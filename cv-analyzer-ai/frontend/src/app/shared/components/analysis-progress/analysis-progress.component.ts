import { Component, computed, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';

import { AgentState, AgentStatus } from '../../../core/models/analysis.model';

const STATE_LABELS: Record<AgentState, string> = {
  pending: 'Waiting',
  running: 'In progress',
  completed: 'Completed',
  failed: 'Failed',
  skipped: 'Skipped',
};

@Component({
  selector: 'app-analysis-progress',
  imports: [MatIconModule, MatProgressBarModule, MatProgressSpinnerModule],
  templateUrl: './analysis-progress.component.html',
  styleUrl: './analysis-progress.component.scss',
})
export class AnalysisProgressComponent {
  readonly statuses = input.required<AgentStatus[]>();
  readonly title = input('Analyzing your CV');

  readonly progress = computed(() => {
    const statuses = this.statuses();
    if (!statuses.length) {
      return 0;
    }
    const done = statuses.filter((s) => s.status === 'completed').length;
    const running = statuses.filter((s) => s.status === 'running').length;
    return Math.round(((done + running * 0.5) / statuses.length) * 100);
  });

  readonly hasFailure = computed(() => this.statuses().some((s) => s.status === 'failed'));

  stateLabel(state: AgentState): string {
    return STATE_LABELS[state];
  }

  formatDuration(ms: number | null): string {
    if (ms === null) {
      return '';
    }
    return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
  }
}
