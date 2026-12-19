import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, ElementRef, Injector, afterNextRender, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { map } from 'rxjs';
import { FormsModule } from '@angular/forms';
import { MatAutocompleteModule } from '@angular/material/autocomplete';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatCheckboxModule } from '@angular/material/checkbox';
import { MatChipsModule } from '@angular/material/chips';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { MatSortModule, Sort } from '@angular/material/sort';
import { MatTableModule } from '@angular/material/table';
import { MatTooltipModule } from '@angular/material/tooltip';
import { Subject as RxSubject, Subscription, debounceTime } from 'rxjs';

import { ApiService, Meta, Subject, SubjectLight } from '../../api.service';
import { ApplyPanel } from '../../apply-panel';
import { addedOn, sourceLabel, tidy } from '../../shared';
import { StatusPicker } from '../../status-picker';
import { CvHeader } from '../../cv-header';

@Component({
  selector: 'app-catalog',
  imports: [
    CvHeader, FormsModule, MatAutocompleteModule, MatButtonModule, MatButtonToggleModule, MatCheckboxModule, MatChipsModule, MatFormFieldModule, MatIconModule,
    MatInputModule, MatPaginatorModule, MatProgressBarModule, MatSelectModule, MatSortModule, MatTableModule,
    MatTooltipModule, ApplyPanel, StatusPicker,
  ],
  templateUrl: './catalog.html',
  styleUrl: './catalog.css',
})
export class CatalogPage {
  private api = inject(ApiService);
  private injector = inject(Injector);
  private host: HTMLElement = inject(ElementRef).nativeElement;
  private search$ = new RxSubject<void>();

  readonly meta = signal<Meta | null>(null);
  readonly rows = signal<SubjectLight[]>([]);
  readonly total = signal(0);
  readonly loading = signal(false);
  readonly failed = signal(false);
  private request?: Subscription;
  readonly selected = signal<Subject | null>(null);
  readonly skillInput = signal('');

  readonly tidy = tidy;
  readonly sourceLabel = sourceLabel;
  /** Petit écran : colonnes essentielles et filtres repliables. */
  readonly small = toSignal(
    inject(BreakpointObserver).observe('(max-width: 700px)').pipe(map((r) => r.matches)),
    { initialValue: false },
  );
  readonly showFilters = signal(false);
  readonly allColumns = ['company', 'title', 'campaign', 'skills', 'added', 'apply', 'source', 'track'];
  readonly columns = computed(() => (this.small() ? ['company', 'title']
    : this.selected() ? ['company', 'title', 'apply', 'track'] : this.allColumns));

  /** Nombre de filtres actifs (affiché sur le bouton « Filtres » en mobile). */
  activeFilters(): number {
    return [this.q, this.source, this.added, this.apply, this.cover,
      this.campaign !== (this.meta()?.campaigns[0] ?? '')].filter((x) => !!x).length + this.skills().length + this.companies().length;
  }
  q = '';
  /** Entreprises sélectionnées (le sujet vient de l'une d'elles). */
  readonly companies = signal<string[]>([]);
  readonly companyInput = signal('');
  campaign = '';
  /** Compétences sélectionnées ; mode « all » (toutes demandées) ou « any » (au moins une). */
  readonly skills = signal<string[]>([]);
  skillMode: 'all' | 'any' = 'all';
  source = '';
  added = '';
  /** Mode de candidature : email | site (site ou formulaire) | offre ; lettre de motivation demandée. */
  apply = '';
  cover = false;
  pageIndex = 0;
  pageSize = 25;
  sort = 'company';

  readonly skillOptions = computed(() => {
    const t = this.skillInput().toLowerCase();
    const picked = new Set(this.skills());
    return (this.meta()?.skills ?? [])
      .filter((s) => !picked.has(s.name) && s.name.toLowerCase().includes(t))
      .slice(0, 30);
  });

  /** Suggestions d'entreprises : sans tenir compte des accents ni de la casse. */
  readonly companyOptions = computed(() => {
    const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const t = plain(this.companyInput().trim());
    const picked = new Set(this.companies());
    return (this.meta()?.companies ?? []).filter((c) => !picked.has(c.name) && plain(c.name).includes(t)).slice(0, 30);
  });

  constructor() {
    this.start();
    this.search$.pipe(debounceTime(300)).subscribe(() => {
      this.pageIndex = 0;
      this.load();
    });
  }

  private start(): void {
    this.loading.set(true);
    this.api.meta().subscribe({
      next: (m) => {
        this.meta.set(m);
        this.campaign = m.campaigns[0] ?? '';
        this.load();
      },
      error: () => this.fail(),
    });
  }

  private fail(): void {
    this.loading.set(false);
    this.failed.set(true);
    this.rows.set([]);
    this.total.set(0);
  }

  changed(): void {
    this.search$.next();
  }

  pickCompany(name: string, input: HTMLInputElement): void {
    if (!this.companies().includes(name)) this.companies.update((l) => [...l, name]);
    input.value = '';
    this.companyInput.set('');
    this.changed();
  }

  removeCompany(name: string): void {
    this.companies.update((l) => l.filter((c) => c !== name));
    this.changed();
  }

  clearCompanies(): void {
    this.companies.set([]);
    this.companyInput.set('');
    this.changed();
  }

  pickSkill(name: string, input: HTMLInputElement): void {
    if (!this.skills().includes(name)) this.skills.update((l) => [...l, name]);
    input.value = '';
    this.skillInput.set('');
    this.changed();
  }

  removeSkill(name: string): void {
    this.skills.update((l) => l.filter((k) => k !== name));
    this.changed();
  }

  clearSkills(): void {
    this.skills.set([]);
    this.skillInput.set('');
    this.changed();
  }

  reset(): void {
    this.q = this.source = this.added = this.apply = '';
    this.cover = false;
    this.companies.set([]);
    this.companyInput.set('');
    this.skills.set([]);
    this.skillMode = 'all';
    this.skillInput.set('');
    this.campaign = this.meta()?.campaigns[0] ?? '';
    this.changed();
  }

  onPage(e: PageEvent): void {
    this.pageIndex = e.pageIndex;
    this.pageSize = e.pageSize;
    this.load();
  }

  onSort(s: Sort): void {
    this.sort = s.direction === 'desc' ? `-${s.active}` : s.active || 'company';
    this.load();
  }

  load(): void {
    this.failed.set(false);
    if (!this.meta()) return this.start();
    this.loading.set(true);
    this.request?.unsubscribe(); // une réponse en retard ne remplace pas la plus récente
    this.request = this.api
      .subjects({
        q: this.q, company: this.companies().join('|'), campaign: this.campaign, skill: this.skills().join('|'),
        skill_mode: this.skills().length > 1 ? this.skillMode : '', source: this.source,
        added: this.added, apply: this.apply, cover: this.cover || undefined, offset: this.pageIndex * this.pageSize, limit: this.pageSize, sort: this.sort,
      })
      .subscribe({
        next: (p) => {
          this.rows.set(p.items);
          this.total.set(p.total);
          this.loading.set(false);
        },
        error: () => this.fail(),
      });
  }

  applyIcon(mode?: string): string {
    return ({ email: 'mail', site: 'language', formulaire: 'assignment', offre: 'article' } as Record<string, string>)[mode ?? ''] ?? '';
  }

  applyLabel(mode?: string): string {
    return ({ email: 'Candidature par e-mail', site: "Candidature sur le site de l'entreprise",
              formulaire: 'Formulaire en ligne', offre: "Via la page de l'offre / sans contact" } as Record<string, string>)[mode ?? ''] ?? '';
  }

  open(row: SubjectLight): void {
    this.api.subject(row.id).subscribe((s) => {
      this.selected.set(s);
      // une seule colonne : le détail est sous le tableau, on y amène le lecteur
      afterNextRender(() => {
        const panel = this.host.querySelector('.detail');
        if (window.innerWidth <= 1100) panel?.scrollIntoView({ block: 'start' });
        else if (panel) panel.scrollTop = 0;
      }, { injector: this.injector });
    });
  }

  /** Ferme le détail et rend le focus à la ligne d'où il vient. */
  close(): void {
    const id = this.selected()?.id;
    this.selected.set(null);
    afterNextRender(() => this.host.querySelector<HTMLElement>(`tr[data-id="${id}"]`)?.focus(), { injector: this.injector });
  }

  /** Date lisible (« 10/12/2026 ») : ISO complet (ajout) ou AAAA-MM-JJ (publication). */
  readonly addedOn = addedOn;

  link(s: SubjectLight): string | null {
    const u = s.source_url || s.apply_contact;
    return u && /^https?:/.test(u) ? u : null;
  }
}
