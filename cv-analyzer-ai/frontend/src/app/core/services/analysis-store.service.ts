import { Injectable, signal } from '@angular/core';

import { AnalysisResult } from '../models/analysis.model';

/** Holds the latest analysis so the results page can render it after navigation. */
@Injectable({ providedIn: 'root' })
export class AnalysisStore {
  private readonly _result = signal<AnalysisResult | null>(null);

  readonly result = this._result.asReadonly();

  setResult(result: AnalysisResult): void {
    this._result.set(result);
  }

  clear(): void {
    this._result.set(null);
  }
}
