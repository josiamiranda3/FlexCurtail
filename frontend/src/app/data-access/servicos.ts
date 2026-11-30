import { Injectable, inject, signal } from '@angular/core';
import { Observable, tap, catchError, throwError, map } from 'rxjs';

import {
  AgregadoDia,
  Auditoria,
  Calculo,
  Cenario,
  Diagnostico,
  EventoDetalhe,
  EventoResumo,
  Execucao,
  Fonte,
  FonteStatus,
  Ingestao,
  IntegracoesEstado,
  MemoriaCalculo,
  Overview,
  Page,
  PrecoResumo,
  ReconciliacaoDetalhe,
  ReconciliacaoResumo,
  ReconciliacaoRun,
  Sessao,
  Usuario,
  VerificacaoCadeia,
} from './api.model';
import { ApiService, ErroHttp } from './api.service';

/** Filtros de eventos. Espelham exatamente os query params do endpoint. */
export interface FiltroEventos {
  de?: string;
  ate?: string;
  subsistema?: string;
  motivo?: string;
  origem?: string;
  q?: string;
  energia_minima?: string;
  ordenar?: 'inicio' | 'energia' | 'usina';
  desc?: boolean;
  page?: number;
  pageSize?: number;
}

export interface FiltroPrecos {
  de?: string;
  ate?: string;
  subsistema?: string;
  tipo_preco?: string;
  page?: number;
  pageSize?: number;
}

export interface FiltroReconciliacao {
  veredito?: string;
  de?: string;
  ate?: string;
  subsistema?: string;
  execution_id?: string;
  page?: number;
  pageSize?: number;
}

/**
 * Sessão autenticada, mantida só em memória.
 *
 * O token vive num cookie `HttpOnly`; o Angular nunca o lê.
 *
 * ## Correção F1 (29/11) — a URL vem do ApiService
 *
 * As três chamadas usavam caminho **relativo** fixo:
 *
 *     this.http.post('/api/v1/auth/login', ...)
 *
 * Isso resolvia contra a origem do **frontend**. Em produção o frontend está na
 * Vercel e a API no Render — o caminho relativo apontava para a Vercel, onde não
 * existe `/api/v1`. O login devolvia 404 e nunca chegava ao FastAPI.
 *
 * Agora todas as chamadas passam por `ApiService`, que prefixa
 * `assets/config.json → apiBase`. Uma única fonte de verdade para a URL.
 */
@Injectable({ providedIn: 'root' })
export class SessaoService {
  private readonly api = inject(ApiService);

  readonly usuario = signal<Usuario | null>(null);
  readonly carregando = signal(false);

  get autenticado(): boolean {
    return this.usuario() !== null;
  }

  /**
   * Autentica e mantém a sessão.
   *
   * ## Correção do loop de login (29/11)
   *
   * O cookie de sessão é `HttpOnly`, emitido pelo backend. Em desenvolvimento
   * frontend e API compartilham a origem via proxy, e o cookie viaja sozinho.
   * **Em produção eles ficam em domínios diferentes**: sem `withCredentials`,
   * o navegador descarta o `Set-Cookie` da resposta.
   *
   * A sequência do loop era:
   *
   * 1. `POST /auth/login` → 200, mas o cookie **não** é armazenado.
   * 2. A tela navega para `/app/overview`.
   * 3. O guard chama `restaurar()` → `GET /me` sem cookie → **401**.
   * 4. O guard redireciona para `/entrar`.
   * 5. O usuário acha que "não logou" e tenta de novo.
   *
   * `withCredentials: true` faz o navegador guardar e reenviar o cookie. O
   * backend responde com `Access-Control-Allow-Credentials: true` e origem
   * explícita (nunca `*`) — já configurado em `main.py`.
   */
  login(email: string, senha: string): Observable<Sessao> {
    this.carregando.set(true);
    return this.api
      .post<Sessao>('/auth/login', { email, senha }, undefined, { credenciais: true })
      .pipe(
        tap((s) => {
          this.usuario.set(s.usuario);
          this.carregando.set(false);
        }),
        catchError((e: unknown) => {
          this.carregando.set(false);
          return throwError(() => e);
        }),
      );
  }

  /** Restaura a sessão a partir do cookie, se ainda válido. */
  restaurar(): Observable<Usuario | null> {
    return this.api
      .get<Usuario>('/me', {}, { credenciais: true })
      .pipe(
      tap((u) => this.usuario.set(u)),
      map((u) => u),
      catchError(() => {
        this.usuario.set(null);
        return [null];
      }),
    );
  }

  logout(): Observable<void> {
    return this.api
      .post<void>('/auth/logout', {}, undefined, { credenciais: true })
      .pipe(
      tap(() => this.usuario.set(null)),
      catchError(() => {
        this.usuario.set(null);
        return [];
      }),
    );
  }

  temPapel(...papeis: string[]): boolean {
    const u = this.usuario();
    return u !== null && papeis.includes(u.papel);
  }
}

@Injectable({ providedIn: 'root' })
export class FontesService {
  private readonly api = inject(ApiService);
  listar(): Observable<Fonte[]> {
    return this.api.get<Fonte[]>('/sources', undefined, { repetir: true });
  }
  status(): Observable<FonteStatus[]> {
    return this.api.get<FonteStatus[]>('/sources/status', undefined, { repetir: true });
  }
}

@Injectable({ providedIn: 'root' })
export class EventosService {
  private readonly api = inject(ApiService);

  listar(f: FiltroEventos): Observable<Page<EventoResumo>> {
    return this.api.get<Page<EventoResumo>>('/events', { ...f });
  }
  obter(id: string): Observable<EventoDetalhe> {
    return this.api.get<EventoDetalhe>(`/events/${encodeURIComponent(id)}`);
  }
  agregado(de?: string, ate?: string, subsistema?: string): Observable<AgregadoDia[]> {
    return this.api.get<AgregadoDia[]>('/events/aggregate', { de, ate, subsistema });
  }
}

@Injectable({ providedIn: 'root' })
export class PrecosService {
  private readonly api = inject(ApiService);
  listar(f: FiltroPrecos): Observable<Page<PrecoResumo>> {
    return this.api.get<Page<PrecoResumo>>('/prices', { ...f });
  }
  serie(de?: string, ate?: string, subsistema?: string): Observable<
    Array<{ inicio: string; subsistema: string | null; tipoPreco: string; preco: string | null }>
  > {
    return this.api.get('/prices/series', { de, ate, subsistema });
  }
}

@Injectable({ providedIn: 'root' })
export class ReconciliacaoService {
  private readonly api = inject(ApiService);

  listar(f: FiltroReconciliacao): Observable<Page<ReconciliacaoResumo>> {
    return this.api.get<Page<ReconciliacaoResumo>>('/reconciliations', { ...f });
  }
  resumo(): Observable<Record<string, number>> {
    return this.api.get<Record<string, number>>('/reconciliations/summary');
  }
  obter(id: string): Observable<ReconciliacaoDetalhe> {
    return this.api.get<ReconciliacaoDetalhe>(
      `/reconciliations/${encodeURIComponent(id)}`,
    );
  }
  executar(de: string, ate: string, subsistema?: string): Observable<ReconciliacaoRun> {
    return this.api.post<ReconciliacaoRun>('/reconciliations/run', {
      de,
      ate,
      subsistema: subsistema ?? null,
    });
  }
}

@Injectable({ providedIn: 'root' })
export class CenariosService {
  private readonly api = inject(ApiService);

  listar(page = 1, pageSize = 25): Observable<Page<Cenario>> {
    return this.api.get<Page<Cenario>>('/scenarios', { page, pageSize });
  }
  obter(id: string): Observable<Cenario> {
    return this.api.get<Cenario>(`/scenarios/${encodeURIComponent(id)}`);
  }
  criar(nome: string, associacaoId: string, percentual: string, descricao = ''): Observable<Cenario> {
    return this.api.post<Cenario>('/scenarios', {
      nome,
      associacao_id: associacaoId,
      percentual,
      descricao,
    });
  }
}

@Injectable({ providedIn: 'root' })
export class CalculosService {
  private readonly api = inject(ApiService);

  listar(page = 1, pageSize = 25): Observable<Page<Calculo>> {
    return this.api.get<Page<Calculo>>('/calculations', { page, pageSize });
  }
  executar(cenarioId: string): Observable<Calculo> {
    return this.api.post<Calculo>('/calculations/run', {}, { cenario_id: cenarioId });
  }
  obter(id: string): Observable<Calculo> {
    return this.api.get<Calculo>(`/calculations/${encodeURIComponent(id)}`);
  }
  memoria(id: string): Observable<MemoriaCalculo> {
    return this.api.get<MemoriaCalculo>(
      `/calculations/${encodeURIComponent(id)}/memory`,
    );
  }
}

@Injectable({ providedIn: 'root' })
export class IngestoesService {
  private readonly api = inject(ApiService);

  listar(page = 1, pageSize = 25, estado?: string): Observable<Page<Ingestao>> {
    return this.api.get<Page<Ingestao>>('/ingestions', { page, pageSize, estado });
  }
  obter(id: string): Observable<Ingestao> {
    return this.api.get<Ingestao>(`/ingestions/${encodeURIComponent(id)}`);
  }
  erros(id: string): Observable<Diagnostico[]> {
    return this.api.get<Diagnostico[]>(
      `/ingestions/${encodeURIComponent(id)}/errors`,
    );
  }
}

@Injectable({ providedIn: 'root' })
export class ExecucoesService {
  private readonly api = inject(ApiService);
  listar(page = 1, pageSize = 25, tipo?: string, estado?: string): Observable<Page<Execucao>> {
    return this.api.get<Page<Execucao>>('/executions', { page, pageSize, tipo, estado });
  }
}

@Injectable({ providedIn: 'root' })
export class AuditoriaService {
  private readonly api = inject(ApiService);
  listar(page = 1, pageSize = 50, acao?: string): Observable<Page<Auditoria>> {
    return this.api.get<Page<Auditoria>>('/audit', { page, pageSize, acao });
  }
  verificar(): Observable<VerificacaoCadeia> {
    return this.api.get<VerificacaoCadeia>('/audit/verify', undefined, { repetir: true });
  }
}

@Injectable({ providedIn: 'root' })
export class ConfigService {
  private readonly api = inject(ApiService);
  integracoes(): Observable<IntegracoesEstado> {
    return this.api.get<IntegracoesEstado>('/config/integrations', undefined, { repetir: true });
  }
  testarIntegracoes(): Observable<Record<string, unknown>> {
    return this.api.get<Record<string, unknown>>('/config/integrations/status');
  }
}

@Injectable({ providedIn: 'root' })
export class OverviewService {
  private readonly api = inject(ApiService);
  resumo(de?: string, ate?: string, subsistema?: string): Observable<Overview> {
    return this.api.get<Overview>('/overview/summary', { de, ate, subsistema });
  }
}

export { ErroHttp };
