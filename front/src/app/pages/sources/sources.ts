import { DatePipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ApiService, Run, RunKind, SourceInfo, SubjectLight } from '../../api.service';
import { CvHeader } from '../../cv-header';

@Component({
  selector: 'app-sources',
  imports: [
    CvHeader, DatePipe, MatButtonModule, MatIconModule, MatProgressBarModule, MatSnackBarModule, MatTableModule, MatTooltipModule],
  templateUrl: './sources.html',
  styleUrl: './sources.css',
})
export class SourcesPage {
  private api = inject(ApiService);
  private snack = inject(MatSnackBar);

  readonly sources = signal<SourceInfo[]>([]);
  readonly runs = signal<Run[]>([]);
  readonly fresh = signal<SubjectLight[]>([]);
  readonly busy = signal(false);
  readonly loading = signal(true);
  readonly failed = signal(false);
  readonly typeLabels: Record<string, string> = {
    pdf_index_table: 'Index de PFE books',
    html_catalog: 'Catalogue web',
    jobposting_sitemap: 'Site carrières',
    pdf_url: 'PDF unique',
  };

  /** Sources actives d'abord, puis périodiques, puis par nombre de sujets. */
  readonly sorted = computed(() =>
    [...this.sources()].sort(
      (a, b) =>
        Number(b.enabled) - Number(a.enabled) ||
        Number(b.nature === 'periodique') - Number(a.nature === 'periodique') ||
        b.subjects - a.subjects,
    ),
  );
  readonly activeCount = computed(() => this.sources().filter((s) => s.enabled).length);
  readonly periodicCount = computed(() => this.sources().filter((s) => s.enabled && s.nature === 'periodique').length);
  /** Vraies collectes : les recalculs de la base n'apportent pas d'offres. */
  readonly collections = computed(() => this.runs().filter((r) => r.kind !== 'recalcul'));
  readonly rebuilds = computed(() => this.runs().length - this.collections().length);
  readonly showRebuilds = signal(false);
  readonly history = computed(() => (this.showRebuilds() ? this.runs() : this.collections()).slice(0, 10));
  private readonly kinds: Record<RunKind, { label: string; hint: string }> = {
    collecte: { label: 'Automatique', hint: 'Collecte planifiée des sources' },
    manuel: { label: 'Manuelle', hint: 'Sujets ajoutés en dehors de la collecte planifiée' },
    recalcul: { label: 'Recalcul', hint: 'Base reconstruite sans nouvelle collecte (titres, doublons, compétences)' },
  };
  kindOf(run: Run) {
    return this.kinds[run.kind];
  }
  /** Dernière collecte effectuée (la plus récente). */
  readonly lastRun = computed<Run | null>(() => this.collections()[0] ?? null);
  /** Dernière collecte ayant apporté de nouveaux sujets. */
  readonly lastNew = computed(() => this.collections().find((r) => r.n_new > 0) ?? null);
  readonly totalSubjects = computed(() => this.sources().reduce((a, s) => a + (s.subjects || 0), 0));

  constructor() {
    this.refresh();
  }

  domain(url: string): string {
    try {
      return new URL(url).hostname.replace(/^www\./, '');
    } catch {
      return url;
    }
  }

  refresh(): void {
    this.failed.set(false);
    this.api.sources().subscribe({
      next: (s) => {
        this.sources.set(s);
        this.loading.set(false);
      },
      error: () => {
        this.loading.set(false);
        this.failed.set(true);
      },
    });
    this.api.runs().subscribe((r) => this.runs.set(r));
    const since = new Date(Date.now() - 7 * 86400_000).toISOString().slice(0, 19) + '+00:00';
    this.api.newSince(since).subscribe((items) => this.fresh.set(items));
  }

  ingest(): void {
    this.busy.set(true);
    this.api.ingest().subscribe({
      next: (r) => {
        this.busy.set(false);
        this.snack.open(`Mise à jour terminée : ${r['total']} sujets, ${r['new']} nouveaux`, 'OK', { duration: 5000 });
        this.refresh();
      },
      error: () => {
        this.busy.set(false);
        this.snack.open('La mise à jour a échoué', 'OK', { duration: 5000 });
      },
    });
  }

  status(s: SourceInfo): { icon: string; label: string; cls: string } {
    if (!s.tos_checked) return { icon: 'gpp_bad', label: 'Exclue (CGU)', cls: 'bad' };
    if (!s.enabled) return { icon: 'pause_circle', label: 'Désactivée', cls: 'off' };
    return { icon: 'check_circle', label: 'Active', cls: 'ok' };
  }
}
