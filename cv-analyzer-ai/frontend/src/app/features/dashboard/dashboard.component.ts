import { Component, DestroyRef, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed, toSignal } from '@angular/core/rxjs-interop';
import { AbstractControl, FormControl, ValidationErrors, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { Router } from '@angular/router';
import { Subscription, map, startWith } from 'rxjs';

import { AgentStatus } from '../../core/models/analysis.model';
import { AnalysisStore } from '../../core/services/analysis-store.service';
import { AnalysisService } from '../../core/services/analysis.service';
import { ApiError, toApiError } from '../../core/utils/api-error';
import { AnalysisProgressComponent } from '../../shared/components/analysis-progress/analysis-progress.component';
import { CvUploadComponent } from '../cv-upload/cv-upload.component';
import {
  JOB_DESCRIPTION_MAX_LENGTH,
  JOB_DESCRIPTION_MIN_LENGTH,
  JobDescriptionComponent,
} from '../job-description/job-description.component';

export type DashboardState = 'idle' | 'running' | 'error';

function notBlank(control: AbstractControl<string>): ValidationErrors | null {
  return control.value && !control.value.trim() ? { whitespace: true } : null;
}

const INITIAL_STATUSES: AgentStatus[] = [
  // Placeholder until the backend's first stream event replaces it (same order as the orchestrator).
  ['CV Parsing Agent', 'Extracting and validating candidate information...'],
  ['Job Description Analysis Agent', 'Analyzing and classifying job requirements...'],
  ['Matching and Evaluation Agent', 'Comparing candidate with job and scoring the match...'],
  ['Machine Learning Agent', 'Computing ML similarity, role clusters and suggestions...'],
  ['Career Development Agent', 'Generating career recommendations and learning paths...'],
  ['Export System Agent', 'Assembling the downloadable report...'],
].map(([agent, message]) => ({
  agent,
  message,
  status: 'pending',
  started_at: null,
  completed_at: null,
  duration_ms: null,
  error: null,
}));

@Component({
  selector: 'app-dashboard',
  imports: [
    MatButtonModule,
    MatIconModule,
    MatProgressSpinnerModule,
    CvUploadComponent,
    JobDescriptionComponent,
    AnalysisProgressComponent,
  ],
  templateUrl: './dashboard.component.html',
  styleUrl: './dashboard.component.scss',
})
export class DashboardComponent {
  private readonly analysisService = inject(AnalysisService);
  private readonly store = inject(AnalysisStore);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  private subscription: Subscription | null = null;

  readonly jobDescription = new FormControl('', {
    nonNullable: true,
    validators: [
      Validators.required,
      notBlank,
      Validators.minLength(JOB_DESCRIPTION_MIN_LENGTH),
      Validators.maxLength(JOB_DESCRIPTION_MAX_LENGTH),
    ],
  });

  readonly cvFile = signal<File | null>(null);
  readonly state = signal<DashboardState>('idle');
  readonly statuses = signal<AgentStatus[]>(INITIAL_STATUSES);
  readonly error = signal<ApiError | null>(null);

  private readonly jobDescriptionValid = toSignal(
    this.jobDescription.statusChanges.pipe(
      startWith(this.jobDescription.status),
      map((status) => status === 'VALID'),
    ),
    { initialValue: false },
  );

  readonly running = computed(() => this.state() === 'running');
  readonly canAnalyze = computed(
    () => this.cvFile() !== null && this.jobDescriptionValid() && !this.running(),
  );
  readonly missingRequirements = computed(() => {
    const missing: string[] = [];
    if (!this.cvFile()) missing.push('upload a CV');
    if (!this.jobDescriptionValid() && !this.running()) missing.push('paste a job description');
    return missing;
  });

  constructor() {
    this.destroyRef.onDestroy(() => this.subscription?.unsubscribe());
  }

  onFileChange(file: File | null): void {
    this.cvFile.set(file);
    if (this.state() === 'error') {
      this.state.set('idle');
      this.error.set(null);
    }
  }

  analyze(): void {
    const file = this.cvFile();
    if (!file || !this.canAnalyze()) {
      this.jobDescription.markAsTouched();
      return;
    }

    this.error.set(null);
    this.statuses.set(INITIAL_STATUSES);
    this.state.set('running');
    this.jobDescription.disable({ emitEvent: false });

    this.subscription?.unsubscribe();
    this.subscription = this.analysisService
      .analyzeCVWithProgress(file, this.jobDescription.getRawValue().trim())
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (event) => {
          if (event.type === 'status') {
            this.statuses.set(event.agentStatuses);
          } else {
            this.statuses.set(event.result.agent_statuses);
            this.store.setResult(event.result);
            this.jobDescription.enable({ emitEvent: false });
            this.state.set('idle');
            void this.router.navigate(['/results']);
          }
        },
        error: (err: unknown) => {
          const apiError = toApiError(err);
          if (apiError.agentStatuses.length) {
            this.statuses.set(apiError.agentStatuses);
          }
          this.error.set(apiError);
          this.state.set('error');
          this.jobDescription.enable({ emitEvent: false });
        },
      });
  }

  dismissError(): void {
    this.error.set(null);
    this.state.set('idle');
  }
}
