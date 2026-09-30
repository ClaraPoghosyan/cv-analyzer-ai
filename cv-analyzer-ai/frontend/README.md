# CV Analyzer AI — Frontend

Angular 20 single-page app (standalone components, Angular Material, Reactive Forms, signals). See the
[root README](../README.md) for the full project documentation.

## Development

```bash
npm install
ng serve          # or: npm start
```

Open <http://localhost:4200>. The backend must be running on <http://localhost:8000>.

The API base URL is configured per build:

| File | Used by | `apiUrl` |
|---|---|---|
| `src/environments/environment.development.ts` | `ng serve` | `http://localhost:8000/api` |
| `src/environments/environment.ts` | `ng build` (production / Docker) | `/api` (proxied by nginx) |

## Structure

```text
src/app/
├── core/
│   ├── models/        # candidate.model.ts, job.model.ts, analysis.model.ts (mirror backend Pydantic models)
│   ├── services/      # analysis.service.ts, health.service.ts, analysis-store.service.ts
│   ├── guards/        # result.guard.ts
│   └── utils/         # api-error.ts, file-validation.ts
├── features/
│   ├── dashboard/         # DashboardComponent — upload + job description + progress
│   ├── cv-upload/         # CvUploadComponent — drag & drop, validation, file details
│   ├── job-description/   # JobDescriptionComponent — textarea, counter, sample loader
│   └── analysis-result/   # AnalysisResultComponent — /results page
└── shared/
    ├── components/    # AnalysisProgressComponent, MatchScoreComponent, SkillsComponent, RecommendationsComponent
    └── pipes/         # FileSizePipe
```

## Commands

```bash
ng build                 # production build → dist/frontend/browser
npm run test:ci          # unit tests once in headless Chrome
ng test                  # unit tests in watch mode
```
