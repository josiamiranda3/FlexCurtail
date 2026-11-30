import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

@Component({
  selector: 'fc-card',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section [class]="classes">
      @if (title) {
        <header class="fc-card__header">
          <div>
            <h2 class="fc-card__title">{{ title }}</h2>
            @if (subtitle) {
              <p class="fc-card__subtitle">{{ subtitle }}</p>
            }
          </div>
          <div class="fc-card__actions"><ng-content select="[slot=actions]" /></div>
        </header>
      }
      <div class="fc-card__body"><ng-content /></div>
    </section>
  `,
  styleUrl: './card.component.scss',
})
export class CardComponent {
  @Input() title = '';
  @Input() subtitle = '';
  @Input() interactive = false;
  @Input() synthetic = false;
  @Input() padding: 'none' | 'sm' | 'md' = 'md';

  get classes(): string {
    return [
      'fc-card',
      this.interactive ? 'fc-card--interactive' : '',
      this.synthetic ? 'fc-card--synthetic' : '',
      this.padding === 'none' ? 'fc-card--flush' : '',
      this.padding === 'sm' ? 'fc-card--compact' : '',
    ]
      .filter(Boolean)
      .join(' ');
  }
}
