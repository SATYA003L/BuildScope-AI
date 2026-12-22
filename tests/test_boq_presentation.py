from decimal import Decimal
from buildscope.presentation import (
    parse_boq_excerpt,
    detect_boq_currency,
    boq_currency_evidence,
)
from buildscope.models import Chunk


ROW = (
    "including dressing and levelling the bed etc. complete\n"
    "Filling in foundation and plinth with excavated earth\n"
    "2 |including watering and ramming as directed by the\n"
    "99.09\nEach cum\n146.51\n14517.68"
)


def test_boq_values():
    row = parse_boq_excerpt(ROW)
    assert row["quantity"] == Decimal("99.09")
    assert row["rate"] == Decimal("146.51")
    assert row["amount"] == Decimal("14517.68")
    assert row["unit"] == "m\u00b3"


def test_boq_description_cleanup():
    row = parse_boq_excerpt(ROW)
    assert row["description"].startswith(
        "Filling in foundation"
    )
    assert "2 |" not in row["description"]
    assert "levelling the bed" not in row["description"]


def test_original_evidence_preserved():
    assert parse_boq_excerpt(ROW)["source_text"] == ROW


def test_invalid_arithmetic_rejected():
    assert parse_boq_excerpt(
        ROW.replace("14517.68", "99999.99")
    ) is None


def test_explicit_currency():
    assert detect_boq_currency("Rs. 4196093.00") == "INR"
    assert detect_boq_currency("INR 5000") == "INR"


def test_missing_currency():
    assert detect_boq_currency(ROW) is None


def test_mixed_currency_rejected():
    assert detect_boq_currency("INR 5000 USD 100") is None


def test_currency_source_page():
    class DB:
        def chunks(self, ids):
            return [
                Chunk(
                    id="c1",
                    document_id="doc",
                    page=1,
                    source="ocr",
                    text="Rs. 4196093.00"
                )
            ]

    citations = [{
        "document_id": "doc",
        "page": 1,
        "quote": ROW
    }]

    result = boq_currency_evidence(ROW, citations, DB())
    assert result["currency"] == "INR"
    assert result["page"] == 1
    assert result["quote"] == "Rs. 4196093.00"


def test_unrelated_currency_page_rejected():
    class DB:
        def chunks(self, ids):
            return [
                Chunk(
                    id="c2",
                    document_id="doc",
                    page=2,
                    source="ocr",
                    text="Rs. 5000"
                )
            ]

    citations = [{
        "document_id": "doc",
        "page": 1,
        "quote": ROW
    }]

    assert boq_currency_evidence(
        ROW, citations, DB()
    ) is None
