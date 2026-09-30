import { Routes } from '@angular/router';

import { resultGuard } from './core/guards/result.guard';

export const routes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    title: 'CV Analyzer AI',
    loadComponent: () =>
      import('./features/dashboard/dashboard.component').then((m) => m.DashboardComponent),
  },
  {
    path: 'results',
    title: 'Analysis Results | CV Analyzer AI',
    canActivate: [resultGuard],
    loadComponent: () =>
      import('./features/analysis-result/analysis-result.component').then(
        (m) => m.AnalysisResultComponent,
      ),
  },
  { path: '**', redirectTo: '' },
];
