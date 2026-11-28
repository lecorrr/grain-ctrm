import { Routes } from '@angular/router';

import { authGuard } from './core/auth.guard';

export const routes: Routes = [
  {
    path: 'login',
    title: 'Sign in',
    loadComponent: () => import('./features/login/login.page').then((m) => m.LoginPage),
  },
  {
    path: '',
    canActivate: [authGuard],
    loadComponent: () => import('./features/shell/shell').then((m) => m.Shell),
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'positions' },
      {
        path: 'positions',
        title: 'Positions',
        loadComponent: () =>
          import('./features/positions/positions.page').then((m) => m.PositionsPage),
      },
      {
        path: 'contracts',
        title: 'Contracts',
        loadComponent: () =>
          import('./features/contracts/contracts.page').then((m) => m.ContractsPage),
      },
      {
        path: 'contracts/new',
        title: 'New contract',
        loadComponent: () =>
          import('./features/contracts/contract-form.page').then((m) => m.ContractFormPage),
      },
      {
        path: 'contracts/:id',
        title: 'Contract',
        loadComponent: () =>
          import('./features/contracts/contract-detail.page').then((m) => m.ContractDetailPage),
      },
      {
        path: '**',
        title: 'Not found',
        loadComponent: () => import('./features/shell/not-found.page').then((m) => m.NotFoundPage),
      },
    ],
  },
];
