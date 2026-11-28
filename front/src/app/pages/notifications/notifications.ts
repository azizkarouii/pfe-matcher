import { DatePipe, PercentPipe } from '@angular/common';
import { Component, OnDestroy, inject } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';

import { NotificationsService } from '../../notifications.service';

@Component({
  selector: 'app-notifications',
  imports: [DatePipe, PercentPipe, MatButtonModule, MatIconModule, MatTooltipModule],
  templateUrl: './notifications.html',
  styleUrl: './notifications.css',
})
export class NotificationsPage implements OnDestroy {
  readonly notif = inject(NotificationsService);
  /** Date de dernière visite au moment d'ouvrir la page (pour garder les « Nouveau » visibles). */
  readonly seenAtOpen = this.notif.lastSeen();

  constructor() {
    // lu dès l'affichage ; les lots arrivés depuis la dernière visite restent marqués « Nouveau »
    this.notif.refresh(() => this.notif.markSeen());
  }

  ngOnDestroy(): void {
    this.notif.markSeen();
  }

  isNew(ts: string): boolean {
    return ts > this.seenAtOpen;
  }

  label(p: string): string {
    return p.replace('cv_fr ', '');
  }

  link(url: string, contact: string): string | null {
    const u = url || contact;
    return u && /^https?:/.test(u) ? u : null;
  }
}
