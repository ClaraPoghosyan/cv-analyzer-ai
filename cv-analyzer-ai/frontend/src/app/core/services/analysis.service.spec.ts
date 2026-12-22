import { HttpEventType, provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';

import { environment } from '../../../environments/environment';
import { mockAnalysisResult, mockStatuses } from '../../../testing/mock-analysis';
import { ApiError } from '../utils/api-error';
import { AnalysisProgressEvent, AnalysisService } from './analysis.service';

describe('AnalysisService', () => {
  let service: AnalysisService;
  let http: HttpTestingController;
  const file = new File(['%PDF-1.7'], 'cv.pdf', { type: 'application/pdf' });

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    service = TestBed.inject(AnalysisService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('posts multipart form data to /analysis', () => {
    let received: unknown;
    service.analyzeCV(file, 'Senior Python developer').subscribe((result) => (received = result));

    const req = http.expectOne(`${environment.apiUrl}/analysis`);
    expect(req.request.method).toBe('POST');
    const body = req.request.body as FormData;
    expect(body instanceof FormData).toBeTrue();
    expect((body.get('cv_file') as File).name).toBe('cv.pdf');
    expect(body.get('job_description')).toBe('Senior Python developer');

    const result = mockAnalysisResult();
    req.flush(result);
    expect(received).toEqual(result);
  });

  it('maps backend error bodies to ApiError', () => {
    let error: ApiError | undefined;
    service.analyzeCV(file, 'jd').subscribe({ error: (e: ApiError) => (error = e) });

    http
      .expectOne(`${environment.apiUrl}/analysis`)
      .flush(
        { error: { code: 'file_too_large', message: 'The file exceeds 10 MB.' } },
        { status: 413, statusText: 'Payload Too Large' },
      );

    expect(error).toEqual(jasmine.any(ApiError));
    expect(error?.status).toBe(413);
    expect(error?.code).toBe('file_too_large');
    expect(error?.message).toBe('The file exceeds 10 MB.');
  });

  it('uses a friendly message when the server is unreachable', () => {
    let error: ApiError | undefined;
    service.analyzeCV(file, 'jd').subscribe({ error: (e: ApiError) => (error = e) });

    http.expectOne(`${environment.apiUrl}/analysis`).error(new ProgressEvent('error'), { status: 0 });

    expect(error?.message).toContain('Cannot reach the analysis server');
  });

  it('parses streamed NDJSON progress events and the final result', () => {
    const events: AnalysisProgressEvent[] = [];
    let completed = false;
    service.analyzeCVWithProgress(file, 'jd').subscribe({
      next: (e) => events.push(e),
      complete: () => (completed = true),
    });

    const req = http.expectOne(`${environment.apiUrl}/analysis/stream`);
    expect(req.request.responseType).toBe('text');
    expect(req.request.reportProgress).toBeTrue();

    const line1 = JSON.stringify({ type: 'status', agent_statuses: mockStatuses('pending') }) + '\n';
    const line2 = JSON.stringify({ type: 'status', agent_statuses: mockStatuses('running') }) + '\n';
    const line3 = JSON.stringify({ type: 'result', result: mockAnalysisResult() }) + '\n';

    // First chunk ends mid-line: only the complete first line is emitted.
    req.event({ type: HttpEventType.DownloadProgress, loaded: 1, partialText: line1 + line2.slice(0, 10) });
    expect(events.length).toBe(1);

    req.event({ type: HttpEventType.DownloadProgress, loaded: 2, partialText: line1 + line2 });
    expect(events.length).toBe(2);

    req.flush(line1 + line2 + line3);

    expect(events.map((e) => e.type)).toEqual(['status', 'status', 'result']);
    expect(completed).toBeTrue();
  });

  it('turns a streamed error event into ApiError with agent statuses', () => {
    let error: ApiError | undefined;
    service.analyzeCVWithProgress(file, 'jd').subscribe({ error: (e: ApiError) => (error = e) });

    const statuses = mockStatuses('failed');
    http.expectOne(`${environment.apiUrl}/analysis/stream`).flush(
      JSON.stringify({
        type: 'error',
        status_code: 504,
        error: { code: 'ai_timeout', message: 'The analysis took too long.' },
        agent_statuses: statuses,
      }) + '\n',
    );

    expect(error?.status).toBe(504);
    expect(error?.code).toBe('ai_timeout');
    expect(error?.agentStatuses.length).toBe(6);
  });

  it('exports a report as a blob with the server-provided filename', () => {
    let received: { blob: Blob; filename: string } | undefined;
    const result = mockAnalysisResult();
    service.exportReport(result, 'docx').subscribe((file) => (received = file));

    const req = http.expectOne((r) => r.url === `${environment.apiUrl}/analysis/export`);
    expect(req.request.method).toBe('POST');
    expect(req.request.params.get('format')).toBe('docx');
    expect(req.request.body).toEqual(result);
    req.flush(new Blob(['docx-bytes']), {
      headers: { 'Content-Disposition': 'attachment; filename="cv-analysis-alex-morgan.docx"' },
    });
    expect(received?.filename).toBe('cv-analysis-alex-morgan.docx');
  });

  it('decodes JSON error bodies returned for export requests', async () => {
    const errorPromise = new Promise<ApiError>((resolve) =>
      service.exportReport(mockAnalysisResult(), 'pdf').subscribe({ error: (e: ApiError) => resolve(e) }),
    );
    const req = http.expectOne((r) => r.url === `${environment.apiUrl}/analysis/export`);
    req.flush(new Blob([JSON.stringify({ error: { code: 'export_failed', message: 'Report failed.' } })]), {
      status: 500,
      statusText: 'Server Error',
    });
    const error = await errorPromise;
    expect(error.code).toBe('export_failed');
    expect(error.message).toBe('Report failed.');
  });
});
