import { DecimalPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatIconModule } from '@angular/material/icon';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ApiService, Evaluation } from '../../api.service';
import { CvHeader } from '../../cv-header';

type Row = Record<string, number | string>;

@Component({
  selector: 'app-evaluation',
  imports: [
    CvHeader, DecimalPipe, MatButtonToggleModule, MatIconModule, MatTableModule, MatTooltipModule],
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

  constructor() {
    this.api.evaluation().subscribe((d) => this.data.set(d));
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
    return `rgba(140, 35, 71, ${a * 0.9})`;
  }

  label(name: string): string {
    return name.replace('fictif_', 'fictif · ').replace('cv_fr ', '');
  }
}
