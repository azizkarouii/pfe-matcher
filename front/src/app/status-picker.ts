import { Component, computed, inject, input } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';

import { AppStatus } from './api.service';
import { ApplicationsService, STATUSES, frDate } from './applications.service';

/** Bouton « Suivi » : statut de candidature d'un sujet, modifiable via un menu. */
@Component({
  selector: 'app-status-picker',
  imports: [RouterLink, MatButtonModule, MatIconModule, MatMenuModule, MatSnackBarModule, MatTooltipModule],
  template: `
    <button type="button" [class]="'status ' + (app()?.status ?? 'none')" [class.due]="app()?.due"
            [matMenuTriggerFor]="menu" (click)="$event.stopPropagation()"
            [matTooltip]="tooltip()" aria-label="Statut de la candidature">
      <mat-icon inline>{{ current()?.icon ?? 'bookmark_border' }}</mat-icon>
      {{ current()?.label ?? 'Suivre' }}
      @if (app()?.due) { <span class="due-dot">relance</span> }
    </button>
    <mat-menu #menu="matMenu">
      @for (s of statuses; track s.value) {
        <button mat-menu-item (click)="set(s.value)" [disabled]="s.value === app()?.status">
          <mat-icon>{{ s.icon }}</mat-icon> {{ s.label }}
        </button>
      }
      @if (app()) {
        <button mat-menu-item routerLink="/candidatures"><mat-icon>checklist</mat-icon> Voir mes candidatures</button>
        <button mat-menu-item (click)="clear()"><mat-icon>delete_outline</mat-icon> Ne plus suivre</button>
      }
    </mat-menu>
  `,
  styles: `
    .status { display: inline-flex; align-items: center; gap: 4px; padding: 3px 10px; border-radius: 4px; font: inherit; color: inherit;
              font-size: 13px; cursor: pointer; border: 1px solid var(--mat-sys-outline-variant, #ccc); background: none; white-space: nowrap; }
    .status.none { opacity: .8; }
    .status.a_postuler { background: var(--accent-soft); border-color: #e3bccb; color: var(--accent); }
    .status.envoye, .status.relance { background: var(--warn-soft); border-color: #ecd0a2; color: var(--warn); }
    .status.reponse { background: var(--good-soft); border-color: #a5d3cd; color: var(--good); }
    .status.refus { background: var(--tint); color: var(--muted); }
    .status.due { border-color: var(--bad); }
    .due-dot { margin-left: 2px; padding: 0 6px; border-radius: 3px; background: var(--bad); color: #fff; font-size: 12px; }
  `,
})
export class StatusPicker {
  private apps = inject(ApplicationsService);
  private snack = inject(MatSnackBar);
  readonly subjectId = input.required<string>();
  readonly statuses = STATUSES;

  readonly app = computed(() => this.apps.byId().get(this.subjectId()));
  readonly current = computed(() => STATUSES.find((s) => s.value === this.app()?.status));
  readonly tooltip = computed(() => {
    const a = this.app();
    if (!a) return 'Ajouter ce sujet à mes candidatures';
    const parts = [a.applied_at ? `Envoyée le ${frDate(a.applied_at)}` : '',
      a.follow_up ? `relance ${a.due ? 'à faire depuis' : 'prévue'} le ${frDate(a.follow_up)}` : ''];
    return parts.filter(Boolean).join(' · ') || a.label;
  });

  set(status: AppStatus): void {
    this.apps.save(this.subjectId(), { status }).subscribe({
      next: (a) => this.snack.open(
        a.follow_up ? `${a.label} · relance prévue le ${frDate(a.follow_up)}` : a.label, undefined, { duration: 2500 }),
      error: (e) => this.snack.open(`Erreur : ${e?.error?.detail ?? e.message}`, 'OK', { duration: 5000 }),
    });
  }

  clear(): void {
    this.apps.remove(this.subjectId()).subscribe({
      next: () => this.snack.open('Sujet retiré du suivi', undefined, { duration: 2000 }),
      error: () => this.snack.open('Suppression impossible', 'OK', { duration: 4000 }),
    });
  }
}
