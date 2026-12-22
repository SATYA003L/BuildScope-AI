"""Display verified source excerpts without changing verification or calculations."""
import re
from decimal import Decimal
from .models import Chunk
from .takeoff import parse_measurement, signature
from .verification import norm


def present_claims(claims):
    """Collapse equivalent dimension readings, but never conflicting readings.

    Only parse text already accepted by the evidence verifier, and only when
    the complete excerpt is contained in a single verified citation.
    """
    measurements, excerpts, citations = {}, [], []
    seen_quotes = set()
    review_required = False
    for claim in claims:
        claim_text = claim["text"]
        measurement = None
        for cite in claim["citations"]:
            review_required |= bool(cite.get("review_required"))
            key = (cite["chunk_id"], cite["quote"])
            if key not in seen_quotes:
                citations.append(cite)
                seen_quotes.add(key)
            if measurement is None and norm(claim_text) in norm(cite["quote"]):
                measurement = parse_measurement(Chunk(
                    id=cite["chunk_id"], document_id=cite["document_id"],
                    page=cite["page"], source=cite["source"], text=claim_text,
                ))
        if measurement:
            measurements.setdefault(signature(measurement), measurement)
        elif claim_text.strip() and norm(claim_text) not in {norm(x) for x in excerpts}:
            excerpts.append(claim_text)
    # Different readings for the same element must remain visible.
    elements = [(m.element.casefold(), m.work) for m in measurements.values()]
    return {
        "measurements": list(measurements.values()),
        "excerpts": excerpts, "citations": citations,
        "review_required": review_required,
        "conflicting": len(set(elements)) < len(elements),
    }


def dimension_value(value):
    return format(value, ",f").rstrip("0").rstrip(".") if value != value.to_integral() else format(value.quantize(1), ",f")


def dimension_text(measurement):
    values = [measurement.length, measurement.width]
    if measurement.depth is not None:
        values.append(measurement.depth)
    return " × ".join(dimension_value(v) for v in values) + " " + measurement.dimension_unit



def clean_boq_description(description):
    """Remove recognizable OCR boundary artifacts for display only."""
    lines = [line.strip() for line in description.splitlines()
             if line.strip()]

    if len(lines) > 1 and re.match(
        r"^(including|and|as directed|etc\.)\b",
        lines[0], re.I
    ):
        if re.search(r"\bcomplete\.?$", lines[0], re.I):
            lines = lines[1:]

    lines = [
        re.sub(r"^\s*\d+\s*\|\s*", "", line)
        for line in lines
    ]

    return " ".join(lines).strip()


def detect_boq_currency(text):
    """Return INR only when explicit and unambiguous."""
    patterns = {
        "INR": r"\u20b9|\bINR\b|\bRs\.?\s*[\d:]",
        "USD": r"\bUSD\b|US\$",
        "EUR": r"\bEUR\b|\u20ac",
        "GBP": r"\bGBP\b|\u00a3",
        "OTHER": r"\$|\b(?:AED|SAR|CAD|AUD|JPY|CNY|PKR|LKR|NPR)\b"
    }

    found = {
        code for code, pattern in patterns.items()
        if re.search(pattern, text, re.I)
    }

    return "INR" if found == {"INR"} else None


def boq_currency_evidence(excerpt, citations, db):
    """Find explicit currency evidence on the cited source page."""
    matching = [
        c for c in citations
        if norm(excerpt) in norm(c["quote"])
    ]

    locations = {
        (c["document_id"], c["page"]) for c in matching
    }

    if len(locations) != 1:
        return None

    doc_id, page = next(iter(locations))

    chunks = [
        c for c in db.chunks([doc_id])
        if c.page == page
    ]

    combined = "\n".join(c.text for c in chunks)

    if detect_boq_currency(combined) != "INR":
        return None

    for chunk in chunks:
        for line in chunk.text.splitlines():
            if detect_boq_currency(line) == "INR":
                return {
                    "currency": "INR",
                    "document_id": doc_id,
                    "page": page,
                    "quote": line.strip()
                }

    return None


def parse_boq_excerpt(text):
    """Recognize a single OCR BOQ row conservatively."""
    number = r"[0-9]+(?:,[0-9]+)*(?:\.[0-9]+)?"

    pattern = (
        rf"(?P<quantity>{number})\s+"
        r"(?P<unit>(?:each\s+)?(?:cum|sqm|rm|kg|nos?))\s+"
        rf"(?P<rate>{number})\s+"
        rf"(?P<amount>{number})(?![\d.,])"
    )

    matches = list(re.finditer(pattern, text, re.I))

    if len(matches) != 1:
        return None

    match = matches[0]
    description = text[:match.start()].strip()

    if not description or not re.search(r"[A-Za-z]{3}", description):
        return None

    unit = match.group("unit").lower()
    unit = re.sub(r"^each\s+", "", unit)

    units = {
        "cum": "m\u00b3",
        "sqm": "m\u00b2",
        "rm": "m",
        "kg": "kg",
        "no": "no.",
        "nos": "nos."
    }

    quantity = Decimal(match.group("quantity").replace(",", ""))
    rate = Decimal(match.group("rate").replace(",", ""))
    amount = Decimal(match.group("amount").replace(",", ""))

    if abs(quantity * rate - amount) > Decimal("0.01"):
        return None

    return {
        "description": clean_boq_description(description),
        "quantity": quantity,
        "unit": units[unit],
        "rate": rate,
        "amount": amount,
        "currency": detect_boq_currency(text),
        "source_text": text
    }
