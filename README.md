# BuildScope AI

[Open the live application](https://buildscope-ai.streamlit.app/)

Try **Sample project → Footing detail → Generate estimate** for a 0.702 m³ footing priced at INR 3,510. For live inference, select **AI workspace**, load the sample footing and rates, and consent to sending the selected evidence to Groq.

### Multimodal Construction Document Intelligence & Estimation Agent

![Python](https://img.shields.io/badge/Python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688)
![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B)
![Tests](https://img.shields.io/badge/Local_Tests-61_Passed-brightgreen)
![CI](https://github.com/SATYA003L/BuildScope-AI/actions/workflows/test.yml/badge.svg)

BuildScope AI is a Python-based construction document intelligence
application that transforms annotated engineering drawings, specifications,
rate schedules and Bills of Quantities (BOQs) into evidence-grounded
answers and reviewable cost estimates.

It combines multimodal document processing, hybrid retrieval, AI agent
workflows, deterministic engineering calculations and human verification.

## Problem Statement

Construction professionals manually review drawings, specifications
and financial documents to identify dimensions, calculate quantities,
match rates and validate estimates.

This process is time-consuming and susceptible to transcription errors,
incorrect rate selection and duplicate measurements.

BuildScope AI assists engineers by connecting extracted information
with its original source and providing transparent calculations.

## Key Features

- Multimodal PDF and image ingestion
- Native PDF text and table extraction
- OCR-first processing with optional vision inference
- Hybrid retrieval using BM25 and vector similarity
- Natural-language document Q&A with page-level citations
- Structured BOQ extraction and arithmetic validation
- Read-only AI agent with bounded tool execution
- Dimension-based quantity takeoff
- Rate schedule matching and cost estimation
- Duplicate element identification and conflict resolution
- Human-in-the-loop approval workflows
- CSV exports and review audit trails
- Local fallback mechanisms for supported queries

## System Architecture

```mermaid
flowchart TD
    A[Construction Documents] --> B[Document Ingestion]
    B --> C[PyMuPDF]
    B --> D[Tesseract OCR]
    B --> E[Vision Model]

    C --> F[Evidence Chunking]
    D --> F
    E --> F

    F --> G[(SQLite Evidence Store)]

    G --> H[BM25 Retrieval]
    G --> I[Vector Retrieval]

    H --> J[Reciprocal Rank Fusion]
    I --> J

    J --> K[Question Answering and Agent]
    K --> L[Citation Verification]
    K --> M[Engineering Calculation Tools]
    K --> N[BOQ Extraction]

    L --> O[Streamlit Dashboard]
    M --> O
    N --> O

    O --> P[Human Review]
    P --> Q[Approved Estimates and Exports]
```

## Technology Stack

| Component | Technology |
|---|---|
| Programming language | Python 3.12 |
| Frontend | Streamlit |
| Backend API | FastAPI |
| Database | SQLite |
| Document processing | PyMuPDF |
| OCR | Tesseract |
| Text inference | GPT-OSS 20B through Groq, configurable |
| Vision inference | Configurable multimodal model |
| Semantic embeddings | all-MiniLM-L6-v2 |
| Keyword retrieval | BM25 |
| Ranking fusion | Reciprocal Rank Fusion |
| Data validation | Pydantic |
| Numerical calculations | Python Decimal |
| Testing | Pytest |
| CI | GitHub Actions |

## Application Modes

| Capability | Sample project | Public AI workspace | Local private workspace |
|---|---|---|---|
| Documents | Bundled samples | Samples or uploads | Uploads |
| Retrieval | BM25 + feature hashing | BM25 + feature hashing | Optional MiniLM + BM25 |
| Agent planning | Rules | Groq or local rules | Configurable |
| Image processing | Preloaded examples | Qwen vision | Optional OCR and vision |

Use only non-sensitive examples online. Selected evidence can be sent to Groq with consent. Public uploads support three files of up to 10 MB and 15 pages each, with vision limited to three pages per file. Multiple visitors share inference limits. Export work before ending a session.

## Live verification

Three independent synthetic inputs tested two trades, separate pricing and a scanned schedule. These are individual checks, not a real-world accuracy benchmark.

| Check | Observed result |
|---|---|
| F17 concrete, two 2 × 1.5 × 0.4 m footings | 2.4 m³ at INR 6,250/m³ = INR 15,000 |
| E08 excavation from a PNG | 3 m³ at INR 250/m³ = INR 750 |
| Quantity takeoff | INR 15,750 draft subtotal |
| Read-only agent | Returned both correctly priced rows |
| Inspection lead | Priya Rao, North.pdf page 1 |
| Missing F99 | Declined to supply a measurement |
| Repeat question | One cache hit without another model request |

## AI Agent Workflow

```mermaid
flowchart TD
    A[User Question] --> B[Intent and Scope Identification]
    B --> C[Agent Planner]

    C --> D[Retrieve Evidence]
    C --> E[Calculate Estimate]
    C --> F[Inspect BOQ]

    D --> G[Evidence Validation]
    E --> H[Deterministic Calculations]
    F --> G

    G --> I{Sufficient Evidence?}
    I -->|Yes| J[Cited Answer]
    I -->|No| K[Abstain or Request Review]

    H --> L[Rate and Conflict Checks]
    L --> M[Draft Estimate]
    M --> N[Human Approval]
```

The agent operates within a restricted set of application tools.
Approval decisions remain under human control.

## Example — Foundation Cost Estimation

Consider a reinforced concrete footing with the following labeled
measurements and an illustrative concrete rate.

| Parameter | Value |
|---|---:|
| Element ID | F03 |
| Count | 1 |
| Length | 1,800 mm |
| Width | 1,300 mm |
| Depth | 300 mm |
| Concrete rate | INR 5,000/m³ |

### Quantity calculation

```text
Volume = Count × Length × Width × Depth

       = 1 × 1.8 × 1.3 × 0.3

       = 0.702 m³
```

### Cost calculation

```text
Cost = Quantity × Unit Rate

     = 0.702 × 5,000

     = INR 3,510.00
```

The application retains the drawing and rate schedule citations
for human verification before approval.

## Installation

### Prerequisites

- Python 3.12
- Git
- Tesseract OCR for optional local OCR

### Clone the repository

```bash
git clone https://github.com/SATYA003L/BuildScope-AI.git
cd BuildScope-AI
```

### Create a virtual environment

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Install dependencies

```powershell
python -m pip install -r requirements.txt
```

## Running the Public Demo

No API key or external model is required.

```powershell
.\Start-Demo.ps1
```

Alternatively:

```bash
python -m streamlit run public_demo.py
```

Open http://localhost:8501 or the URL printed by Streamlit.

## Running the Full Application

Install semantic retrieval dependencies.

```powershell
python -m pip install -e ".[semantic]"
```

Create a local environment configuration.

```powershell
Copy-Item .env.example .env
notepad .env
```

Example configuration:

```env
BUILDSCOPE_PROVIDER=openai_compatible
BUILDSCOPE_BASE_URL=https://api.groq.com/openai/v1
BUILDSCOPE_API_KEY=your_api_key_here
BUILDSCOPE_TEXT_MODEL=openai/gpt-oss-20b
BUILDSCOPE_VISION_MODEL=your_supported_vision_model
BUILDSCOPE_EMBEDDER=sentence_transformer
BUILDSCOPE_EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
BUILDSCOPE_OCR=1
BUILDSCOPE_VISION_MODE=auto
```

Configure a vision-capable model supported by your provider.
Install Tesseract OCR and ensure it is available on PATH.

Start the application:

```powershell
.\Start-Local.ps1
```

Select Private workspace to process custom documents.

Never commit API keys, private drawings or local databases.

## Try the Demo

Select the Footing detail drawing set.

### Document Q&A

| Question | Expected result |
|---|---|
| What are the dimensions of F03? | 1,800 × 1,300 × 300 mm |
| What is the depth of F1? | Missing measurement for F1 |

### Read-Only Agent

Ask:

> Calculate the concrete quantity and total cost of the footing using the selected drawing and rate schedule.

Expected result:

- Concrete quantity — 0.702 m³
- Draft cost — INR 3,510.00
- Drawing and rate schedule references

### Quantity Takeoff

1. Select the footing drawing and rate schedule.
2. Click Generate estimate.
3. Inspect the calculated quantity and cost.
4. Compare the source drawing and rate schedule.
5. Record a review decision.
6. Export the reviewed estimate.

## Reliability and Verification

BuildScope AI incorporates multiple safeguards.

- Pydantic schema validation
- Exact source excerpt verification
- Numeric evidence checks
- Document and page-level citations
- OCR transcription review
- Duplicate element detection
- Conflicting measurement checks
- Decimal-based arithmetic
- Provider error handling and bounded retries
- Local extraction for supported queries
- Human approval and review history

Citation matching establishes that quoted evidence exists.
Semantic correctness and engineering applicability still require review.

## Testing and Evaluation

Install the testing dependency.

```bash
python -m pip install pytest
python -m pytest -q
```

### Latest Local Test Results

| Metric | Result |
|---|---:|
| Automated tests | 61 |
| Passed | 61 |
| Failed | 0 |


The test suite covers document processing, retrieval, citation
verification, BOQ presentation, estimation, element identification,
review workflows and dashboard behaviour.

Automated test results measure software behaviour. Real-world
document extraction accuracy requires separate evaluation.

Additional evaluation scripts:

```bash
python evaluate.py
python evaluate_takeoff.py
```

## Project Structure

```text
BuildScope-AI/
├── buildscope/
│   ├── agent.py              Agent planning and execution
│   ├── api.py                FastAPI endpoints
│   ├── boq.py                BOQ extraction
│   ├── config.py             Environment configuration
│   ├── element_answer.py     Element-specific answers
│   ├── estimate_store.py     Estimate review persistence
│   ├── exports.py            CSV exports
│   ├── id_review.py          Ambiguous element resolution
│   ├── ingestion.py          Document processing
│   ├── models.py             Pydantic schemas
│   ├── ocr.py                Tesseract integration
│   ├── presentation.py       Structured answer formatting
│   ├── providers.py          Model provider adapters
│   ├── qa.py                 Evidence-grounded Q&A
│   ├── retrieval.py          Hybrid retrieval
│   ├── storage.py            SQLite persistence
│   ├── takeoff.py            Engineering calculations
│   ├── verification.py       Evidence verification
│   └── static/               Synthetic sample documents
├── tests/                    Automated regression tests
├── evaluation/               Evaluation cases
├── dashboard.py              Full Streamlit application
├── public_demo.py            Public demo entry point
├── evaluate.py               Retrieval evaluation
├── evaluate_takeoff.py       Takeoff evaluation
├── Start-Demo.ps1            Public demo launcher
├── Start-Local.ps1           Full application launcher
├── requirements.txt
├── pyproject.toml
└── .env.example
```

## Deployment

The public demo is designed for Streamlit Community Cloud.

| Setting | Value |
|---|---|
| Repository | SATYA003L/BuildScope-AI |
| Branch | main |
| Entry point | public_demo.py |
| Python | 3.12 |
| API secrets | None required |

For optional public AI access, add BUILDSCOPE_GROQ_KEY and set BUILDSCOPE_PUBLIC_AI to "1" in Streamlit Secrets. Keep credentials out of source control. Sample mode works without secrets. Use a free-plan account for a free demo. One visitor can exhaust the shared quota.

### Privacy and access

Public AI mode allows anonymous visitors to use a shared inference quota. Set BUILDSCOPE_SAMPLES_ONLY to "1" alongside public AI mode to disable visitor uploads while retaining the live agent. Clearing the AI workspace resets session data and cleans its temporary directory. This cannot recall documents sent to Groq or downloaded exports. Reviewer names are self-reported. For confidential workloads, require user identity, authorization and tenant isolation before deployment. Do not expose the standalone API without separate access controls.

## Current Limitations

- Requires explicit, labeled dimensions for supported takeoff.
- Does not infer physical measurements from arbitrary drawing scale.
- Supports rectangular excavation, concrete and masonry volumes
  and gross plaster area.
- OCR and vision transcriptions may require correction.
- Hosted inference depends on provider availability and quotas.
- Estimates exclude taxes, deductions and unsupported geometry.
- Professional engineering review is required before practical use.

## Future Improvements

- CAD and BIM integration
- Coordinate-aware drawing interpretation
- Expanded construction trade coverage
- Larger real-world evaluation datasets
- Persistent multi-user project management
- Production monitoring and observability

## Author

[GitHub — SATYA003L](https://github.com/SATYA003L)

Built at the intersection of Civil Engineering, Artificial
Intelligence and Software Engineering.

## Repository guidance

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
