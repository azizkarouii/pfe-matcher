import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { RouterLink } from '@angular/router';

import { AppStatus, Application, ApplicationUpdate } from '../../api.service';
import { ApplicationsService, STATUSES, frDate } from '../../applications.service';
import { ApplyPanel } from '../../apply-panel';
import { StatusPicker } from '../../status-picker';
import { CvHeader } from '../../cv-header';

type Filter = 'all' | 'due' | AppStatus;

@Component({
  selector: 'app-applications',
  imports: [
    CvHeader, FormsModule, RouterLink, MatButtonModule, MatChipsModule, MatFormFieldModule, MatIconModule, MatInputModule,
            MatSnackBarModule, MatTooltipModule, ApplyPanel, StatusPicker],
  templateUrl: './applications.html',
  styleUrl: './applications.css',
})
export class ApplicationsPage {
  readonly apps = inject(ApplicationsService);
  private snack = inject(MatSnackBar);
  readonly statuses = STATUSES;
  readonly frDate = frDate;
  readonly filter = signal<Filter>('all');
  /** Sujet dont le panneau « Postuler / relancer » est ouvert. */
  readonly open = signal('');

  readonly counts = computed(() => {
    const c: Record<string, number> = { all: 0, due: 0, ...Object.fromEntries(STATUSES.map((s) => [s.value, 0])) };
    for (const a of this.apps.list()) {
      c['all']++;
      c[a.status]++;
      if (a.due) c['due']++;
    }
    return c;
  });

  /** Relances dues d'abord, puis par date de relance, puis les plus récemment modifiées. */
  readonly items = computed(() => {
    const f = this.filter();
    const rank = (a: Application) => (a.due ? 0 : a.follow_up ? 1 : 2);
    return this.apps.list()
      .filter((a) => f === 'all' || (f === 'due' ? a.due : a.status === f))
      .sort((a, b) => rank(a) - rank(b) || (a.follow_up ?? '').localeCompare(b.follow_up ?? '')
        || b.updated_at.localeCompare(a.updated_at));
  });

  constructor() {
    this.apps.refresh();
  }

  update(a: Application, change: Partial<ApplicationUpdate>): void {
    this.apps.save(a.subject_id, { status: a.status, ...change }).subscribe({
      next: () => this.snack.open('Enregistré', undefined, { duration: 1500 }),
      error: (e) => {
        this.snack.open(`Erreur : ${e?.error?.detail ?? e.message}`, 'OK', { duration: 5000 });
        this.apps.refresh();
      },
    });
  }

  saveNote(a: Application, note: string): void {
    if (note.trim() !== a.note) this.update(a, { note });
  }

  /** Relance faite : statut « Relancée », prochaine relance calculée par le serveur. */
  followedUp(a: Application): void {
    this.update(a, { status: 'relance', reset_follow_up: true });
  }

  link(a: Application): string | null {
    const u = a.subject?.source_url || a.subject?.apply_contact || '';
    return /^https?:/.test(u) ? u : null;
  }

  /** Contact affiché seulement s'il s'agit d'une adresse (les liens sont derrière l'icône). */
  email(a: Application): string {
    const c = a.subject?.apply_contact ?? '';
    return c.includes('@') && !/^https?:/.test(c) ? c : '';
  }

  /** Copie du suivi affiché (CSV pour Excel : séparateur « ; », BOM UTF-8). */
  exportCsv(): void {
    const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""').replace(/\s+/g, ' ').trim()}"`;
    const head = ['Titre', 'Entreprise', 'Statut', 'Envoyée le', 'Relance le', 'Note', 'Contact'];
    const rows = this.items().map((a) => [
      a.subject?.title, a.subject?.company, a.label, frDate(a.applied_at), frDate(a.follow_up), a.note,
      a.subject?.apply_contact || a.subject?.source_url,
    ]);
    const csv = '\uFEFF' + [head, ...rows].map((r) => r.map(esc).join(';')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'mes-candidatures.csv';
    link.click();
    URL.revokeObjectURL(url);
  }

  toggle(id: string): void {
    this.open.set(this.open() === id ? '' : id);
  }
}
