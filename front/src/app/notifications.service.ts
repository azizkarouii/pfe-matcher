import { Injectable, computed, inject, signal } from '@angular/core';

import { ApiService, NotificationsResponse } from './api.service';

const KEY = 'pfe.notifications.lastSeen';

/** Notifications partagées entre le menu (pastille) et la page Notifications. */
@Injectable({ providedIn: 'root' })
export class NotificationsService {
  private api = inject(ApiService);
  readonly data = signal<NotificationsResponse | null>(null);
  readonly failed = signal(false);
  readonly lastSeen = signal<string>(this.read());

  /** Nombre de sujets signalés depuis la dernière visite de la page Notifications. */
  readonly unread = computed(() => {
    const d = this.data();
    if (!d) return 0;
    return d.items
      .filter((n) => n.ts > this.lastSeen())
      .reduce((acc, n) => acc + n.batches.reduce((a, b) => a + b.items.length, 0), 0);
  });

  refresh(onLoaded?: () => void): void {
    this.api.notifications().subscribe({
      next: (d) => {
        this.data.set(d);
        this.failed.set(false);
        onLoaded?.();
      },
      error: () => this.failed.set(true),
    });
  }

  markSeen(): void {
    const latest = this.data()?.items[0]?.ts;
    if (!latest) return;
    this.lastSeen.set(latest);
    try {
      localStorage.setItem(KEY, latest);
    } catch {
      /* stockage indisponible : la pastille réapparaîtra au prochain chargement */
    }
  }

  isNew(ts: string): boolean {
    return ts > this.lastSeen();
  }

  private read(): string {
    try {
      return localStorage.getItem(KEY) ?? '';
    } catch {
      return '';
    }
  }
}
