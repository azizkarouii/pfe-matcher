import { Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** En-tête de page dessiné comme celui d'un CV : vignette « photo », nom, accroche, trombone et coin plié. */
@Component({
  selector: 'app-cv-header',
  imports: [MatIconModule],
  template: `
    <header class="panel fold">
      <div class="photo" aria-hidden="true"><mat-icon>{{ icon() }}</mat-icon></div>
      <div class="who">
        <h1>{{ heading() }}</h1>
        <p>{{ sub() }}</p>
      </div>
      <div class="actions"><ng-content /></div>
    </header>
  `,
  styles: `
    :host { display: block; margin-bottom: 20px; }
    header { display: flex; align-items: center; gap: 18px; padding: 16px 44px 16px 24px; border-bottom: 4px solid var(--accent); }
    header::before { content: ''; position: absolute; top: -13px; left: 31px; width: 18px; height: 46px; pointer-events: none;
      background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 52' fill='none' stroke='%238b7a82' stroke-width='2.2' stroke-linecap='round'%3E%3Cpath d='M5 15v25a5 5 0 0 0 10 0V9a7 7 0 0 0-13 0v32a8 8 0 0 0 16 0V17'/%3E%3C/svg%3E") center / contain no-repeat; }
    .photo { flex: none; width: 64px; height: 72px; display: grid; place-items: center; background: var(--accent-soft);
      color: var(--accent); border-radius: 4px; }
    .photo mat-icon { width: 32px; height: 32px; font-size: 32px; }
    .who { flex: 1; min-width: 0; }
    h1 { margin: 0; font: 700 clamp(26px, 2.6vw, 36px) / 1.05 var(--display); letter-spacing: -0.01em; text-wrap: balance; }
    p { margin: 6px 0 0; max-width: 100ch; font-size: 16px; line-height: 1.45; color: var(--muted); }
    .actions { display: flex; gap: 8px; flex-wrap: wrap; }
    .actions:empty { display: none; }
    @media (max-width: 700px) {
      header { flex-wrap: wrap; gap: 14px; padding: 18px 30px 18px 18px; }
      header::before { left: 24px; }
      .photo { width: 52px; height: 60px; }
      .photo mat-icon { width: 28px; height: 28px; font-size: 28px; }
      .who { flex: 1 1 200px; }
    }
  `,
})
export class CvHeader {
  readonly icon = input.required<string>();
  readonly heading = input.required<string>();
  readonly sub = input.required<string>();
}
