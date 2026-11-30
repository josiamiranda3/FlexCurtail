import {
  Component,
  Input,
  Output,
  EventEmitter,
  ChangeDetectionStrategy,
  forwardRef,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { ControlValueAccessor, NG_VALUE_ACCESSOR, FormsModule } from '@angular/forms';

/** Campo de texto acessível, com label, hint e erro. */
@Component({
  selector: 'fc-input',
  standalone: true,
  imports: [CommonModule, FormsModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  providers: [
    {
      provide: NG_VALUE_ACCESSOR,
      useExisting: forwardRef(() => InputComponent),
      multi: true,
    },
  ],
  template: `
    <div class="fc-field" [class.has-error]="erro">
      @if (label) {
        <label class="fc-field__label" [attr.for]="id">{{ label }}</label>
      }
      <div class="fc-field__control">
        <input
          [id]="id"
          class="fc-input"
          [type]="type"
          [placeholder]="placeholder"
          [value]="valor"
          [disabled]="disabled"
          [attr.aria-invalid]="erro ? 'true' : null"
          [attr.aria-describedby]="descritoPor"
          [attr.inputmode]="inputmode || null"
          (input)="aoDigitar($event)"
          (blur)="aoSair()"
        />
      </div>
      @if (erro) {
        <p class="fc-field__error" [id]="id + '-erro'" role="alert">{{ erro }}</p>
      } @else if (hint) {
        <p class="fc-field__hint" [id]="id + '-dica'">{{ hint }}</p>
      }
    </div>
  `,
  styleUrl: './input.component.scss',
})
export class InputComponent implements ControlValueAccessor {
  @Input({ required: true }) id = '';
  @Input() label = '';
  @Input() hint = '';
  @Input() erro = '';
  @Input() placeholder = '';
  @Input() type: 'text' | 'email' | 'password' | 'number' | 'search' | 'datetime-local' | 'date' = 'text';
  @Input() inputmode = '';
  @Input() disabled = false;
  @Output() valorAlterado = new EventEmitter<string>();

  valor = '';

  private aoMudar: (v: string) => void = () => {};
  private aoTocar: () => void = () => {};

  get descritoPor(): string | null {
    if (this.erro) return `${this.id}-erro`;
    if (this.hint) return `${this.id}-dica`;
    return null;
  }

  writeValue(v: string | null): void {
    this.valor = v ?? '';
  }
  registerOnChange(fn: (v: string) => void): void {
    this.aoMudar = fn;
  }
  registerOnTouched(fn: () => void): void {
    this.aoTocar = fn;
  }
  setDisabledState(d: boolean): void {
    this.disabled = d;
  }

  aoDigitar(evento: Event): void {
    const alvo = evento.target as HTMLInputElement;
    this.valor = alvo.value;
    this.aoMudar(this.valor);
    this.valorAlterado.emit(this.valor);
  }

  aoSair(): void {
    this.aoTocar();
  }
}
