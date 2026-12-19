import { Component, computed, effect, inject, input, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatMenuModule } from '@angular/material/menu';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSnackBar, MatSnackBarModule } from '@angular/material/snack-bar';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ApiService, ApplyInfo, MailDraft } from './api.service';
import { ApplicationsService, frDate } from './applications.service';

/**
 * « Postuler » : mode de candidature d'un sujet (site, formulaire, e-mail) et, pour l'e-mail,
 * brouillon complet (destinataire, objet, corps) rédigé par un LLM. Rien n'est envoyé
 * automatiquement : le brouillon est modifiable puis ouvert dans Gmail ou la messagerie.
 */
@Component({
  selector: 'app-apply-panel',
  imports: [FormsModule, MatButtonModule, MatButtonToggleModule, MatFormFieldModule, MatIconModule, MatInputModule, MatMenuModule,
            MatProgressBarModule, MatSnackBarModule, MatTooltipModule],
  template: `
    @if (info(); as i) {
      <div class="apply">
        <div class="apply-head">
          <mat-icon>{{ icons[i.mode] }}</mat-icon>
          <span>{{ i.label }}</span>
        </div>
        <div class="apply-actions">
          @if (i.mode !== 'email' && i.url) {
            <a mat-flat-button [href]="i.url" target="_blank" rel="noopener">
              <mat-icon>open_in_new</mat-icon>
              {{ i.mode === 'formulaire' ? 'Ouvrir le formulaire' : i.mode === 'site' ? 'Postuler sur le site' : "Voir l'offre" }}
            </a>
          }
          @if (i.email) {
            @if (i.mode === 'email') {
              <button mat-flat-button (click)="generate()" [disabled]="busy()">
                <mat-icon>auto_awesome</mat-icon> {{ mailLabel() }}
              </button>
            } @else {
              <button mat-stroked-button (click)="generate()" [disabled]="busy()" matTooltip="Un e-mail est aussi cité dans l'offre">
                <mat-icon>auto_awesome</mat-icon> {{ mailLabel() }}
              </button>
            }
            <button mat-icon-button [matMenuTriggerFor]="prov" matTooltip="Choisir le modèle" [disabled]="busy()">
              <mat-icon>tune</mat-icon>
            </button>
            <mat-menu #prov="matMenu">
              <button mat-menu-item (click)="generate('gemini')"><mat-icon>cloud</mat-icon> Gemini (API)</button>
              <button mat-menu-item (click)="generate('ollama')"><mat-icon>computer</mat-icon> Modèle local (Ollama)</button>
            </mat-menu>
            <mat-button-toggle-group [value]="lang()" (change)="lang.set($event.value)" hideSingleSelectionIndicator
                                     class="lang" aria-label="Langue du mail et du CV"
                                     matTooltip="Langue du mail et du CV (par défaut : celle de l'offre)">
              <mat-button-toggle value="fr">FR</mat-button-toggle>
              <mat-button-toggle value="en">EN</mat-button-toggle>
            </mat-button-toggle-group>
          }
        </div>
        @if (followUp()) {
          <p class="hint">Le mail généré est une <strong>relance</strong> de la candidature déjà envoyée.</p>
        } @else if (i.cover_letter) {
          <p class="cover"><mat-icon inline>history_edu</mat-icon> Cette offre demande aussi une <strong>lettre de motivation</strong> en plus du CV.</p>
        }
        @if (i.email && !i.llm_configured && i.provider === 'gemini') {
          <p class="hint">Clé Gemini absente (GEMINI_API_KEY dans .env) : le modèle local Ollama sera utilisé.</p>
        }
        @if (i.email && !cvFile()) {
          <p class="hint">Mail et CV {{ lang() === 'en' ? 'en anglais' : 'en français' }} (CV du profil).</p>
        }
        @if (busy()) { <mat-progress-bar mode="indeterminate" /> }
        @if (error()) { <p class="error"><mat-icon inline>error</mat-icon> {{ error() }}</p> }

        @if (draft(); as d) {
          <div class="draft">
            @if (d.unsupported.length) {
              <div class="error">
                <mat-icon inline>warning</mat-icon> À vérifier : le mail semble vous attribuer des compétences absentes de votre CV.
                <ul>
                  @for (u of d.unsupported; track u.skill) { <li><strong>{{ u.skill }}</strong> : « {{ u.sentence }} »</li> }
                </ul>
              </div>
            }
            <mat-form-field appearance="outline" subscriptSizing="dynamic">
              <mat-label>Destinataire</mat-label>
              <input matInput [(ngModel)]="d.to" [attr.list]="'to-' + subjectId()" />
              <datalist [id]="'to-' + subjectId()">
                @for (e of i.emails; track e) { <option [value]="e"></option> }
              </datalist>
            </mat-form-field>
            <mat-form-field appearance="outline" subscriptSizing="dynamic">
              <mat-label>Objet</mat-label>
              <input matInput [(ngModel)]="d.subject" />
            </mat-form-field>
            <mat-form-field appearance="outline" subscriptSizing="dynamic">
              <mat-label>Corps du mail</mat-label>
              <textarea matInput [(ngModel)]="d.body" rows="12"></textarea>
            </mat-form-field>
            <div class="apply-actions">
              <button type="button" class="cv" (click)="downloadCv(d)" matTooltip="Télécharger ce CV">
                <mat-icon inline>attach_file</mat-icon> {{ d.cv_name }}
              </button>
            </div>
            <div class="apply-actions">
              <mat-form-field appearance="outline" subscriptSizing="dynamic" class="account"
                              matTooltip="N° du compte Gmail connecté (0 = premier, 2 = troisième, comme /mail/u/2) ou son adresse">
                <mat-label>Compte Gmail</mat-label>
                <input matInput [ngModel]="account()" (ngModelChange)="setAccount($event)" placeholder="0, 1, 2… ou adresse" />
              </mat-form-field>
              <a mat-flat-button [href]="gmail(d)" target="_blank" rel="noopener"><mat-icon>mail</mat-icon> Ouvrir dans Gmail</a>
              <a mat-stroked-button [href]="mailto(d)"><mat-icon>forward_to_inbox</mat-icon> Messagerie</a>
              <button mat-stroked-button (click)="copy(d)"><mat-icon>content_copy</mat-icon> Copier</button>
              @if (!sent()) {
                <button mat-stroked-button (click)="markSent()" matTooltip="Ajouter à mes candidatures, relance prévue dans 10 jours">
                  <mat-icon>task_alt</mat-icon> Marquer comme envoyée
                </button>
              }
            </div>
            <p class="hint">
              Rédigé par {{ d.model }} ({{ d.provider === 'gemini' ? 'API Gemini' : 'local' }})@if (d.fallback_reason) { — repli : {{ d.fallback_reason }} }.
              Relisez avant d'envoyer.
              Pensez à joindre le CV ci-dessus.
              @if (d.cover_letter) { Ajoutez aussi votre lettre de motivation. }
            </p>
          </div>
        }
      </div>
    } @else if (error()) {
      <p class="error"><mat-icon inline>error</mat-icon> {{ error() }}</p>
    }
  `,
  styles: `
    .apply { border: 1px solid var(--mat-sys-outline-variant, #ddd); border-radius: 6px; padding: 14px 16px; margin: 4px 0 12px; }
    .apply-head { display: flex; align-items: center; gap: 8px; font-weight: 500; margin-bottom: 8px; }
    .apply-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
    .hint { font-size: 13px; color: var(--muted); margin: 8px 0 0; }
    .error { color: var(--mat-sys-error, #b3261e); font-size: 13px; margin: 8px 0 0; }
    .draft { display: flex; flex-direction: column; gap: 10px; margin-top: 12px; }
    textarea { font-family: inherit; line-height: 1.45; }
    .account { width: 170px; }
    .error ul { margin: 4px 0 0; padding-left: 20px; }
    .lang { height: 36px; align-items: center; }
    .cv { display: inline-flex; align-items: center; gap: 4px; padding: 4px 10px; border: 1px solid var(--mat-sys-outline-variant, #ddd);
          border-radius: 999px; background: none; font: inherit; font-size: 13px; cursor: pointer; overflow-wrap: anywhere; text-align: left; }
    .cover { font-size: 13px; margin: 8px 0 0; color: var(--mat-sys-tertiary, #7d5260); }
  `,
})
export class ApplyPanel {
  private api = inject(ApiService);
  private snack = inject(MatSnackBar);
  private apps = inject(ApplicationsService);

  readonly subjectId = input.required<string>();
  readonly cvFile = input<File | null>(null);
  /** Candidature déjà envoyée : le mail généré est une relance. */
  readonly followUp = computed(() => this.sent());

  readonly info = signal<ApplyInfo | null>(null);
  readonly draft = signal<MailDraft | null>(null);
  readonly busy = signal(false);
  /** Langue du mail et du CV : celle de l'offre, modifiable. */
  readonly lang = signal<'fr' | 'en'>('fr');
  readonly error = signal('');
  readonly icons: Record<string, string> = { formulaire: 'assignment', site: 'language', email: 'mail', offre: 'article' };

  constructor() {
    effect((onCleanup) => {
      const id = this.subjectId();
      this.info.set(null);
      this.draft.set(null);
      this.error.set('');
      const sub = this.api.applyInfo(id).subscribe({
        next: (i) => { this.lang.set(i.language); this.info.set(i); },
        error: (e) => this.error.set(e?.status === 404 ? "Ce sujet n'est plus dans la base." : 'Mode de candidature indisponible.'),
      });
      onCleanup(() => sub.unsubscribe());
    });
  }

  /** Déjà envoyée ou relancée (suivi des candidatures). */
  sent(): boolean {
    const s = this.apps.get(this.subjectId())?.status;
    return s === 'envoye' || s === 'relance';
  }

  markSent(): void {
    this.apps.save(this.subjectId(), { status: 'envoye' }).subscribe({
      next: (a) => this.snack.open(`Candidature suivie · relance prévue le ${frDate(a.follow_up)}`, undefined, { duration: 3000 }),
      error: (e) => this.snack.open(`Erreur : ${e?.error?.detail ?? e.message}`, 'OK', { duration: 5000 }),
    });
  }

  mailLabel(): string {
    const what = this.followUp() ? 'la relance' : 'le mail';
    return this.draft()?.follow_up === this.followUp() ? `Régénérer ${what}` : `Générer ${what}`;
  }

  generate(provider: '' | 'gemini' | 'ollama' = ''): void {
    this.busy.set(true);
    this.error.set('');
    this.api.generateMail(this.subjectId(), this.cvFile(), provider, this.lang(), this.followUp()).subscribe({
      next: (d) => { this.draft.set(d); this.busy.set(false); },
      error: (e) => { this.error.set(e?.error?.detail ?? 'Génération impossible'); this.busy.set(false); },
    });
  }

  downloadCv(d: MailDraft): void {
    const file = d.cv_profile ? null : this.cvFile();
    const url = file ? URL.createObjectURL(file) : this.api.profileCvUrl(d.language);
    const a = document.createElement('a');
    a.href = url;
    a.download = d.cv_name;
    a.click();
    if (file) URL.revokeObjectURL(url);
  }

  /** Compte Gmail utilisé pour la rédaction : n° de session (/mail/u/N) ou adresse (authuser). */
  readonly account = signal(ApplyPanel.loadAccount());

  private static loadAccount(): string {
    try { return localStorage.getItem('gmailAccount') ?? '0'; } catch { return '0'; }
  }

  setAccount(v: string): void {
    this.account.set(v.trim());
    try { localStorage.setItem('gmailAccount', v.trim()); } catch { /* stockage indisponible */ }
  }

  gmail(d: MailDraft): string {
    const p = new URLSearchParams({ view: 'cm', fs: '1', to: d.to, su: d.subject, body: d.body });
    const acc = this.account();
    if (acc.includes('@')) {
      p.set('authuser', acc);
      return `https://mail.google.com/mail/?${p.toString()}`;
    }
    return `https://mail.google.com/mail/u/${/^\d+$/.test(acc) ? acc : '0'}/?${p.toString()}`;
  }

  mailto(d: MailDraft): string {
    return `mailto:${encodeURIComponent(d.to)}?subject=${encodeURIComponent(d.subject)}&body=${encodeURIComponent(d.body)}`;
  }

  copy(d: MailDraft): void {
    navigator.clipboard.writeText(`À : ${d.to}\nObjet : ${d.subject}\n\n${d.body}`)
      .then(
        () => this.snack.open('Mail copié', undefined, { duration: 2000 }),
        () => this.snack.open('Copie impossible : sélectionnez le texte à la main', undefined, { duration: 3000 }),
      );
  }
}
