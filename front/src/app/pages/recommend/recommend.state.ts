import { Injectable, signal } from '@angular/core';
import { Subscription } from 'rxjs';

import { Method, RecommendResponse } from '../../api.service';

/** CV déposé, réglages et résultats : gardés en mémoire quand on change de page, perdus au rechargement. */
@Injectable({ providedIn: 'root' })
export class RecommendState {
  readonly file = signal<File | null>(null);
  readonly result = signal<RecommendResponse | null>(null);
  readonly loading = signal(false);
  method: Method = 'hybrid';
  campaign = '2026-2027';
  topK = 20;
  request?: Subscription;
}
