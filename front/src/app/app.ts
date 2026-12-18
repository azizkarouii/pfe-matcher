import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatTooltipModule } from '@angular/material/tooltip';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter, map, startWith } from 'rxjs';

import { ApiService, Meta } from './api.service';
import { ApplicationsService } from './applications.service';
import { NotificationsService } from './notifications.service';

@Component({
  selector: 'app-root',
  imports: [
    RouterOutlet, RouterLink, RouterLinkActive,
    MatToolbarModule, MatSidenavModule, MatListModule, MatIconModule, MatButtonModule, MatTooltipModule,
  ],
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class App {
  private api = inject(ApiService);
  readonly notif = inject(NotificationsService);
  readonly apps = inject(ApplicationsService);
  readonly isHandset = toSignal(
    inject(BreakpointObserver).observe('(max-width: 900px)').pipe(map((r) => r.matches)),
    { initialValue: false },
  );
  readonly meta = signal<Meta | null>(null);
  readonly apiDown = signal(false);

  readonly nav = [
    { path: '/recommandations', icon: 'auto_awesome', label: 'Recommandations', hint: 'Classer les sujets selon votre CV' },
    { path: '/catalogue', icon: 'view_list', label: 'Catalogue', hint: 'Parcourir et filtrer tous les sujets' },
    { path: '/notifications', icon: 'notifications', label: 'Notifications', hint: 'Nouveaux sujets pertinents pour vos CVs' },
    { path: '/candidatures', icon: 'checklist', label: 'Candidatures', hint: 'Suivi des candidatures et relances' },
    { path: '/sources', icon: 'travel_explore', label: 'Sources & collecte', hint: 'Sources surveillées et nouveautés' },
    { path: '/evaluation', icon: 'insights', label: 'Évaluation', hint: 'Comparaison des méthodes NLP' },
  ];

  private router = inject(Router);
  /** Libellé et description de la page affichée (barre du haut). */
  readonly current = toSignal(
    this.router.events.pipe(
      filter((e) => e instanceof NavigationEnd),
      startWith(null),
      map(() => this.nav.find((n) => this.router.url.startsWith(n.path)) ?? this.nav[0]),
    ),
    { initialValue: null },
  );

  constructor() {
    this.notif.refresh();
    this.apps.refresh();
    this.api.meta().subscribe({
      next: (m) => this.meta.set(m),
      error: () => this.apiDown.set(true),
    });
  }
}
