import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, catchError, map, of, timeout } from 'rxjs';

import { environment } from '../../../environments/environment';
import { HealthResponse } from '../models/analysis.model';

export type BackendHealth =
  | { state: 'online'; details: HealthResponse }
  | { state: 'misconfigured'; details: HealthResponse }
  | { state: 'offline' };

@Injectable({ providedIn: 'root' })
export class HealthService {
  private readonly http = inject(HttpClient);

  check(): Observable<HealthResponse> {
    return this.http.get<HealthResponse>(`${environment.apiUrl}/health`);
  }

  /** Never errors: maps failures to an `offline` state for display purposes. */
  status(): Observable<BackendHealth> {
    return this.check().pipe(
      timeout(5000),
      map((details): BackendHealth =>
        details.ai_configured ? { state: 'online', details } : { state: 'misconfigured', details },
      ),
      catchError(() => of<BackendHealth>({ state: 'offline' })),
    );
  }
}
