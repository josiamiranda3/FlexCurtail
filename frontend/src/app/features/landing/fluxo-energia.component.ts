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
 * Fluxo de energia: parque → subestação → transmissão → carga.
 *
 * ## O que comunica
 *
 * O caminho físico da energia, e onde ele pode ser interrompido. No capítulo de
 * geração restringida, o fluxo **para** entre o parque e a subestação — é a
 * representação visual do constrained-off.
 *
 * ## O que NÃO é
 *
 * Não é medição. Não há porcentagem, potência, período ou valor. A interrupção
 * é **posicional e qualitativa**: mostra que há um ponto onde o fluxo não
 * segue, sem afirmar quanto deixou de passar.
 *
 * A seção declara isso na interface. Inventar um número aqui seria o oposto do
 * que o produto faz com dados.
 *
 * ## Implementação
 *
 * SVG puro. Quatro nós e três trechos de linha. Cada trecho tem um `path` com
 * `stroke-dasharray` animado e um pulso que percorre via `offset-path`. O
 * trecho interrompido fica tracejado, sem pulso, e com um marcador de corte.
 *
 * Zero bibliotecas, zero vídeo. ~3 KB de markup.
 */
@Component({
  selector: 'fc-fluxo-energia',
  standalone: true,
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <figure class="fluxo" [class.fluxo--ativo]="ativo()">
      <svg
        class="fluxo__svg"
        viewBox="0 0 960 200"
        role="img"
        [attr.aria-label]="rotuloAcessivel"
      >
        <defs>
          <linearGradient id="fluxo-ativo" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#1fd9c8" stop-opacity="0.25" />
            <stop offset="50%" stop-color="#1fd9c8" stop-opacity="0.7" />
            <stop offset="100%" stop-color="#1fd9c8" stop-opacity="0.25" />
          </linearGradient>
          <filter id="fluxo-brilho" x="-100%" y="-100%" width="300%" height="300%">
            <feGaussianBlur stdDeviation="2.6" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        <!-- Bases das linhas -->
        @for (l of linhas; track l.id) {
          <line
            class="fluxo__base"
            [class.fluxo__base--cortada]="l.cortada"
            [attr.x1]="l.x1" [attr.y1]="100"
            [attr.x2]="l.x2" [attr.y2]="100"
            [attr.stroke-dasharray]="l.cortada ? '5 7' : null"
          />
        }

        <!-- Linhas ativas (brilho) -->
        @for (l of linhas; track l.id) {
          @if (!l.cortada) {
            <line
              class="fluxo__ativa"
              [attr.x1]="l.x1" [attr.y1]="100"
              [attr.x2]="l.x2" [attr.y2]="100"
            />
          }
        }

        <!-- Pulsos: percorrem apenas os trechos com fluxo -->
        @for (p of pulsos; track p.id) {
          <circle
            class="fluxo__pulso"
            r="3.2"
            filter="url(#fluxo-brilho)"
            [style.offset-path]="p.offsetPath"
            [style.animation-duration]="p.duracao"
            [style.animation-delay]="p.atraso"
          />
        }

        <!-- Marcador de interrupção -->
        @if (interrompido) {
          <g class="fluxo__corte">
            <line x1="536" y1="82" x2="536" y2="118" />
            <line x1="546" y1="82" x2="546" y2="118" />
          </g>
        }

        <!-- Nós -->
        @for (n of nos; track n.id) {
          <g class="fluxo__no">
            <circle [attr.cx]="n.x" cy="100" r="7" />
            <circle class="fluxo__no-nucleo" [attr.cx]="n.x" cy="100" r="2.6" />
            <text [attr.x]="n.x" y="140" text-anchor="middle">{{ n.rotulo }}</text>
            <text class="fluxo__no-sub" [attr.x]="n.x" y="158" text-anchor="middle">
              {{ n.sub }}
            </text>
          </g>
        }
      </svg>

      <figcaption class="fluxo__legenda">
        @if (interrompido) {
          Representação conceitual do caminho da energia. O trecho tracejado
          indica restrição operativa — não é medição de volume interrompido.
        } @else {
          Representação conceitual do caminho da energia: geração,
          transformação, transmissão e carga.
        }
      </figcaption>
    </figure>
  `,
  styleUrl: './fluxo-energia.component.scss',
})
export class FluxoEnergiaComponent implements OnInit, OnDestroy {
  private readonly el = inject(ElementRef<HTMLElement>);
  private readonly _ativo = signal(false);
  private observador?: IntersectionObserver;

  readonly ativo = this._ativo.asReadonly();

  /** No capítulo de restrição o fluxo é cortado entre parque e subestação. */
  readonly interrompido = true;

  readonly rotuloAcessivel =
    'Fluxo conceitual de energia: parque eólico, subestação, transmissão e ' +
    'carga. O trecho entre parque e subestação está interrompido, ' +
    'representando restrição operativa.';

  readonly nos = [
    { id: 'parque', x: 110, rotulo: 'Parque', sub: 'geração' },
    { id: 'subestacao', x: 380, rotulo: 'Subestação', sub: 'transformação' },
    { id: 'transmissao', x: 640, rotulo: 'Transmissão', sub: 'transporte' },
    { id: 'carga', x: 880, rotulo: 'Carga', sub: 'consumo' },
  ];

  /** Trechos entre os nós. O primeiro é o interrompido. */
  readonly linhas = [
    { id: 'l0', x1: 120, x2: 370, cortada: true },
    { id: 'l1', x1: 390, x2: 630, cortada: false },
    { id: 'l2', x1: 650, x2: 870, cortada: false },
  ];

  /** Pulsos apenas nos trechos com fluxo. */
  readonly pulsos = [
    {
      id: 'p0',
      offsetPath: 'path("M 390 100 L 630 100")',
      duracao: '3.2s',
      atraso: '0s',
    },
    {
      id: 'p1',
      offsetPath: 'path("M 650 100 L 870 100")',
      duracao: '3.2s',
      atraso: '1.1s',
    },
    {
      id: 'p2',
      offsetPath: 'path("M 650 100 L 870 100")',
      duracao: '3.2s',
      atraso: '2.2s',
    },
  ];

  ngOnInit(): void {
    if (typeof window === 'undefined') return;

    if (typeof IntersectionObserver === 'undefined') {
      this._ativo.set(true);
      return;
    }

    // Anima só quando visível — sem consumo fora da viewport.
    this.observador = new IntersectionObserver(
      ([e]) => {
        const v = !!e?.isIntersecting;
        this._ativo.set(v);
        this.el.nativeElement.style.setProperty(
          '--fluxo-play-state',
          v ? 'running' : 'paused',
        );
      },
      { threshold: 0.25 },
    );
    this.observador.observe(this.el.nativeElement);
  }

  ngOnDestroy(): void {
    this.observador?.disconnect();
    this.observador = undefined;
  }
}
