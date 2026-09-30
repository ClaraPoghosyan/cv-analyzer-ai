import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { mockAnalysisResult } from '../../../testing/mock-analysis';
import { AnalysisStore } from '../../core/services/analysis-store.service';
import { AnalysisResultComponent } from './analysis-result.component';

describe('AnalysisResultComponent', () => {
  let fixture: ComponentFixture<AnalysisResultComponent>;
  let element: HTMLElement;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AnalysisResultComponent],
      providers: [provideRouter([])],
    }).compileComponents();

    TestBed.inject(AnalysisStore).setResult(mockAnalysisResult());
    fixture = TestBed.createComponent(AnalysisResultComponent);
    element = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
  });

  it('renders the overall match score', () => {
    expect(element.querySelector('[data-testid="score-value"]')?.textContent?.trim()).toBe('78%');
    expect(element.textContent).toContain('Overall Match');
  });

  it('renders matched and missing skills as chips', () => {
    const chips = Array.from(element.querySelectorAll('mat-chip'));
    const matched = chips.filter((c) => c.classList.contains('matched')).map((c) => c.textContent?.trim());
    const missing = chips.filter((c) => c.classList.contains('missing')).map((c) => c.textContent?.trim());

    expect(matched.join(' ')).toContain('Python');
    expect(matched.join(' ')).toContain('REST API');
    expect(missing.join(' ')).toContain('Kubernetes');
    expect(missing.join(' ')).toContain('Docker');
  });

  it('renders the experience analysis', () => {
    const card = element.querySelector('[data-testid="experience-card"]');
    expect(card?.textContent).toContain('3 years');
    expect(card?.textContent).toContain('2+ years');
    expect(card?.textContent).toContain('Requirement satisfied');
  });

  it('renders numbered recommendations', () => {
    const items = element.querySelectorAll('.recommendation');
    expect(items.length).toBe(2);
    expect(items[0].textContent).toContain('1');
    expect(items[0].textContent).toContain('Add Docker experience');
  });

  it('lists CV quality issues ordered by severity', () => {
    const issues = element.querySelectorAll('[data-testid="cv-quality"] .issue');
    expect(issues.length).toBe(2);
    expect(issues[0].textContent).toContain('Phone number is missing');
  });

  it('shows an empty state when there is no result', () => {
    TestBed.inject(AnalysisStore).clear();
    fixture.detectChanges();
    expect(element.textContent).toContain('No analysis yet');
  });
});
