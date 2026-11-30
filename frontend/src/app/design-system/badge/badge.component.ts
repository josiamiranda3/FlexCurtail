import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

export type BadgeTone =
  | 'success'
  | 'validada'
  | 'operacional'
  | 'warning'
  | 'danger'
  | 'info'
  | 'synthetic'
  | 'neutral';

/**
 * Badge de status.
 *
 * Regra de acessibilidade: o status NUNCA depende só de cor. Há sempre
 * ponto + rótulo textual; `synthetic` e `warning` usam borda tracejada como
 * reforço não cromático.
 */
@Component({
  selector: 'fc-badge',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <span [class]="classes">
          <span class="fc-badge__label">{{ label }}</span>
    </span>
  `,
  styleUrl: './badge.component.scss',
})
export class BadgeComponent {
  @Input({ required: true }) label = '';
  @Input() tone: BadgeTone = 'neutral';
  @Input() size: 'sm' | 'md' = 'sm';

  get classes(): string {
    const padrao =
      this.tone === 'success' ||
      this.tone === 'warning' ||
      this.tone === 'danger' ||
      this.tone === 'validada' ||
      this.tone === 'operacional'
        ? 'is-patterned'
        : '';
    return `fc-badge fc-badge--${this.tone} fc-badge--${this.size} ${padrao}`.trim();
  }
}
