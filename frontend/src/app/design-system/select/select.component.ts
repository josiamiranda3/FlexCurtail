import {
  Component,
  Input,
  Output,
  EventEmitter,
  ChangeDetectionStrategy,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';

export interface OpcaoSelect {
  valor: string;
  rotulo: string;
}

/** Select nativo — acessível por teclado e leitor de tela sem trabalho extra. */
@Component({
  selector: 'fc-select',
  standalone: true,
  imports: [CommonModule, FormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="fc-field">
      @if (label) {
        <label class="fc-field__label" [attr.for]="id">{{ label }}</label>
      }
      <select
        [id]="id"
        class="fc-select"
        [value]="valor"
        [disabled]="disabled"
        (change)="aoMudar($event)"
      >
        @if (placeholder) {
          <option value="">{{ placeholder }}</option>
        }
        @for (o of opcoes; track o.valor) {
          <option [value]="o.valor">{{ o.rotulo }}</option>
        }
      </select>
    </div>
  `,
  styleUrl: './select.component.scss',
})
export class SelectComponent {
  @Input({ required: true }) id = '';
  @Input() label = '';
  @Input() placeholder = '';
  @Input() opcoes: OpcaoSelect[] = [];
  @Input() disabled = false;
  @Input() valor = '';
  @Output() valorAlterado = new EventEmitter<string>();

  aoMudar(evento: Event): void {
    const alvo = evento.target as HTMLSelectElement;
    this.valor = alvo.value;
    this.valorAlterado.emit(this.valor);
  }
}
