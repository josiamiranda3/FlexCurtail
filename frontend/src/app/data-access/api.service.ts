import { Injectable, inject, signal, computed } from '@angular/core';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { Observable, throwError, timer, map } from 'rxjs';
import { catchError, retry, timeout } from 'rxjs/operators';

import { ConfigAppService } from '../core/config-app.service';
import { ErroApi } from './api.model';

/**
 * Opções HTTP comuns às chamadas do `ApiService`.
 *
 * `credenciais` liga `withCredentials`, necessário nas rotas que dependem do
 * cookie `HttpOnly` de sessão (`login`, `/me`, `logout`). Fica desligado por
 * padrão para não enviar cookie em chamadas que não precisam dele.
 */
export interface OpcoesHttp {
  readonly credenciais?: boolean;
}

/** Base da API. Em dev usa proxy; em produção usa a variável de ambiente. */
/** Fallback quando a configuracao de runtime nao carregou. */
export const API_BASE_PADRAO = '/api/v1';

export class ErroHttp extends Error {
  constructor(
    readonly status: number,
    readonly codigo: string,
    mensagem: string,
    readonly correlationId: string | null,
    readonly detalhes: Array<Record<string, unknown>> = [],
  ) {
    super(mensagem);
    this.name = 'ErroHttp';
  }

  get sessaoExpirada(): boolean {
    return this.status === 401;
  }

  get semPermissao(): boolean {
    return this.status === 403;
  }

  get naoEncontrado(): boolean {
    return this.status === 404;
  }

  get limiteExcedido(): boolean {
    return this.status === 429;
  }
}

/** Converte a resposta de erro do backend no tipo tipado do frontend. */
function interpretarErro(resposta: HttpErrorResponse): ErroHttp {
  const corpo = resposta.error as ErroApi | null;
  if (corpo && typeof corpo === 'object' && 'error' in corpo) {
    return new ErroHttp(
      resposta.status,
      corpo.error.code,
      corpo.error.message,
      corpo.error.correlationId ?? null,
      corpo.error.details ?? [],
    );
  }
  if (resposta.status === 0) {
    return new ErroHttp(
      0,
      'NETWORK',
      'Nao foi possivel contactar a API. Verifique a conexao.',
      null,
    );
  }
  return new ErroHttp(
    resposta.status,
    `HTTP_${resposta.status}`,
    resposta.message || 'Erro inesperado.',
    null,
  );
}

/** Retry apenas para falhas transitórias. 4xx nunca é repetido. */
function deveRepetir(erro: unknown): boolean {
  if (erro instanceof ErroHttp) {
    return erro.status === 0 || erro.status >= 500;
  }
  return false;
}

@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  private readonly config = inject(ConfigAppService);

  /** Base resolvida em runtime (assets/config.json). */
  private get base(): string {
    return this.config.apiBase;
  }

  /** Guarda o último erro para exibição transversal (toast). */
  readonly ultimoErro = signal<ErroHttp | null>(null);
  readonly temErro = computed(() => this.ultimoErro() !== null);

  /**
   * GET tipado, com timeout, retry controlado e erro normalizado.
   *
   * O retry é desligado por padrão em operações mutáveis e em listagens com
   * filtro — repetir uma consulta cara não ajuda o usuário.
   */
  get<T>(
    caminho: string,
    params?: Record<string, string | number | boolean | null | undefined>,
    opcoes: { repetir?: boolean; timeoutMs?: number } & OpcoesHttp = {},
  ): Observable<T> {
    const { repetir = false, timeoutMs = 20000, credenciais = false } = opcoes;
    let httpParams = new HttpParams();
    if (params) {
      for (const [chave, valor] of Object.entries(params)) {
        if (valor !== null && valor !== undefined && valor !== '') {
          httpParams = httpParams.set(chave, String(valor));
        }
      }
    }

    const requisicao = this.http
      .get<T>(`${this.base}${caminho}`, {
        params: httpParams,
        withCredentials: credenciais,
      })
      .pipe(timeout(timeoutMs));

    const comRetry = repetir
      ? requisicao.pipe(
          retry({
            count: 2,
            delay: (erro, tentativa) =>
              deveRepetir(erro)
                ? timer(300 * 2 ** (tentativa - 1))
                : throwError(() => erro),
          }),
        )
      : requisicao;

    return comRetry.pipe(catchError((e: unknown) => this.tratar(e)));
  }

  post<T>(
    caminho: string,
    corpo?: unknown,
    params?: Record<string, string>,
    opcoes: OpcoesHttp = {},
  ): Observable<T> {
    const { credenciais = false } = opcoes;
    let httpParams = new HttpParams();
    if (params) {
      for (const [k, v] of Object.entries(params)) httpParams = httpParams.set(k, v);
    }
    return this.http
      .post<T>(`${this.base}${caminho}`, corpo ?? {}, {
        params: httpParams,
        withCredentials: credenciais,
      })
      .pipe(timeout(30000), catchError((e: unknown) => this.tratar(e)));
  }

  /**
   * GET binário (PDF, CSV). Devolve o Blob e o nome sugerido pelo servidor.
   *
   * Separado de `get<T>` por três motivos: a resposta não é JSON, o timeout
   * precisa ser maior (geração de PDF no servidor) e o erro não pode ser
   * interpretado como payload — um PDF de erro seria exibido como documento.
   */
  baixarArquivo(
    caminho: string,
    params?: Record<string, string | number | boolean | null | undefined>,
    opcoes: { timeoutMs?: number } = {},
  ): Observable<{ blob: Blob; nome: string }> {
    const { timeoutMs = 60000 } = opcoes;
    let httpParams = new HttpParams();
    if (params) {
      for (const [chave, valor] of Object.entries(params)) {
        if (valor !== null && valor !== undefined && valor !== '') {
          httpParams = httpParams.set(chave, String(valor));
        }
      }
    }

    return this.http
      .get(`${this.base}${caminho}`, {
        params: httpParams,
        responseType: 'blob',
        observe: 'response',
      })
      .pipe(
        timeout(timeoutMs),
        map((resposta) => ({
          blob: resposta.body ?? new Blob(),
          nome: this.nomeDoCabecalho(resposta.headers.get('Content-Disposition')),
        })),
        catchError((e: unknown) => this.tratar(e)),
      );
  }

  /** Extrai o nome do arquivo de `Content-Disposition`. */
  private nomeDoCabecalho(cabecalho: string | null): string {
    if (!cabecalho) {
      return 'relatorio.pdf';
    }
    const match = /filename="?([^";]+)"?/i.exec(cabecalho);
    return match?.[1]?.trim() || 'relatorio.pdf';
  }

  private tratar(erro: unknown): Observable<never> {
    const normalizado =
      erro instanceof ErroHttp
        ? erro
        : erro instanceof HttpErrorResponse
          ? interpretarErro(erro)
          : new ErroHttp(0, 'DESCONHECIDO', 'Erro inesperado.', null);

    this.ultimoErro.set(normalizado);
    return throwError(() => normalizado);
  }

  limparErro(): void {
    this.ultimoErro.set(null);
  }
}
