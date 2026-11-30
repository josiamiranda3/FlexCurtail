/**
 * Contratos da API (espelham os schemas Pydantic do backend).
 *
 * Regra: decimais chegam como STRING; nunca convertemos para `number` em valor
 * financeiro. O frontend exibe e formata, mas não recalcula dinheiro com float.
 */

export interface ErroApi {
  error: {
    code: string;
    message: string;
    details: Array<Record<string, unknown>>;
    correlationId: string;
    timestamp: string;
  };
}

export interface Page<T> {
  items: T[];
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  hasNext: boolean;
}

export type Subsistema = 'N' | 'NE' | 'S' | 'SE';
export type Origem = 'REAL' | 'SYNTHETIC';
export type TipoPreco = 'CMO' | 'PLD' | 'OTHER';
export type Motivo = 'REL' | 'CNF' | 'ENE' | 'PAR' | 'UNKNOWN';
export type Veredito =
  | 'ASSOCIATED'
  | 'NO_MATCH'
  | 'INCOMPATIBLE'
  | 'INSUFFICIENT_INFORMATION'
  | 'SYNTHETIC';
export type TipoEvidencia = 'IDENTIFIER' | 'PERIOD' | 'UNIT' | 'SEMANTICS' | 'DATA';
export type ResultadoEvidencia = 'PASS' | 'FAIL' | 'WARN';

export interface Fonte {
  fonte_id: string;
  nome: string;
  tipo: string;
  url: string;
  versao: string;
  disponivel: boolean;
  origem: Origem;
  ultima_coleta_em: string | null;
  /** Estado medido na ultima verificacao (8 valores possiveis). */
  estado?: string;
  motivo?: string | null;
  verificadoEm?: string | null;
  dadosAte?: string | null;
}

export interface FonteStatus {
  fonte: string;
  nome: string;
  disponivel: boolean;
  ultimaColeta: string | null;
  /** Estado medido por verificacao datada. Nao e booleano: cada estado
   *  explica o que aconteceu (bloqueio, rede, schema, defasagem). */
  estado: EstadoFonte;
  motivo: string | null;
  verificadoEm: string | null;
  dadosAte: string | null;
  endpoint: string | null;
}

export type EstadoFonte =
  | 'AVAILABLE'
  | 'DEGRADED'
  | 'BLOCKED_AUTH'
  | 'NETWORK_ERROR'
  | 'SCHEMA_CHANGED'
  | 'STALE'
  | 'NOT_CONFIGURED'
  | 'UNAVAILABLE';

export interface EventoResumo {
  evento_id: string;
  ons_id: string;
  usina_nome: string | null;
  ceg: string | null;
  subsistema_codigo: Subsistema | null;
  inicio: string;
  fim: string;
  duracao_horas: string;
  energia_restringida_mwh: string | null;
  motivo: Motivo;
  origem: Origem;
  versao_registro: number;
  hash_artefato: string | null;
}

export interface EventoDetalhe extends EventoResumo {
  subsistema_nome: string | null;
  fonte_id: string;
  potencia_geracao_mwmed: string | null;
  potencia_limitada_mwmed: string | null;
  potencia_referencia_mwmed: string | null;
  gnra_fonte_mwh: string | null;
  gnra_calculada_mwh: string | null;
  gnra_divergente: boolean;
  descricao_restricao: string | null;
  agente_operador: string | null;
  ponto_conexao_id: string | null;
  ingestion_id: string | null;
}

export interface PrecoResumo {
  observacao_id: string;
  subsistema_codigo: Subsistema | null;
  tipo_preco: TipoPreco;
  inicio: string;
  fim: string;
  preco: string | null;
  valor_bruto: string | null;
  unidade_preco: string;
  origem: Origem;
  versao_registro: number;
  hash_artefato: string | null;
}

export interface Evidencia {
  tipo: TipoEvidencia;
  resultado: ResultadoEvidencia;
  obrigatoria: boolean;
  mensagem: string;
  campo_evento: string | null;
  valor_evento: string | null;
  campo_preco: string | null;
  valor_preco: string | null;
  ordem: number;
}

export interface ReconciliacaoResumo {
  associacao_id: string;
  evento_id: string;
  observacao_id: string | null;
  veredito: Veredito;
  confianca: 'HIGH' | 'MEDIUM' | 'LOW';
  regra: string;
  regra_versao: string;
  justificativa: string;
  origem: Origem;
  execution_id: string | null;
  criado_em: string;
  evento_inicio: string;
  evento_fim: string;
  subsistema: Subsistema | null;
  usina: string | null;
  ons_id: string;
  energia_mwh: string | null;
}

export interface ReconciliacaoDetalhe {
  associacao: ReconciliacaoResumo;
  evidencias: Evidencia[];
}

export interface ReconciliacaoRun {
  executionId: string;
  eventosAvaliados: number;
  associacoesPersistidas: number;
  duracaoMs: number;
  porVeredito: Record<string, number>;
  regraVersao: string;
}

export interface Cenario {
  cenario_id: string;
  nome: string;
  descricao: string | null;
  associacao_id: string | null;
  percentual: string;
  snapshot_energia_mwh: string | null;
  snapshot_preco_brl_mwh: string | null;
  snapshot_valor_referencia: string | null;
  snapshot_em: string | null;
  origem: Origem;
  versao: number;
  criado_em: string;
}

export interface Calculo {
  calculo_id: string;
  evento_id: string | null;
  associacao_id: string | null;
  cenario_id: string | null;
  status: string;
  valor_referencia: string | null;
  valor_alocado: string | null;
  unidade: string;
  versao_regras: string;
  hash_memoria: string | null;
  criado_em: string;
}

export interface MemoriaCalculo {
  calculo_id: string;
  formula: string;
  entradas: Record<string, unknown>;
  intermediarios: Record<string, unknown>;
  unidades: Record<string, unknown>;
  fontes: Record<string, unknown>;
  limitacoes: unknown[];
  versao_regras: string;
  hash_memoria: string;
}

export interface Ingestao {
  ingestion_id: string;
  fonte_id: string;
  dataset: string;
  estado: string;
  modo: string;
  iniciado_em: string;
  concluido_em: string | null;
  registros_lidos: number;
  registros_validos: number;
  registros_rejeitados: number;
  registros_duplicados: number;
  artefato_id: string | null;
  periodo_inicio: string | null;
  periodo_fim: string | null;
  mensagem: string | null;
}

export interface Diagnostico {
  diagnostico_id: string;
  entidade: string;
  linha: number | null;
  campo: string | null;
  codigo: string;
  severidade: string;
  mensagem: string;
  valor_bruto: string | null;
}

export interface Execucao {
  id: string;
  tipo: string;
  estado: string;
  iniciado_em: string;
  concluido_em: string | null;
  duracao_ms: number | null;
  correlation_id: string | null;
  erro: string | null;
}

export interface Auditoria {
  evento_id: string;
  sequencia: number;
  ocorrido_em: string;
  acao: string;
  entidade_tipo: string;
  entidade_id: string;
  usuario_id: string | null;
  hash_anterior: string | null;
  hash_atual: string;
}

export interface VerificacaoCadeia {
  valida: boolean;
  totalEventos: number;
  motivo: string | null;
  eventoFalha: string | null;
}

export interface Overview {
  periodo: { de: string; ate: string };
  eventos: { total: number; validados: number; pendentes: number };
  reconciliacao: {
    /** Total de reconciliacoes no escopo — soma dos cinco vereditos. */
    total: number;
    associados: number;
    semCorrespondencia: number;
    incompativeis: number;
    insuficientes: number;
    sinteticos: number;
  };
  ingestao: Record<string, number>;
  totais: { calculos: number; cenarios: number; execucoes: number };
  geradoEm: string;
}

export interface AgregadoDia {
  dia: string;
  subsistema: Subsistema | null;
  intervalos: number;
  energia_mwh: string;
}

export interface Usuario {
  usuario_id: string;
  email: string;
  nome: string;
  papel: 'VIEWER' | 'ANALYST' | 'AUDITOR' | 'ADMIN';
  ativo: boolean;
}

export interface Sessao {
  usuario: Usuario;
  expiraEm: string;
}

export interface IntegracaoEstado {
  id: string;
  nome: string;
  tipo: string;
  configurada: boolean;
  finalidade: string;
  obrigatoria: boolean;
}

export interface IntegracoesEstado {
  ambiente: string;
  fontes: Array<{
    fonte: string;
    nome: string;
    tipo: string;
    disponivel: boolean;
    versao: string;
    ultimaColeta: string | null;
  }>;
  integracoes: IntegracaoEstado[];
  limites: { reconciliacaoDiasPorExecucao: number; pageSizeMaximo: number };
}