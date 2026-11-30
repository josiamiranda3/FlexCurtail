import {
  ChangeDetectionStrategy,
  Component,
  EventEmitter,
  Input,
  Output,
} from '@angular/core';
import { CommonModule } from '@angular/common';

export interface ColunaTabela<T = Record<string, unknown>> {
  chave: string;
  titulo: string;
  /** Alinhamento. Números sempre à direita. */
  alinhar?: 'left' | 'right' | 'center';
  /** Largura fixa opcional (ex.: '160px'). */
  largura?: string;
  /** Coluna numérica: aplica DM Mono + tabular-nums. */
  numerica?: boolean;
  ordenavel?: boolean;
  /** Fixa a coluna à esquerda (identificador). */
  fixa?: boolean;
}

export interface OrdenacaoTabela {
  coluna: string;
  direcao: 'asc' | 'desc';
}

/**
 * Data table reutilizável.
 *
 * Responsividade: abaixo de 768px a tabela NÃO usa scroll horizontal — vira
 * lista de cards com label/valor. Scroll horizontal em 10 colunas é inutilizável
 * no celular.
 */
@Component({
  selector: 'fc-data-table',
  standalone: true,
  imports: [CommonModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="fc-table-wrap">
      <table class="fc-table" [class.fc-table--clickable]="clicavel">
        <caption class="fc-visually-hidden">{{ caption }}</caption>
        <thead>
          <tr>
            @for (col of colunas; track col.chave) {
              <th
                scope="col"
                [style.width]="col.largura"
                [class.fc-table__cell--right]="col.alinhar === 'right' || col.numerica"
                [class.fc-table__cell--center]="col.alinhar === 'center'"
                [class.fc-table__cell--sticky]="col.fixa"
                [attr.aria-sort]="ariaSort(col)"
              >
                @if (col.ordenavel) {
                  <button type="button" class="fc-table__sort" (click)="ordenar(col)">
                    {{ col.titulo }}
                    <span class="fc-table__sort-icon" aria-hidden="true">{{
                      iconeOrdenacao(col)
                    }}</span>
                  </button>
                } @else {
                  {{ col.titulo }}
                }
              </th>
            }
          </tr>
        </thead>
        <tbody>
          @for (linha of linhas; track trackBy(linha)) {
            <tr
              [attr.tabindex]="clicavel ? 0 : null"
              [attr.role]="clicavel ? 'button' : null"
              (click)="aoClicar(linha)"
              (keydown.enter)="aoClicar(linha)"
              (keydown.space)="aoClicar(linha, $event)"
            >
              @for (col of colunas; track col.chave) {
                <td
                  [class.fc-table__cell--right]="col.alinhar === 'right' || col.numerica"
                  [class.fc-table__cell--center]="col.alinhar === 'center'"
                  [class.fc-table__cell--sticky]="col.fixa"
                  [class.fc-mono]="col.numerica"
                  [attr.data-label]="col.titulo"
                >
                  {{ valor(linha, col.chave) }}
                </td>
              }
            </tr>
          }
        </tbody>
      </table>
    </div>
  `,
  styleUrl: './data-table.component.scss',
})
export class DataTableComponent<T extends Record<string, unknown>> {
  @Input({ required: true }) colunas: ColunaTabela<T>[] = [];
  @Input({ required: true }) linhas: T[] = [];
  @Input() caption = 'Tabela de dados';
  @Input() chaveIdentificacao = 'id';
  @Input() ordenacao: OrdenacaoTabela | null = null;
  @Input() clicavel = false;

  /** Emitido quando o usuário clica num cabeçalho ordenável. */
  @Input() aoOrdenar?: (o: OrdenacaoTabela) => void;

  /** Emitido quando o usuário aciona uma linha (apenas se `clicavel`). */
  @Output() linhaClicada = new EventEmitter<T>();

  trackBy(linha: T): unknown {
    const valor = linha[this.chaveIdentificacao];
    return valor ?? JSON.stringify(linha);
  }

  valor(linha: T, chave: string): string {
    const bruto = linha[chave];
    if (bruto === null || bruto === undefined) {
      return '—';
    }
    return String(bruto);
  }

  ariaSort(col: ColunaTabela<T>): 'ascending' | 'descending' | 'none' | null {
    if (!col.ordenavel) return null;
    if (this.ordenacao?.coluna !== col.chave) return 'none';
    return this.ordenacao.direcao === 'asc' ? 'ascending' : 'descending';
  }

  iconeOrdenacao(col: ColunaTabela<T>): string {
    if (this.ordenacao?.coluna !== col.chave) return '↕';
    return this.ordenacao.direcao === 'asc' ? '↑' : '↓';
  }

  ordenar(col: ColunaTabela<T>): void {
    if (!col.ordenavel || !this.aoOrdenar) return;
    const mesmaColuna = this.ordenacao?.coluna === col.chave;
    const direcao = mesmaColuna && this.ordenacao?.direcao === 'asc' ? 'desc' : 'asc';
    this.aoOrdenar({ coluna: col.chave, direcao });
  }

  aoClicar(linha: T, evento?: Event): void {
    if (!this.clicavel) return;
    evento?.preventDefault();
    this.linhaClicada.emit(linha);
  }
}
