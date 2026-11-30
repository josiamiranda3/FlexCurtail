import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';

import { RelatoriosService } from '../../data-access/relatorios.service';
import {
  DESCRICOES_TIPO,
  ListaRelatorios,
  Relatorio,
  RelatorioResumo,
  ROTULOS_SUBSISTEMA,
  ROTULOS_TIPO,
  SecaoRelatorio,
  TipoRelatorio,
} from '../../data-access/relatorios.model';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { AlertComponent } from '../../design-system/alert/alert.component';

/**
 * Módulo de Relatórios Inteligentes.
 *
 * ## Decisão de interface
 *
 * O relatório tem três camadas de informação e a tela as apresenta
 * separadamente:
 *
 * 1. **Indicadores e tabelas** — determinísticos, com a fonte visível.
 * 2. **Seção interpretativa** — quando existe, marcada como IA e com aviso de
 *    que não contém números novos.
 * 3. **Rastreabilidade** — fontes, limitações e notas metodológicas.
 *
 * O ponto crítico é a honestidade sobre a IA: um relatório sem interpretação
 * **não é um relatório incompleto**, e a tela precisa dizer isso com clareza em
 * vez de deixar um bloco vazio.
 */
@Component({
  selector: 'app-relatorios',
  standalone: true,
  imports: [
    CommonModule,
    FormsModule,
    BadgeComponent,
    ButtonComponent,
    SkeletonComponent,
    AlertComponent,
  ],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './relatorios.component.html',
  styleUrl: './relatorios.component.scss',
})
export class RelatoriosComponent {
  private readonly servico = inject(RelatoriosService);

  // ---- Formulário
  readonly tipo = signal<TipoRelatorio>('EXECUTIVO');
  readonly de = signal<string>('');
  readonly ate = signal<string>('');
  readonly subsistema = signal<string>('');
  readonly incluirIa = signal<boolean>(true);

  // ---- Estado
  readonly gerando = signal(false);
  readonly baixando = signal(false);
  readonly erro = signal<string | null>(null);
  readonly relatorio = signal<Relatorio | null>(null);
  readonly historico = signal<RelatorioResumo[]>([]);
  readonly carregandoHistorico = signal(false);

  readonly tipos: TipoRelatorio[] = [
    'EXECUTIVO',
    'PERIODO',
    'SUBSISTEMA',
    'ANOMALIAS',
  ];
  readonly rotulosTipo = ROTULOS_TIPO;
  readonly descricoesTipo = DESCRICOES_TIPO;
  readonly rotulosSubsistema = ROTULOS_SUBSISTEMA;
  readonly subsistemas = ['N', 'NE', 'S', 'SE'];

  /** Percentual máximo de uma série, para dimensionar as barras. */
  readonly maxSerie = computed(() => {
    const r = this.relatorio();
    if (!r) {
      return 1;
    }
    let maior = 1;
    for (const s of r.secoes) {
      for (const serie of s.series) {
        for (const v of serie.valores) {
          if (v > maior) {
            maior = v;
          }
        }
      }
    }
    return maior;
  });

  constructor() {
    this.carregarHistorico();
  }

  // ---------------------------------------------------------------- ações
  gerar(): void {
    if (this.gerando()) {
      return;
    }
    this.erro.set(null);
    this.gerando.set(true);

    this.servico
      .gerar({
        tipo: this.tipo(),
        de: this.de() ? `${this.de()}T00:00:00Z` : null,
        ate: this.ate() ? `${this.ate()}T00:00:00Z` : null,
        subsistema: this.subsistema() || null,
        incluir_ia: this.incluirIa(),
      })
      .subscribe({
        next: (r) => {
          this.relatorio.set(r);
          this.gerando.set(false);
          this.carregarHistorico();
        },
        error: (e: unknown) => {
          this.gerando.set(false);
          this.erro.set(this.mensagemDeErro(e));
        },
      });
  }

  abrir(item: RelatorioResumo): void {
    this.erro.set(null);
    this.gerando.set(true);
    this.servico.obter(item.id).subscribe({
      next: (r) => {
        this.relatorio.set(r);
        this.gerando.set(false);
      },
      error: (e: unknown) => {
        this.gerando.set(false);
        this.erro.set(this.mensagemDeErro(e));
      },
    });
  }

  exportarPdf(): void {
    const r = this.relatorio();
    if (!r || this.baixando()) {
      return;
    }
    this.baixando.set(true);
    this.erro.set(null);

    this.servico.exportarPdf(r.id).subscribe({
      next: ({ blob, nome }) => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = nome;
        a.click();
        URL.revokeObjectURL(url);
        this.baixando.set(false);
      },
      error: (e: unknown) => {
        this.baixando.set(false);
        this.erro.set(this.mensagemDeErro(e));
      },
    });
  }

  carregarHistorico(): void {
    this.carregandoHistorico.set(true);
    this.servico.listar(1, 10).subscribe({
      next: (lista: ListaRelatorios) => {
        this.historico.set(lista.items);
        this.carregandoHistorico.set(false);
      },
      error: () => {
        this.historico.set([]);
        this.carregandoHistorico.set(false);
      },
    });
  }

  limpar(): void {
    this.relatorio.set(null);
    this.erro.set(null);
  }

  // ------------------------------------------------------------- auxiliares
  /** Seção interpretativa é destacada e avisada. */
  ehInterpretativa(secao: SecaoRelatorio): boolean {
    return secao.natureza === 'INTERPRETATIVA';
  }

  /** Largura da barra, em %, para o gráfico em CSS. */
  larguraBarra(valor: number): string {
    const max = this.maxSerie();
    return `${Math.max(2, (valor / max) * 100).toFixed(1)}%`;
  }

  /** O estado do relatório indica ausência de IA? */
  semIa(): boolean {
    const r = this.relatorio();
    return !!r && r.interpretacao === null;
  }

  formatarNumero(v: number): string {
    return new Intl.NumberFormat('pt-BR').format(v);
  }

  private mensagemDeErro(e: unknown): string {
    const bruto = e as {
      error?: { error?: { message?: string } };
      message?: string;
    };
    return (
      bruto?.error?.error?.message ??
      bruto?.message ??
      'Falha ao processar o relatório.'
    );
  }
}
