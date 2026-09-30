import { TestBed } from '@angular/core/testing';

import { MatchScoreComponent, scoreBand } from './match-score.component';

describe('MatchScoreComponent', () => {
  it('renders the rounded score with an accessible meter', () => {
    const fixture = TestBed.createComponent(MatchScoreComponent);
    fixture.componentRef.setInput('score', 77.6);
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('[data-testid="score-value"]')?.textContent?.trim()).toBe('78%');
    expect(element.querySelector('[role="meter"]')?.getAttribute('aria-valuenow')).toBe('78');
  });

  it('clamps out-of-range values', () => {
    const fixture = TestBed.createComponent(MatchScoreComponent);
    fixture.componentRef.setInput('score', 140);
    fixture.detectChanges();
    expect(fixture.componentInstance.rounded()).toBe(100);
  });

  it('classifies score bands', () => {
    expect(scoreBand(85)).toBe('excellent');
    expect(scoreBand(65)).toBe('good');
    expect(scoreBand(45)).toBe('fair');
    expect(scoreBand(10)).toBe('low');
  });
});
