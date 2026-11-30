/**
 * Contratos do Gemini Analyst no frontend.
 *
 * Espelham `app/api/schemas_gemini.py`. A separação entre bloco determinístico
 * e interpretativo é o ponto central: a interface precisa deixar claro ao
 * usuário o que é fato do motor e o que é leitura da IA.
 */

export type EstadoAnaliseGemini =
  | 'CONCLUIDA'
  | 'CONFIGURACAO_AUSENTE'
  | 'FALHA_PROVEDOR'
  | 'QUOTA_EXCEDIDA'
  | 'RESPOSTA_INVALIDA'
  | 'LIMITE_EXCEDIDO'
  | 'CIRCUITO_ABERTO'
  | 'EVENTO_NAO_ENCONTRADO';

export interface FatoVerificado {
  campo: string;
  valor: string;
  fonte: string;
}

export interface EvidenciaAnalise {
  tipo: string;
  resultado: string;
  obrigatoria: boolean;
  mensagem: string;
  campo_evento: string | null;
  valor_evento: string | null;
  campo_preco: string | null;
  valor_preco: string | null;
}

export interface ReferenciaDados {
  associacao_id: string;
  evento_id: string;
  observacao_id: string | null;
  execution_id: string | null;
  regra_versao: string;
  evidencias_consultadas: number;
  consultado_em: string;
}

export interface UsoTokens {
  entrada: number;
  saida: number;
  total: number;
  modelo: string;
  latencia_ms: number;
  cache_hit: boolean;
}

export interface EstadoAnalise {
  estado: EstadoAnaliseGemini;
  detalhe: string;
  versao_prompt: string;
  gerado_em: string;
  duracao_ms: number;
}

export interface AnaliseGemini {
  // Determinístico — do motor, não da IA.
  status_oficial: string;
  confianca_oficial: string;
  justificativa_oficial: string;
  referencia: ReferenciaDados;
  fatos: FatoVerificado[];
  evidencias: EvidenciaAnalise[];

  // Interpretativo — da IA.
  resumo: string;
  interpretacao: string;
  inconsistencias: string[];
  hipoteses: string[];
  nao_verificado: string[];
  recomendacoes: string[];
  informacoes_adicionais: string[];

  // Metadados.
  estado: EstadoAnalise;
  uso: UsoTokens;
}

/** Rótulos legíveis dos estados de análise. */
export const ROTULOS_ESTADO_ANALISE: Record<EstadoAnaliseGemini, string> = {
  CONCLUIDA: 'Análise concluída',
  CONFIGURACAO_AUSENTE: 'IA não configurada',
  FALHA_PROVEDOR: 'Provedor indisponível',
  QUOTA_EXCEDIDA: 'Cota excedida',
  RESPOSTA_INVALIDA: 'Resposta inválida',
  LIMITE_EXCEDIDO: 'Limite de uso atingido',
  CIRCUITO_ABERTO: 'Temporariamente indisponível',
  EVENTO_NAO_ENCONTRADO: 'Evento não encontrado',
};
