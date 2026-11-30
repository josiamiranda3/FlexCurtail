/**
 * Contratos do Gemini Copilot no frontend.
 *
 * Espelham `app/api/schemas_copilot.py`.
 *
 * A distinção central que a UI precisa respeitar: `ferramentas_usadas` diz de
 * onde veio a resposta. Uma resposta sem ferramenta é conhecimento geral do
 * modelo, não dado do FlexCurtail — e a tela não pode deixar isso ambíguo.
 */

/** Ferramenta executada para produzir uma resposta. */
export interface UsoFerramentaCopilot {
  nome: string;
  argumentos: Record<string, unknown>;
  sucesso: boolean;
  linhas: number;
  erro: string | null;
  duracao_ms: number;
}

export type EstadoCopilot =
  | 'CONCLUIDA'
  | 'CONFIGURACAO_AUSENTE'
  | 'FALHA_PROVEDOR'
  | 'QUOTA_EXCEDIDA'
  | 'RESPOSTA_INVALIDA'
  | 'LIMITE_EXCEDIDO'
  | 'CIRCUITO_ABERTO'
  | 'LIMITE_FERRAMENTAS'
  | 'CONVERSA_NAO_ENCONTRADA';

export interface EstadoCopilotMeta {
  estado: EstadoCopilot;
  detalhe: string;
  versao_prompt: string;
  gerado_em: string;
  duracao_ms: number;
  turnos: number;
}

export interface UsoCopilot {
  entrada: number;
  saida: number;
  total: number;
  modelo: string;
}

/** Resposta do Copilot a uma pergunta. */
export interface RespostaCopilot {
  conversa_id: string;
  resposta: string;

  /** Consultas que alimentaram a resposta. Vazio = sem dado do sistema. */
  ferramentas_usadas: UsoFerramentaCopilot[];
  /** A resposta cita ao menos uma consulta bem-sucedida? */
  fundamentada_em_dados: boolean;
  /** Avisos honestos sobre limitação. */
  limitacoes: string[];

  estado: EstadoCopilotMeta;
  uso: UsoCopilot;
}

export interface MensagemCopilot {
  papel: 'user' | 'assistant';
  conteudo: string;
  criado_em: string;
  ferramentas: UsoFerramentaCopilot[];
}

export interface ConversaCopilot {
  conversa_id: string;
  titulo: string;
  criado_em: string;
  atualizado_em: string;
  mensagens: MensagemCopilot[];
}

/** Ferramenta disponível, para exibição de auditoria. */
export interface FerramentaCopilot {
  nome: string;
  descricao: string;
  schema: Record<string, unknown>;
}

export interface FerramentasCopilotOut {
  total: number;
  somente_leitura: boolean;
  ferramentas: FerramentaCopilot[];
}

/** Estados em que não houve resposta útil — a UI mostra aviso, não texto vazio. */
export const ESTADOS_SEM_RESPOSTA: ReadonlySet<EstadoCopilot> = new Set<EstadoCopilot>([
  'CONFIGURACAO_AUSENTE',
  'FALHA_PROVEDOR',
  'QUOTA_EXCEDIDA',
  'RESPOSTA_INVALIDA',
  'LIMITE_EXCEDIDO',
  'CIRCUITO_ABERTO',
  'LIMITE_FERRAMENTAS',
  'CONVERSA_NAO_ENCONTRADA',
]);
