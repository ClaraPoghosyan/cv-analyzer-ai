import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';

import { mockAnalysisResult } from '../../../testing/mock-analysis';
import { AnalysisStore } from '../../core/services/analysis-store.service';
import { AnalysisService } from '../../core/services/analysis.service';
import { ApiError } from '../../core/utils/api-error';
import { AnalysisResultComponent } from './analysis-result.component';

describe('AnalysisResultComponent', () => {
  let fixture: ComponentFixture<AnalysisResultComponent>;
  let element: HTMLElement;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AnalysisResultComponent],
      providers: [provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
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

  it('renders the machine learning insights', () => {
    const card = element.querySelector('[data-testid="ml-card"]');
    expect(card?.textContent).toContain('0.151');
    expect(card?.textContent).toContain('97% of reference roles');
    expect(card?.textContent).toContain('Backend Development');
    expect(card?.textContent).toContain('Python Backend Developer');
    expect(card?.textContent).toContain('kubernetes');
  });

  it('renders the career plan with real resource links only', () => {
    const card = element.querySelector('[data-testid="career-card"]');
    expect(card?.textContent).toContain('You are well placed for backend roles.');
    expect(card?.textContent).toContain('Start now');
    const links = Array.from(card?.querySelectorAll('a') ?? []);
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['https://docs.docker.com/get-started/']);
    expect(links[0].getAttribute('rel')).toContain('noopener');
  });

  it('hides optional agent sections when their output is missing', () => {
    const store = TestBed.inject(AnalysisStore);
    store.setResult({ ...mockAnalysisResult(), ml_analysis: null, career_report: undefined });
    fixture.detectChanges();
    expect(element.querySelector('[data-testid="ml-card"]')).toBeNull();
    expect(element.querySelector('[data-testid="career-card"]')).toBeNull();
  });

  it('downloads a report through the export service', () => {
    const service = TestBed.inject(AnalysisService);
    const blob = new Blob(['%PDF-'], { type: 'application/pdf' });
    const exportSpy = spyOn(service, 'exportReport').and.returnValue(of({ blob, filename: 'cv-analysis-alex.pdf' }));
    spyOn(URL, 'createObjectURL').and.returnValue('blob:report');
    const clickSpy = spyOn(HTMLAnchorElement.prototype, 'click');

    (element.querySelector('[data-testid="download-pdf"]') as HTMLButtonElement).click();

    expect(exportSpy).toHaveBeenCalledWith(jasmine.objectContaining({ processing_time: 12.4 }), 'pdf');
    expect(clickSpy).toHaveBeenCalled();
    expect(fixture.componentInstance.exporting()).toBeNull();
  });

  it('shows an error when the export fails', () => {
    const service = TestBed.inject(AnalysisService);
    spyOn(service, 'exportReport').and.returnValue(throwError(() => new ApiError('Report failed.', 'export_failed', 500)));

    (element.querySelector('[data-testid="download-docx"]') as HTMLButtonElement).click();
    fixture.detectChanges();

    expect(element.querySelector('.export-error')?.textContent).toContain('Report failed.');
  });

  it('shows an empty state when there is no result', () => {
    TestBed.inject(AnalysisStore).clear();
    fixture.detectChanges();
    expect(element.textContent).toContain('No analysis yet');
  });
});
