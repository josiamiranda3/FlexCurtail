import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

/** Skeleton de carregamento. Nunca inventa percentual de progresso. */
@Component({
  selector: 'fc-skeleton',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @switch (tipo) {
      @case ('table') {
        <div class="fc-skel" role="status" [attr.aria-label]="rotulo">
          @for (_ of linhasArray; track $index) {
            <div class="fc-skel__row">
              <span class="fc-skel__block" style="width: 18%"></span>
              <span class="fc-skel__block" style="width: 32%"></span>
              <span class="fc-skel__block" style="width: 12%"></span>
              <span class="fc-skel__block" style="width: 16%"></span>
            </div>
          }
        </div>
      }
      @case ('kpi') {
        <div class="fc-skel fc-skel--kpi" role="status" [attr.aria-label]="rotulo">
          <span class="fc-skel__block" style="width: 40%; height: 10px"></span>
          <span class="fc-skel__block" style="width: 65%; height: 26px"></span>
          <span class="fc-skel__block" style="width: 55%; height: 10px"></span>
        </div>
      }
      @default {
        <span
          class="fc-skel__block fc-skel__block--line"
          role="status"
          [attr.aria-label]="rotulo"
        ></span>
      }
    }
  `,
  styleUrl: './skeleton.component.scss',
})
export class SkeletonComponent {
  @Input() tipo: 'line' | 'table' | 'kpi' = 'line';
  @Input() linhas = 5;
  @Input() rotulo = 'Carregando';

  get linhasArray(): number[] {
    return Array.from({ length: this.linhas }, (_, i) => i);
  }
}
