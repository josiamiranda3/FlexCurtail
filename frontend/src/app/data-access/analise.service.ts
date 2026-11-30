import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiService } from './api.service';
import { AnaliseGemini } from './analise.model';

/**
 * Serviço do Gemini Analyst.
 *
 * A chave da API **nunca** passa pelo frontend: este serviço fala apenas com
 * `/reconciliations/{id}/analysis`, que monta o contexto e chama o provedor no
 * backend. O navegador não conhece o modelo, a chave, nem os tokens brutos de
 * autenticação do provedor.
 */
@Injectable({ providedIn: 'root' })
export class AnaliseGeminiService {
  private readonly api = inject(ApiService);

  analisar(associacaoId: string, forcar = false): Observable<AnaliseGemini> {
    return this.api.post<AnaliseGemini>(
      `/reconciliations/${encodeURIComponent(associacaoId)}/analysis`,
      { associacao_id: associacaoId, forcar },
    );
  }
}
