import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  ViewChild,
  inject,
  signal,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  NavigationCancel,
  NavigationEnd,
  NavigationError,
  NavigationStart,
  Router,
} from '@angular/router';

/**
 * Transição entre rotas.
 *
 * ## Como funciona
 *
 * Ao iniciar uma navegação, uma cortina geométrica entra da direita em diagonal
 * — inspirada na geometria do produto (linhas de rede, cortes retos), não em
 * nenhuma referência literal. Ao concluir, a cortina recua revelando a página
 * nova, e o conteúdo principal entra com deslocamento vertical curto.
 *
 * ## Garantias
 *
 * **Não bloqueia a navegação.** O `RouterOutlet` troca normalmente; a cortina é
 * puramente decorativa e `pointer-events: none`. Se o JavaScript falhar, nada
 * aparece.
 *
 * **Não intercepta histórico.** Voltar/avançar, acesso direto por URL e
 * refresh passam pelo mesmo fluxo do Router — a cortina só reage a eventos.
 *
 * **Respeita reduced-motion.** Sem animação: a cortina nem é montada.
 *
 * **Limpa tudo.** Timers e listeners são cancelados na destruição.
 */
@Component({
  selector: 'fc-transicao-rota',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (!reduzido()) {
      <div
        #cortina
        class="cortina"
        [class.cortina--ativa]="ativa()"
        aria-hidden="true"
      >
        <!-- Faixas diagonais: geometria do produto, não um fade genérico. -->
        <span class="cortina__faixa cortina__faixa--1"></span>
        <span class="cortina__faixa cortina__faixa--2"></span>
        <span class="cortina__faixa cortina__faixa--3"></span>
      </div>
    }
  `,
  styles: [
    `
      :host {
        position: fixed;
        inset: 0;
        z-index: 9990;
        pointer-events: none;
      }

      .cortina {
        position: absolute;
        inset: 0;
        display: flex;
        /* Fora da tela à direita quando inativa. */
        transform: translateX(101%);
        transition: transform 420ms cubic-bezier(0.76, 0, 0.24, 1);
        will-change: transform;
      }

      .cortina--ativa {
        transform: translateX(0);
        transition: transform 360ms cubic-bezier(0.22, 1, 0.36, 1);
      }

      .cortina__faixa {
        flex: 1;
        height: 100%;
        background: #050a09;
        /* Corte diagonal entre as faixas. */
        transform: skewX(-7deg);
        margin: 0 -1px;
      }

      .cortina__faixa--1 {
        background: #050a09;
      }

      .cortina__faixa--2 {
        background: #071310;
        /* A faixa do meio carrega o acento — é o "fio" da transição. */
        box-shadow: inset 1px 0 0 rgba(31, 217, 200, 0.42);
      }

      .cortina__faixa--3 {
        background: #040808;
      }

      @media (prefers-reduced-motion: reduce) {
        .cortina {
          display: none;
        }
      }
    `,
  ],
})
export class TransicaoRotaComponent {
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  @ViewChild('cortina') private cortinaRef?: ElementRef<HTMLElement>;

  private readonly _ativa = signal(false);
  private readonly _reduzido = signal(false);

  readonly ativa = this._ativa.asReadonly();
  readonly reduzido = this._reduzido.asReadonly();

  private temporizadores: ReturnType<typeof setTimeout>[] = [];
  /** Incrementa a cada navegação; timers de geração antiga são ignorados. */
  private geracao = 0;

  constructor() {
    if (typeof window !== 'undefined') {
      this._reduzido.set(
        window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false,
      );
    }

    if (this._reduzido()) return;

    this.router.events.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((e) => {
      if (e instanceof NavigationStart) {
        // Nova navegação: invalida timers e a geração anterior.
        this.limpar();
        const geracao = ++this.geracao;

        // Só entra em cena se a navegação demorar — evita piscar em rotas
        // que resolvem no mesmo frame.
        this.temporizadores.push(
          setTimeout(() => {
            if (geracao === this.geracao) this._ativa.set(true);
          }, 90),
        );
        return;
      }

      if (
        e instanceof NavigationEnd ||
        e instanceof NavigationCancel ||
        e instanceof NavigationError
      ) {
        // Fecha SEMPRE, independentemente de a cortina ter aparecido.
        // Incondicional porque um timer atrasado pode tê-la aberto.
        this.geracao++;
        this.limpar();
        this._ativa.set(false);

        if (e instanceof NavigationEnd) {
          this.temporizadores.push(
            setTimeout(() => this.animarEntradaConteudo(), 60),
          );
        }
      }
    });

    this.destroyRef.onDestroy(() => this.limpar());
  }

  /** Entrada do conteúdo principal. Curta, sem esconder nada. */
  private animarEntradaConteudo(): void {
    const main = document.querySelector('main, .pagina, app-root > *');
    if (!(main instanceof HTMLElement)) return;

    main.animate(
      [
        { opacity: 0, transform: 'translateY(14px)' },
        { opacity: 1, transform: 'translateY(0)' },
      ],
      {
        duration: 520,
        easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
        fill: 'none',
      },
    );
  }

  private limpar(): void {
    for (const t of this.temporizadores) clearTimeout(t);
    this.temporizadores = [];
  }
}
