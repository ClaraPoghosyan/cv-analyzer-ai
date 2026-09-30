import { provideHttpClient } from '@angular/common/http';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { Subject } from 'rxjs';

import { mockAnalysisResult, mockStatuses } from '../../../testing/mock-analysis';
import { AnalysisStore } from '../../core/services/analysis-store.service';
import { AnalysisProgressEvent, AnalysisService } from '../../core/services/analysis.service';
import { ApiError } from '../../core/utils/api-error';
import { DashboardComponent } from './dashboard.component';

describe('DashboardComponent', () => {
  let fixture: ComponentFixture<DashboardComponent>;
  let component: DashboardComponent;
  let stream: Subject<AnalysisProgressEvent>;
  let analyzeSpy: jasmine.Spy;

  const file = new File(['%PDF-1.7'], 'cv.pdf', { type: 'application/pdf' });
  const jobDescription = 'We are hiring a backend engineer with strong Python and SQL skills.';

  beforeEach(async () => {
    stream = new Subject<AnalysisProgressEvent>();
    analyzeSpy = jasmine.createSpy('analyzeCVWithProgress').and.returnValue(stream.asObservable());

    await TestBed.configureTestingModule({
      imports: [DashboardComponent],
      providers: [
        provideRouter([]),
        provideHttpClient(),
        { provide: AnalysisService, useValue: { analyzeCVWithProgress: analyzeSpy } },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(DashboardComponent);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  const button = (): HTMLButtonElement =>
    (fixture.nativeElement as HTMLElement).querySelector('[data-testid="analyze-button"]') as HTMLButtonElement;

  it('disables Analyze when the CV is missing', () => {
    component.jobDescription.setValue(jobDescription);
    fixture.detectChanges();
    expect(button().disabled).toBeTrue();
  });

  it('disables Analyze when the job description is empty', () => {
    component.onFileChange(file);
    component.jobDescription.setValue('   ');
    fixture.detectChanges();
    expect(button().disabled).toBeTrue();
  });

  it('enables Analyze when both inputs are valid, and disables it while running', () => {
    component.onFileChange(file);
    component.jobDescription.setValue(jobDescription);
    fixture.detectChanges();
    expect(button().disabled).toBeFalse();

    button().click();
    fixture.detectChanges();

    expect(analyzeSpy).toHaveBeenCalledWith(file, jobDescription);
    expect(button().disabled).toBeTrue();
    expect((fixture.nativeElement as HTMLElement).querySelector('app-analysis-progress')).not.toBeNull();
  });

  it('shows live statuses, then stores the result and navigates', () => {
    const navigate = spyOn(TestBed.inject(Router), 'navigate').and.resolveTo(true);
    component.onFileChange(file);
    component.jobDescription.setValue(jobDescription);
    component.analyze();

    stream.next({ type: 'status', agentStatuses: mockStatuses('running') });
    expect(component.statuses()[0].status).toBe('running');

    const result = mockAnalysisResult();
    stream.next({ type: 'result', result });

    expect(TestBed.inject(AnalysisStore).result()).toEqual(result);
    expect(navigate).toHaveBeenCalledWith(['/results']);
  });

  it('shows a user-friendly error message on failure', () => {
    component.onFileChange(file);
    component.jobDescription.setValue(jobDescription);
    component.analyze();

    stream.error(new ApiError('The AI service is busy right now.', 'ai_rate_limited', 429, mockStatuses('failed')));
    fixture.detectChanges();

    const banner = (fixture.nativeElement as HTMLElement).querySelector('[data-testid="error-banner"]');
    expect(banner?.textContent).toContain('The AI service is busy right now.');
    expect(component.state()).toBe('error');
    expect(button().disabled).toBeFalse();
  });
});
