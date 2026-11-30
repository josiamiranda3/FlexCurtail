import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  inject,
  input,
  signal,
} from '@angular/core';

/**
 * Card com duas faces (flip).
 *
 * ## Por que existe como componente
 *
 * A segunda camada de informação só funciona quando o usuário sabe que ela
 * existe. Por isso a frente **sempre** carrega um affordance textual ("Ver
 * detalhe"), não apenas um ícone. E o verso é alcançável por teclado: o card é
 * um `<button>`, não uma `<div>` com `onclick`.
 *
 * ## Acessibilidade
 *
 * - `aria-expanded` reflete o estado real.
 * - O conteúdo do verso existe no DOM desde o início (não é criado no clique),
 *   então leitores de tela o alcançam.
 * - `prefers-reduced-motion`: sem rotação 3D — a face troca por opacidade.
 *
 * ## O que NÃO faz
 *
 * Não esconde informação essencial. O verso é complemento; a frente sozinha já
 * faz sentido. Se algum dia o verso for obrigatório, este componente não serve.
 */
@Component({
  selector: 'fc-flip-card',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <button
      type="button"
      class="flip"
      [class.flip--virado]="virado()"
      [attr.aria-expanded]="virado()"
      [attr.aria-label]="rotuloAcessivel()"
      (click)="alternar()"
    >
      <span class="flip__interno">
        <!-- FRENTE -->
        <span class="flip__face flip__face--frente">
          <span class="flip__rotulo">{{ rotulo() }}</span>
          <span class="flip__titulo">{{ titulo() }}</span>
          @if (resumo()) {
            <span class="flip__resumo">{{ resumo() }}</span>
          }
          <span class="flip__acao" aria-hidden="true">
            Ver detalhe
            <svg viewBox="0 0 12 12" width="10" height="10" fill="none"
                 stroke="currentColor" stroke-width="1.6" stroke-linecap="round">
              <path d="M6 2v8M2 6h8" />
            </svg>
          </span>
        </span>

        <!-- VERSO -->
        <span class="flip__face flip__face--verso">
          <span class="flip__rotulo">{{ rotulo() }}</span>
          <span class="flip__detalhe">{{ detalhe() }}</span>
          <span class="flip__acao flip__acao--voltar" aria-hidden="true">
            Voltar
            <svg viewBox="0 0 12 12" width="10" height="10" fill="none"
                 stroke="currentColor" stroke-width="1.6" stroke-linecap="round">
              <path d="M2 6h8" />
            </svg>
          </span>
        </span>
      </span>
    </button>
  `,
  styleUrl: './flip-card.component.scss',
})
export class FlipCardComponent implements OnInit, OnDestroy {
  private readonly el = inject(ElementRef<HTMLElement>);

  readonly rotulo = input<string>('');
  readonly titulo = input.required<string>();
  readonly resumo = input<string>('');
  readonly detalhe = input.required<string>();

  private readonly _virado = signal(false);
  private readonly _reduzido = signal(false);
  private observador?: IntersectionObserver;

  readonly virado = this._virado.asReadonly();

  readonly rotuloAcessivel = () =>
    `${this.titulo()}. ${this._virado() ? 'Detalhe aberto' : 'Ver detalhe'}`;

  ngOnInit(): void {
    this._reduzido.set(
      typeof window !== 'undefined' &&
        (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ??
          false),
    );

    if (typeof IntersectionObserver === 'undefined') return;

    // Entrada progressiva: o card sobe levemente ao entrar em viewport.
    this.observador = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting) {
          this.el.nativeElement.classList.add('flip--visivel');
          this.observador?.disconnect();
          this.observador = undefined;
        }
      },
      { threshold: 0.2 },
    );
    this.observador.observe(this.el.nativeElement);
  }

  ngOnDestroy(): void {
    this.observador?.disconnect();
    this.observador = undefined;
  }

  alternar(): void {
    this._virado.update((v) => !v);
  }
}
