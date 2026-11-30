import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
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
  RouterOutlet,
} from '@angular/router';
import { ControleAudioComponent } from './shared/controle-audio.component';
import { TransicaoRotaComponent } from './shared/transicao-rota.component';

/**
 * Raiz da aplicação: barra de progresso de navegação + trilha de progresso de
 * leitura.
 *
 * ## Por que aqui, e não em cada página
 *
 * A sensação de "experiência única" depende de elementos que **persistem** entre
 * rotas. Se cada página montasse a própria barra, ela piscaria a cada transição.
 * No componente raiz, ela é contínua.
 *
 * ## O que faz
 *
 * **Barra de navegação** — aparece em `NavigationStart`, some em `NavigationEnd`.
 * Só aparece se a navegação demorar mais de 120 ms, para não piscar em rotas
 * instantâneas.
 *
 * **Progresso de leitura** — calculado por `scroll` passivo. Reflete a posição
 * real do documento, não uma animação artificial. Em rotas curtas que não
 * rolam, fica escondida (progresso 0 é ruído visual).
 *
 * ## O que NÃO faz
 *
 * Não intercepta a navegação, não bloqueia o `RouterOutlet`, não esconde a
 * página durante a transição. Histórico, voltar/avançar e âncoras continuam
 * funcionando nativamente.
 */
@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, ControleAudioComponent, TransicaoRotaComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <!-- Progresso de navegação entre rotas -->
    <div
      class="barra-nav"
      [class.barra-nav--ativa]="navegando()"
      role="progressbar"
      aria-label="Carregando página"
      [attr.aria-hidden]="navegando() ? null : 'true'"
    ></div>

    <!-- Progresso de leitura da página atual -->
    @if (leitura() > 0.02) {
      <div
        class="barra-leitura"
        role="progressbar"
        aria-label="Progresso de leitura"
        [attr.aria-valuenow]="percentualLeitura()"
        aria-valuemin="0"
        aria-valuemax="100"
      >
        <span
          class="barra-leitura__preenchimento"
          [style.transform]="'scaleX(' + leitura() + ')'"
        ></span>
      </div>
    }

    <fc-transicao-rota />

    <router-outlet />

    <!-- Controle de áudio: aparece só quando a cena ativa tem som. -->
    <fc-controle-audio />
  `,
  styles: [
    `
      :host {
        display: block;
        min-height: 100%;
      }

      .barra-nav {
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        height: 2px;
        z-index: 9999;
        background: linear-gradient(
          90deg,
          transparent,
          var(--fc-palette-teal-400, #1fd9c8)
        );
        transform: scaleX(0);
        transform-origin: left;
        opacity: 0;
        transition:
          transform 220ms ease,
          opacity 220ms ease;
        pointer-events: none;
      }

      .barra-nav--ativa {
        opacity: 1;
        transform: scaleX(0.72);
        transition: transform 2.4s cubic-bezier(0.1, 0.7, 0.2, 1), opacity 120ms;
      }

      .barra-leitura {
        position: fixed;
        top: 0;
        left: 0;
        right: 0;
        height: 2px;
        z-index: 9998;
        background: transparent;
        pointer-events: none;
      }

      .barra-leitura__preenchimento {
        display: block;
        height: 100%;
        background: var(--fc-palette-teal-400, #1fd9c8);
        transform-origin: left;
        will-change: transform;
        opacity: 0.85;
      }

      @media (prefers-reduced-motion: reduce) {
        .barra-nav,
        .barra-nav--ativa {
          transition: none;
        }
      }
    `,
  ],
})
export class App {
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  private readonly _navegando = signal(false);
  private readonly _leitura = signal(0);
  private temporizador?: ReturnType<typeof setTimeout>;
  private aoRolar?: () => void;

  readonly navegando = this._navegando.asReadonly();
  readonly leitura = this._leitura.asReadonly();

  constructor() {
    // --- navegação
    this.router.events.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((e) => {
      if (e instanceof NavigationStart) {
        // Só mostra se demorar: evita piscar em rotas instantâneas.
        clearTimeout(this.temporizador);
        this.temporizador = setTimeout(() => this._navegando.set(true), 120);
        return;
      }
      if (
        e instanceof NavigationEnd ||
        e instanceof NavigationCancel ||
        e instanceof NavigationError
      ) {
        clearTimeout(this.temporizador);
        this._navegando.set(false);
        // Recalcula ao trocar de rota (a página nova tem outra altura).
        if (e instanceof NavigationEnd) {
          setTimeout(() => this.medir(), 60);
        }
      }
    });

    // --- leitura
    if (typeof window !== 'undefined') {
      this.aoRolar = () => this.medir();
      window.addEventListener('scroll', this.aoRolar, { passive: true });
      window.addEventListener('resize', this.aoRolar, { passive: true });
      this.medir();
    }

    this.destroyRef.onDestroy(() => {
      clearTimeout(this.temporizador);
      if (this.aoRolar) {
        window.removeEventListener('scroll', this.aoRolar);
        window.removeEventListener('resize', this.aoRolar);
      }
    });
  }

  percentualLeitura(): number {
    return Math.round(this._leitura() * 100);
  }

  private medir(): void {
    const doc = document.documentElement;
    const total = doc.scrollHeight - doc.clientHeight;
    const p = total > 40 ? Math.min(1, Math.max(0, doc.scrollTop / total)) : 0;
    // Arredonda: evita re-render por variação sub-pixel.
    this._leitura.set(Math.round(p * 500) / 500);
  }
}
