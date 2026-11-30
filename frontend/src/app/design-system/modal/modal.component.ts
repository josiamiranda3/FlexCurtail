import {
  Component,
  Input,
  Output,
  EventEmitter,
  ChangeDetectionStrategy,
  HostListener,
  ElementRef,
  inject,
} from '@angular/core';
import { CommonModule } from '@angular/common';

/**
 * Modal / Drawer.
 *
 * Implementa o essencial de um diálogo acessível: `role="dialog"`,
 * `aria-modal`, foco inicial no painel, `Esc` fecha, e clique no backdrop fecha.
 * O foco é devolvido ao elemento anterior ao fechar.
 */
@Component({
  selector: 'fc-modal',
  standalone: true,
  imports: [CommonModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (aberto) {
      <div class="fc-modal-layer" [class.fc-modal-layer--drawer]="comoDrawer">
        <div
          class="fc-modal__backdrop"
          (click)="fechar()"
          aria-hidden="true"
        ></div>

        <div
          class="fc-modal"
          [class.fc-modal--drawer]="comoDrawer"
          [class.fc-modal--wide]="largo"
          role="dialog"
          aria-modal="true"
          [attr.aria-labelledby]="tituloId"
          tabindex="-1"
          #painel
        >
          <header class="fc-modal__header">
            <h2 class="fc-modal__title" [id]="tituloId">{{ titulo }}</h2>
            <button
              type="button"
              class="fc-modal__close"
              aria-label="Fechar"
              (click)="fechar()"
            >
              ✕
            </button>
          </header>

          <div class="fc-modal__body">
            <ng-content />
          </div>

          <footer class="fc-modal__footer">
            <ng-content select="[slot=footer]" />
          </footer>
        </div>
      </div>
    }
  `,
  styleUrl: './modal.component.scss',
})
export class ModalComponent {
  @Input() aberto = false;
  @Input() titulo = '';
  @Input() comoDrawer = false;
  @Input() largo = false;
  @Output() fechado = new EventEmitter<void>();

  private readonly host = inject(ElementRef<HTMLElement>);
  private focoAnterior: HTMLElement | null = null;

  readonly tituloId = `fc-modal-titulo-${Math.random().toString(36).slice(2, 9)}`;

  ngOnChanges(): void {
    if (this.aberto) {
      this.focoAnterior = document.activeElement as HTMLElement | null;
      document.body.style.overflow = 'hidden';
      setTimeout(() => {
        const painel = this.host.nativeElement.querySelector(
          '.fc-modal',
        ) as HTMLElement | null;
        painel?.focus();
      });
    } else {
      document.body.style.overflow = '';
      this.focoAnterior?.focus();
    }
  }

  ngOnDestroy(): void {
    document.body.style.overflow = '';
  }

  @HostListener('document:keydown.escape')
  aoEsc(): void {
    if (this.aberto) this.fechar();
  }

  fechar(): void {
    this.fechado.emit();
  }
}
