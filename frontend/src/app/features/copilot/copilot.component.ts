import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';

import { CopilotService } from '../../data-access/copilot.service';
import {
  ESTADOS_SEM_RESPOSTA,
  FerramentaCopilot,
  RespostaCopilot,
  UsoFerramentaCopilot,
} from '../../data-access/copilot.model';
import { BadgeComponent } from '../../design-system/badge/badge.component';
import { ButtonComponent } from '../../design-system/button/button.component';
import { SkeletonComponent } from '../../design-system/skeleton/skeleton.component';

/** Um turno exibido na tela. */
interface TurnoTela {
  papel: 'user' | 'assistant';
  conteudo: string;
  ferramentas: UsoFerramentaCopilot[];
  /** Só existe em turno do assistente. */
  fundamentada?: boolean;
  limitacoes?: string[];
  estado?: string;
  detalhe?: string;
}

/**
 * Painel do Gemini Copilot.
 *
 * ## Decisão de interface
 *
 * O ponto crítico é a **transparência da fundamentação**. Uma resposta que veio
 * de consulta ao banco e uma resposta de conhecimento geral do modelo não
 * podem parecer iguais — se parecerem, o usuário atribui ao sistema dados que
 * a IA inventou.
 *
 * Por isso cada turno do assistente carrega:
 *
 * - um selo "consultou dados" ou "sem consulta", conforme `fundamentada_em_dados`;
 * - a lista das ferramentas executadas, com número de linhas e erro, se houver;
 * - os avisos de limitação devolvidos pelo backend.
 *
 * Nada disso é decoração: é o que permite ao usuário julgar a resposta.
 */
@Component({
  selector: 'app-copilot-painel',
  standalone: true,
  imports: [CommonModule, FormsModule, BadgeComponent, ButtonComponent, SkeletonComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './copilot.component.html',
  styleUrl: './copilot.component.scss',
})
export class CopilotComponent {
  private readonly copilot = inject(CopilotService);

  private readonly areaMensagens =
    viewChild<ElementRef<HTMLElement>>('areaMensagens');

  readonly pergunta = signal('');
  readonly turnos = signal<TurnoTela[]>([]);
  readonly enviando = signal(false);
  readonly erroRede = signal<string | null>(null);
  readonly conversaId = signal<string | null>(null);
  readonly ferramentas = signal<FerramentaCopilot[]>([]);
  readonly mostrarFerramentas = signal(false);

  readonly podeEnviar = computed(
    () => this.pergunta().trim().length > 0 && !this.enviando(),
  );

  constructor() {
    // Lista de ferramentas é auditoria: mostra exatamente o que a IA pode ler.
    this.copilot.ferramentas().subscribe({
      next: (r) => this.ferramentas.set(r.ferramentas),
      error: () => this.ferramentas.set([]),
    });
  }

  enviar(): void {
    const texto = this.pergunta().trim();
    if (!texto || this.enviando()) {
      return;
    }

    this.erroRede.set(null);
    this.pergunta.set('');
    this.turnos.update((t) => [
      ...t,
      { papel: 'user', conteudo: texto, ferramentas: [] },
    ]);
    this.enviando.set(true);
    this.rolarParaFim();

    this.copilot.enviar(texto, this.conversaId()).subscribe({
      next: (r) => {
        this.conversaId.set(r.conversa_id);
        this.turnos.update((t) => [...t, this.paraTurno(r)]);
        this.enviando.set(false);
        this.rolarParaFim();
      },
      error: (e: unknown) => {
        this.enviando.set(false);
        this.erroRede.set(this.mensagemDeErro(e));
        this.rolarParaFim();
      },
    });
  }

  /** Enter envia; Shift+Enter quebra linha. */
  aoTeclar(evento: KeyboardEvent): void {
    if (evento.key === 'Enter' && !evento.shiftKey) {
      evento.preventDefault();
      this.enviar();
    }
  }

  novaConversa(): void {
    this.conversaId.set(null);
    this.turnos.set([]);
    this.erroRede.set(null);
    this.pergunta.set('');
  }

  alternarFerramentas(): void {
    this.mostrarFerramentas.update((v) => !v);
  }

  acompanharTurno(index: number, _turno: TurnoTela): number {
    return index;
  }

  /** Converte a resposta do backend no turno de tela. */
  private paraTurno(r: RespostaCopilot): TurnoTela {
    return {
      papel: 'assistant',
      conteudo: r.resposta,
      ferramentas: r.ferramentas_usadas,
      fundamentada: r.fundamentada_em_dados,
      limitacoes: r.limitacoes,
      estado: r.estado.estado,
      detalhe: r.estado.detalhe,
    };
  }

  private mensagemDeErro(e: unknown): string {
    const bruto = e as { error?: { error?: { message?: string } }; message?: string };
    const msg =
      bruto?.error?.error?.message ??
      bruto?.message ??
      'Falha ao consultar o Copilot.';
    return msg;
  }

  private rolarParaFim(): void {
    // Espera o próximo frame para o DOM já conter o novo turno.
    requestAnimationFrame(() => {
      const el = this.areaMensagens()?.nativeElement;
      if (el) {
        el.scrollTop = el.scrollHeight;
      }
    });
  }

  /** O turno termina sem resposta útil? */
  semResposta(t: TurnoTela): boolean {
    return (
      t.papel === 'assistant' &&
      !!t.estado &&
      ESTADOS_SEM_RESPOSTA.has(t.estado as never)
    );
  }
}
