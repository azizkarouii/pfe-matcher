import { Injectable, computed, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';

import { ApiService, AppStatus, Application, ApplicationUpdate } from './api.service';

export const STATUSES: { value: AppStatus; label: string; icon: string }[] = [
  { value: 'a_postuler', label: 'À postuler', icon: 'bookmark' },
  { value: 'envoye', label: 'Envoyée', icon: 'send' },
  { value: 'relance', label: 'Relancée', icon: 'replay' },
  { value: 'reponse', label: 'Réponse reçue', icon: 'mark_email_read' },
  { value: 'refus', label: 'Refus', icon: 'block' },
];

/** Suivi des candidatures, partagé entre les pages (statut d'un sujet, relances à faire). */
@Injectable({ providedIn: 'root' })
export class ApplicationsService {
  private api = inject(ApiService);
  readonly list = signal<Application[]>([]);
  /** Dernier chargement en échec : à distinguer d'un suivi vide. */
  readonly failed = signal(false);
  readonly byId = computed(() => new Map(this.list().map((a) => [a.subject_id, a])));
  /** Relances arrivées à échéance (pastille du menu). */
  readonly dueCount = computed(() => this.list().filter((a) => a.due).length);

  refresh(): void {
    this.api.applications().subscribe({
      next: (l) => {
        this.list.set(l);
        this.failed.set(false);
      },
      error: () => this.failed.set(true),
    });
  }

  get(id: string): Application | undefined {
    return this.byId().get(id);
  }

  save(id: string, body: ApplicationUpdate): Observable<Application> {
    return this.api.saveApplication(id, body).pipe(
      tap((a) => this.list.update((l) => [a, ...l.filter((x) => x.subject_id !== id)])),
    );
  }

  remove(id: string): Observable<void> {
    return this.api.deleteApplication(id).pipe(
      tap(() => this.list.update((l) => l.filter((x) => x.subject_id !== id))),
    );
  }
}

/** « 2026-12-28 » → « 28/12/2026 ». */
export function frDate(d: string | null | undefined): string {
  return d ? d.slice(0, 10).split('-').reverse().join('/') : '';
}
