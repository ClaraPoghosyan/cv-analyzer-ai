# CV Analyzer AI

**AI-powered CV and Job Description Matching**

CV Analyzer AI compares a candidate's CV (PDF or DOCX) with a job description using **six cooperating agents**:
CV Parsing, Job Description Analysis, Matching and Evaluation, **Machine Learning** (scikit-learn), Career
Development and an **Export System** (PDF/DOCX). It computes a **transparent, reproducible match score**,
explains strengths and gaps, adds an ML similarity/job-family analysis, builds a personalised learning path and
exports everything as a downloadable report.

> **Full technical documentation of the 6-agent system** (architecture, every agent, the ML model and its
> evaluation, the export system, an end-to-end example and presentation notes):
> [`docs/MULTI_AGENT_SYSTEM.md`](docs/MULTI_AGENT_SYSTEM.md)

- Angular 20 frontend (standalone components, Angular Material, Reactive Forms, signals)
- Python 3.11+ FastAPI backend with Pydantic models
- Anthropic **Claude** (`claude-opus-5-5` by default) via the official `anthropic` SDK, using structured outputs
- Live agent progress streamed to the UI (NDJSON)

---

## Architecture

```text
Angular (http://localhost:4200)
   │  multipart/form-data: cv_file + job_description            AnalysisResult JSON ──► /api/analysis/export
   ▼                                                                                   (PDF / DOCX download)
FastAPI  (/api/analysis, /api/analysis/stream)
   ▼
Orchestrator  (typed Pydantic hand-offs, live status, timeout, cache, failure policy)
   ├── 1 CV Parsing Agent              ─┐ concurrent   document extraction + Claude + validation
   ├── 2 Job Description Analysis Agent ┘              Claude + importance classification
   ├── 3 Matching and Evaluation Agent                 deterministic score + Claude explanation
   ├── 4 Machine Learning Agent                        TF-IDF cosine, LSA + K-Means clusters, k-NN roles
   ├── 5 Career Development Agent                      gaps, learning path, certifications, roles (+ Claude)
   └── 6 Export System Agent                           report manifest; PDF/DOCX rendering on demand
```

### How the agents communicate

The agents never call each other. The **orchestrator** (`backend/app/agents/orchestrator.py`) passes **typed
Pydantic objects** between them, and every agent's `BaseAgent.run()` validates its input and re-validates its
output:

| Agent | Input | Output |
|---|---|---|
| 1 CV Parsing (`cv_parsing_agent.py`) | CV text | `CVParsingResult` = `CandidateProfile` + `CVValidationReport` |
| 2 Job Description Analysis (`job_analysis_agent.py`) | job text | `JobAnalysisResult` = `JobRequirements` + `JobInsights` |
| 3 Matching and Evaluation (`matching_agent.py`) | profile + requirements | `MatchAnalysis` |
| 4 Machine Learning (`ml_agent.py`) | texts + profile + requirements + match | `MLAnalysis` |
| 5 Career Development (`career_agent.py`) | outputs of 1–4 | `CareerReport` |
| 6 Export System (`export_agent.py`) | the complete `AnalysisResult` | `ReportManifest`; PDF/DOCX on download |

Agents 1–3 are **critical** (a failure stops the analysis; later agents are marked `skipped`). Agents 4–6 are
**optional**: a failure is reported in `agent_statuses`, the field stays `null` and the analysis still
completes. Identical CV / job texts reuse cached Agent 1/2 results (in memory, 15 min TTL). Every state change
(`pending → running → completed / failed / skipped`) is streamed to the frontend.

### Scoring logic (deterministic and reproducible)

| Criterion        | Weight | Fulfilment ratio                                                |
|------------------|--------|-----------------------------------------------------------------|
| Required skills  | 50 %   | matched required skills / required skills                        |
| Experience       | 20 %   | `min(candidate_years / required_years, 1)`                        |
| Education        | 10 %   | 1 if the required degree level is met, 0.5 for a lower degree, 0 if none |
| Certifications   | 10 %   | matched required certifications / required certifications        |
| Preferred skills | 10 %   | matched preferred skills / preferred skills                      |

```text
overall = Σ(weight_i × ratio_i) / Σ(weight_i of applicable criteria) × 100
```

A criterion the job does not define (e.g. no certifications requested) is *not applicable*: its weight is
redistributed across the others, so the candidate is neither rewarded nor penalized. Skill matching normalizes
names (case, punctuation, versions such as "Python 3"), resolves aliases (`JS → JavaScript`, `Postgres →
PostgreSQL`, `K8s → Kubernetes`...), applies a few implications (`PostgreSQL ⇒ SQL`, `GitHub Actions ⇒ CI/CD`) and
whole-phrase containment (`AWS` matches `AWS Lambda`, but `Java` does not match `JavaScript`). The same
structured inputs always produce the same score, and the full per-criterion breakdown is returned and displayed.

---

## Technologies

| Layer      | Technology |
|------------|------------|
| Frontend   | Angular 20.3, TypeScript 5.9, Angular Material 20.2 (M3 theme), RxJS 7.8, SCSS, Karma + Jasmine |
| Backend    | Python 3.11+ (tested with 3.12), FastAPI 0.141, Uvicorn 0.54, Pydantic 2.13, pydantic-settings 2.15 |
| AI         | Anthropic Python SDK 1.9 (`anthropic`), Claude Opus 5.5 (`claude-opus-5-5`), adaptive thinking, structured outputs |
| Documents  | PyMuPDF 1.28 (PDF), python-docx 1.2 (DOCX), python-multipart |
| ML         | scikit-learn 1.10 (TF-IDF, TruncatedSVD, K-Means, silhouette/ARI), NumPy, joblib |
| Export     | reportlab 5.1 (PDF), python-docx (DOCX), matplotlib 3.11 (charts) |
| Testing    | pytest 9, FastAPI TestClient (httpx), Karma/Jasmine (ChromeHeadless) |
| Deployment | Docker, Docker Compose, nginx |

Versions are pinned in `backend/requirements.txt` and `frontend/package.json`.

---

## Project structure

```text
cv-analyzer-ai/
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app, middleware, exception handlers
│   │   ├── config.py               # Pydantic Settings (.env)
│   │   ├── dependencies.py         # DI providers (AI service, parser, orchestrator)
│   │   ├── exceptions.py           # Domain errors → HTTP status codes
│   │   ├── api/routes/             # health.py, analysis.py (+ export), ml.py
│   │   ├── agents/                 # base_agent, the 6 agents, orchestrator, cache
│   │   ├── ml/                     # preprocessing, similarity, role_model (K-Means), train CLI, data/role_catalog.json
│   │   ├── export/                 # report_builder, charts, pdf_renderer, docx_renderer
│   │   ├── data/                   # learning_resources.json (official docs only)
│   │   ├── models/                 # candidate, job, analysis, ml, career, report
│   │   ├── services/               # document_parser, ai_service, scoring, cv_validation, job_insights, career_planner
│   │   └── utils/logger.py         # structured JSON logging
│   ├── tests/                      # pytest suite + data/ (fictional sample CV & job description)
│   ├── scripts/generate_sample_cv.py
│   ├── requirements.txt, .env.example, Dockerfile
├── frontend/
│   ├── src/app/
│   │   ├── core/                   # models, services, guards, utils
│   │   ├── features/               # dashboard, cv-upload, job-description, analysis-result
│   │   ├── shared/                 # analysis-progress, match-score, skills, recommendations, file-size pipe
│   │   ├── app.component.ts, app.routes.ts, app.config.ts
│   ├── src/environments/           # API URL per build configuration
│   ├── angular.json, package.json, Dockerfile, nginx.conf
├── docs/MULTI_AGENT_SYSTEM.md      # full documentation of the 6-agent system
├── docker-compose.yml
└── README.md
```

---

## Installation

### Prerequisites

- Python **3.11 or newer**
- Node.js **20.19+** (or 22.12+) and npm
- An Anthropic API key from <https://console.anthropic.com/>

### Backend

```bash
cd backend
python -m venv venv
```

Activate the virtual environment:

- Windows: `venv\Scripts\activate`
- Linux/macOS: `source venv/bin/activate`

Install dependencies:

```bash
pip install -r requirements.txt
```

Copy `.env.example` to `.env` (Windows: `copy .env.example .env`, Linux/macOS: `cp .env.example .env`) and set
your key:

```dotenv
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-opus-5-5
FRONTEND_URL=http://localhost:4200
```

Run the API:

```bash
uvicorn app.main:app --reload
```

The API runs on <http://localhost:8000>. Interactive API documentation: <http://localhost:8000/docs> (Swagger UI)
and <http://localhost:8000/redoc>.

### Frontend

```bash
cd frontend
npm install
ng serve        # or: npm start  (if the Angular CLI is not installed globally)
```

Open <http://localhost:4200>. In development the app calls the backend at `http://localhost:8000/api`
(`src/environments/environment.development.ts`). The header badge shows whether the API is online and whether
the AI key is configured.

### Environment variables (backend)

| Variable | Default | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | – (required) | Anthropic API key. Only ever read by the backend. |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Claude model used by all agents. |
| `ANTHROPIC_EFFORT` | `medium` | Reasoning effort: `low`, `medium`, `high`, `xhigh`, `max`. |
| `ANTHROPIC_TIMEOUT_SECONDS` | `120` | Per-request timeout for Claude calls. |
| `ANTHROPIC_MAX_RETRIES` | `2` | SDK retries for transient errors (429 / 5xx / network). |
| `ANTHROPIC_ENABLE_FALLBACKS` | `true` | Server-side refusal fallback (`fallbacks: "default"`); set `false` to disable. |
| `FRONTEND_URL` | `http://localhost:4200` | Allowed CORS origin(s), comma-separated. |
| `MAX_UPLOAD_SIZE_MB` | `10` | Maximum CV file size. |
| `MAX_CV_CHARACTERS` / `MAX_JOB_DESCRIPTION_CHARACTERS` | `60000` / `20000` | Input length limits. |
| `ANALYSIS_TIMEOUT_SECONDS` | `300` | Overall time budget for one analysis. |
| `LOG_LEVEL` | `INFO` | Log level. |

> The original specification mentioned `OPENAI_API_KEY` / `OPENAI_MODEL`; since the project uses Claude, these are
> `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`.

---

## Running with Docker Compose

```bash
cp backend/.env.example backend/.env   # then set ANTHROPIC_API_KEY
docker compose up --build
```

- Frontend: <http://localhost:4200> (nginx serves the Angular build and proxies `/api` to the backend)
- Backend: <http://localhost:8000> (docs at `/docs`)

---

## Running the tests

```bash
# Backend
cd backend
pytest

# Frontend (headless Chrome)
cd frontend
npm run test:ci      # or: ng test   (watch mode)
```

The backend tests (116) never call Claude: a fake AI service returns fictional canned agent output. They cover the
health endpoint, CORS, PDF/DOCX parsing, invalid/oversized/corrupted files, Pydantic models and strict output
schemas, the scoring logic, the analysis and streaming endpoints, AI error mapping and orchestrator timeouts, and
for the 6-agent upgrade: each agent independently, agent-to-agent hand-offs, optional-agent failures, the cache,
contract violations, ML preprocessing/training/evaluation/persistence/prediction and PDF/DOCX generation.
Frontend tests cover file validation, the upload component, the HTTP service (multipart request, NDJSON stream
parsing, error mapping), the dashboard's button/error states and result rendering.

Sample data (fictional): `backend/tests/data/sample_cv.{txt,pdf,docx}` and
`backend/tests/data/sample_job_description.txt`. Regenerate the PDF/DOCX with
`python scripts/generate_sample_cv.py`. The dashboard's **Use sample** button fills in the sample job description.

---

## API

### `GET /api/health`

```json
{ "status": "ok", "service": "CV Analyzer AI", "version": "1.0.0", "ai_configured": true, "model": "claude-opus-5-5" }
```

### `POST /api/analysis`

`multipart/form-data` fields: `cv_file` (PDF/DOCX, ≤ 10 MB), `job_description` (text).

```bash
curl -X POST http://localhost:8000/api/analysis \
  -F "cv_file=@backend/tests/data/sample_cv.pdf;type=application/pdf" \
  -F "job_description=<backend/tests/data/sample_job_description.txt"
```

Response (abridged):

```json
{
  "candidate": {
    "full_name": "Alex Morgan",
    "email": "alex.morgan@example.com",
    "skills": ["Python", "SQL", "JavaScript", "FastAPI", "Django", "PostgreSQL", "Redis", "Git", "Docker", "GitHub Actions", "REST API"],
    "total_experience_years": 4.5,
    "education": [{ "degree": "BSc Computer Science", "degree_level": "bachelor", "institution": "State University of Springfield" }],
    "cv_quality_issues": [
      { "category": "achievements", "severity": "medium",
        "description": "The Northwind Digital role lists duties without measurable outcomes.",
        "suggestion": "Add metrics such as report usage or time saved." }
    ]
  },
  "job": {
    "job_title": "Senior Python Backend Engineer",
    "seniority": "senior",
    "required_skills": ["Python", "FastAPI", "Django", "SQL", "PostgreSQL", "Docker", "Kubernetes", "AWS", "Git", "CI/CD"],
    "preferred_skills": ["Terraform", "Kafka", "Redis"],
    "required_experience_years": 5,
    "minimum_education_level": "bachelor"
  },
  "match": {
    "overall_match_score": 79.3,
    "matched_skills": ["Python", "FastAPI", "Django", "SQL", "PostgreSQL", "Docker", "Git", "CI/CD"],
    "missing_required_skills": ["Kubernetes", "AWS"],
    "matched_preferred_skills": ["Redis"],
    "experience_match": false,
    "education_match": true,
    "certification_match": null,
    "score_breakdown": [
      { "key": "required_skills", "label": "Required skills", "weight": 50, "applicable": true, "score": 0.8,
        "effective_weight": 55.56, "points": 44.44, "details": "8 of 10 required skills found." }
    ],
    "summary": "…",
    "strengths": ["…"],
    "gaps": ["…"],
    "recommendations": ["Add Kubernetes experience …", "Highlight AWS-related projects …"]
  },
  "agent_statuses": [
    { "agent": "CV Parsing Agent", "status": "completed", "message": "Candidate profile extracted and validated.", "duration_ms": … },
    { "agent": "Job Description Analysis Agent", "status": "completed", "message": "Job requirements analyzed.", "duration_ms": … },
    { "agent": "Matching and Evaluation Agent", "status": "completed", "message": "Match analysis completed.", "duration_ms": … },
    { "agent": "Machine Learning Agent", "status": "completed", "message": "ML similarity and role clustering completed.", "duration_ms": … },
    { "agent": "Career Development Agent", "status": "completed", "message": "Career development report generated.", "duration_ms": … },
    { "agent": "Export System Agent", "status": "completed", "message": "Report ready for PDF and DOCX download.", "duration_ms": … }
  ],
  "document": { "filename": "sample_cv.pdf", "file_type": "pdf", "size_bytes": 2721, "page_count": 1, "character_count": 1523 },
  "model": "claude-opus-5-5",
  "processing_time": 30.4,
  "cv_validation": { "completeness_score": 100, "missing_sections": [], "corrections": ["…"], "warnings": ["…"], … },
  "job_insights": { "requirements": [{ "name": "Python", "category": "technical_skill", "importance": "critical", … }], … },
  "ml_analysis": { "text_similarity": { "cosine_similarity": 0.151, "percentile_vs_reference_roles": 100, … },
                   "role_predictions": [ … ], "cluster": { "label": "Backend Development", … }, "model": { … } },
  "career_report": { "skill_gaps": [ … ], "learning_path": [ … ], "certifications": [ … ], "suitable_roles": [ … ], … },
  "report": { "sections_included": [ … ], "sections_missing": [], "available_formats": ["pdf", "docx"] }
}
```

(Values from Claude will vary slightly between runs; given the same extracted profiles, the score is always
identical.)

### `POST /api/analysis/stream`

Same input. Responds with `application/x-ndjson`, one JSON event per line — used by the UI for live progress:

```text
{"type":"status","agent_statuses":[...all pending...]}
{"type":"status","agent_statuses":[...CV Analyzer running...]}
...
{"type":"result","result":{ ...AnalysisResult... }}
```

On failure the last event is `{"type":"error","status_code":502,"error":{"code":"...","message":"..."},"agent_statuses":[...]}`.

### `POST /api/analysis/export?format=pdf|docx`

Body: an `AnalysisResult` (as returned above). Returns the report as an attachment
(`Content-Disposition: attachment; filename="cv-analysis-<name>.pdf"`). The AI agents are not run again.

### `GET /api/ml/model`

Machine Learning Agent model status: algorithms, data source, document count, and evaluation metrics
(selected k, silhouette, adjusted Rand index, purity) computed at training time. Retrain with
`python -m app.ml.train`.

### Errors

All errors use one sanitized format: `{"error": {"code": "...", "message": "..."}, "request_id": "..."}`.

| Status | Code(s) | Cause |
|---|---|---|
| 400 | `missing_file`, `invalid_file` | No file, empty or corrupted file, content does not match extension |
| 413 | `file_too_large` | File exceeds 10 MB |
| 415 | `unsupported_file_type` | Not `.pdf` / `.docx`, or MIME type mismatch |
| 422 | `empty_cv`, `document_parsing_error`, `empty_job_description`, `content_too_long`, `validation_error`, `ai_refused` | Unreadable/empty input or declined content |
| 429 | `ai_rate_limited` | Claude rate limit |
| 502 | `ai_service_error`, `ai_invalid_response` | Claude API failure or response failing schema validation |
| 503 | `ai_not_configured` | Missing/invalid API key or unavailable model |
| 504 | `ai_timeout` | Claude or overall analysis timed out |
| 500 | `internal_error`, `export_failed`, `agent_contract_violation` | Unexpected error, report generation failure, or an agent produced invalid data (details only in server logs) |

---

## Security

- The Anthropic API key lives only in `backend/.env` (git-ignored) and is never sent to the browser.
- Uploads are validated by extension, MIME type, **file signature** (`%PDF-` / DOCX zip with `word/document.xml`)
  and size (read in chunks, aborted above the limit); password-protected PDFs are rejected.
- CV text is never logged; logs contain only event names, sizes, counts, durations and token usage. The uploaded
  file name is not logged, and contact details are not sent to the Matching Agent.
- Errors returned to the frontend are sanitized; stack traces stay in server logs.
- CORS only allows the configured `FRONTEND_URL` origin(s).
- User-provided CV / job text is wrapped in delimiters and treated as data in every agent prompt.
- The ML Agent strips emails, URLs and phone numbers before vectorising, and builds the role-matching document
  from structured fields only (no contact data). The agent cache lives only in memory with a TTL.
- The trained model is loaded with joblib (pickle) only from a file the app wrote itself; it is git-ignored.
- Exported reports escape all user text; learning-resource links come from a curated file, never from the LLM.

## Notes and decisions

- **Claude instead of OpenAI**, as requested. The single shared `AIService` wraps `anthropic.AsyncAnthropic`
  (one connection pool), maps every SDK error to a domain error and requests JSON-schema-constrained output with
  adaptive thinking.
- **Live progress** uses a streaming NDJSON endpoint rather than WebSockets: it works with plain `HttpClient`
  (download progress events) and through the nginx proxy (`proxy_buffering off`).
- A *results* route (`/results`) shows the report; it is guarded so it's only reachable after an analysis.
- Scanned (image-only) PDFs contain no extractable text and are rejected with a clear message (no OCR).
