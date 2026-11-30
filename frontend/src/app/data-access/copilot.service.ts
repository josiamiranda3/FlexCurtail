import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

import { ApiService } from './api.service';
import {
  ConversaCopilot,
  FerramentasCopilotOut,
  RespostaCopilot,
} from './copilot.model';

/**
 * Serviço do Gemini Copilot.
 *
 * A chave da API **nunca** passa pelo frontend. Este serviço fala apenas com
 * `/copilot/*`, que orquestra as ferramentas e chama o provedor no backend.
 *
 * O `usuario_id` nunca é enviado: o backend o obtém da sessão. Isso impede que
 * o navegador tente consultar a conversa de outra pessoa.
 */
@Injectable({ providedIn: 'root' })
export class CopilotService {
  private readonly api = inject(ApiService);

  /** Envia uma pergunta. `conversaId` ausente cria conversa nova. */
  enviar(mensagem: string, conversaId?: string | null): Observable<RespostaCopilot> {
    return this.api.post<RespostaCopilot>('/copilot/chat', {
      mensagem,
      conversa_id: conversaId ?? null,
      forcar: false,
    });
  }

  /** Recupera o histórico de uma conversa. */
  conversa(conversaId: string): Observable<ConversaCopilot> {
    return this.api.get<ConversaCopilot>(
      `/copilot/conversations/${encodeURIComponent(conversaId)}`,
    );
  }

  /** Lista as ferramentas disponíveis — auditoria do que a IA pode consultar. */
  ferramentas(): Observable<FerramentasCopilotOut> {
    return this.api.get<FerramentasCopilotOut>('/copilot/tools');
  }
}
