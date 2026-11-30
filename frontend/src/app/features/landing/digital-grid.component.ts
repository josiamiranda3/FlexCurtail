import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  inject,
  signal,
} from '@angular/core';

/**
 * Digital Grid with Dynamic Flow.
 *
 * ## Composição
 *
 * Duas camadas:
 *
 * 1. **Vídeo base** — *Futuristic Digital Grid with Dynamic Flow* (Pexels
 *    34645139, Chandresh Uike). Grid digital com linhas e partículas em
 *    movimento. É a atmosfera.
 * 2. **Malha SVG por cima** — nós e arestas discretos que acrescentam
 *    *significado*: representam eventos, decisões e caminhos. Sem competir com
 *    o vídeo (opacidade baixa, traço fino).
 *
 * ## Por que as duas camadas
 *
 * O vídeo sozinho comunica "tecnologia", não "reconciliação de eventos". O SVG
 * sozinho comunicava o conceito mas era visualmente seco. Juntas: atmosfera +
 * significado.
 *
 * ## Honestidade
 *
 * Nem o vídeo nem a malha são telemetria. A seção declara isso na interface —
 * o mesmo padrão usado no Inner Energy.
 */
@Component({
  selector: 'fc-digital-grid',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section
      class="grade"
      aria-labelledby="grade-titulo"
      [class.grade--ativa]="ativa()"
    >
      <!-- Vídeo base -->
      <video
        #video
        class="grade__video"
        muted
        playsinline
        loop
        preload="none"
        [attr.poster]="poster"
        [attr.src]="videoSrc"
        disablepictureinpicture
        (loadeddata)="aoCarregar()"
        (error)="aoFalhar()"
      ></video>

      <!-- Véu: garante leitura do texto sobre qualquer frame -->
      <div class="grade__veu" aria-hidden="true"></div>

      <!-- Malha SVG: significado sobre a atmosfera -->
      <svg
        class="grade__svg"
        viewBox="0 0 1200 520"
        preserveAspectRatio="xMidYMid slice"
        aria-hidden="true"
        focusable="false"
      >
        <defs>
          <linearGradient id="grade-linha" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#1fd9c8" stop-opacity="0" />
            <stop offset="50%" stop-color="#1fd9c8" stop-opacity="0.5" />
            <stop offset="100%" stop-color="#1fd9c8" stop-opacity="0" />
          </linearGradient>
        </defs>

        <g class="grade__arestas">
          @for (a of arestas; track a.id) {
            <line
              [attr.x1]="nos[a.de].x"
              [attr.y1]="nos[a.de].y"
              [attr.x2]="nos[a.para].x"
              [attr.y2]="nos[a.para].y"
              [attr.stroke-dasharray]="a.dash"
              [attr.opacity]="a.opacidade"
            />
          }
        </g>

        <g class="grade__nos">
          @for (n of nos; track n.id; let i = $index) {
            <circle
              [attr.cx]="n.x"
              [attr.cy]="n.y"
              [attr.r]="n.r"
              [style.animation-delay]="i * 0.2 + 's'"
            />
          }
        </g>
      </svg>

      <div class="grade__conteudo">
        <p class="grade__eyebrow">Infraestrutura de dados</p>
        <h2 id="grade-titulo" class="grade__titulo">
          Cada evento é um nó.
          <span class="grade__destaque">Cada decisão é um caminho.</span>
        </h2>
        <p class="grade__texto">
          Geração, restrição operativa e preço de referência são informações
          relacionadas — e é a trilha de auditoria que preserva a rastreabilidade
          da decisão que as uniu.
        </p>

        <ul class="grade__fatos">
          <li><span class="fc-mono">222.096</span> eventos de restrição</li>
          <li><span class="fc-mono">1.110.480</span> evidências</li>
          <li><span class="fc-mono">SHA-256</span> por elo</li>
        </ul>
      </div>

      <span class="grade__legenda">
        Ilustração conceitual da malha de dados — não é telemetria.
      </span>
    </section>
  `,
  styleUrl: './digital-grid.component.scss',
})
export class DigitalGridComponent implements OnInit, OnDestroy {
  private readonly el = inject(ElementRef<HTMLElement>);
  private readonly _ativa = signal(false);
  private observador?: IntersectionObserver;
  private videoEl?: HTMLVideoElement;

  readonly ativa = this._ativa.asReadonly();

  /** Vídeo aprovado (opção A). Nome com sufixo para não colidir com `#video`. */
  readonly videoSrc = 'assets/midia/digital-grid.mp4';
  readonly poster = 'assets/midia/digital-grid.jpg';

  /** Nós da malha — coordenadas determinísticas. */
  readonly nos = [
    { id: 'n0', x: 95, y: 305, r: 2.8 },
    { id: 'n1', x: 215, y: 215, r: 3.8 },
    { id: 'n2', x: 335, y: 325, r: 2.2 },
    { id: 'n3', x: 455, y: 175, r: 4.4 },
    { id: 'n4', x: 475, y: 385, r: 2.6 },
    { id: 'n5', x: 605, y: 265, r: 5.2 },
    { id: 'n6', x: 725, y: 155, r: 2.9 },
    { id: 'n7', x: 745, y: 355, r: 3.5 },
    { id: 'n8', x: 875, y: 245, r: 2.5 },
    { id: 'n9', x: 995, y: 335, r: 4.0 },
    { id: 'n10', x: 1095, y: 205, r: 2.3 },
  ];

  /** Arestas: conexões entre nós próximos. */
  readonly arestas = [
    { id: 'a0', de: 0, para: 1, dash: '6 12', opacidade: 0.3 },
    { id: 'a1', de: 1, para: 2, dash: '5 11', opacidade: 0.26 },
    { id: 'a2', de: 1, para: 3, dash: '7 13', opacidade: 0.34 },
    { id: 'a3', de: 2, para: 3, dash: '4 10', opacidade: 0.22 },
    { id: 'a4', de: 3, para: 5, dash: '8 14', opacidade: 0.38 },
    { id: 'a5', de: 2, para: 4, dash: '5 12', opacidade: 0.24 },
    { id: 'a6', de: 4, para: 5, dash: '6 11', opacidade: 0.3 },
    { id: 'a7', de: 5, para: 6, dash: '7 15', opacidade: 0.34 },
    { id: 'a8', de: 5, para: 7, dash: '5 10', opacidade: 0.32 },
    { id: 'a9', de: 6, para: 8, dash: '6 13', opacidade: 0.28 },
    { id: 'a10', de: 7, para: 8, dash: '4 11', opacidade: 0.26 },
    { id: 'a11', de: 8, para: 9, dash: '7 12', opacidade: 0.36 },
    { id: 'a12', de: 9, para: 10, dash: '5 14', opacidade: 0.22 },
  ];

  ngOnInit(): void {
    if (typeof window === 'undefined') return;

    const reduzido = window.matchMedia?.(
      '(prefers-reduced-motion: reduce)',
    ).matches;

    if (typeof IntersectionObserver === 'undefined') {
      this._ativa.set(true);
      if (!reduzido) this.carregarVideo();
      return;
    }

    this.observador = new IntersectionObserver(
      ([e]) => {
        const visivel = !!e?.isIntersecting;
        this._ativa.set(visivel);
        document.documentElement.style.setProperty(
          '--grade-play-state',
          visivel ? 'running' : 'paused',
        );
        if (visivel && !reduzido) this.carregarVideo();
      },
      { rootMargin: '250px 0px', threshold: 0.05 },
    );
    this.observador.observe(this.el.nativeElement);
  }

  ngOnDestroy(): void {
    this.observador?.disconnect();
    this.observador = undefined;
    document.documentElement.style.removeProperty('--grade-play-state');

    const v = this.videoEl;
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
    this._ativa.set(true);
    const v = this.videoEl;
    if (v) {
      v.muted = true;
      const p = v.play();
      if (p && typeof p.then === 'function') p.catch(() => undefined);
    }
  }

  aoFalhar(): void {
    // O véu e o SVG continuam: a seção nunca fica vazia.
    this._ativa.set(false);
  }

  /**
   * Carrega o vídeo sob demanda.
   *
   * `preload="none"` + `src` presente não inicia download: é preciso `load()`.
   * Sem isso o poster fica para sempre (defeito já visto no Inner Energy).
   */
  private carregarVideo(): void {
    const v = this.el.nativeElement.querySelector(
      '.grade__video',
    ) as HTMLVideoElement | null;
    if (!v) return;
    if (this.videoEl === v && v.readyState >= 2) return;

    this.videoEl = v;
    v.muted = true;
    v.preload = 'auto';
    if (v.readyState === 0) v.load();

    const p = v.play();
    if (p && typeof p.then === 'function') p.catch(() => undefined);
  }
}
