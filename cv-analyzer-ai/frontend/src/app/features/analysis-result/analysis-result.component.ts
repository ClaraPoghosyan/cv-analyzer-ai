import { DecimalPipe } from '@angular/common';
import { Component, computed, inject, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Router } from '@angular/router';

import { AnalysisResult } from '../../core/models/analysis.model';
import { CVIssueCategory, IssueSeverity } from '../../core/models/candidate.model';
import { AnalysisStore } from '../../core/services/analysis-store.service';
import { MatchScoreComponent } from '../../shared/components/match-score/match-score.component';
import { RecommendationsComponent } from '../../shared/components/recommendations/recommendations.component';
import { SkillsComponent } from '../../shared/components/skills/skills.component';
import { FileSizePipe } from '../../shared/pipes/file-size.pipe';

const SEVERITY_ORDER: Record<IssueSeverity, number> = { high: 0, medium: 1, low: 2 };

const CATEGORY_LABELS: Record<CVIssueCategory, string> = {
  contact_information: 'Contact information',
  skills: 'Skills',
  descriptions: 'Descriptions',
  achievements: 'Achievements',
  job_titles: 'Job titles',
  dates: 'Dates',
  formatting: 'Formatting',
  structure: 'Structure',
  other: 'Other',
};

@Component({
  selector: 'app-analysis-result',
  imports: [
    DecimalPipe,
    MatButtonModule,
    MatExpansionModule,
    MatIconModule,
    MatProgressBarModule,
    MatTooltipModule,
    MatchScoreComponent,
    SkillsComponent,
    RecommendationsComponent,
    FileSizePipe,
  ],
  templateUrl: './analysis-result.component.html',
  styleUrl: './analysis-result.component.scss',
})
export class AnalysisResultComponent {
  private readonly store = inject(AnalysisStore);
  private readonly router = inject(Router);

  /** Optional explicit input (used in tests / embedding); falls back to the store. */
  readonly analysis = input<AnalysisResult | null>(null);

  readonly result = computed(() => this.analysis() ?? this.store.result());

  readonly qualityIssues = computed(() => {
    const issues = this.result()?.candidate.cv_quality_issues ?? [];
    return [...issues].sort((a, b) => SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity]);
  });

  readonly experienceProgress = computed(() => {
    const exp = this.result()?.match.experience_analysis;
    if (!exp || exp.required_years === null || exp.required_years <= 0) {
      return exp?.satisfied ? 100 : 0;
    }
    return Math.min(((exp.candidate_years ?? 0) / exp.required_years) * 100, 100);
  });

  categoryLabel(category: CVIssueCategory): string {
    return CATEGORY_LABELS[category];
  }

  severityClass(severity: IssueSeverity): string {
    return severity === 'high' ? 'danger' : severity === 'medium' ? 'warning' : 'neutral';
  }

  statusClass(value: boolean | null): string {
    return value === null ? 'status-neutral' : value ? 'status-ok' : 'status-bad';
  }

  statusIcon(value: boolean | null): string {
    return value === null ? 'remove_circle_outline' : value ? 'check_circle' : 'cancel';
  }

  formatYears(years: number | null): string {
    if (years === null) {
      return 'Not specified';
    }
    const rounded = Math.round(years * 10) / 10;
    return `${rounded} ${rounded === 1 ? 'year' : 'years'}`;
  }

  newAnalysis(): void {
    this.store.clear();
    void this.router.navigate(['/']);
  }

  print(): void {
    window.print();
  }
}
