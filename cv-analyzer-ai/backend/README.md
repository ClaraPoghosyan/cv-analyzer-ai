# CV Analyzer AI — Backend

FastAPI service that parses CVs (PDF/DOCX), runs three Claude agents through an orchestrator and returns a
structured, deterministically scored match report. See the [root README](../README.md) for the full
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

## Layout

```text
app/
├── main.py              # app factory, CORS, request-ID middleware, error handlers
├── config.py            # Settings from environment / .env
├── dependencies.py      # dependency injection providers
├── exceptions.py        # domain errors with HTTP status + stable error codes
├── api/routes/          # health.py, analysis.py
├── agents/              # base_agent, cv_analyzer_agent, job_analyzer_agent, matching_agent, orchestrator
├── models/              # candidate.py, job.py, analysis.py (Pydantic)
├── services/            # ai_service.py (Claude client), document_parser.py, scoring.py
└── utils/logger.py      # JSON logging with request IDs
```

## Tests

```bash
pytest
```

Tests use a fake AI service and never call the Anthropic API. Sample fictional data lives in `tests/data/`;
regenerate the PDF/DOCX fixtures with `python scripts/generate_sample_cv.py`.
