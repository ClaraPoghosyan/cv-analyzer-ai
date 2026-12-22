import {
  HttpClient,
  HttpDownloadProgressEvent,
  HttpErrorResponse,
  HttpEvent,
  HttpEventType,
} from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, Subscriber, catchError, from, map, switchMap, throwError } from 'rxjs';

import { environment } from '../../../environments/environment';
import { AgentStatus, AnalysisResult, AnalysisStreamEvent } from '../models/analysis.model';
import { ExportFormat } from '../models/career.model';
import { ApiError, fallbackMessage, toApiError } from '../utils/api-error';

export interface ExportedFile {
  blob: Blob;
  filename: string;
}

export type AnalysisProgressEvent =
  | { type: 'status'; agentStatuses: AgentStatus[] }
  | { type: 'result'; result: AnalysisResult };

@Injectable({ providedIn: 'root' })
export class AnalysisService {
  private readonly http = inject(HttpClient);
  private readonly baseUrl = environment.apiUrl;

  /** Runs the full analysis and resolves with the final report. */
  analyzeCV(cvFile: File, jobDescription: string): Observable<AnalysisResult> {
    return this.http
      .post<AnalysisResult>(`${this.baseUrl}/analysis`, this.buildFormData(cvFile, jobDescription))
      .pipe(catchError((error: unknown) => throwError(() => toApiError(error))));
  }

  /**
   * Runs the analysis via the NDJSON streaming endpoint, emitting live agent
   * statuses followed by the final result. Errors are emitted as `ApiError`.
   */
  analyzeCVWithProgress(cvFile: File, jobDescription: string): Observable<AnalysisProgressEvent> {
    return new Observable<AnalysisProgressEvent>((subscriber) => {
      let consumed = 0;
      const subscription = this.http
        .post(`${this.baseUrl}/analysis/stream`, this.buildFormData(cvFile, jobDescription), {
          observe: 'events',
          reportProgress: true,
          responseType: 'text',
        })
        .subscribe({
          next: (event: HttpEvent<string>) => {
            if (event.type === HttpEventType.DownloadProgress) {
              const partial = (event as HttpDownloadProgressEvent).partialText ?? '';
              consumed = this.emitLines(partial, consumed, false, subscriber);
            } else if (event.type === HttpEventType.Response) {
              consumed = this.emitLines(event.body ?? '', consumed, true, subscriber);
              if (!subscriber.closed) {
                subscriber.error(new ApiError('The analysis ended unexpectedly. Please try again.', 'incomplete_stream', 500));
              }
            }
          },
          error: (error: unknown) => subscriber.error(toApiError(error)),
        });
      return () => subscription.unsubscribe();
    });
  }

  /**
   * Asks the Export System Agent to render a finished analysis as PDF or DOCX.
   * The result is sent back as JSON, so the AI agents are not run again.
   */
  exportReport(result: AnalysisResult, format: ExportFormat): Observable<ExportedFile> {
    return this.http
      .post(`${this.baseUrl}/analysis/export`, result, {
        params: { format },
        observe: 'response',
        responseType: 'blob',
      })
      .pipe(
        map((response) => ({
          blob: response.body ?? new Blob(),
          filename: filenameFrom(response.headers.get('Content-Disposition')) ?? `cv-analysis.${format}`,
        })),
        catchError((error: unknown) =>
          // Error bodies arrive as a Blob because of responseType: 'blob'; decode the JSON first.
          error instanceof HttpErrorResponse && error.error instanceof Blob
            ? from(error.error.text()).pipe(
                switchMap((text) =>
                  throwError(() => toApiError(new HttpErrorResponse({ error: text, status: error.status }))),
                ),
              )
            : throwError(() => toApiError(error)),
        ),
      );
  }

  private buildFormData(cvFile: File, jobDescription: string): FormData {
    const formData = new FormData();
    formData.append('cv_file', cvFile, cvFile.name);
    formData.append('job_description', jobDescription);
    return formData;
  }

  /** Parses every complete NDJSON line after `offset`; returns the new offset. */
  private emitLines(
    text: string,
    offset: number,
    final: boolean,
    subscriber: Subscriber<AnalysisProgressEvent>,
  ): number {
    const end = final ? text.length : text.lastIndexOf('\n') + 1;
    if (end <= offset) {
      return offset;
    }
    const lines = text.slice(offset, end).split('\n');
    for (const line of lines) {
      if (!line.trim() || subscriber.closed) {
        continue;
      }
      let event: AnalysisStreamEvent;
      try {
        event = JSON.parse(line) as AnalysisStreamEvent;
      } catch {
        subscriber.error(new ApiError('Received an invalid response from the server.', 'invalid_stream', 502));
        return end;
      }
      this.handleEvent(event, subscriber);
    }
    return end;
  }

  private handleEvent(event: AnalysisStreamEvent, subscriber: Subscriber<AnalysisProgressEvent>): void {
    switch (event.type) {
      case 'status':
        subscriber.next({ type: 'status', agentStatuses: event.agent_statuses });
        break;
      case 'result':
        subscriber.next({ type: 'result', result: event.result });
        subscriber.complete();
        break;
      case 'error':
        subscriber.error(
          new ApiError(
            event.error.message || fallbackMessage(event.status_code),
            event.error.code,
            event.status_code,
            event.agent_statuses ?? [],
          ),
        );
        break;
    }
  }
}

function filenameFrom(disposition: string | null): string | null {
  const match = disposition?.match(/filename="?([^";]+)"?/i);
  return match ? match[1] : null;
}
