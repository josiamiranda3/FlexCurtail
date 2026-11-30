import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiService } from './api.service';
import {
  ListaRelatorios,
  Relatorio,
  RelatorioParams,
  TipoRelatorio,
} from './relatorios.model';

/**
 * Serviço de Relatórios Inteligentes.
 *
 * A chave da API **nunca** passa pelo frontend: este serviço fala apenas com
 * `/reports`, que consolida os dados e chama o provedor no backend.
 *
 * A exportação em PDF vem do servidor. Gerar o PDF no navegador exigiria
 * duplicar a lógica de layout e arriscaria divergência entre o que o usuário vê
 * e o que ele baixa — o documento tem de ser o mesmo nos dois lugares.
 */
@Injectable({ providedIn: 'root' })
export class RelatoriosService {
  private readonly api = inject(ApiService);

  /** Gera um relatório e o persiste. */
  gerar(params: RelatorioParams): Observable<Relatorio> {
    return this.api.post<Relatorio>('/reports', {
      tipo: params.tipo,
      de: params.de ?? null,
      ate: params.ate ?? null,
      subsistema: params.subsistema ?? null,
      incluir_ia: params.incluir_ia ?? true,
    });
  }

  /** Recupera um relatório congelado. */
  obter(id: string): Observable<Relatorio> {
    return this.api.get<Relatorio>(`/reports/${encodeURIComponent(id)}`);
  }

  /** Lista relatórios do próprio usuário. */
  listar(
    page = 1,
    pageSize = 20,
    tipo?: TipoRelatorio | null,
  ): Observable<ListaRelatorios> {
    return this.api.get<ListaRelatorios>('/reports', {
      page,
      page_size: pageSize,
      tipo: tipo ?? null,
    });
  }

  /** Baixa o PDF do relatório. */
  exportarPdf(id: string): Observable<{ blob: Blob; nome: string }> {
    return this.api.baixarArquivo(
      `/reports/${encodeURIComponent(id)}/export`,
      { formato: 'pdf' },
    );
  }
}
