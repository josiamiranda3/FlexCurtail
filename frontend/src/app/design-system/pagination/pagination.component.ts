import {
  Component,
  Input,
  Output,
  EventEmitter,
  ChangeDetectionStrategy,
} from '@angular/core';

/** Controles de paginação. Informa posição e total, não só setas. */
@Component({
  selector: 'fc-pagination',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <nav class="fc-pag" aria-label="Paginacao">
      <p class="fc-pag__info">
        @if (total === 0) {
          Nenhum registro
        } @else {
          <span class="fc-mono">{{ inicio }}–{{ fim }}</span> de
          <span class="fc-mono">{{ total }}</span>
        }
      </p>

      <div class="fc-pag__controls">
        <button
          type="button"
          class="fc-pag__btn"
          [disabled]="page <= 1 || carregando"
          aria-label="Pagina anterior"
          (click)="ir(page - 1)"
        >
          ←
        </button>
        <span class="fc-pag__atual fc-mono">{{ page }} / {{ totalPages || 1 }}</span>
        <button
          type="button"
          class="fc-pag__btn"
          [disabled]="!hasNext || carregando"
          aria-label="Proxima pagina"
          (click)="ir(page + 1)"
        >
          →
        </button>
      </div>
    </nav>
  `,
  styleUrl: './pagination.component.scss',
})
export class PaginationComponent {
  @Input() page = 1;
  @Input() pageSize = 25;
  @Input() total = 0;
  @Input() totalPages = 1;
  @Input() hasNext = false;
  @Input() carregando = false;
  @Output() mudouPagina = new EventEmitter<number>();

  get inicio(): number {
    return this.total === 0 ? 0 : (this.page - 1) * this.pageSize + 1;
  }

  get fim(): number {
    return Math.min(this.page * this.pageSize, this.total);
  }

  ir(nova: number): void {
    if (nova < 1 || nova > Math.max(this.totalPages, 1)) return;
    this.mudouPagina.emit(nova);
  }
}
