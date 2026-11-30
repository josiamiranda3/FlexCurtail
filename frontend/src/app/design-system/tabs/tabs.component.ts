import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

export interface AbaItem {
  id: string;
  rotulo: string;
  contagem?: number;
}

/**
 * Tabs com navegação por teclado (setas), conforme padrão WAI-ARIA.
 * `role="tablist"` + `role="tab"` + `aria-selected`.
 */
@Component({
  selector: 'fc-tabs',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="fc-tabs" role="tablist" [attr.aria-label]="rotulo">
      @for (aba of abas; track aba.id; let i = $index) {
        <button
          type="button"
          role="tab"
          class="fc-tabs__tab"
          [class.is-active]="aba.id === ativa"
          [attr.aria-selected]="aba.id === ativa"
          [attr.tabindex]="aba.id === ativa ? 0 : -1"
          (click)="selecionar(aba)"
          (keydown.arrowright)="mover(i, 1, $event)"
          (keydown.arrowleft)="mover(i, -1, $event)"
        >
          {{ aba.rotulo }}
          @if (aba.contagem !== undefined) {
            <span class="fc-tabs__count fc-mono">{{ aba.contagem }}</span>
          }
        </button>
      }
    </div>
  `,
  styleUrl: './tabs.component.scss',
})
export class TabsComponent {
  @Input() abas: AbaItem[] = [];
  @Input() ativa = '';
  @Input() rotulo = 'Abas';
  /** Callback chamado ao trocar de aba. */
  @Input() aoTrocar?: (id: string) => void;

  selecionar(aba: AbaItem): void {
    this.ativa = aba.id;
    this.aoTrocar?.(aba.id);
  }

  mover(indice: number, passo: number, evento: Event): void {
    evento.preventDefault();
    const destino = (indice + passo + this.abas.length) % this.abas.length;
    const aba = this.abas[destino];
    this.selecionar(aba);
    const lista = (evento.target as HTMLElement)
      .closest('[role=tablist]')
      ?.querySelectorAll<HTMLElement>('[role=tab]');
    lista?.[destino]?.focus();
  }
}
