# CV Analyzer AI — Backend

FastAPI service that parses CVs (PDF/DOCX) and runs six agents through an orchestrator (CV Parsing, Job
Description Analysis, Matching and Evaluation, Machine Learning, Career Development, Export System), returning a
structured, deterministically scored match report with ML insights, a career plan and PDF/DOCX export. See
[`../docs/MULTI_AGENT_SYSTEM.md`](../docs/MULTI_AGENT_SYSTEM.md) for the full documentation and the [root README](../README.md) for the
architecture, scoring logic and API reference.

## Setup

```bash
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # Linux/macOS
pip install -r requirements.txt
cp .env.example .env           # Windows: copy .env.example .env  — then set ANTHROPIC_API_KEY
uvicorn app.main:app --reload
```

- API: <http://localhost:8000>
- Swagger UI: <http://localhost:8000/docs> · ReDoc: <http://localhost:8000/redoc> · OpenAPI: `/openapi.json`

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Health check (`{"status": "ok", ...}`) |
| POST | `/api/analysis` | `cv_file` + `job_description` → `AnalysisResult` JSON |
| POST | `/api/analysis/stream` | Same input; NDJSON stream of agent status events then the result |
| POST | `/api/analysis/export?format=pdf\|docx` | `AnalysisResult` JSON body → downloadable report |
| GET | `/api/ml/model` | ML model status and evaluation metrics |

## Layout

```text
app/
├── main.py              # app factory, CORS, request-ID middleware, error handlers
├── config.py            # Settings from environment / .env
├── dependencies.py      # dependency injection providers
├── exceptions.py        # domain errors with HTTP status + stable error codes
├── api/routes/          # health.py, analysis.py (+ export), ml.py
├── agents/              # base_agent, cv_parsing, job_analysis, matching, ml, career, export agents; orchestrator; cache
├── ml/                  # TF-IDF similarity, K-Means role model, train CLI, data/role_catalog.json
├── export/              # report builder, matplotlib charts, PDF (reportlab) and DOCX renderers
├── data/                # learning_resources.json
├── models/              # candidate, job, analysis, ml, career, report (Pydantic)
├── services/            # ai_service, document_parser, scoring, cv_validation, job_insights, career_planner
└── utils/logger.py      # JSON logging with request IDs
```

## ML model

```bash
python -m app.ml.train      # train + save to app/ml/artifacts/, print silhouette / ARI / purity
```

The app also trains automatically on startup if the saved model is missing or stale.

## Tests

```bash
pytest
```

Tests use a fake AI service and never call the Anthropic API. Sample fictional data lives in `tests/data/`;
regenerate the PDF/DOCX fixtures with `python scripts/generate_sample_cv.py`.
