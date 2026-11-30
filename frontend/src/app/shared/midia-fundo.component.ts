import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  ViewChild,
  computed,
  input,
  signal,
} from '@angular/core';

/**
 * Player de mídia de fundo acessível.
 *
 * ## Decisões
 *
 * **Nunca deixa a seção vazia.** O poster é sempre renderizado como
 * `background-image` do container. Se o vídeo falhar, cair, não existir ou o
 * usuário pedir menos movimento, o poster permanece — e há um overlay de
 * gradiente que garante contraste do texto sobre ele.
 *
 * **Não reproduz sem consentimento implícito.** O vídeo entra como
 * `preload="none"` e só é carregado quando o componente entra em viewport
 * (`IntersectionObserver`). A exceção é `prioridade="alta"`, usada apenas no
 * hero.
 *
 * **Respeita `prefers-reduced-motion`.** Se o usuário pediu menos movimento, o
 * vídeo **não é montado** — fica só o poster. O controle de pausa some, porque
 * não há o que pausar.
 *
 * **Respeita economia de dados.** Com `navigator.connection.saveData`, o vídeo
 * também não é montado.
 *
 * **Controles acessíveis.** Botão de pausa/retomada com `aria-label` dinâmico e
 * `aria-pressed`. Nunca é apenas um ícone sem nome acessível.
 *
 * **Sem áudio.** `muted` + `playsinline` + `loop`. Mídia decorativa não tem som.
 */
@Component({
  selector: 'fc-midia-fundo',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div
      class="midia"
      [class.midia--carregada]="carregada()"
      [class.midia--erro]="erro()"
      [style.background-image]="'url(' + poster() + ')'"
      role="img"
      [attr.aria-label]="alt()"
    >
      @if (deveMontarVideo()) {
        <video
          #video
          class="midia__video"
          [attr.poster]="poster()"
          [attr.src]="src()"
          [muted]="true"
          playsinline
          loop
          preload="none"
          disablepictureinpicture
          (loadeddata)="aoCarregar()"
          (error)="aoFalhar()"
          (canplay)="aoCarregar()"
        ></video>
      }

      <div class="midia__veu" aria-hidden="true"></div>

      @if (deveMontarVideo() && !erro() && carregada()) {
        <button
          type="button"
          class="midia__controle"
          [attr.aria-label]="
            tocando() ? 'Pausar vídeo de fundo' : 'Reproduzir vídeo de fundo'
          "
          [attr.aria-pressed]="tocando()"
          (click)="alternar()"
        >
          <span class="midia__icone" aria-hidden="true">
            {{ tocando() ? '❚❚' : '▶' }}
          </span>
        </button>
      }
    </div>
  `,
  styles: [
    `
      :host {
        display: block;
        position: absolute;
        inset: 0;
        overflow: hidden;
      }

      .midia {
        position: absolute;
        inset: 0;
        background-size: cover;
        background-position: center;
        background-repeat: no-repeat;
        /* Cor de base: se nem o poster carregar, ainda há superfície. */
        background-color: #070d0b;
      }

      /*
       * O vídeo entra com fade só depois de ter dados. Antes disso o poster
       * está visível — não há "buraco" durante o carregamento.
       */
      .midia__video {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: cover;
        opacity: 0;
        transition: opacity 700ms ease;
      }

      .midia--carregada .midia__video {
        opacity: 1;
      }

      .midia--erro .midia__video {
        opacity: 0;
      }

      /* Véu de contraste: garante legibilidade do texto sobre qualquer frame. */
      .midia__veu {
        position: absolute;
        inset: 0;
        background:
          linear-gradient(
            to top,
            rgba(7, 13, 11, 0.96) 0%,
            rgba(7, 13, 11, 0.72) 38%,
            rgba(7, 13, 11, 0.35) 70%,
            rgba(7, 13, 11, 0.18) 100%
          ),
          linear-gradient(
            to right,
            rgba(7, 13, 11, 0.82) 0%,
            rgba(7, 13, 11, 0.42) 45%,
            rgba(7, 13, 11, 0) 78%
          );
      }

      .midia__controle {
        position: absolute;
        right: var(--fc-space-4, 1rem);
        bottom: var(--fc-space-4, 1rem);
        z-index: 2;
        display: grid;
        place-items: center;
        width: 2.25rem;
        height: 2.25rem;
        padding: 0;
        border: 1px solid rgba(255, 255, 255, 0.22);
        border-radius: 999px;
        background: rgba(7, 13, 11, 0.55);
        backdrop-filter: blur(8px);
        color: #e8f4ef;
        cursor: pointer;
        transition:
          background 160ms ease,
          border-color 160ms ease;
      }

      .midia__controle:hover {
        background: rgba(7, 13, 11, 0.78);
        border-color: rgba(255, 255, 255, 0.4);
      }

      .midia__controle:focus-visible {
        outline: 2px solid var(--fc-accent, #3ee0a0);
        outline-offset: 3px;
      }

      .midia__icone {
        font-size: 0.68rem;
        line-height: 1;
      }

      @media (prefers-reduced-motion: reduce) {
        .midia__video {
          transition: none;
        }
      }
    `,
  ],
})
export class MidiaFundoComponent implements OnInit, OnDestroy {
  readonly src = input.required<string>();
  readonly poster = input.required<string>();
  readonly alt = input.required<string>();
  /** `alta` só no hero: carrega sem esperar viewport. */
  readonly prioridade = input<'alta' | 'baixa'>('baixa');

  @ViewChild('video') private videoRef?: ElementRef<HTMLVideoElement>;

  private readonly _carregada = signal(false);
  private readonly _erro = signal(false);
  private readonly _tocando = signal(false);
  private readonly _visivel = signal(false);
  private readonly _movimentoReduzido = signal(false);
  private readonly _economiaDados = signal(false);

  private observador?: IntersectionObserver;
  private host?: HTMLElement;

  readonly carregada = computed(() => this._carregada());
  readonly erro = computed(() => this._erro());
  readonly tocando = computed(() => this._tocando());

  /**
   * Monta o `<video>`? Só quando faz sentido.
   *
   * Condições: prioridade alta OU já visível; sem erro; usuário não pediu
   * movimento reduzido; sem economia de dados.
   */
  readonly deveMontarVideo = computed(
    () =>
      (this.prioridade() === 'alta' || this._visivel()) &&
      !this._erro() &&
      !this._movimentoReduzido() &&
      !this._economiaDados(),
  );

  constructor(private readonly el: ElementRef<HTMLElement>) {}

  ngOnInit(): void {
    if (typeof window === 'undefined') return;

    // Preferências do usuário, lidas uma vez.
    const mq = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    this._movimentoReduzido.set(mq?.matches ?? false);

    const conexao = (
      navigator as Navigator & { connection?: { saveData?: boolean } }
    ).connection;
    this._economiaDados.set(conexao?.saveData ?? false);

    this.host = this.el.nativeElement;

    // Prioridade alta (hero) reproduz já; o resto espera entrar em viewport.
    if (this.prioridade() === 'alta') {
      this._visivel.set(true);
      queueMicrotask(() => this.reproduzir());
      return;
    }

    if (
      typeof IntersectionObserver === 'undefined' ||
      this._movimentoReduzido() ||
      this._economiaDados()
    ) {
      return;
    }

    this.observador = new IntersectionObserver(
      (entradas) => {
        for (const e of entradas) {
          if (e.isIntersecting) {
            this._visivel.set(true);
            // Espera o <video> ser montado pelo ciclo de detecção.
            queueMicrotask(() => this.reproduzir());
            this.observador?.disconnect();
            this.observador = undefined;
            break;
          }
        }
      },
      { rootMargin: '200px 0px' },
    );
    this.observador.observe(this.host);
  }

  ngOnDestroy(): void {
    this.observador?.disconnect();
    this.observador = undefined;
    const v = this.videoRef?.nativeElement;
    if (v) {
      try {
        v.pause();
        v.removeAttribute('src');
        v.load();
      } catch {
        /* ambiente sem mídia */
      }
    }
  }

  aoCarregar(): void {
    this._carregada.set(true);
    this._erro.set(false);
  }

  aoFalhar(): void {
    // Erro não quebra a seção: o poster continua visível por baixo.
    this._erro.set(true);
    this._carregada.set(false);
    this._tocando.set(false);
  }

  alternar(): void {
    const v = this.videoRef?.nativeElement;
    if (!v) return;
    if (v.paused) {
      this.reproduzir();
    } else {
      v.pause();
      this._tocando.set(false);
    }
  }

  private reproduzir(): void {
    const v = this.videoRef?.nativeElement;
    if (!v) {
      // O elemento ainda não foi montado; tenta no próximo ciclo.
      setTimeout(() => this.reproduzir(), 60);
      return;
    }
    const p = v.play();
    if (p && typeof p.then === 'function') {
      p.then(() => this._tocando.set(true)).catch(() => {
        // Autoplay bloqueado: poster fica, controle aparece quando carregar.
        this._tocando.set(false);
      });
    } else {
      this._tocando.set(true);
    }
  }
}
