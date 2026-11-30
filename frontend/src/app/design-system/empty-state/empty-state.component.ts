import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

export type EmptyVariant =
  | 'no-data'
  | 'no-results'
  | 'not-configured'
  | 'insufficient-data'
  | 'error';

/**
 * Estado vazio / de erro.
 *
 * Distinção obrigatória entre `no-data` (nada ingerido) e `no-results`
 * (filtros sem correspondência) — confundir os dois é o erro mais comum.
 */
@Component({
  selector: 'fc-empty-state',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="fc-empty" role="status">
      <svg class="fc-empty__icon" viewBox="0 0 48 48" aria-hidden="true">
        @switch (variant) {
          @case ('error') {
            <circle cx="24" cy="24" r="18" fill="none" stroke="currentColor" stroke-width="2" />
            <path d="M24 15v11M24 31v2" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" />
          }
          @case ('no-results') {
            <circle cx="21" cy="21" r="12" fill="none" stroke="currentColor" stroke-width="2" />
            <path d="M30 30l9 9" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" />
          }
          @case ('insufficient-data') {
            <circle cx="24" cy="24" r="18" fill="none" stroke="currentColor" stroke-width="2" />
            <path d="M24 22v11" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" />
            <circle cx="24" cy="15" r="2" fill="currentColor" />
          }
          @default {
            <rect x="8" y="12" width="32" height="26" rx="3" fill="none" stroke="currentColor" stroke-width="2" />
            <path d="M8 22h32M18 12v26" stroke="currentColor" stroke-width="2" />
          }
        }
      </svg>

      <h3 class="fc-empty__title">{{ title }}</h3>
      @if (description) {
        <p class="fc-empty__description">{{ description }}</p>
      }
      <div class="fc-empty__action"><ng-content /></div>
    </div>
  `,
  styleUrl: './empty-state.component.scss',
})
export class EmptyStateComponent {
  @Input() variant: EmptyVariant = 'no-data';
  @Input({ required: true }) title = '';
  @Input() description = '';
}
