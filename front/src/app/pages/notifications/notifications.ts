import { DatePipe, PercentPipe } from '@angular/common';
import { Component, OnDestroy, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ApplyPanel } from '../../apply-panel';
import { NotificationsService } from '../../notifications.service';
import { StatusPicker } from '../../status-picker';
import { CvHeader } from '../../cv-header';

@Component({
  selector: 'app-notifications',
  imports: [
    CvHeader, DatePipe, PercentPipe, MatButtonModule, MatIconModule, MatProgressBarModule, MatTooltipModule, ApplyPanel, StatusPicker],
  templateUrl: './notifications.html',
  styleUrl: './notifications.css',
})
export class NotificationsPage implements OnDestroy {
  readonly notif = inject(NotificationsService);
  /** Date de dernière visite au moment d'ouvrir la page (pour garder les « Nouveau » visibles). */
  readonly seenAtOpen = this.notif.lastSeen();

  /** Ligne dont le panneau « Postuler » est ouvert (un seul à la fois, chargé à la demande). */
  private readonly applying = signal('');

  constructor() {
    // lu dès l'affichage ; les lots arrivés depuis la dernière visite restent marqués « Nouveau »
    this.notif.refresh(() => this.notif.markSeen());
  }

  ngOnDestroy(): void {
    this.notif.markSeen();
  }

  isApplying(batch: string, profile: string, id: string): boolean {
    return this.applying() === `${batch}|${profile}|${id}`;
  }

  toggleApply(batch: string, profile: string, id: string): void {
    this.applying.set(this.isApplying(batch, profile, id) ? '' : `${batch}|${profile}|${id}`);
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
