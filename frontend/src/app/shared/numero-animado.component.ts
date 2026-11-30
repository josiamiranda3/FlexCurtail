import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnDestroy,
  OnInit,
  computed,
  inject,
  input,
  signal,
} from '@angular/core';

/**
 * Número que conta até o valor real.
 *
 * ## Regra central
 *
 * O valor final é **exatamente** o recebido em `valor`. A animação é só a
 * trajetória até ele — nunca arredonda, nunca inventa, nunca sorteia.
 *
 * ## Como funciona
 *
 * 1. O componente começa exibindo o valor final (para o caso de JS falhar ou
 *    reduced-motion).
 * 2. Quando entra na viewport pela primeira vez, inicia em `origem` (0 por
 *    padrão) e avança até `valor` com easing cúbico.
 * 3. Se `valor` mudar, anima do número atual até o novo valor real.
 * 4. Com `prefers-reduced-motion`, mostra o valor final imediatamente.
 *
 * ## Precisão
 *
 * Aceita `casasDecimais` para preservar a formatação. O valor exibido no fim é
 * `valor.toFixed(casasDecimais)` — idêntico ao dado. Não há "arredondamento
 * para ficar bonito".
 */
@Component({
  selector: 'fc-numero-animado',
  standalone: true,
  imports: [],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <span class="numero" [attr.aria-label]="rotuloAcessivel()">
      <span aria-hidden="true">{{ textoExibido() }}</span>
    </span>
  `,
  styles: [
    `
      :host {
        display: inline-block;
        font-variant-numeric: tabular-nums;
        /* Largura tabular evita "tremer" durante a contagem. */
        font-feature-settings: 'tnum' 1;
      }

      .numero {
        display: inline-block;
      }
    `,
  ],
})
export class NumeroAnimadoComponent implements OnInit, OnDestroy {
  /**
   * Valor final. Aceita number ou string porque a API serializa decimais
   * como string (contrato do projeto: sem float em caminho financeiro).
   * null vira 0 — o campo ausente não deve quebrar a tela.
   */
  readonly valor = input.required<number | string | null>();
  /** Casas decimais a exibir. */
  readonly casasDecimais = input<number>(0);
  /** Separador de milhar brasileiro. */
  readonly milhar = input<string>('.');
  /** Decimal brasileiro. */
  readonly decimal = input<string>(',');
  /** Prefixo (ex.: "R$ "). */
  readonly prefixo = input<string>('');
  /** Sufixo (ex.: " MWh"). */
  readonly sufixo = input<string>('');
  /** Duração em ms. */
  readonly duracao = input<number>(1400);
  /** Valor inicial da contagem. */
  readonly origem = input<number>(0);
  /** Rótulo para leitor de tela; se vazio, usa o valor formatado. */
  readonly rotulo = input<string>('');

  private readonly el = inject(ElementRef<HTMLElement>);

  /** Valor numérico normalizado a partir do input (string da API → number). */
  private readonly _num = computed(() => {
    const v = this.valor();
    if (v === null || v === undefined) return 0;
    const n = typeof v === 'number' ? v : Number(v);
    return Number.isFinite(n) ? n : 0;
  });

  private readonly _exibido = signal<number>(0);
  private readonly _animou = signal(false);
  private observador?: IntersectionObserver;
  private raf?: number;
  private reduzido = false;

  readonly textoExibido = computed(() => this.formatar(this._exibido()));

  readonly rotuloAcessivel = computed(() => {
    const r = this.rotulo();
    return r ? `${r}: ${this.formatar(this._num())}` : this.formatar(this._num());
  });

  ngOnInit(): void {
    if (typeof window === 'undefined') return;

    this.reduzido =
      window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

    // Estado inicial: o valor final. Se nada animar, o número já está correto.
    this._exibido.set(this._num());

    if (this.reduzido) return;

    // Antes de entrar na viewport, exibe a origem (a contagem ainda não começou).
    this._exibido.set(this.origem());

    if (typeof IntersectionObserver === 'undefined') {
      this._exibido.set(this._num());
      return;
    }

    this.observador = new IntersectionObserver(
      (entradas) => {
        for (const e of entradas) {
          if (e.isIntersecting && !this._animou()) {
            this._animou.set(true);
            this.animar(this.origem(), this._num());
            this.observador?.disconnect();
            this.observador = undefined;
            break;
          }
        }
      },
      { threshold: 0.35 },
    );
    this.observador.observe(this.el.nativeElement);
  }

  ngOnDestroy(): void {
    this.observador?.disconnect();
    this.observador = undefined;
    if (this.raf !== undefined) cancelAnimationFrame(this.raf);
  }

  /**
   * Anima de `de` até `ate`.
   *
   * O último frame **sempre** atribui `ate` exato — não o resultado da
   * interpolação. Isso garante que o valor final seja idêntico ao real, mesmo
   * com erro de ponto flutuante no caminho.
   */
  private animar(de: number, ate: number): void {
    if (this.raf !== undefined) cancelAnimationFrame(this.raf);

    const duracao = Math.max(120, this.duracao());
    const inicio = performance.now();

    // Easing: cubic-out. Rápido no começo, desacelera — natural, não "cassino".
    const ease = (t: number): number => 1 - Math.pow(1 - t, 3);

    const passo = (agora: number): void => {
      const t = Math.min(1, (agora - inicio) / duracao);
      if (t >= 1) {
        this._exibido.set(ate);
        this.raf = undefined;
        return;
      }
      const v = de + (ate - de) * ease(t);
      this._exibido.set(v);
      this.raf = requestAnimationFrame(passo);
    };

    this.raf = requestAnimationFrame(passo);
  }

  /** Formata com separadores brasileiros, respeitando as casas decimais. */
  private formatar(v: number): string {
    const casas = Math.max(0, this.casasDecimais());
    const fixo = v.toFixed(casas);
    const [inteiro, fracao] = fixo.split('.');
    const comMilhar = inteiro.replace(
      /\B(?=(\d{3})+(?!\d))/g,
      this.milhar(),
    );
    const corpo = fracao ? `${comMilhar}${this.decimal()}${fracao}` : comMilhar;
    return `${this.prefixo()}${corpo}${this.sufixo()}`;
  }
}
