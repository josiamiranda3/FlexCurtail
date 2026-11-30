import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiService } from './api.service';
import { Intelligence, IntelligenceParams } from './intelligence.model';

/**
 * Serviço do Gemini Intelligence.
 *
 * A chave da API **nunca** passa pelo frontend: este serviço fala apenas com
 * `/intelligence/analysis`, que apura o agregado em SQL e chama o provedor no
 * backend.
 *
 * O agregado devolvido é deterministicamente calculado — a IA só acrescenta a
 * camada interpretativa.
 */
@Injectable({ providedIn: 'root' })
export class IntelligenceService {
  private readonly api = inject(ApiService);

  /** Analisa um período agregado. Período ausente = histórico completo. */
  analisar(params: IntelligenceParams = {}): Observable<Intelligence> {
    return this.api.post<Intelligence>('/intelligence/analysis', {
      de: params.de ?? null,
      ate: params.ate ?? null,
      subsistema: params.subsistema ?? null,
      forcar: params.forcar ?? false,
    });
  }
}
