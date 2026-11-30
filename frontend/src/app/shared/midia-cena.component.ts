import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  ViewChild,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';

import { AudioService } from '../core/audio.service';

/**
 * Mídia de fundo de uma cena, com áudio opcional e parallax.
 *
 * ## Comportamento
 *
 * **Nunca deixa a seção vazia.** O poster é `background-image` do container.
 * Se o vídeo falhar, for bloqueado ou o usuário pedir menos movimento, o poster
 * permanece com um véu de gradiente que garante contraste.
 *
 * **Lazy.** `preload="none"` + `IntersectionObserver` (`rootMargin: 300px`). A
 * exceção é `prioridade="alta"` (Hero), que carrega imediatamente.
 *
 * **Áudio — atenção ao `muted`.** O atributo `muted` do `<video>` é ESTÁTICO,
 * nunca um binding `[muted]`. Com binding, o Angular reescrevia a propriedade
 * a cada ciclo de detecção e desfazia o `video.muted = false` aplicado pelo
 * controle — o som nunca era audível. A propriedade é alterada apenas
 * imperativamente, no `aoCarregar()` e no callback do `AudioService`.
 *
 * **Áudio.** Registra-se no `AudioService`, que garante uma única trilha. O
 * componente nunca decide sozinho ligar o som — só aplica o estado.
 *
 * **Parallax.** Quando `parallax` é informado, o vídeo desloca em `y` conforme a
 * rolagem, via GSAP ScrollTrigger com `scrub`. É movimento real, não CSS
 * estático.
 *
 * **Reduced motion.** Não monta `<video>` e não aplica parallax. Só poster.
 */
@Component({
  selector: 'fc-midia-cena',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div
      class="cena"
      [class.cena--pronta]="pronta()"
      [class.cena--erro]="erro()"
      [style.background-image]="fundoPoster()"
      role="img"
      [attr.aria-label]="alt()"
    >
      @if (deveMontar()) {
        <video
          #video
          class="cena__video"
          muted
          [attr.poster]="posterAtual()"
          [attr.src]="videoAtual()"
          playsinline
          loop
          preload="none"
          disablepictureinpicture
          (loadeddata)="aoCarregar()"
          (canplay)="aoCarregar()"
          (error)="aoFalhar()"
        ></video>
      }

      <div class="cena__veu" aria-hidden="true"></div>
      <div class="cena__grao" aria-hidden="true"></div>

      @if (pausavel() && !erro() && pronta()) {
        <button
          type="button"
          class="cena__pausa"
          [attr.aria-label]="tocando() ? 'Pausar cena' : 'Reproduzir cena'"
          [attr.aria-pressed]="tocando()"
          (click)="alternarPausa()"
        >
          <span aria-hidden="true">{{ tocando() ? '❚❚' : '▶' }}</span>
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

      .cena {
        position: absolute;
        inset: 0;
        background-size: cover;
        background-position: center;
        background-repeat: no-repeat;
        background-color: #050a09;
      }

      .cena__video {
        position: absolute;
        inset: 0;
        width: 100%;
        height: 100%;
        object-fit: cover;
        opacity: 0;
        /* Escala base >1 permite o parallax sem revelar borda. */
        transform: scale(1.08);
        transition: opacity 900ms ease;
        will-change: transform, opacity;
      }

      .cena--pronta .cena__video {
        opacity: 1;
      }

      .cena--erro .cena__video {
        opacity: 0;
      }

      /* Véu duplo: garante leitura do texto sobre qualquer frame. */
      .cena__veu {
        position: absolute;
        inset: 0;
        background:
          linear-gradient(
            to top,
            rgba(5, 10, 9, 0.97) 0%,
            rgba(5, 10, 9, 0.78) 34%,
            rgba(5, 10, 9, 0.34) 66%,
            rgba(5, 10, 9, 0.14) 100%
          ),
          linear-gradient(
            to right,
            rgba(5, 10, 9, 0.88) 0%,
            rgba(5, 10, 9, 0.46) 46%,
            rgba(5, 10, 9, 0) 80%
          );
      }

      /* Grão sutil: tira o aspecto "vídeo de banco de imagens". */
      .cena__grao {
        position: absolute;
        inset: 0;
        opacity: 0.16;
        mix-blend-mode: overlay;
        background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3'/%3E%3C/filter%3E%3Crect width='140' height='140' filter='url(%23n)' opacity='0.42'/%3E%3C/svg%3E");
        pointer-events: none;
      }

      .cena__pausa {
        position: absolute;
        right: var(--fc-space-4, 1rem);
        bottom: var(--fc-space-4, 1rem);
        z-index: 3;
        display: grid;
        place-items: center;
        width: 2.25rem;
        height: 2.25rem;
        padding: 0;
        border: 1px solid rgba(255, 255, 255, 0.24);
        border-radius: 999px;
        background: rgba(5, 10, 9, 0.58);
        backdrop-filter: blur(10px);
        color: #e6f2ee;
        font-size: 0.66rem;
        cursor: pointer;
        transition:
          background 160ms ease,
          border-color 160ms ease;
      }

      .cena__pausa:hover {
        background: rgba(5, 10, 9, 0.8);
        border-color: rgba(255, 255, 255, 0.45);
      }

      .cena__pausa:focus-visible {
        outline: 2px solid var(--fc-palette-teal-400, #1fd9c8);
        outline-offset: 3px;
      }

      @media (prefers-reduced-motion: reduce) {
        .cena__video {
          transition: none;
          transform: none;
        }
        .cena__grao {
          opacity: 0.08;
        }
      }
    `,
  ],
})
export class MidiaCenaComponent implements OnInit, OnDestroy {
  readonly video = input.required<string>();
  readonly videoMobile = input<string | undefined>(undefined);
  readonly poster = input.required<string>();
  readonly posterMobile = input<string | undefined>(undefined);
  readonly alt = input.required<string>();
  readonly temAudio = input<boolean>(false);
  /** `alta` só no Hero: carrega sem esperar viewport. */
  readonly prioridade = input<'alta' | 'baixa'>('baixa');
  /** Habilita parallax de rolagem no vídeo. */
  readonly parallax = input<boolean>(false);
  /** Identificador único para o serviço de áudio. */
  readonly cenaId = input.required<string>();
  /** Mostra botão de pausa. */
  readonly pausavel = input<boolean>(true);

  @ViewChild('video') private videoRef?: ElementRef<HTMLVideoElement>;

  private readonly audio = inject(AudioService);

  private readonly _pronta = signal(false);
  private readonly _erro = signal(false);
  private readonly _tocando = signal(false);
  private readonly _visivel = signal(false);
  private readonly _movimentoReduzido = signal(false);
  private readonly _economiaDados = signal(false);
  private readonly _ehMobile = signal(false);
  /** A cena domina a viewport? Só então ela pode reivindicar o áudio. */
  private emFoco = false;

  private observador?: IntersectionObserver;
  /** Observa visibilidade para registrar/liberar o audio. */
  private observadorFoco?: IntersectionObserver;
  private host?: HTMLElement;
  private ctxGsap?: { revert: () => void };

  readonly pronta = this._pronta.asReadonly();
  readonly erro = this._erro.asReadonly();
  readonly tocando = this._tocando.asReadonly();

  /** Escolhe o arquivo conforme o viewport. */
  readonly videoAtual = computed(() =>
    this._ehMobile() && this.videoMobile() ? this.videoMobile()! : this.video(),
  );
  readonly posterAtual = computed(() =>
    this._ehMobile() && this.posterMobile()
      ? this.posterMobile()!
      : this.poster(),
  );

  readonly fundoPoster = computed(
    () => `url(${this.posterAtual()})`,
  );

  readonly deveMontar = computed(
    () =>
      (this.prioridade() === 'alta' || this._visivel()) &&
      !this._erro() &&
      !this._movimentoReduzido() &&
      !this._economiaDados(),
  );

  constructor(private readonly el: ElementRef<HTMLElement>) {}

  ngOnInit(): void {
    if (typeof window === 'undefined') return;

    const mqMov = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    this._movimentoReduzido.set(mqMov?.matches ?? false);

    const mqMobile = window.matchMedia?.('(max-width: 760px)');
    this._ehMobile.set(mqMobile?.matches ?? false);

    const conexao = (
      navigator as Navigator & { connection?: { saveData?: boolean } }
    ).connection;
    this._economiaDados.set(conexao?.saveData ?? false);

    this.host = this.el.nativeElement;

    if (this.prioridade() === 'alta') {
      this._visivel.set(true);
      this.agendarReproducao();
      // O hero tambem precisa liberar o audio quando sai da tela.
      this.iniciarFocoDeAudio();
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
            this.agendarReproducao();
            this.observador?.disconnect();
            this.observador = undefined;
            break;
          }
        }
      },
      { rootMargin: '300px 0px' },
    );
    this.observador.observe(this.host);

    this.iniciarFocoDeAudio();
  }

  ngOnDestroy(): void {
    this.observador?.disconnect();
    this.observador = undefined;
    this.observadorFoco?.disconnect();
    this.observadorFoco = undefined;
    this.ctxGsap?.revert();
    this.ctxGsap = undefined;
    this.audio.liberar(this.cenaId());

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
    this._pronta.set(true);
    this._erro.set(false);
    const v = this.videoRef?.nativeElement;
    if (v) {
      // Estado inicial: silencioso. O `muted` é imperativo (ver comentário no
      // template); o volume real é aplicado agora para que o primeiro clique
      // no controle já produza som audível, sem precisar de um segundo ajuste.
      v.muted = true;
      v.volume = this.audio.volumeAtual();
    }
    this.configurarAudio();
    this.configurarParallax();
  }

  aoFalhar(): void {
    this._erro.set(true);
    this._pronta.set(false);
    this._tocando.set(false);
  }

  alternarPausa(): void {
    const v = this.videoRef?.nativeElement;
    if (!v) return;
    if (v.paused) {
      this.reproduzir();
    } else {
      v.pause();
      this._tocando.set(false);
    }
  }

  // ------------------------------------------------------------------ interno
  private agendarReproducao(): void {
    queueMicrotask(() => this.reproduzir());
    // O <video> é montado pelo ciclo de detecção; tenta de novo depois.
    setTimeout(() => {
      const v = this.videoRef?.nativeElement;
      if (v && v.paused && !this._erro()) this.reproduzir();
    }, 120);
  }

  private reproduzir(): void {
    const v = this.videoRef?.nativeElement;
    if (!v) return;
    const p = v.play();
    if (p && typeof p.then === 'function') {
      p.then(() => this._tocando.set(true)).catch(() => {
        this._tocando.set(false);
      });
    } else {
      this._tocando.set(true);
    }
  }


  /**
   * Registra a cena como dona do áudio quando ela domina a viewport e libera
   * quando sai. Sem isso, a primeira cena a carregar ficaria dona para sempre.
   */
  private iniciarFocoDeAudio(): void {
    if (typeof IntersectionObserver === 'undefined') return;
    if (!this.host) return;

    this.observadorFoco = new IntersectionObserver(
      (entradas) => {
        for (const e of entradas) {
          // 0.55 evita empate entre duas cenas adjacentes.
          if (e.isIntersecting && e.intersectionRatio >= 0.55) {
            this.emFoco = true;
            this.audioJaRegistrado = true;
            this.contextoAudio();
          } else if (e.intersectionRatio < 0.2) {
            this.emFoco = false;
            this.audio.liberar(this.cenaId());
          }
        }
      },
      { threshold: [0, 0.2, 0.55, 0.75] },
    );
    this.observadorFoco.observe(this.host);
  }

  /** Registra (ou re-registra) esta cena no serviço de áudio. */
  private contextoAudio(): void {
    this.audio.registrar(this.cenaId(), this.temAudio(), (mudo) => {
      const v = this.videoRef?.nativeElement;
      if (!v) return;

      /*
       * Ordem importa. O Chrome rejeita a transição mudo → com som se o
       * elemento não estiver reproduzindo no momento da mudança (autoplay
       * policy). Aplicamos o volume ANTES de desmutar e, se o vídeo estiver
       * pausado, retomamos a reprodução — sempre dentro do gesto do usuário,
       * que é o que autoriza o áudio.
       */
      v.volume = mudo ? 0 : this.audio.volumeAtual();
      v.muted = mudo;

      if (!mudo) {
        if (v.paused) {
          const p = v.play();
          if (p && typeof p.then === 'function') {
            p.then(() => this._tocando.set(true)).catch(() => {
              // Autoplay bloqueado: volta ao estado silencioso e honesto.
              v.muted = true;
              v.volume = 0;
              this._tocando.set(false);
            });
          }
        }
      }
    });
  }

  private configurarAudio(): void {
    // Só registra se a cena está em foco. Carregar não é o mesmo que estar
    // visível: o vídeo é lazy e pode terminar de baixar fora da tela.
    if (!this.emFoco) return;
    this.audioJaRegistrado = true;
    this.contextoAudio();
  }

  private audioJaRegistrado = false;

  /**
   * Parallax via GSAP ScrollTrigger.
   *
   * Importação dinâmica: o GSAP só é baixado se a cena realmente montar vídeo,
   * e apenas quando `parallax` está habilitado. Sem isso, ele nunca entra no
   * bundle inicial.
   */
  private configurarParallax(): void {
    if (!this.parallax() || this._movimentoReduzido() || this.ctxGsap) return;
    if (!this.host) return;

    const alvo = this.videoRef?.nativeElement;
    if (!alvo) return;

    void (async () => {
      const [{ gsap }, { ScrollTrigger }] = await Promise.all([
        import('gsap'),
        import('gsap/ScrollTrigger'),
      ]);
      gsap.registerPlugin(ScrollTrigger);

      // Se o componente morreu enquanto o módulo carregava, não faz nada.
      if (!this.host || this._erro()) return;

      this.ctxGsap = gsap.context(() => {
        gsap.fromTo(
          alvo,
          { yPercent: -4 },
          {
            yPercent: 6,
            ease: 'none',
            scrollTrigger: {
              trigger: this.host,
              start: 'top bottom',
              end: 'bottom top',
              scrub: 0.8,
            },
          },
        );
      });
    })();
  }
}
