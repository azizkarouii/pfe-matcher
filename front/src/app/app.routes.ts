import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', pathMatch: 'full', redirectTo: 'recommandations' },
  {
    path: 'recommandations',
    title: 'Recommandations · PFE Matcher',
    loadComponent: () => import('./pages/recommend/recommend').then((m) => m.RecommendPage),
  },
  {
    path: 'catalogue',
    title: 'Catalogue · PFE Matcher',
    loadComponent: () => import('./pages/catalog/catalog').then((m) => m.CatalogPage),
  },
  {
    path: 'notifications',
    title: 'Notifications · PFE Matcher',
    loadComponent: () => import('./pages/notifications/notifications').then((m) => m.NotificationsPage),
  },
  {
    path: 'candidatures',
    title: 'Candidatures · PFE Matcher',
    loadComponent: () => import('./pages/applications/applications').then((m) => m.ApplicationsPage),
  },
  {
    path: 'sources',
    title: 'Sources · PFE Matcher',
    loadComponent: () => import('./pages/sources/sources').then((m) => m.SourcesPage),
  },
  {
    path: 'evaluation',
    title: 'Évaluation · PFE Matcher',
    loadComponent: () => import('./pages/evaluation/evaluation').then((m) => m.EvaluationPage),
  },
  { path: '**', redirectTo: 'recommandations' },
];
