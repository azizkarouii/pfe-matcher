import { DecimalPipe, PercentPipe } from '@angular/common';
import { Component, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatChipsModule } from '@angular/material/chips';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSliderModule } from '@angular/material/slider';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ApiService, Method } from '../../api.service';
import { ApplicationsService, STATUSES } from '../../applications.service';
import { ApplyPanel } from '../../apply-panel';
import { StatusPicker } from '../../status-picker';
import { addedOn, sourceLabel, tidy } from '../../shared';
import { CvHeader } from '../../cv-header';
import { RecommendState } from './recommend.state';

@Component({
  selector: 'app-recommend',
  imports: [
    CvHeader, FormsModule, DecimalPipe, PercentPipe,
    MatButtonModule, MatButtonToggleModule, MatChipsModule, MatExpansionModule, MatFormFieldModule,
    MatIconModule, MatInputModule, MatProgressBarModule, MatSelectModule, MatSliderModule,
    MatSnackBarModule, MatTooltipModule, ApplyPanel, StatusPicker,
  ],
  templateUrl: './recommend.html',
  styleUrl: './recommend.css',
})
export class RecommendPage {
  private api = inject(ApiService);
  readonly state = inject(RecommendState);
  private snack = inject(MatSnackBar);
  private apps = inject(ApplicationsService);
  readonly statuses = STATUSES;

  readonly methods: { value: Method; label: string; hint: string; how: string; best: string }[] = [
    {
      value: 'hybrid', label: 'Hybride', hint: 'Combine les trois méthodes (recommandée)',
      how: 'Combine les trois scores ci-dessous, chacun ramené entre 0 et 1 : 40 % compétences, 15 % TF-IDF, 45 % sémantique.',
      best: 'Recommandée : la plus fiable de nos évaluations, car chaque méthode compense les faiblesses des autres.',
    },
    {
      value: 'embedding', label: 'Sémantique', hint: 'Compare le sens des textes (FR/EN)',
      how: 'Un modèle de langue multilingue transforme chaque passage du sujet et du CV en vecteur de sens ; '
        + 'pour chaque passage du sujet, on retient le passage du CV le plus proche.',
      best: 'Comprend les reformulations et le mélange français/anglais (« apprentissage automatique » ≈ « machine learning »).',
    },
    {
      value: 'tfidf', label: 'TF-IDF', hint: 'Compare les mots importants',
      how: 'Compare les mots et paires de mots communs au CV et au sujet, en donnant plus de poids aux termes rares '
        + '(« LangChain » compte plus que « projet »).',
      best: 'Très efficace quand le CV et le sujet emploient le même vocabulaire technique.',
    },
    {
      value: 'exact', label: 'Compétences', hint: 'Compte les compétences en commun',
      how: 'Part des compétences demandées par le sujet qui figurent dans votre CV (les langues et soft skills pèsent peu).',
      best: 'La plus simple et la plus transparente : idéale pour voir ce qui vous manque.',
    },
  ];

  currentMethod() {
    return this.methods.find((m) => m.value === this.state.method)!;
  }

  readonly file = this.state.file;
  readonly dragging = signal(false);
  readonly loading = this.state.loading;
  readonly result = this.state.result;
  readonly campaigns = signal<string[]>([]);
  readonly filterText = signal('');

  readonly tidy = tidy;
  readonly sourceLabel = sourceLabel;
  readonly showAllSkills = signal(false);

  /** Dernière visite de la page (stockage local) : un sujet apparu depuis est « Nouveau ». */
  private readonly lastVisit = RecommendPage.readVisit();

  isNew(firstSeen?: string): boolean {
    return !!firstSeen && !!this.lastVisit && firstSeen > this.lastVisit;
  }

  private static readVisit(): string {
    try {
      const v = localStorage.getItem('pfe.recommend.lastVisit') ?? '';
      localStorage.setItem('pfe.recommend.lastVisit', new Date().toISOString().slice(0, 19) + '+00:00');
      return v;
    } catch {
      return '';
    }
  }

  /** Filtre rapide (puces) et tri des résultats. */
  readonly quick = signal<'all' | 'nogap' | 'new'>('all');
  readonly sortBy = signal<'score' | 'gap' | 'company' | 'added'>('score');
  /** Filtre « Suivi » : tous, non suivis, suivis, ou un statut de candidature précis. */
  readonly track = signal<string>('all');
  readonly addedOn = addedOn;
  readonly totalSubjects = signal(0);

  readonly filtered = computed(() => {
    const r = this.result();
    if (!r) return [];
    const q = this.filterText().trim().toLowerCase();
    let items = r.results.filter((x) => {
      if (this.quick() === 'nogap' && x.explanation.missing_skills.length) return false;
      if (this.quick() === 'new' && !this.isNew(x.subject.first_seen)) return false;
      const t = this.track();
      const status = this.apps.byId().get(x.subject.id)?.status;
      if (t === 'untracked' ? status : t === 'tracked' ? !status : t !== 'all' && status !== t) return false;
      return !q || `${x.subject.title} ${x.subject.company} ${x.subject.skills.join(' ')}`.toLowerCase().includes(q);
    });
    const sort = this.sortBy();
    if (sort === 'gap') {
      items = [...items].sort((a, b) => a.explanation.missing_skills.length - b.explanation.missing_skills.length || b.score - a.score);
    } else if (sort === 'added') {
      items = [...items].sort((a, b) => (b.subject.first_seen ?? '').localeCompare(a.subject.first_seen ?? '') || b.score - a.score);
    } else if (sort === 'company') {
      items = [...items].sort((a, b) => a.subject.company.localeCompare(b.subject.company, 'fr') || b.score - a.score);
    }
    return items;
  });

  readonly maxScore = computed(() => Math.max(1e-9, ...(this.result()?.results.map((r) => r.score) ?? [1])));

  /** Synthèse affichée au-dessus des résultats. */
  readonly stats = computed(() => {
    const res = this.result()?.results ?? [];
    const gaps = new Map<string, number>();
    for (const r of res) for (const g of r.explanation.missing_skills) gaps.set(g, (gaps.get(g) ?? 0) + 1);
    const topGap = [...gaps.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? '';
    return {
      strong: res.filter((r) => r.score / this.maxScore() >= 0.9).length,
      noGap: res.filter((r) => !r.explanation.missing_skills.length).length,
      fresh: res.filter((r) => this.isNew(r.subject.first_seen)).length,
      companies: new Set(res.map((r) => r.subject.company)).size,
      topGap,
    };
  });

  /** Export des résultats affichés (CSV compatible Excel : séparateur « ; », BOM UTF-8). */
  exportCsv(): void {
    const r = this.result();
    if (!r) return;
    const esc = (v: unknown) => `"${String(v ?? '').replace(/"/g, '""').replace(/\s+/g, ' ').trim()}"`;
    const head = ['Rang', 'Score', 'Titre', 'Entreprise', 'Lieu', 'Durée', 'Compétences communes',
      'Compétences à acquérir', 'Ajouté le', 'Source / contact'];
    const rows = this.filtered().map((x) => [
      x.rank, Math.round(x.score * 100) + ' %', x.subject.title, x.subject.company, x.subject.location,
      x.subject.duration, x.explanation.matched_skills.join(', '), x.explanation.missing_skills.join(', '),
      addedOn(x.subject.first_seen), x.subject.source_url || x.subject.apply_contact,
    ]);
    const csv = '﻿' + [head, ...rows].map((row) => row.map(esc).join(';')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `recommandations-pfe-${r.campaign}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  constructor() {
    this.api.meta().subscribe((m) => {
      this.totalSubjects.set(m.by_campaign[this.state.campaign] ?? m.total);
      this.campaigns.set(m.campaigns);
      if (m.campaigns.length && !m.campaigns.includes(this.state.campaign)) this.state.campaign = m.campaigns[0];
    });
  }

  onDrop(ev: DragEvent): void {
    ev.preventDefault();
    this.dragging.set(false);
    const f = ev.dataTransfer?.files?.[0];
    if (f) this.pick(f);
  }

  onFileInput(ev: Event): void {
    const f = (ev.target as HTMLInputElement).files?.[0];
    if (f) this.pick(f);
  }

  private pick(f: File): void {
    if (!/\.(pdf|docx|txt)$/i.test(f.name)) {
      this.snack.open('Format accepté : PDF, DOCX ou TXT', 'OK', { duration: 4000 });
      return;
    }
    this.file.set(f);
    this.run();
  }

  run(): void {
    const f = this.file();
    if (!f) return;
    this.loading.set(true);
    this.state.request?.unsubscribe(); // seul le dernier réglage compte
    this.state.request = this.api.recommend(f, this.state.method, this.state.topK, this.state.campaign).subscribe({
      next: (r) => {
        this.result.set(r);
        this.loading.set(false);
      },
      error: (e) => {
        this.loading.set(false);
        this.snack.open(`Erreur : ${e?.error?.detail ?? e.message}`, 'OK', { duration: 6000 });
      },
    });
  }

  scoreClass(score: number): string {
    const rel = score / this.maxScore();
    return rel >= 0.9 ? 'high' : rel >= 0.75 ? 'mid' : 'low';
  }

  relatedText(rel: Record<string, string[]>): string {
    return Object.entries(rel)
      .slice(0, 3)
      .map(([k, v]) => `${k} ≈ ${v.slice(0, 2).join(', ')}`)
      .join(' · ');
  }

  componentEntries(c?: Record<string, number>): { name: string; value: number }[] {
    const labels: Record<string, string> = { exact: 'Compétences', tfidf: 'TF-IDF', embedding: 'Sémantique' };
    return Object.entries(c ?? {}).map(([k, v]) => ({ name: labels[k] ?? k, value: v }));
  }

  sourceLink(s: { source_url: string; apply_contact: string }): string | null {
    const u = s.source_url || s.apply_contact;
    return u && /^https?:/.test(u) ? u : null;
  }
}
