import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

export type AlertTone = 'info' | 'success' | 'warning' | 'danger';

/** Faixa de alerta inline. `role="alert"` só em `danger` para não interromper. */
@Component({
  selector: 'fc-alert',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div
      class="fc-alert"
      [class]="'fc-alert fc-alert--' + tone"
      [attr.role]="tone === 'danger' ? 'alert' : 'status'"
    >
      <span class="fc-alert__icon" aria-hidden="true">{{ icone }}</span>
      <div class="fc-alert__content">
        @if (titulo) {
          <p class="fc-alert__title">{{ titulo }}</p>
        }
        <div class="fc-alert__body"><ng-content /></div>
      </div>
    </div>
  `,
  styleUrl: './alert.component.scss',
})
export class AlertComponent {
  @Input() tone: AlertTone = 'info';
  @Input() titulo = '';

  get icone(): string {
    return { info: 'i', success: '✓', warning: '!', danger: '✕' }[this.tone];
  }
}
