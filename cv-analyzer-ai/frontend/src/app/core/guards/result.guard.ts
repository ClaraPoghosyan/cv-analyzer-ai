import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';

import { AnalysisStore } from '../services/analysis-store.service';

/** The results page is only reachable once an analysis has completed. */
export const resultGuard: CanActivateFn = () => {
  const store = inject(AnalysisStore);
  return store.result() ? true : inject(Router).createUrlTree(['/']);
};
