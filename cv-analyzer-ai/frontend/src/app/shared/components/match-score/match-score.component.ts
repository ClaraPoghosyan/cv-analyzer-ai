import { Component, computed, input } from '@angular/core';

const RADIUS = 52;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

export type ScoreBand = 'excellent' | 'good' | 'fair' | 'low';

export function scoreBand(score: number): ScoreBand {
  if (score >= 80) return 'excellent';
  if (score >= 60) return 'good';
  if (score >= 40) return 'fair';
  return 'low';
}

const BAND_LABELS: Record<ScoreBand, string> = {
  excellent: 'Excellent match',
  good: 'Good match',
  fair: 'Partial match',
  low: 'Low match',
};

@Component({
  selector: 'app-match-score',
  templateUrl: './match-score.component.html',
  styleUrl: './match-score.component.scss',
})
export class MatchScoreComponent {
  readonly score = input.required<number>();
  readonly label = input('Overall Match');

  readonly radius = RADIUS;
  readonly circumference = CIRCUMFERENCE;

  readonly clamped = computed(() => Math.min(Math.max(this.score(), 0), 100));
  readonly rounded = computed(() => Math.round(this.clamped()));
  readonly dashOffset = computed(() => CIRCUMFERENCE * (1 - this.clamped() / 100));
  readonly band = computed(() => scoreBand(this.clamped()));
  readonly bandLabel = computed(() => BAND_LABELS[this.band()]);
}
