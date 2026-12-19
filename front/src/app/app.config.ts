import { provideHttpClient, withFetch } from '@angular/common/http';
import {
  ApplicationConfig,
  LOCALE_ID,
  provideBrowserGlobalErrorListeners,
  provideZoneChangeDetection,
} from '@angular/core';
import { registerLocaleData } from '@angular/common';
import localeFr from '@angular/common/locales/fr';
import { MAT_FORM_FIELD_DEFAULT_OPTIONS, MatFormFieldDefaultOptions } from '@angular/material/form-field';
import { MatPaginatorIntl } from '@angular/material/paginator';
import { provideRouter, withComponentInputBinding } from '@angular/router';

import { routes } from './app.routes';

registerLocaleData(localeFr);

/** Tous les champs : contour, libellé toujours en haut, pas de ligne réservée aux messages. */
const FIELDS: MatFormFieldDefaultOptions = { appearance: 'outline', floatLabel: 'always', subscriptSizing: 'dynamic' };

function frenchPaginator(): MatPaginatorIntl {
  const t = new MatPaginatorIntl();
  t.itemsPerPageLabel = 'Sujets par page';
  t.firstPageLabel = 'Première page';
  t.previousPageLabel = 'Page précédente';
  t.nextPageLabel = 'Page suivante';
  t.lastPageLabel = 'Dernière page';
  t.getRangeLabel = (page, size, total) =>
    total ? `${page * size + 1} à ${Math.min((page + 1) * size, total)} sur ${total}` : '0 sujet';
  return t;
}

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideZoneChangeDetection({ eventCoalescing: true }),
    provideRouter(routes, withComponentInputBinding()),
    provideHttpClient(withFetch()),
    { provide: LOCALE_ID, useValue: 'fr' },
    { provide: MAT_FORM_FIELD_DEFAULT_OPTIONS, useValue: FIELDS },
    { provide: MatPaginatorIntl, useFactory: frenchPaginator },
  ],
};
