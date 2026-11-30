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
 * Inner Energy — a geração eólica explicada.
 *
 * ## Função narrativa
 *
 * O Hero usa a turbina para **impacto**. Esta seção usa um vídeo diferente de
 * turbina para **explicar**: vento → pás → conversão mecânica → geração. O
 * enquadramento é panorâmico (2.39:1), a escala é menor e o texto ocupa o lado
 * oposto ao do Hero.
 *
 * ## Sobre a ilustração de fluxo
 *
 * O diagrama vento→pás→gerador→rede é **ilustração conceitual**, não telemetria.
 * Está rotulado como tal na interface. Nenhum número dele é apresentado como
 * dado real — os únicos números reais da página são os dos cards de evidência.
 *
 * ## Sobre o vídeo e curtailment
 *
 * O vídeo mostra uma turbina **em operação normal**. Ele não documenta um
 * evento de constrained-off. A seção diz isso explicitamente: o vídeo ilustra a
 * geração que *pode* ser restringida, não a restrição em si.
 */
@Component({
  selector: 'fc-inner-energy',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section
      class="inner"
      aria-labelledby="inner-titulo"
      [class.inner--ativa]="ativa()"
    >
      <div class="inner__cabecalho">
        <p class="inner__eyebrow">
          <span class="inner__num fc-mono">01</span>
          Inner Energy
        </p>
        <h2 id="inner-titulo" class="inner__titulo">
          A força do vento
          <span class="inner__destaque">vira energia — até deixar de virar.</span>
        </h2>
      </div>

      <div class="inner__grade">
        <!-- Mídia: enquadramento panorâmico, distinto do Hero. -->
        <figure class="inner__midia">
          <div class="inner__moldura">
            <video
              #video
              class="inner__video"
              muted
              playsinline
              loop
              preload="none"
              [attr.poster]="poster"
              [attr.src]="videoSrc"
              disablepictureinpicture
            ></video>
            <div class="inner__veu" aria-hidden="true"></div>
            <span class="inner__selo fc-mono">Imagem ilustrativa</span>
          </div>
          <figcaption class="inner__legenda">
            Turbina em operação normal. O vídeo ilustra a geração sujeita a
            restrição — não documenta um evento de constrained-off.
          </figcaption>
        </figure>

        <div class="inner__texto">
          <p class="inner__paragrafo">
            Uma turbina converte a energia cinética do vento em eletricidade. As
            pás giram um eixo, o gerador transforma rotação em corrente, e a
            energia segue para a rede.
          </p>
          <p class="inner__paragrafo">
            O constrained-off acontece quando essa energia <em>poderia</em> ser
            gerada mas o sistema pede que não seja — por restrição de
            transmissão, segurança elétrica ou ordem de mérito. A usina existe,
            o vento existe, e a injeção não acontece.
          </p>

          <!-- Ilustração conceitual do fluxo. Rotulada como tal. -->
          <div class="inner__fluxo" role="img"
               aria-label="Ilustração conceitual: vento move as pás, que movem o gerador, que alimenta a rede">
            @for (e of etapas; track e.id; let i = $index) {
              <div class="fluxo-etapa" [style.animation-delay]="i * 0.55 + 's'">
                <span class="fluxo-etapa__icone" aria-hidden="true">
                  <svg viewBox="0 0 24 24" width="18" height="18" fill="none"
                       stroke="currentColor" stroke-width="1.6"
                       stroke-linecap="round" stroke-linejoin="round">
                    @switch (e.id) {
                      @case ('vento') {
                        <path d="M3 8h11a3 3 0 1 0-3-3" />
                        <path d="M3 12h15a3 3 0 1 1-3 3" />
                        <path d="M3 16h8" />
                      }
                      @case ('pas') {
                        <path d="M12 12v9" />
                        <path d="M12 12 4 6" />
                        <path d="M12 12l8-6" />
                      }
                      @case ('gerador') {
                        <circle cx="12" cy="12" r="8" />
                        <path d="M12 8v8M8 12h8" />
                      }
                      @default {
                        <path d="M4 12h6l3-5 3 10 3-5h2" />
                      }
                    }
                  </svg>
                </span>
                <span class="fluxo-etapa__rotulo">{{ e.rotulo }}</span>
                <span class="fluxo-etapa__desc">{{ e.descricao }}</span>
              </div>
              @if (i < etapas.length - 1) {
                <span class="fluxo-conector" aria-hidden="true">
                  <span class="fluxo-conector__pulso"></span>
                </span>
              }
            }
          </div>

          <p class="inner__nota">
            Ilustração conceitual do fluxo de conversão. Não representa
            telemetria nem medição de um ativo específico.
          </p>

          <a class="inner__acao" href="#curtailment">
            Entender o curtailment
            <span aria-hidden="true">→</span>
          </a>
        </div>
      </div>
    </section>
  `,
  styleUrl: './inner-energy.component.scss',
})
export class InnerEnergyComponent implements OnInit, OnDestroy {
  private readonly el = inject(ElementRef<HTMLElement>);
  private readonly _ativa = signal(false);
  private observador?: IntersectionObserver;
  private videoEl?: HTMLVideoElement;

  readonly ativa = this._ativa.asReadonly();

  /**
   * Recorte panorâmico 2.39:1 — distinto do Hero (16:9).
   *
   * Nome com sufixo `Src` de propósito: `video` colidiria com a referência
   * local `#video` do template, e o Angular resolveria o binding para o
   * próprio elemento HTMLVideoElement.
   */
  readonly videoSrc = 'assets/midia/inner-energy.mp4';
  readonly poster = 'assets/midia/inner-energy.jpg';

  readonly etapas = [
    { id: 'vento', rotulo: 'Vento', descricao: 'Energia cinética' },
    { id: 'pas', rotulo: 'Pás', descricao: 'Movimento mecânico' },
    { id: 'gerador', rotulo: 'Gerador', descricao: 'Conversão elétrica' },
    { id: 'rede', rotulo: 'Rede', descricao: 'Injeção no sistema' },
  ];

  ngOnInit(): void {
    if (typeof window === 'undefined') return;

    const reduzido = window.matchMedia?.(
      '(prefers-reduced-motion: reduce)',
    ).matches;
    if (reduzido) {
      this._ativa.set(true);
      return;
    }

    if (typeof IntersectionObserver === 'undefined') {
      this._ativa.set(true);
      this.carregarVideo();
      return;
    }

    this.observador = new IntersectionObserver(
      ([e]) => {
        if (e?.isIntersecting) {
          this._ativa.set(true);
          this.carregarVideo();
          this.observador?.disconnect();
          this.observador = undefined;
        }
      },
      { rootMargin: '300px 0px' },
    );
    this.observador.observe(this.el.nativeElement);
  }

  ngOnDestroy(): void {
    this.observador?.disconnect();
    this.observador = undefined;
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

  /**
   * Carrega e reproduz o vídeo sob demanda.
   *
   * O `<video>` está no DOM desde o início (para o poster aparecer), mas com
   * `preload="none"`: sem chamada explícita, o navegador **não baixa** o
   * arquivo, só mostra o poster. `preload = 'auto'` sozinho não dispara o
   * download quando o `src` já estava no elemento — é preciso `load()`.
   *
   * Isso foi um defeito real: a seção mostrava o poster para sempre porque o
   * vídeo nunca começava a carregar.
   */
  private carregarVideo(): void {
    const v = this.el.nativeElement.querySelector(
      '.inner__video',
    ) as HTMLVideoElement | null;
    if (!v) return;

    // Já carregado e tocando? Não reinicia.
    if (this.videoEl === v && v.readyState >= 2) return;
    this.videoEl = v;

    v.muted = true;
    v.preload = 'auto';

    // `load()` reinicia o pipeline de carregamento com o `src` já presente.
    if (v.readyState === 0) v.load();

    const p = v.play();
    if (p && typeof p.then === 'function') p.catch(() => undefined);
  }
}
