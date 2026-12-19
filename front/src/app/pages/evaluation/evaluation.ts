import { DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ApiService, Evaluation } from '../../api.service';
import { CvHeader } from '../../cv-header';

type Row = Record<string, number | string>;

@Component({
  selector: 'app-evaluation',
  imports: [
    CvHeader, DecimalPipe, MatButtonModule, MatButtonToggleModule, MatIconModule, MatProgressBarModule, MatTableModule, MatTooltipModule],
  templateUrl: './evaluation.html',
  styleUrl: './evaluation.css',
})
export class EvaluationPage {
  private api = inject(ApiService);
  readonly data = signal<Evaluation | null>(null);
  readonly metric = signal('nDCG@10');

  readonly metricInfo: Record<string, string> = {
    'nDCG@10': 'Qualité de l’ordre du top 10 (pertinence graduée 0/1/2)',
    'P2@10': 'Part des sujets « très pertinents » (note 2) dans le top 10',
    'P@10': 'Part des sujets pertinents (note ≥ 1) dans le top 10',
    MAP: 'Précision moyenne sur tout le classement',
    'R@10': 'Part des sujets pertinents retrouvés dans le top 10',
  };
  readonly metrics = Object.keys(this.metricInfo);
  readonly tableCols = ['method', 'P@5', 'P2@5', 'nDCG@5', 'P@10', 'P2@10', 'nDCG@10', 'MAP', 'judged@10'];

  readonly methods = computed<Row[]>(() => this.data()?.methods ?? []);
  readonly best = computed(() => {
    const m = this.metric();
    return Math.max(...this.methods().map((r) => Number(r[m]) || 0), 1e-9);
  });
  readonly cvs = computed(() => [...new Set((this.data()?.per_cv ?? []).map((r) => String(r['cv'])))]);
  readonly methodNames = computed(() => this.methods().map((r) => String(r['method'])));

  readonly failed = signal(false);

  constructor() {
    this.load();
  }

  load(): void {
    this.failed.set(false);
    this.api.evaluation().subscribe({ next: (d) => this.data.set(d), error: () => this.failed.set(true) });
  }

  /** Nom affiché d'une méthode (identifiants techniques dans les fichiers de résultats). */
  name(method: unknown): string {
    const names: Record<string, string> = {
      exact: 'Compétences', tfidf: 'TF-IDF', embedding: 'Sémantique',
      'hybrid (poids défaut)': 'Hybride', 'hybrid (poids appris, LOO)': 'Hybride, poids appris',
    };
    return names[String(method)] ?? String(method);
  }

  value(row: Row, key: string): number {
    return Number(row[key]) || 0;
  }

  cell(cv: string, method: string): number | null {
    const r = (this.data()?.per_cv ?? []).find((x) => x['cv'] === cv && x['method'] === method);
    return r ? Number(r[this.metric()]) : null;
  }

  heat(v: number | null): string {
    if (v === null || isNaN(v)) return 'transparent';
    const a = Math.max(0.08, Math.min(1, v));
    return `rgba(152, 15, 66, ${a * 0.9})`;
  }

  label(name: string): string {
    const profiles: Record<string, string> = {
      fictif_data_ia: 'Data et IA', fictif_fullstack: 'Full stack', fictif_embarque_iot: 'Embarqué et IoT',
      fictif_genie_industriel: 'Génie industriel', fictif_cyber_cloud: 'Cyber et cloud', fictif_finance_gestion: 'Finance et gestion',
    };
    return name in profiles ? `${profiles[name]} (CV fictif)` : name.replace('cv_fr ', '');
  }
}
