import {
  Component,
  Input,
  Output,
  EventEmitter,
  ChangeDetectionStrategy,
  ElementRef,
  ViewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subject, debounceTime, distinctUntilChanged } from 'rxjs';

/**
 * Busca com debounce.
 *
 * Debounce de 300 ms: digitar "CJU_PAULINO" gera 1 requisição, não 12. O
 * cancelamento da anterior é responsabilidade de quem assina (switchMap).
 */
@Component({
  selector: 'fc-search-bar',
  standalone: true,
  imports: [FormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="fc-search" role="search">
      <svg class="fc-search__icon" viewBox="0 0 20 20" aria-hidden="true">
        <circle cx="9" cy="9" r="6" fill="none" stroke="currentColor" stroke-width="1.8" />
        <path d="M13.5 13.5L17 17" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
      </svg>
      <input
        #campo
        type="search"
        class="fc-search__input"
        [placeholder]="placeholder"
        [value]="valor"
        [attr.aria-label]="rotuloAcessivel"
        (input)="aoDigitar($event)"
        (keydown.escape)="limpar()"
      />
      @if (valor) {
        <button type="button" class="fc-search__clear" aria-label="Limpar busca" (click)="limpar()">
          ✕
        </button>
      }
    </div>
  `,
  styleUrl: './search-bar.component.scss',
})
export class SearchBarComponent {
  @Input() placeholder = 'Buscar…';
  @Input() rotuloAcessivel = 'Buscar registros';
  @Input() valor = '';
  @Input() debounceMs = 300;
  @Output() buscou = new EventEmitter<string>();

  @ViewChild('campo') campo?: ElementRef<HTMLInputElement>;

  private readonly digitacao = new Subject<string>();

  constructor() {
    this.digitacao
      .pipe(debounceTime(this.debounceMs), distinctUntilChanged())
      .subscribe((termo) => this.buscou.emit(termo));
  }

  aoDigitar(evento: Event): void {
    this.valor = (evento.target as HTMLInputElement).value;
    this.digitacao.next(this.valor);
  }

  limpar(): void {
    this.valor = '';
    if (this.campo) this.campo.nativeElement.value = '';
    this.buscou.emit('');
  }
}
