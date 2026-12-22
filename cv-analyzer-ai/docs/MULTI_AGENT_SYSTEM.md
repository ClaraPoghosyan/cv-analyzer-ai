# CV Analyzer AI — The 6-Agent System

Technical and educational documentation of the multi-agent upgrade. Every number in this document was
produced by the code in this repository (see **I. Implementation summary** for how to reproduce it).

Contents

- [A. Project overview](#a-project-overview)
- [B. Architecture](#b-architecture)
- [C. The six agents in detail](#c-the-six-agents-in-detail)
- [D. Machine learning explained](#d-machine-learning-explained)
- [E. Export system explained](#e-export-system-explained)
- [F. Technologies and libraries](#f-technologies-and-libraries)
- [G. End-to-end example](#g-end-to-end-example)
- [H. Presentation preparation](#h-presentation-preparation)
- [I. Implementation summary](#i-implementation-summary)

---

## A. Project overview

### What the CV Analyzer does

A user uploads a CV (PDF or DOCX) and pastes a job description. The system:

1. extracts a structured candidate profile from the CV and checks it for errors;
2. extracts structured job requirements and ranks them by importance;
3. computes a transparent, reproducible **match score** (0–100) and explains strengths, gaps and recommendations;
4. adds an independent **machine-learning** view: text similarity, the job family the candidate belongs to and
   the closest reference roles;
5. produces a personalised **career development plan** (prioritised skill gaps, learning path with official
   resources, certifications, CV improvements, suitable roles);
6. lets the user **download** everything as a professionally formatted PDF or DOCX report with charts and tables.

### Why a multi-agent architecture

The original application already had three Claude-backed agents (CV Analyzer, Job Analyzer, Matching). The
upgrade turns it into six agents because each new capability is a *different kind of work*:

| Kind of work | Needs | Agent |
|---|---|---|
| Reading messy human text | A language model | 1, 2 |
| Deterministic scoring | Plain, testable Python | 3 |
| Statistical learning from data | scikit-learn | 4 |
| Planning from facts | Rules + a language model for wording | 5 |
| File generation | reportlab / python-docx / matplotlib | 6 |

Putting all of that into one function would mix concerns that fail differently, are tested differently and
change for different reasons. Separate agents give each concern:

- **one responsibility**, with a typed input and a typed output (Pydantic models);
- **independent testability**: every agent can run alone with a fake AI service (see `tests/test_*_agent.py`);
- **isolated failure**: if the ML or career agent fails, the analysis still completes (see B. Failure policy);
- **replaceability**: an agent can change internally (another model, another algorithm) without changing others.

### What problems it solves

- Recruiters and candidates get a **score they can audit**: every point is traced to a criterion.
- Candidates get **actionable next steps**, not only a number.
- AI extraction errors are **caught by validation** instead of silently propagating.
- An **ML cross-check** flags cases where keyword wording and actual requirements disagree.
- Results become a **shareable document** (PDF/DOCX).

### Why exactly six agents

The task required an ML agent and an export agent. The other four follow the natural data flow
*input → understanding → evaluation → advice*. Each agent produces a distinct artefact that another agent
consumes:

| Agent | Distinct artefact | Consumed by |
|---|---|---|
| 1 CV Parsing | `CVParsingResult` (profile + validation report) | 3, 4, 5, 6 |
| 2 Job Description Analysis | `JobAnalysisResult` (requirements + importance) | 3, 4, 5, 6 |
| 3 Matching and Evaluation | `MatchAnalysis` (score + explanation) | 4, 5, 6 |
| 4 Machine Learning | `MLAnalysis` (similarity, clusters, roles) | 5, 6 |
| 5 Career Development | `CareerReport` | 6 |
| 6 Export System | `ReportManifest` + PDF/DOCX files | user |

Fewer agents would merge unrelated concerns (e.g. ML inside matching). More would create agents with no real
responsibility, such as a "logging agent" or a "validation agent" that is really a helper function. Validation
belongs to the agent whose data it checks.

---

## B. Architecture

### System architecture

```mermaid
flowchart LR
    subgraph Browser["Angular 20 frontend"]
        UI[Dashboard + Results page]
    end
    subgraph API["FastAPI backend"]
        R1["POST /api/analysis(/stream)"]
        R2["POST /api/analysis/export"]
        R3["GET /api/ml/model"]
        O[Agent Orchestrator]
        subgraph Agents
            A1[1 CV Parsing Agent]
            A2[2 Job Description Analysis Agent]
            A3[3 Matching and Evaluation Agent]
            A4[4 Machine Learning Agent]
            A5[5 Career Development Agent]
            A6[6 Export System Agent]
        end
        C[(AgentResultCache<br/>in-memory LRU+TTL)]
        M[(RoleModel<br/>joblib file)]
    end
    Claude[(Anthropic Claude API)]

    UI -- multipart CV + JD --> R1 --> O
    O --> A1 & A2
    A1 & A2 --> A3 --> A4 --> A5 --> A6
    O <--> C
    A1 & A2 & A3 & A5 -- structured outputs --> Claude
    A4 --- M
    R3 --- M
    UI -- AnalysisResult JSON --> R2 --> A6
    A6 -- PDF / DOCX --> UI
```

### How the agents communicate

Agents never call each other and never share prompts or global state. The **orchestrator** passes **typed
Pydantic objects** from one agent to the next. Each hand-off is a data contract:

```text
str (CV text)  ──► [1] ──► CVParsingResult{profile: CandidateProfile, validation: CVValidationReport}
str (JD text)  ──► [2] ──► JobAnalysisResult{requirements: JobRequirements, insights: JobInsights}
MatchingInput{candidate, job}                             ──► [3] ──► MatchAnalysis
MLInput{cv_text, job_text, candidate, job, match}         ──► [4] ──► MLAnalysis
CareerInput{candidate, job, match, job_insights, ml, validation} ──► [5] ──► CareerReport
AnalysisResult (everything above)                         ──► [6] ──► ReportManifest  (and on demand: ExportedReport)
```

Every agent subclasses `BaseAgent` (`app/agents/base_agent.py`) and declares `input_type` and `output_type`.
`BaseAgent.run()` therefore:

1. checks that the input has the declared type and is not empty (`AgentContractError` otherwise);
2. logs `agent_started`, runs `execute()`, and logs `agent_completed` or `agent_failed` with the duration;
3. **re-validates the output** against the Pydantic model, which catches objects built with `model_copy()`
   that skipped validation.

A broken agent cannot hand malformed data to the next one. This is tested in
`test_orchestrator.py::test_contract_violation_is_reported`.

### The Agent Orchestrator

`app/agents/orchestrator.py`, class `AnalysisOrchestrator`. Its responsibilities:

| Requirement | How it is implemented |
|---|---|
| Execution order and dependencies | `_run_pipeline` runs the stages in dependency order; 1 and 2 run concurrently with `asyncio.gather` |
| Pass structured outputs | builds `MatchingInput`, `MLInput`, `CareerInput` from earlier outputs |
| Validate inputs/outputs | delegated to `BaseAgent.run()` (contract checks) |
| Handle failed agents | critical vs optional policy (below); `AnalysisError` carries all statuses |
| Maintain execution status | `StatusTracker`: `pending → running → completed / failed / skipped`, with timestamps and durations |
| Live status | every status change calls a callback; the `/stream` endpoint turns it into NDJSON events for the UI |
| Prevent repeated processing | `AgentResultCache` for Agents 1–2; stateless export (no re-analysis); ML model trained once and persisted |
| Clear logs per agent | structured JSON logs with `agent`, `duration_ms`, `error_code`, request ID (never CV text) |
| Overall time budget | `asyncio.timeout(ANALYSIS_TIMEOUT_SECONDS)`; running agents become `failed`, pending ones `skipped` |
| Independent testing | the orchestrator receives its six agents via its constructor, so tests inject fakes and spies |

**Failure policy**

- Agents **1, 2 and 3 are critical**. Without a profile, requirements and a match there is no meaningful result.
  A failure stops the pipeline, marks the remaining agents `skipped`, and returns an HTTP error that includes
  every agent's status.
- Agents **4, 5 and 6 are optional**. A failure is recorded as `failed`, the corresponding result field is
  `null`, and the analysis still completes. The export marks the section as "Not available".

**Caching.** The key is the SHA-256 of *(agent name, agent system prompt, input text)*. Including the prompt
means a prompt change automatically invalidates old entries. Entries live only in process memory, with a TTL
(`AGENT_CACHE_TTL_SECONDS`, default 900 s) and an LRU size limit (`AGENT_CACHE_MAX_ENTRIES`, default 128).
Nothing is written to disk, because CVs contain personal data.

### Workflow diagram

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant FE as Angular UI
    participant API as FastAPI
    participant O as Orchestrator
    participant A1 as 1 CV Parsing
    participant A2 as 2 Job Analysis
    participant A3 as 3 Matching
    participant A4 as 4 ML
    participant A5 as 5 Career
    participant A6 as 6 Export

    U->>FE: upload CV + paste job description
    FE->>API: POST /api/analysis/stream (multipart)
    API->>A1: load_document(file): validate type/size/signature, extract text
    API-->>FE: NDJSON status: all pending
    API->>O: analyze(cv_text, jd_text)
    par concurrently
        O->>A1: run(cv_text): Claude extraction + validation
    and
        O->>A2: run(jd_text): Claude extraction + importance classification
    end
    O->>A3: run(MatchingInput): deterministic score + Claude explanation
    O->>A4: run(MLInput): TF-IDF similarity, k-NN roles, K-Means cluster
    O->>A5: run(CareerInput): plan + Claude narrative (rule-based fallback)
    O->>A6: prepare(result): ReportManifest
    API-->>FE: NDJSON status updates ... then result
    U->>FE: click "Download PDF"
    FE->>API: POST /api/analysis/export?format=pdf (AnalysisResult JSON)
    API->>A6: run(ExportInput): build report, render, verify
    A6-->>FE: application/pdf attachment
```

---

## C. The six agents in detail

### Agent 1 — CV Parsing Agent

1. **Purpose:** turn an uploaded CV file into a validated, structured candidate profile.
2. **Why needed:** every other agent depends on knowing the candidate's skills, experience and education. AI
   extraction can contain duplicates, malformed contact data or inconsistent numbers, so it must be checked.
3. **Responsibilities:**
   - validate the upload: extension, MIME type, file signature (`%PDF-`, or a DOCX zip containing
     `word/document.xml`), size and encryption;
   - extract text: PDF via PyMuPDF; DOCX paragraphs, tables, headers and footers via python-docx;
   - extract a structured profile with Claude: contact, skills by category, experience, education,
     certifications, languages, projects and CV quality issues;
   - validate and repair the profile.
4. **Receives:** an `UploadFile` (stage 1) and then the CV text (`str`).
5. **Processing:**
   - *Stage 1:* `load_document()` runs at request time, so invalid files return proper HTTP codes (400/413/415/422).
   - *Stage 2:* Claude, using **structured outputs**. The JSON schema generated from `CandidateProfile`
     constrains the answer, which is then validated with Pydantic.
   - *Stage 3:* `validate_candidate_profile()` (`app/services/cv_validation.py`) runs deterministic checks:
     - discards invalid emails, too-short phone numbers and non-LinkedIn URLs;
     - merges categorised skills into the main list and removes duplicates using the same normaliser as the scorer;
     - parses dates in common formats ("2021-03", "03/2021", "Mar 2021", "2019", "Present");
     - computes missing role durations and **merges overlapping intervals** to recompute total experience;
     - warns if the AI's total differs from the computed total by more than 1 year;
     - calculates a weighted completeness score (contact 20, skills 25, experience 25, education 15,
       summary/languages/certifications 5 each).
6. **Algorithms/technologies:** PyMuPDF, python-docx, Claude structured outputs, regex date parsing, interval
   union, Pydantic.
7. **Returns:** `CVParsingResult{profile: CandidateProfile, validation: CVValidationReport}`.
8. **Depended on by:** Agents 3, 4, 5 and 6.
9. **Files:** `app/agents/cv_parsing_agent.py` (`CVParsingAgent`), `app/services/cv_validation.py`,
   `app/services/document_parser.py` (`DocumentParser`), `app/models/candidate.py`.
10. **Example (real output on the sample CV):** the CV says "4 years of experience", but its roles run from
    January 2020 to February 2022 and from March 2022 to the present. The validator computed **6.9 years** and
    reported:
    `"Extracted total experience (4 years) differs from the 6.9 years computed from role dates; please check the dates in the CV."`
    It also added Flask, Linux and pytest from the category lists to the main skill list:
    `"Added 3 categorised skill(s) missing from the main skill list."` Completeness: 100%.

### Agent 2 — Job Description Analysis Agent

1. **Purpose:** turn free-text job descriptions into structured, importance-ranked requirements.
2. **Why needed:** a job ad mixes must-haves, nice-to-haves and marketing text. The match needs clean lists,
   and the career plan needs to know which gaps matter most.
3. **Responsibilities:**
   - extract required and preferred skills, experience, education, certifications and soft skills;
   - classify each requirement by type (technical / soft / certification / education / experience / language)
     and importance (critical / high / medium / low).
4. **Receives:** the job description text.
5. **Processing:**
   - Claude extracts `JobRequirements` using structured outputs.
   - `classify_job()` (`app/services/job_insights.py`) then:
     - removes duplicates, and removes skills listed as both required and preferred (required wins);
     - counts whole-word mentions of each requirement, including known aliases ("Postgres" counts for
       PostgreSQL, but "Java" does not match "JavaScript");
     - applies transparent rules:

| Rule | Importance |
|---|---|
| Required skill in the job title, or mentioned 2+ times | critical |
| Required skill | high |
| Mandatory education | critical |
| Required certification, minimum experience | high |
| Preferred skill, non-mandatory education, language, soft skill mentioned 2+ times | medium |
| Technology only mentioned, other soft skills | low |

6. **Algorithms/technologies:** Claude structured outputs, regex word-boundary matching, alias table, rule
   classification.
7. **Returns:** `JobAnalysisResult{requirements: JobRequirements, insights: JobInsights}`.
8. **Depended on by:** Agents 3, 4, 5 and 6.
9. **Files:** `app/agents/job_analysis_agent.py` (`JobAnalysisAgent`), `app/services/job_insights.py`,
   `app/models/job.py`.
10. **Example (sample job):** Python is **critical** because it appears in the title "Senior Python Backend
    Engineer" and 3 times in the text. PostgreSQL and AWS are **critical** (2 mentions each). Kubernetes is
    **high** (required, 1 mention). Terraform is **medium** (nice to have). Totals: 3 critical, 8 high,
    5 medium, 2 low.

### Agent 3 — Matching and Evaluation Agent

1. **Purpose:** compare candidate and job, and produce an explainable score.
2. **Why needed:** this is the core question, "how well does this CV fit this job?" A language model should
   not invent the score: it must be reproducible and auditable.
3. **Responsibilities:**
   - match skills (exact, alias, implied and whole-phrase matching);
   - evaluate experience, education and certifications;
   - compute a weighted score;
   - write a summary, strengths, gaps and recommendations.
4. **Receives:** `MatchingInput{candidate, job}`.
5. **Processing:**
   - `calculate_match()` (`app/services/scoring.py`, unchanged from the original project) computes:
     - required skills 50%, experience 20%, education 10%, certifications 10%, preferred skills 10%;
     - criteria the job does not define are excluded and their weight is redistributed:
       `score = Σ weight·ratio / Σ applicable weights × 100`.
   - Claude then receives the profile (without contact details), the requirements and the computed facts. It
     writes the narrative and **cannot change the score**.
6. **Algorithms/technologies:**
   - skill normalisation: aliases ("k8s" → kubernetes) and implications (PostgreSQL ⇒ SQL);
   - weighted scoring;
   - Claude structured outputs.
7. **Returns:** `MatchAnalysis` (score, matched/missing lists, score breakdown, summary, strengths, gaps,
   recommendations).
8. **Depended on by:** Agents 4 (for the score cross-check), 5 and 6.
9. **Files:** `app/agents/matching_agent.py` (`MatchingAgent`), `app/services/scoring.py`, `app/models/analysis.py`.
10. **Example:**
    - required skills: 7 of 9 → 38.9 / 50 points;
    - experience: 4 of 5 years → 16 / 20;
    - education → 10 / 10;
    - certification: 0 of 1 → 0 / 10;
    - preferred skills: 1 of 3 → 3.3 / 10;
    - **total 68.2**.

### Agent 4 — Machine Learning Agent

1. **Purpose:** add a real, statistical, data-driven view next to the rule-based score.
2. **Why needed:**
   - rules only see the *extracted lists*; ML looks at the *whole text* and at the candidate's position among
     job families;
   - it can find terminology mismatches, suggest roles the user did not ask about, and cross-check the score.
3. **Responsibilities:**
   - TF-IDF + cosine similarity between CV and job, with exact explanations;
   - k-nearest-neighbour role suggestions;
   - K-Means job-family clustering;
   - evaluation metrics;
   - model persistence;
   - handling insufficient data;
   - cross-checking against the rule-based score.
4. **Receives:** `MLInput{cv_text, job_text, candidate, job, match}`.
5. **Processing:** see section D. The work runs in a worker thread (`asyncio.to_thread`) so it never blocks
   the server.
6. **Algorithms/technologies:** scikit-learn `TfidfVectorizer`, cosine similarity, `TruncatedSVD` (LSA),
   `KMeans`, silhouette score, Adjusted Rand Index, joblib. NumPy and SciPy are used for the vector maths.
7. **Returns:** `MLAnalysis{text_similarity, role_predictions, cluster, agreement, model, warnings}`.
8. **Depended on by:** Agent 5 (suitable roles, ML keyword gaps, keyword-alignment advice) and Agent 6.
9. **Files:**
   - `app/agents/ml_agent.py` (`MLAgent`);
   - `app/ml/preprocessing.py`, `app/ml/similarity.py`, `app/ml/role_model.py` (`RoleModel`), `app/ml/catalog.py`;
   - `app/ml/train.py` (CLI);
   - `app/ml/data/role_catalog.json`;
   - `app/models/ml.py`.
10. **Example:** the sample CV vs. the sample job gives a cosine similarity of 0.151. This is higher than the
    CV's similarity to **100%** of the 32 reference roles. The closest role is Python Backend Developer (0.51),
    and the cluster is Backend Development. For comparison, the same CV against a short iOS job ad scores only
    0.014 (22nd percentile).

### Agent 5 — Recommendation and Career Development Agent

1. **Purpose:** turn the analysis into a personalised, actionable development plan.
2. **Why needed:** a score says *where you are*; candidates need *what to do next*, prioritised.
3. **Responsibilities:**
   - identify skill gaps and recommend skills to improve;
   - suggest courses, certifications and a learning path;
   - suggest CV improvements and suitable roles;
   - write a summary and action plan.
4. **Receives:** `CareerInput{candidate, job, match, job_insights, ml, validation}`.
5. **Processing:**
   - *Planning (deterministic)* in `app/services/career_planner.py`. Gaps are collected from:
     - missing required skills (**high** priority; "critical" if Agent 2 ranked them so);
     - missing certifications (**high**);
     - experience and education shortfalls (**medium**);
     - missing preferred skills (**medium**);
     - ML-detected missing job terms that are known skills (**low**).
   - Gaps become a learning path: high → "Start now", medium → "Next months", low → "Later".
   - Resources come **only** from a curated map of official documentation (`app/data/learning_resources.json`).
     Unknown skills get a link-free suggestion, so URLs are never invented.
   - Certifications: those the job requests, those that validate a missing required skill, and those common
     for the closest ML role. Ones the candidate already holds are excluded.
   - CV improvements come from Agent 1's quality review and validation warnings.
   - Suitable roles come from Agent 4.
   - *Narrative (Claude):* a summary and action plan written **only from these facts**. If Claude fails, a
     rule-based narrative is used and `narrative_source` is set to `"rule_based"`. The agent degrades instead
     of failing.
6. **Algorithms/technologies:** priority rules, a curated knowledge base, Claude structured outputs with a
   fallback.
7. **Returns:** `CareerReport`.
8. **Depended on by:** Agent 6.
9. **Files:** `app/agents/career_agent.py` (`CareerAgent`), `app/services/career_planner.py`,
   `app/data/learning_resources.json`, `app/models/career.py`.
10. **Example:**
    - gaps: Kubernetes (high), AWS (high), AWS Certified Developer – Associate (high), 1 more year of
      experience (medium), Terraform (medium), Kafka (medium);
    - learning step 1: Kubernetes, "Start now", linking *Kubernetes Basics (kubernetes.io)*;
    - certifications: AWS Certified Developer – Associate (requested by the job) and CKAD (validates Kubernetes);
    - AWS Certified Cloud Practitioner is not suggested because the candidate already holds it.

### Agent 6 — Export System Agent

1. **Purpose:** produce downloadable, professional reports.
2. **Why needed:** results must be shareable and archivable outside the browser.
3. **Responsibilities:**
   - consolidate the outputs of all agents;
   - render PDF and DOCX with tables and charts;
   - handle missing data and errors;
   - verify that the generated files are readable.
4. **Receives:** an `AnalysisResult`. For a download it receives `ExportInput{analysis, format}`.
5. **Processing:** see section E.
6. **Algorithms/technologies:** reportlab (PDF), python-docx (DOCX), matplotlib (charts), PyMuPDF (verifies the PDF).
7. **Returns:** a `ReportManifest` during analysis, and `ExportedReport{filename, media_type, content}` on download.
8. **Depended on by:** the user (through the frontend download buttons).
9. **Files:**
   - `app/agents/export_agent.py` (`ExportAgent`);
   - `app/export/report_builder.py`, `app/export/charts.py`, `app/export/pdf_renderer.py`, `app/export/docx_renderer.py`;
   - `app/models/report.py`.
10. **Example:** the sample analysis produced a 6-page, 161 KB PDF and a 113 KB DOCX. Each contains 9 sections,
    3 charts, and tables for the score breakdown, ML terms, gaps, learning path, roles, experience,
    requirements and pipeline.

---

## D. Machine learning explained

### What "machine learning" means here

Machine learning means the system learns patterns **from data** instead of following rules a programmer
wrote. Here, two things are learned:

1. **Term weights (TF-IDF):** how informative each word is, learned from word frequencies across a corpus.
2. **Job-family clusters (K-Means):** groups of similar roles, learned without labels from the role corpus.

No `if/else` decides the similarity, the clusters or the role ranking. They all come from fitted models.

### The data, and an honest statement about it

The repository contains **one** sample CV and **one** sample job description, and **no hiring outcomes**
(nobody recorded who was hired or rejected). That fact drives the design:

- **Supervised learning was rejected.** A classifier needs labelled examples such as "good fit" / "bad fit".
  Creating those labels would mean fabricating training data, and any accuracy number would be meaningless.
  This project therefore reports **no accuracy score**.
- **Unsupervised learning was chosen.** TF-IDF and K-Means need no labels.
- **The corpus is a curated reference catalog** (`app/ml/data/role_catalog.json`):
  - 32 typical IT role profiles in 8 families, written for this project;
  - each profile has a title, description, skills and real certification names;
  - the file itself says it is *not* observed hiring data.
  - the `family` field is used **only to evaluate** the clustering, never to train it.

### Why these algorithms

| Algorithm | Why it fits |
|---|---|
| TF-IDF | Standard, fast, explainable text representation; works with tiny corpora; no training labels |
| Cosine similarity | Compares documents of different lengths fairly; with L2-normalised vectors it equals the dot product, which makes it **exactly explainable** per term |
| k-nearest neighbours | Role suggestions = the most similar reference profiles; trivially explainable via shared skills |
| LSA (TruncatedSVD) | Measured to be necessary: K-Means on raw sparse TF-IDF was poor (see the evaluation table) |
| K-Means | Simple, well-understood clustering; centroids map back to readable terms |

Rejected alternatives:

- **Word embeddings or transformers**: these would require downloading large pretrained models and add
  significant weight. TF-IDF is easier to explain and was sufficient here.
- **Classifiers** (no labels, see above).

### Features (what the model "sees")

- **For CV ↔ job similarity:** unigrams and bigrams of the full CV text and job text after preprocessing
  (e.g. "fastapi", "machine learning", "rest apis").
- **For role models:** unigrams of each role document (title + description + skills). The candidate document
  is built only from structured profile fields: summary, job titles, role descriptions, skills, certifications.
  It contains **no contact data**.

### Preprocessing (`app/ml/preprocessing.py`)

1. lowercase;
2. remove personal data that carries no signal: emails, URLs, phone numbers;
3. protect technology names that tokenisers would break: `C++ → cplusplus`, `C# → csharp`,
   `Node.js → nodejs`, `CI/CD → cicd`, `.NET → dotnet`;
4. unify aliases with the same table the rule-based scorer uses: `k8s → kubernetes`,
   `postgres → postgresql`, `golang → go`;
5. strip punctuation; tokens must start with a letter, so years like "2021" are dropped;
6. remove English and domain stop words ("experience", "team", "strong", "responsible", ...);
7. TF-IDF with **sublinear TF** (`1 + log tf`: ten mentions are not ten times more important) and smoothed IDF;
8. L2-normalise every vector.

Example: `"Senior C++/C# dev, Node.js & CI/CD; k8s, postgres, golang, .NET, A/B testing"` becomes
`"senior cplusplus csharp dev nodejs cicd kubernetes postgresql go dotnet abtesting"`.

### Training (`RoleModel.train`, `app/ml/role_model.py`)

```text
32 role documents ─TF-IDF(unigrams)→ 32 × 452 sparse matrix
                  ─TruncatedSVD(8 components = one per expected family)→ 32 × 8 dense
                  ─L2 normalise→
                  ─K-Means for k = 2..12 (n_init=10, random_state=42)→ keep the k with the best silhouette
```

- Training takes well under a second.
- `random_state=42` makes it reproducible; this is tested.
- The model is saved with joblib to `app/ml/artifacts/role_model.joblib`, together with the scikit-learn
  version and a SHA-256 of the catalog. On startup the app loads it, or retrains if the file is missing,
  corrupt, or **stale** (catalog or scikit-learn changed).
- The Docker image trains it at build time.
- Retrain manually with `python -m app.ml.train`.

**Insufficient data:** with fewer than 8 documents or fewer than 2 families, clustering is skipped and the
model reports `status = "insufficient_data"`. k-NN role suggestions still work. This is tested in
`test_ml.py::test_insufficient_data_is_handled`.

### Prediction

- **Text similarity** (`app/ml/similarity.py`):
  - a TF-IDF vectoriser is fitted per request on *reference roles + CV + job* (34 documents), so common IT
    words get low weight and distinctive ones high weight;
  - the score is the cosine between the CV and job vectors;
  - because both vectors have unit length, `cosine = Σₜ cv[t]·job[t]`. Each term's product is its **exact
    contribution**, and the listed contributions add up to the score (this is tested);
  - "missing job terms" are the highest-weighted job terms absent from the CV. A bigram is not counted as
    missing if the CV contains all of its words.
- **Percentile:** the raw cosine is hard to interpret (0.15 sounds low), so it is compared with the CV's
  similarity to each reference role. "100" means the job is closer to the CV than every reference role.
- **Role suggestions:** cosine between the candidate document and every role (k-NN, k = 5), with shared and
  missing skills.
- **Cluster:** the candidate vector is projected through the same SVD and assigned to the nearest K-Means
  centroid.
- **Cross-check:** both the rule score and the ML percentile are put into bands (low / medium / high). They
  are "inconsistent" only for high-vs-low. A high rule score with low ML similarity suggests the CV meets the
  requirements but uses different wording. The reverse suggests similar wording but unmet requirements.

### Evaluation, and what the metrics mean

Real output of `python -m app.ml.train`:

```text
Documents: 32 roles in 8 families   Vocabulary size: 452
Selected k: 8   Silhouette: 0.712   ARI vs families: 0.842   Purity: 0.938
k    2     3     4     5     6     7     8*    9     10    11    12
sil 0.250 0.310 0.384 0.473 0.534 0.656 0.712 0.709 0.704 0.682 0.630
```

| Metric | Meaning | Range | Our value |
|---|---|---|---|
| **Silhouette** (cosine) | For each point: how much closer it is to its own cluster than to the next one, averaged | −1 … 1, higher is better | 0.712 |
| **Adjusted Rand Index** | Agreement between clusters found *without labels* and the hand-assigned families, corrected for chance | ≈0 = random, 1 = identical | 0.842 |
| **Purity** | Share of roles whose cluster's majority family equals their own | 0 … 1 | 0.938 |
| **Inertia** | Sum of squared distances to centroids (always falls as k grows, so not used to choose k) | ≥ 0 | reported per k |

The silhouette selected k = 8 on its own, which matches the 8 families. Two of 32 roles ended up in another
family's cluster (purity 0.938):

- **Angular Developer** was grouped with Backend Development. Its profile mentions REST APIs and integration
  with backend services.
- **Cloud Security Engineer** was grouped with DevOps and Cloud. It shares AWS, Terraform and Kubernetes
  vocabulary with that family.

Both are plausible, honest imperfections of a small corpus.

**Design comparison measured during development** (best k by silhouette for each setting; measured before a
tokenizer fix for "C#" that later changed the final ARI from 0.841 to 0.842):

| Features | Silhouette | ARI |
|---|---|---|
| TF-IDF unigrams, no LSA | 0.103 | 0.741 |
| TF-IDF uni+bigrams, no LSA | 0.055 | 0.647 |
| Unigrams + LSA 6 | 0.763 | 0.771 |
| **Unigrams + LSA 8 (chosen)** | **0.712** | **0.841** |
| Unigrams + LSA 10 | 0.665 | 0.776 |
| Unigrams + LSA 12 | 0.603 | 0.612 |
| Unigrams + LSA 15 | 0.508 | 0.640 |

How to read this table:

- **Raw sparse vectors cluster badly.** In ~450 dimensions, almost all points look equally far apart.
- **LSA fixes it** by merging co-occurring terms into topics.
- Silhouette alone would prefer fewer dimensions, because low-dimensional spaces flatter it. LSA = 8 (one
  dimension per expected family) gave the best agreement with the families.
- *Transparency note:* choosing 8 uses the *number* of families, so the external metric is not perfectly
  independent of that one design choice. k itself is chosen purely by silhouette.

The similarity part has no labelled ground truth, so it is checked by **behavioural tests** instead:

- identical documents give 1.0;
- disjoint documents give 0.0;
- contributions sum to the cosine;
- a related job scores higher than an unrelated one.

### How ML influences the final analysis

- It **does not change** the rule-based match score. That score stays reproducible and auditable, and ML is
  shown next to it as an independent signal.
- It **feeds Agent 5:**
  - suitable roles (k-NN);
  - certifications typical of the closest role;
  - low-priority "ML keyword" gaps;
  - a keyword-alignment CV suggestion when the cross-check disagrees.
- It **appears in the report and UI:** similarity, percentile, cluster, role chart, term table and model metrics.

### A simple worked example

CV: *"Python FastAPI developer with Docker."* Job: *"Python FastAPI Docker Kubernetes role."*

After preprocessing, both share `python`, `fastapi` and `docker`. The job also has `kubernetes`. TF-IDF gives
`kubernetes` a fairly high weight, because it is distinctive. The cosine is the sum of `cv[t]·job[t]` over the
shared terms, and the result lists `kubernetes` as a **missing job term**. This exact case is
`test_ml.py::test_contributions_sum_to_cosine`.

---

## E. Export system explained

**How the agent receives results.** The export is **stateless**: the browser already holds the
`AnalysisResult` and posts it to `POST /api/analysis/export?format=pdf|docx`. FastAPI validates it against the
Pydantic model, so a malformed payload returns 422. A download therefore **never re-runs the AI agents**.
Results produced before the upgrade (without the new fields) remain exportable; this is tested.

**How the report is assembled.** `build_report()` (`app/export/report_builder.py`) converts the result into a
renderer-neutral `ReportDocument`: sections made of generic blocks (paragraph, bullet list, key/value list,
table, chart). Both renderers draw the same blocks, so **PDF and DOCX always contain the same information**.

Sections:

1. Overview
2. Match score breakdown
3. Skills comparison
4. Strengths and weaknesses (with recommendations)
5. Machine learning analysis
6. Career development plan
7. Candidate profile (with data-quality notes and CV issues)
8. Job requirements (importance table)
9. Agent pipeline (status and duration of each agent)

If the ML or career output is missing, its section says "Not available" and is listed in
`ReportManifest.sections_missing`.

**PDF generation.** `app/export/pdf_renderer.py`, using reportlab *platypus*:

- A4 pages, title block, coloured headings;
- tables with header shading, zebra rows and repeated header rows on page breaks;
- images scaled to width while keeping their aspect ratio;
- a footer with the generation time and page number.
- **Unicode:** reportlab's built-in Helvetica only covers Latin-1, so the renderer registers **DejaVu Sans**
  (shipped with matplotlib). It covers Latin, Cyrillic, Greek and Armenian. This is tested with an Armenian
  and Cyrillic name.
- **Safety:** all user text is XML-escaped, so a name like `<b>&</b>` prints literally instead of being
  interpreted as markup.

**DOCX generation.** `app/export/docx_renderer.py`, using python-docx:

- A4 page with margins;
- Word heading styles, so the navigation pane works;
- "Table Grid" tables with shaded headers;
- bullet lists;
- embedded chart PNGs;
- a footer with a real `PAGE` field;
- document properties (title, subject, author).

**Charts.** `app/export/charts.py`, using matplotlib's headless Agg backend and the object-oriented `Figure`
API (no global pyplot state, so it is thread-safe). Three charts are rendered once as PNG and embedded in both
formats:

1. score breakdown (points achieved vs. available);
2. skills matched vs. missing;
3. closest reference roles.

The colours come from a colour-vision-deficiency-validated palette. Identity is never shown by colour alone;
every chart has a legend or direct value labels.

**Error handling and verification.**

- Text is stripped of characters that are illegal in XML.
- Any rendering exception becomes `ExportError` (HTTP 500, code `export_failed`), with details in the logs only.
- After rendering, the agent **re-opens the file with an independent reader**:
  - PDF: PyMuPDF must find ≥ 1 page with text;
  - DOCX: python-docx must find text.
- An unreadable file is never sent.

**How users download.** On the results page, **Download PDF** and **Download DOCX** call
`AnalysisService.exportReport()`:

- it requests a `Blob`;
- it reads the filename from `Content-Disposition` (exposed through CORS);
- it saves the file through a temporary object URL;
- while a report is generating, the buttons show "Generating...";
- errors appear as an alert.

The backend filename is ASCII-safe, e.g. `cv-analysis-alex-morgan.pdf`.

---

## F. Technologies and libraries

| Technology / library | Purpose | Where used | Why selected |
|---|---|---|---|
| Python 3.12 | Backend language | `backend/` | Existing project language; best ML ecosystem |
| FastAPI | HTTP API, validation, OpenAPI docs | `app/main.py`, `app/api/routes/` | Already used; async; Pydantic-native |
| Pydantic 2 | Data contracts between agents, settings | `app/models/`, `app/config.py`, `BaseAgent` | Typed, validated hand-offs; JSON schema for structured outputs |
| Anthropic SDK + Claude | Text understanding and narrative writing (Agents 1, 2, 3, 5) | `app/services/ai_service.py` | Already part of the project; structured outputs |
| PyMuPDF | PDF text extraction; verification of generated PDFs | `document_parser.py`, `export_agent.py` | Already used; fast and robust |
| python-docx | DOCX text extraction; DOCX report generation | `document_parser.py`, `docx_renderer.py` | Already used; reused for export instead of adding a library |
| **scikit-learn 1.10** | TF-IDF, TruncatedSVD, K-Means, silhouette, ARI | `app/ml/` | Standard, well-documented ML library; no GPU or downloads |
| **NumPy / SciPy** | Vector maths, sparse matrices | `app/ml/` | Required by scikit-learn |
| **joblib** | Saving and loading the trained model | `role_model.py` | The persistence method recommended for scikit-learn |
| **reportlab 5** | PDF layout (tables, images, fonts, footers) | `pdf_renderer.py` | Purpose-built PDF layout engine; PyMuPDF is kept for reading |
| **matplotlib 3.11** | Charts as PNG; supplies the DejaVu Unicode font | `charts.py`, `pdf_renderer.py` | One chart code path for both formats; widely known |
| asyncio | Concurrency (Agents 1 ‖ 2), timeouts, worker threads | orchestrator, ML and Export agents | Standard library; FastAPI is async |
| pytest + TestClient | Backend tests | `tests/` | Already used |
| Angular 20 + Material | Frontend UI, download buttons, ML and career panels | `frontend/src/app` | Existing frontend, preserved |
| Karma + Jasmine | Frontend tests (headless Chrome) | `*.spec.ts` | Already used |
| Docker / nginx | Deployment | `Dockerfile`, `docker-compose.yml` | Already used; the model is trained at image build time |

New backend dependencies (pinned in `requirements.txt`): `scikit-learn`, `numpy`, `joblib`, `reportlab`,
`matplotlib`. There are no new frontend dependencies and no new paid APIs.

---

## G. End-to-end example

*Inputs are the fictional sample files in `backend/tests/data/`. The values below are real outputs of the
pipeline. Because no working Claude key was available during verification, the Claude-written parts came from
the test suite's canned responses; everything else — validation, classification, scoring, ML, career planning
and export — was computed live.*

**1. Candidate uploads a CV.** `sample_cv.pdf` (Alex Morgan, backend engineer). The CV Parsing Agent's
document stage checks the `.pdf` extension, the MIME type, the `%PDF-` signature and the size, then PyMuPDF
extracts the text.

**2. A job description is submitted.** "Senior Python Backend Engineer – Lakeside Software Co.":

- required: 5+ years, Python, FastAPI or Django, SQL/PostgreSQL, Docker, Kubernetes, AWS, Git, CI/CD,
  a bachelor's degree;
- nice to have: Terraform, Kafka, Redis, AWS Certified Developer – Associate.

**3. The CV is parsed (Agent 1).**

```json
{"completeness_score": 100, "missing_sections": [],
 "corrections": ["Added 3 categorised skill(s) missing from the main skill list."],
 "warnings": ["Extracted total experience (4 years) differs from the 6.9 years computed from role dates; please check the dates in the CV."],
 "computed_experience_years": 6.9}
```

**4. Job requirements are analysed (Agent 2).**

- critical: Python (in the title, 3 mentions), PostgreSQL (2), AWS (2);
- high: FastAPI, SQL, Docker, Kubernetes, Git, CI/CD, the certification, "5+ years";
- medium: Terraform, Kafka, Redis, the degree, English;
- low: Communication, Mentoring.

**5. Matching is calculated (Agent 3).**

| Criterion | Weight | Fulfilment | Points |
|---|---|---|---|
| Required skills | 50 | 7/9 = 78% | 38.9 |
| Experience | 20 | 4/5 = 80% | 16.0 |
| Education | 10 | 100% | 10.0 |
| Certifications | 10 | 0/1 | 0.0 |
| Preferred skills | 10 | 1/3 | 3.3 |
| **Total** | | | **68.2** |

Missing required skills: Kubernetes, AWS.

**6. ML processes the information (Agent 4).**

- TF-IDF cosine 0.151 over a vocabulary of 1,552 terms from 34 documents; **100th percentile** against the
  reference roles.
- Top shared terms: postgresql, backend engineer, backend, fastapi, django, rest apis.
- Distinctive job terms missing from the CV: senior, mentor, design build, ...
- Closest roles: Python Backend Developer 0.51 (11 of 12 typical skills), DevOps Engineer 0.22,
  Node.js Backend Developer 0.21.
- Cluster: **Backend Development** (centroid similarity 0.82).
- Cross-check: "The rule-based score (medium) and the ML text similarity (high) broadly agree."

**7. Career recommendations are generated (Agent 5).**

- Gaps:
  - high: Kubernetes, AWS, AWS Certified Developer – Associate;
  - medium: 1 more year of experience, Terraform, Kafka.
- Learning path:
  1. Kubernetes (start now) — Kubernetes Basics on kubernetes.io;
  2. AWS (start now) — AWS Skill Builder;
  3. the certification;
  4. Terraform (next months) — HashiCorp tutorials;
  5. Kafka — Apache Kafka documentation.
- Certifications: AWS Certified Developer – Associate; CKAD.
- CV improvements:
  - add measurable results to the Northwind Digital bullets;
  - check the dates (the 4-vs-6.9-years inconsistency).
- Suitable roles: Python Backend Developer, DevOps Engineer, Node.js Backend Developer, Cloud Engineer (AWS).

**8. Reports are exported (Agent 6).** During the analysis, the manifest lists 9 included sections, none
missing, and formats pdf and docx. Clicking **Download PDF** returns `cv-analysis-alex-morgan.pdf`: 6 pages,
3 charts, verified readable. **Download DOCX** returns `cv-analysis-alex-morgan.docx` with the same content.
This was verified against a live `uvicorn` server, including the CORS header that exposes the filename.

---

## H. Presentation preparation

### 2-minute explanation

"CV Analyzer AI compares a CV with a job description. I upgraded it from three AI agents to a six-agent system
in which each agent has one clear job and passes typed, validated data to the next.

1. The CV Parsing Agent reads the PDF or DOCX, extracts a profile with Claude, and then checks that profile in
   Python. For example, it recomputes experience from the dates and caught that our sample CV claims 4 years
   while its dates add up to 6.9.
2. The Job Analysis Agent extracts the requirements and ranks each one by importance.
3. The Matching Agent computes a weighted, reproducible score. Claude only explains it and cannot change it.
4. The Machine Learning Agent uses scikit-learn: TF-IDF and cosine similarity compare the texts with exact
   per-word explanations, and K-Means clusters 32 reference roles into job families. The silhouette score
   chose 8 clusters on its own, and they match the 8 real families with an adjusted Rand index of 0.84.
5. The Career Agent turns the gaps into a prioritised learning path that links only official resources.
6. The Export Agent generates PDF and DOCX reports with charts.

An orchestrator runs the agents in dependency order. If an optional agent such as ML fails, the analysis
still completes. 116 backend tests and 42 frontend tests verify it."

### 5-minute presentation script

1. **Problem (30 s).** Screening CVs is slow and subjective, and candidates rarely learn *why* they don't fit.
   We want a score you can audit, plus concrete advice.
2. **Starting point (30 s).** The original app had three Claude agents and a deterministic score. It had no
   ML, no career guidance and no reports.
3. **Architecture (60 s).** Show the Mermaid diagram.
   - Six agents, each with a typed Pydantic input and output.
   - The orchestrator runs 1 and 2 in parallel, then 3, 4, 5 and 6.
   - Explain `BaseAgent`: it validates the input and re-validates the output, so bad data can't flow on.
   - Explain the failure policy: 1–3 are critical, 4–6 are optional.
   - Explain the live progress stream and the cache.
4. **Agents 1–3 (45 s).** AI extraction followed by deterministic validation.
   - Show the 4-vs-6.9-years warning.
   - Show the importance table.
   - Show the score breakdown: every point is traceable.
5. **ML (75 s).**
   - Why unsupervised: there are no hiring labels, and fake labels would make accuracy meaningless.
   - Show preprocessing, then the TF-IDF cosine with exact contributions.
   - Show the role catalog and the LSA + K-Means pipeline.
   - Show the metrics table and the comparison table: raw TF-IDF reached a silhouette of only 0.10, while
     LSA brought it to 0.71 with an ARI of 0.84.
   - Show the live result: cosine 0.151, 100th percentile, Backend Development cluster.
6. **Career and Export (45 s).**
   - The learning path links only official documentation, so URLs are never invented.
   - The career narrative falls back to rule-based text if Claude fails.
   - Show the PDF: charts, tables, a Unicode font, and a verification step after rendering.
7. **Quality and limits (35 s).**
   - 116 backend and 42 frontend tests; a live server smoke test.
   - Limitations: small hand-written corpus; TF-IDF is not semantic; no outcome data; the real Claude run was
     not verified during this upgrade because the key was invalid.
   - Future work: real labelled data, embeddings, feedback loop.

### Likely instructor questions, with answers

1. **Why is this "real" ML and not just rules?**
   TF-IDF weights are learned from corpus statistics, and K-Means learns clusters from unlabelled data. No
   hand-written condition decides the similarity, the clusters or the role ranking. Retraining on a
   different catalog gives different results.
2. **Why no classifier, and why no accuracy score?**
   There are no labelled outcomes such as "hired" or "good fit". Inventing labels would fabricate the
   dataset, and the accuracy would only measure my own invented rules. So we use unsupervised methods and
   report metrics that suit them: silhouette, ARI and purity.
3. **What does the silhouette of 0.712 mean?**
   On average, roles are much closer to their own cluster than to the nearest other cluster. Values above
   0.5 are usually considered clear structure. Note that it is measured in the 8-dimensional LSA space.
4. **What is ARI and why 0.842?**
   The Adjusted Rand Index measures agreement between two groupings, corrected for chance (0 is random, 1 is
   identical). Our unsupervised clusters agree strongly with the hand-assigned families but not perfectly;
   for example, Angular Developer landed in the backend cluster.
5. **Why LSA before K-Means?**
   It was measured: raw TF-IDF gave a silhouette of 0.10. Sparse, high-dimensional vectors are almost
   equidistant. LSA compresses co-occurring terms into topics, and clustering becomes meaningful.
6. **Isn't choosing 8 LSA components cheating?**
   Partly a fair point, and the documentation says so. The *number* of families informed that one setting.
   k itself was chosen purely by silhouette, and it independently picked 8.
7. **Why is the cosine so low (0.15) for a good match?**
   A long CV and a long job ad share only part of their vocabulary, so raw cosines are usually small. That
   is why we report a percentile: the job is closer to this CV than all 32 reference roles are.
8. **How is the ML result explainable?**
   With unit-length vectors, cosine = Σ cv[t]·job[t]. Each term's product is its exact share; the report
   lists the top terms, and a test proves the shares add up to the score.
9. **Does ML change the match score?**
   No. The rule-based score stays reproducible and auditable. ML is an independent second opinion, and
   disagreement is flagged. It also feeds the career agent with suitable roles, certifications and keyword
   gaps.
10. **How do agents communicate?**
    Through the orchestrator, using typed Pydantic objects. `BaseAgent.run()` checks the input type and
    re-validates the output. Agents never call each other or share state.
11. **What happens if an agent fails?**
    If Agent 1, 2 or 3 fails, the pipeline stops, the remaining agents are marked skipped, and the user sees
    which agent failed. If Agent 4, 5 or 6 fails, it is marked failed, its field is null, and the analysis
    still completes; the report says "Not available". Agent 5 also falls back to a rule-based narrative if
    Claude fails.
12. **How do you avoid repeated processing?**
    - an in-memory LRU+TTL cache for the LLM extraction agents, keyed by a hash of agent + prompt + input;
    - stateless export, so a download never re-runs the analysis;
    - the ML model is trained once and persisted.
13. **Why isn't the cache stored on disk or in a database?**
    CVs are personal data. Memory-only with a TTL limits retention, and prompt changes invalidate old entries
    automatically.
14. **How do you stop the AI from hallucinating?**
    - structured outputs constrained by a JSON schema, then Pydantic validation;
    - deterministic validation after extraction;
    - the score computed in code;
    - prompts that use only supplied facts;
    - learning resources and URLs from a curated file, never from the LLM.
15. **How do PDF and DOCX stay consistent?**
    Both renderers draw the same renderer-neutral `ReportDocument`, and the charts are rendered once and
    embedded in both.
16. **How do you know the generated files are valid?**
    After rendering, the agent re-opens the file with an independent reader (PyMuPDF for PDF, python-docx for
    DOCX) and refuses to send an unreadable file. Tests also check sections, images and table counts.
17. **What about non-English names?**
    The PDF uses a Unicode font (DejaVu Sans) covering Armenian and Cyrillic, which is tested. Markup
    characters are escaped.
18. **How is the model kept in sync with code changes?**
    The saved file records the scikit-learn version and a SHA-256 of the catalog. If either changes, the
    model is retrained automatically. Corrupt files are retrained too.
19. **Is joblib safe?**
    joblib uses pickle, so we only load files the application wrote itself, never user uploads. This is
    documented in the code.
20. **What would you improve with more time?**
    - collect real, consented outcome data to train and validate a supervised model;
    - sentence embeddings for semantic similarity;
    - a larger catalog (e.g. based on a public occupational taxonomy);
    - multilingual preprocessing;
    - persistent, access-controlled report storage.

### Key concepts to understand

- **TF-IDF:** term frequency × inverse document frequency. Words frequent in *this* document but rare across
  the corpus get high weight.
- **Cosine similarity:** the angle between vectors; independent of document length.
- **L2 normalisation:** scaling a vector to length 1, so cosine equals the dot product.
- **LSA / TruncatedSVD:** low-rank approximation of the term matrix into "topics".
- **K-Means:** alternately assign points to the nearest centroid and recompute centroids; needs k and is
  sensitive to initialisation (hence `n_init=10` and a fixed seed).
- **Silhouette, ARI, purity, inertia:** see section D.
- **Supervised vs. unsupervised learning:** labels vs. no labels, and why that decided our design.
- **Structured outputs:** the LLM's answer is constrained by a JSON schema.
- **Data contracts:** typed, validated inputs and outputs between components.
- **Graceful degradation:** optional components fail without failing the whole system.
- **Idempotent caching:** identical input gives the identical cached result; keys include the prompt.
- **Stateless export:** the client sends the result back; the server needs no storage.

### Limitations and future improvements

| Limitation | Effect | Possible improvement |
|---|---|---|
| No labelled outcome data | No supervised model or accuracy | Collect consented feedback ("interviewed / hired") |
| Small, hand-written reference catalog (32 roles) | Clusters and percentiles reflect this catalog | Use a public occupational taxonomy; add more roles |
| TF-IDF is lexical, not semantic | Synonyms outside the alias table are missed | Sentence embeddings |
| English-only stop words | Weaker for non-English CVs | Language detection and per-language preprocessing |
| Percentile compares a long JD with short role texts | A relative, not absolute, signal | Calibrate on real JD/CV pairs |
| Claude-based agents were not re-verified live during the upgrade | The API key was rejected (401) | Re-run with a valid key (see I) |
| DOCX visually unverified in this environment | No Word or LibreOffice available | Open the DOCX in Word once |
| Docker image build unverified | Docker not installed here | Run `docker compose build` |
| Cache is per process | Multiple workers don't share it | Redis-backed cache if scaling out |

---

## I. Implementation summary

### New files

**Backend: agents and services**

- `app/agents/ml_agent.py`, `app/agents/career_agent.py`, `app/agents/export_agent.py`, `app/agents/cache.py`
- `app/services/cv_validation.py`, `app/services/job_insights.py`, `app/services/career_planner.py`

**Backend: ML package**

- `app/ml/__init__.py`, `app/ml/preprocessing.py`, `app/ml/catalog.py`, `app/ml/similarity.py`,
  `app/ml/role_model.py`, `app/ml/train.py`
- `app/ml/data/role_catalog.json`
- `app/ml/artifacts/.gitignore` (trained model files are generated, never committed)

**Backend: export package**

- `app/export/__init__.py`, `app/export/report_builder.py`, `app/export/charts.py`,
  `app/export/pdf_renderer.py`, `app/export/docx_renderer.py`

**Backend: data, models and routes**

- `app/data/learning_resources.json`
- `app/models/ml.py`, `app/models/career.py`, `app/models/report.py`
- `app/api/routes/ml.py`

**Backend: tests**

- `tests/test_cv_parsing_agent.py`, `tests/test_job_analysis_agent.py`, `tests/test_ml.py`,
  `tests/test_career_agent.py`, `tests/test_export_agent.py`, `tests/test_orchestrator.py`

**Frontend**

- `src/app/core/models/ml.model.ts`, `src/app/core/models/career.model.ts`

**Docs**

- `docs/MULTI_AGENT_SYSTEM.md` (this file)

### Renamed files

- `app/agents/cv_analyzer_agent.py` → `app/agents/cv_parsing_agent.py` (`CVAnalyzerAgent` → `CVParsingAgent`)
- `app/agents/job_analyzer_agent.py` → `app/agents/job_analysis_agent.py` (`JobAnalyzerAgent` → `JobAnalysisAgent`)

### Modified files

**Backend**

- Agents: `app/agents/base_agent.py`, `app/agents/matching_agent.py`, `app/agents/orchestrator.py`,
  `app/agents/__init__.py`
- Wiring: `app/api/__init__.py`, `app/api/routes/analysis.py`, `app/config.py`, `app/dependencies.py`,
  `app/exceptions.py`, `app/main.py`
- Models: `app/models/analysis.py`, `app/models/candidate.py`, `app/models/job.py`
- Packaging: `requirements.txt`, `Dockerfile`, `.dockerignore`
- Tests: `tests/conftest.py`, `tests/fixtures.py`, `tests/test_analysis.py`

**Frontend**

- Models: `core/models/analysis.model.ts`, `candidate.model.ts`, `job.model.ts`
- Service: `core/services/analysis.service.ts` (+ spec)
- Results page: `features/analysis-result/*` (template, styles, component, spec)
- Dashboard: `features/dashboard/dashboard.component.{ts,html}`
- Test data: `testing/mock-analysis.ts`

**Docs:** `README.md`, `backend/README.md`

Pre-existing uncommitted changes in `app/services/ai_service.py` and `tests/test_models.py` (the
"nullable-sentinel" schema change) were already present before this work. They were kept unchanged and are
covered by the test run.

### Deleted files

None.

### New dependencies

`scikit-learn==1.10.0`, `numpy==2.5.5`, `joblib==1.6.0`, `reportlab==5.1.3`, `matplotlib==3.11.2`. These
pull in transitive packages such as scipy, pillow and threadpoolctl. There are no new frontend packages.

### API endpoints

| Endpoint | Change |
|---|---|
| `POST /api/analysis` | Backward-compatible. New optional fields in the response: `cv_validation`, `job_insights`, `ml_analysis`, `career_report`, `report`. `agent_statuses` now lists 6 agents (previously 3 + "Final Report"). |
| `POST /api/analysis/stream` | Same changes as above, streamed. |
| `POST /api/analysis/export?format=pdf\|docx` | **New.** Body: `AnalysisResult` JSON. Returns the file as an attachment. |
| `GET /api/ml/model` | **New.** Model status, algorithms, data source, evaluation metrics, limitations. |
| CORS | Now also exposes `Content-Disposition`. |

New error codes: `export_failed` (500) and `agent_contract_violation` (500).

New settings: `AGENT_CACHE_TTL_SECONDS` (default 900; 0 disables), `AGENT_CACHE_MAX_ENTRIES` (default 128),
`ML_MODEL_DIR`.

### Database changes

None. The project has no database. The only persisted artefact is the generated ML model file.

### Tests executed and results (2026-12-22)

| Suite | Result |
|---|---|
| Backend `pytest`, before the upgrade (baseline) | 58 passed |
| Backend `pytest`, after the upgrade | **116 passed**, 0 failed (also passes with `-W error::DeprecationWarning`) |
| — of which new | CV parsing 17, job analysis 5, ML 13, career 7, export 9, orchestrator 7 |
| Frontend `ng test` (ChromeHeadless) | **42 passed** (34 existing + 8 new) |
| Frontend `ng build` (production) | Success, no warnings |
| `python -m app.ml.train` | Trained: k=8, silhouette 0.712, ARI 0.842, purity 0.938 |
| Live `uvicorn` smoke test | `/api/health` ok; `/api/ml/model` loaded the persisted model; PDF (6 pages) and DOCX export over HTTP with the correct `Content-Disposition` and CORS headers |
| Visual check of the PDF | Pages rendered to images and inspected; bullets and sub-headings were fixed after that inspection |
| Real Claude end-to-end run | **Not completed:** the API key in `backend/.env` was rejected (401). The error path behaved correctly (503 `ai_not_configured`, statuses failed/skipped). |

Bugs found and fixed by the new tests and checks during development:

- The empty cache evaluated as `False` because it defines `__len__`, so it was bypassed on first use.
- The token alias `csharp` mapped back to "c#", which then became "c".
- Bigram "missing terms" were reported even when the CV contained both words.

### Known issues and incomplete items

- The **live Claude path is unverified** with this upgrade. It needs a valid `ANTHROPIC_API_KEY`. Once one is
  set, run the app (or the snippet below) and check that Agents 1, 2, 3 and 5 complete.
- The **Docker build is unverified** (no Docker in this environment). The Dockerfile now runs
  `python -m app.ml.train` at build time.
- The **DOCX was checked structurally** (headings, 8+ tables, 3 images, text) but not opened in Word.
- The **new frontend panels are covered by unit tests** but were not viewed in a browser.
- The rule-based experience ratio uses the AI's `total_experience_years`. The validator *warns* when the dates
  disagree but does not override the AI's value. This is deliberate (dates can be ambiguous), but it is worth
  explaining.

### How to reproduce

```bash
cd backend
pip install -r requirements.txt
pytest                         # 116 tests
python -m app.ml.train         # prints the evaluation table above
uvicorn app.main:app --reload  # then: GET http://localhost:8000/api/ml/model
cd ../frontend && npm ci && npm run test:ci   # 42 tests
```
