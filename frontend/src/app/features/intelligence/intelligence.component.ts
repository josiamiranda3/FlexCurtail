import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  signal,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';

import { IntelligenceService } from '../../data-access/intelligence.service';
import {
  ESTADOS_SEM_SINTESE,
  Intelligence,
  ROTULOS_SUBSISTEMA,
  ROTULOS_VEREDITO,
} from '../../data-access/intelligence.model';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';
import { AlertComponent } from '../../design-system/alert/alert.component';

/**
 * Painel do Gemini Intelligence.
 *
 * ## Decisão de interface
 *
 * A tela separa duas camadas que não podem se misturar:
 *
 * 1. **Agregado determinístico** — números em SQL. Fonte: motor.
 * 2. **Interpretação** — síntese, padrões, hipóteses. Fonte: IA.
 *
 * O topo mostra o agregado com a origem de cada número. Abaixo, a leitura da
 * IA vem numa seção visualmente distinta, com aviso de que não contém números
 * novos.
 *
 * Se o provedor falhar, o agregado continua completo — a ausência da
 * interpretação é registrada, não escondida.
 */
@Component({
  selector: 'fc-intelligence',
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
  templateUrl: './intelligence.component.html',
  styleUrl: './intelligence.component.scss',
})
export class IntelligenceComponent {
  private readonly servico = inject(IntelligenceService);

  readonly de = signal<string>('');
  readonly ate = signal<string>('');
  readonly subsistema = signal<string>('');

  readonly analisando = signal(false);
  readonly erro = signal<string | null>(null);
  readonly resultado = signal<Intelligence | null>(null);

  readonly subsistemas = ['N', 'NE', 'S', 'SE'];
  readonly rotulosSubsistema = ROTULOS_SUBSISTEMA;
  readonly rotulosVeredito = ROTULOS_VEREDITO;
  readonly estadosSemSintese = ESTADOS_SEM_SINTESE;

  /** Percentual máximo na distribuição, para dimensionar as barras. */
  readonly maxDistribuicao = computed(() => {
    const r = this.resultado();
    if (!r) {
      return 1;
    }
    return Math.max(1, ...r.agregado.distribuicao.map((d) => d.total));
  });

  /** O estado indica ausência de síntese interpretativa? */
  readonly semSintese = computed(() => {
    const r = this.resultado();
    return !!r && ESTADOS_SEM_SINTESE.has(r.estado.estado);
  });

  analisar(): void {
    if (this.analisando()) {
      return;
    }
    this.erro.set(null);
    this.analisando.set(true);

    this.servico
      .analisar({
        de: this.de() ? `${this.de()}T00:00:00Z` : null,
        ate: this.ate() ? `${this.ate()}T00:00:00Z` : null,
        subsistema: this.subsistema() || null,
      })
      .subscribe({
        next: (r) => {
          this.resultado.set(r);
          this.analisando.set(false);
        },
        error: (e: unknown) => {
          this.analisando.set(false);
          this.erro.set(this.mensagemDeErro(e));
        },
      });
  }

  limpar(): void {
    this.resultado.set(null);
    this.erro.set(null);
  }

  larguraBarra(total: number): string {
    return `${Math.max(2, (total / this.maxDistribuicao()) * 100).toFixed(1)}%`;
  }

  formatarNumero(v: number): string {
    return new Intl.NumberFormat('pt-BR').format(v);
  }

  severidadeTone(s: string): 'danger' | 'warning' | 'neutral' {
    if (s === 'ALTA') {
      return 'danger';
    }
    return s === 'MEDIA' ? 'warning' : 'neutral';
  }

  private mensagemDeErro(e: unknown): string {
    const bruto = e as {
      error?: { error?: { message?: string } };
      message?: string;
    };
    return (
      bruto?.error?.error?.message ??
      bruto?.message ??
      'Falha ao analisar o período.'
    );
  }
}
