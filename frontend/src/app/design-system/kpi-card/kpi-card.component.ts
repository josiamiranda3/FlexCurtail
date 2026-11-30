import { Component, Input, ChangeDetectionStrategy } from '@angular/core';
import { BadgeComponent, BadgeTone } from '../badge/badge.component';

/**
 * KPI Card.
 *
 * Regra do produto: todo indicador exibe sua ORIGEM e PERÍODO. Um KPI sem
 * proveniência é proibido pela especificação.
 */
@Component({
  selector: 'fc-kpi-card',
  standalone: true,
  imports: [BadgeComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <article class="fc-kpi">
      <header class="fc-kpi__header">
        <span class="fc-kpi__label">{{ label }}</span>
        @if (badge) {
          <fc-badge [label]="badge" [tone]="badgeTone" />
        }
      </header>

      <p class="fc-kpi__value fc-mono">
        {{ value }}<span class="fc-kpi__unit">{{ unit }}</span>
      </p>

      @if (delta) {
        <p class="fc-kpi__delta" [class.is-negative]="deltaNegative">{{ delta }}</p>
      }

      <footer class="fc-kpi__source">
        <span class="fc-kpi__source-label">Fonte</span>
        <span class="fc-kpi__source-value">{{ source }}</span>
      </footer>
    </article>
  `,
  styleUrl: './kpi-card.component.scss',
})
export class KpiCardComponent {
  @Input({ required: true }) label = '';
  @Input({ required: true }) value = '';
  @Input() unit = '';
  @Input() delta = '';
  @Input() deltaNegative = false;
  @Input({ required: true }) source = '';
  @Input() badge = '';
  @Input() badgeTone: BadgeTone = 'neutral';
}
