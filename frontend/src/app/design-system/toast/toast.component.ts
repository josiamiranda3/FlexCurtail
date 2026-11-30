import { Component, inject, ChangeDetectionStrategy } from '@angular/core';
import { ToastService } from './toast.service';

/** Região de toasts. `aria-live="polite"` para não interromper o leitor. */
@Component({
  selector: 'fc-toast-region',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="fc-toasts" aria-live="polite" aria-atomic="false">
      @for (t of toasts(); track t.id) {
        <div class="fc-toast" [class]="'fc-toast fc-toast--' + t.tone" role="status">
          <span class="fc-toast__icon" aria-hidden="true">{{
            t.tone === 'success' ? '✓' : t.tone === 'danger' ? '✕' : t.tone === 'warning' ? '!' : 'i'
          }}</span>
          <div class="fc-toast__content">
            <p class="fc-toast__title">{{ t.titulo }}</p>
            @if (t.mensagem) {
              <p class="fc-toast__msg">{{ t.mensagem }}</p>
            }
          </div>
          <button
            type="button"
            class="fc-toast__close"
            aria-label="Fechar notificacao"
            (click)="servico.remover(t.id)"
          >
            ✕
          </button>
        </div>
      }
    </div>
  `,
  styleUrl: './toast.component.scss',
})
export class ToastRegionComponent {
  readonly servico = inject(ToastService);
  readonly toasts = this.servico.toasts;
}
