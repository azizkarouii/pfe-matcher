import { Component, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';

/** En-tête de page dessiné comme celui d'un CV : vignette « photo », nom, accroche et trombone.
 * La vague blanche laisse voir le décor à droite, avec une toque de diplômé et un CV reliés en pointillé. */
@Component({
  selector: 'app-cv-header',
  imports: [MatIconModule],
  template: `
    <header class="panel">
      <div class="photo" aria-hidden="true"><mat-icon>{{ icon() }}</mat-icon></div>
      <div class="who">
        <h1>{{ heading() }}</h1>
        <p>{{ sub() }}</p>
      </div>
      <svg class="art" viewBox="0 0 230 124" aria-hidden="true">
        <path class="link" d="M66 96C104 122 138 112 158 82" />
        <circle class="dot" cx="66" cy="96" r="3.5" /><circle class="dot" cx="158" cy="82" r="3.5" />
        <g transform="translate(42 62) rotate(-11)">
          <path class="paper" d="M-23 -32H12L24 -20V32H-23Z" />
          <path class="flap" d="M12 -32V-20H24Z" />
          <circle class="ink" cx="-11" cy="-18" r="6" />
          <path class="ink" d="M-20 -3C-20 -11 -2 -11 -2 -3Z" />
          <path class="lines" d="M4 -10H16M-15 6H16M-15 14H16M-15 22H6" />
        </g>
        <g transform="translate(166 42) rotate(7)">
          <path class="cap-base" d="M-29 8V27C-29 40 29 40 29 27V8L0 21Z" />
          <path class="cap" d="M0 -23L56 0L0 23L-56 0Z" />
          <path class="lines" d="M0 0L43 8V30" />
          <path class="cap" d="M39 29H47L49 45H37Z" />
        </g>
      </svg>
      <div class="actions"><ng-content /></div>
    </header>
  `,
  styles: `
    :host { display: block; margin-bottom: 20px; }
    header { display: flex; align-items: center; gap: 18px; padding: 16px 44px 16px 24px; border: 0; border-bottom: 4px solid var(--accent);
      position: relative; min-height: 72px; background: url('/decor/header.svg') 0 0 / 100% 100% no-repeat; }
    .art { flex: none; width: 200px; height: 108px; margin: -14px 0 -12px; }
    .cap { fill: #8f4a69; } .cap-base { fill: #a9668a; }
    .paper { fill: #fff; stroke: #8f4a69; stroke-width: 2.5; stroke-linejoin: round; } .flap { fill: #e2aec2; stroke: #8f4a69; stroke-width: 2; stroke-linejoin: round; }
    .ink { fill: #a9668a; } .dot { fill: #8f4a69; }
    .lines { fill: none; stroke: #8f4a69; stroke-width: 2.5; stroke-linecap: round; stroke-linejoin: round; }
    .link { fill: none; stroke: #8f4a69; stroke-width: 1.8; stroke-dasharray: 2 6; stroke-linecap: round; }
    header::before { content: ''; position: absolute; top: -13px; left: 31px; width: 18px; height: 46px; pointer-events: none;
      background: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 20 52' fill='none' stroke='%238b7a82' stroke-width='2.2' stroke-linecap='round'%3E%3Cpath d='M5 15v25a5 5 0 0 0 10 0V9a7 7 0 0 0-13 0v32a8 8 0 0 0 16 0V17'/%3E%3C/svg%3E") center / contain no-repeat; }
    .photo { flex: none; width: 64px; height: 72px; display: grid; place-items: center; background: var(--accent-soft);
      color: var(--accent); border-radius: 4px; }
    .photo mat-icon { width: 32px; height: 32px; font-size: 32px; }
    .who { flex: 1; min-width: 0; }
    h1 { margin: 0; font: 700 clamp(26px, 2.6vw, 36px) / 1.05 var(--display); letter-spacing: -0.01em; text-wrap: balance; }
    p { margin: 6px 0 0; max-width: 86ch; font-size: 16px; line-height: 1.45; color: var(--muted); }
    .actions { display: flex; gap: 8px; flex-wrap: wrap; }
    .actions:empty { display: none; }
    :host ::ng-deep .actions .mat-mdc-outlined-button { background: var(--surface); }
    @media (max-width: 1100px) { header { background: var(--sheet); } .art { display: none; } }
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
