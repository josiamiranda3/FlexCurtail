/**
 * Contratos do Gemini Intelligence no frontend.
 *
 * Espelham `app/api/schemas_intelligence.py`.
 *
 * A separação que a UI precisa respeitar: `agregado` vem do motor (SQL), o
 * restante vem da IA. Uma tela que mistura os dois faz o usuário atribuir à
 * IA números que ela nunca calculou.
 */

export interface DistribuicaoVeredito {
  veredito: string;
  total: number;
  percentual: number;
}

export interface AnomaliaDetectada {
  tipo: string;
  descricao: string;
  valor_observado: number;
  valor_referencia: number;
  desvio_percentual: number;
  severidade: 'BAIXA' | 'MEDIA' | 'ALTA';
}

/** Apuração determinística. Calculada em SQL, nunca pela IA. */
export interface AgregadoPeriodo {
  de: string;
  ate: string;
  subsistema: string | null;
  eventos_no_periodo: number;
  eventos_avaliados: number;
  cobertura_percentual: number;
  associacoes: number;
  evidencias: number;
  evidencias_por_associacao: number;
  distribuicao: DistribuicaoVeredito[];
  energia_restringida_mwh: string;
  anomalias: AnomaliaDetectada[];
}

export interface ReferenciaAgregado {
  escopo: string;
  tabelas_consultadas: string[];
  consultado_em: string;
  total_eventos_base: number;
  filtro_sql: string;
}

export interface UsoTokensIntelligence {
  entrada: number;
  saida: number;
  total: number;
  modelo: string;
  latencia_ms: number;
  cache_hit: boolean;
}

export type EstadoIntelligence =
  | 'CONCLUIDA'
  | 'CONFIGURACAO_AUSENTE'
  | 'FALHA_PROVEDOR'
  | 'QUOTA_EXCEDIDA'
  | 'RESPOSTA_INVALIDA'
  | 'LIMITE_EXCEDIDO'
  | 'CIRCUITO_ABERTO'
  | 'SEM_DADOS';

export interface EstadoIntelligenceMeta {
  estado: EstadoIntelligence;
  detalhe: string;
  versao_prompt: string;
  gerado_em: string;
  duracao_ms: number;
}

export interface Intelligence {
  agregado: AgregadoPeriodo;
  referencia: ReferenciaAgregado;

  sintese: string;
  padroes: string[];
  tendencias: string[];
  anomalias_interpretadas: string[];
  hipoteses: string[];
  limitacoes: string[];
  recomendacoes: string[];

  estado: EstadoIntelligenceMeta;
  uso: UsoTokensIntelligence;
}

export interface IntelligenceParams {
  de?: string | null;
  ate?: string | null;
  subsistema?: string | null;
  forcar?: boolean;
}

export const ROTULOS_VEREDITO: Record<string, string> = {
  ASSOCIATED: 'Associada',
  NO_MATCH: 'Sem correspondência',
  INCOMPATIBLE: 'Incompatível',
  INSUFFICIENT_INFORMATION: 'Informação insuficiente',
  SYNTHETIC: 'Sintética',
};

export const ROTULOS_SUBSISTEMA: Record<string, string> = {
  N: 'Norte',
  NE: 'Nordeste',
  S: 'Sul',
  SE: 'Sudeste/Centro-Oeste',
};

/** Estados em que não houve síntese útil — a UI mostra aviso, não texto vazio. */
export const ESTADOS_SEM_SINTESE: ReadonlySet<EstadoIntelligence> =
  new Set<EstadoIntelligence>([
    'CONFIGURACAO_AUSENTE',
    'FALHA_PROVEDOR',
    'QUOTA_EXCEDIDA',
    'RESPOSTA_INVALIDA',
    'LIMITE_EXCEDIDO',
    'CIRCUITO_ABERTO',
    'SEM_DADOS',
  ]);
