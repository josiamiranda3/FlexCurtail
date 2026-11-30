/**
 * Contratos dos Relatórios Inteligentes no frontend.
 *
 * Espelham `app/api/schemas_relatorios.py`.
 *
 * A distinção que a UI precisa respeitar: `interpretacao` pode ser `null`, e
 * isso **não é erro** — é um relatório completo sem a seção de IA. A tela
 * mostra o motivo, não um espaço vazio.
 */

export type TipoRelatorio = 'EXECUTIVO' | 'PERIODO' | 'SUBSISTEMA' | 'ANOMALIAS';

export type EstadoRelatorio =
  | 'CONCLUIDO'
  | 'CONCLUIDO_SEM_IA'
  | 'SEM_DADOS'
  | 'FALHA_IA';

export interface IndicadorKpi {
  chave: string;
  rotulo: string;
  valor: string;
  unidade: string;
  fonte: string;
  detalhe: string;
}

export interface LinhaTabela {
  celulas: string[];
  destaque: boolean;
}

export interface SerieGrafico {
  rotulo: string;
  valores: number[];
  categorias: string[];
}

export interface SecaoRelatorio {
  id: string;
  titulo: string;
  texto: string;
  kpis: IndicadorKpi[];
  colunas: string[];
  linhas: LinhaTabela[];
  series: SerieGrafico[];
  natureza: 'DETERMINISTICA' | 'INTERPRETATIVA';
}

export interface NotaMetodologica {
  titulo: string;
  texto: string;
}

export interface FonteDados {
  tabela: string;
  descricao: string;
  registros: number;
}

export interface InterpretacaoIA {
  sintese: string;
  padroes: string[];
  tendencias: string[];
  hipoteses: string[];
  limitacoes: string[];
  recomendacoes: string[];
  modelo: string;
  versao_prompt: string;
  tokens_entrada: number;
  tokens_saida: number;
  gerada: boolean;
  motivo_ausencia: string;
}

export interface EstadoRelatorioMeta {
  estado: EstadoRelatorio;
  detalhe: string;
  duracao_ms: number;
  com_ia: boolean;
}

export interface Relatorio {
  id: string;
  tipo: TipoRelatorio;
  titulo: string;
  subtitulo: string;
  periodo_de: string;
  periodo_ate: string;
  subsistema: string | null;
  gerado_em: string;
  gerado_por: string;
  versao_template: string;
  secoes: SecaoRelatorio[];
  notas: NotaMetodologica[];
  fontes: FonteDados[];
  limitacoes_dados: string[];
  interpretacao: InterpretacaoIA | null;
  estado: EstadoRelatorioMeta;
  assinatura: string;
}

export interface RelatorioResumo {
  id: string;
  tipo: TipoRelatorio;
  titulo: string;
  periodo_de: string;
  periodo_ate: string;
  subsistema: string | null;
  gerado_em: string;
  estado: string;
  com_ia: boolean;
}

export interface ListaRelatorios {
  items: RelatorioResumo[];
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  hasNext: boolean;
}

export interface RelatorioParams {
  tipo: TipoRelatorio;
  de?: string | null;
  ate?: string | null;
  subsistema?: string | null;
  incluir_ia?: boolean;
}

export const ROTULOS_TIPO: Record<TipoRelatorio, string> = {
  EXECUTIVO: 'Executivo',
  PERIODO: 'Por período',
  SUBSISTEMA: 'Por subsistema',
  ANOMALIAS: 'Anomalias',
};

export const DESCRICOES_TIPO: Record<TipoRelatorio, string> = {
  EXECUTIVO:
    'Visão consolidada: panorama, distribuição, valores de referência e maiores eventos.',
  PERIODO: 'Evolução dos indicadores dentro do intervalo selecionado.',
  SUBSISTEMA: 'Distribuição e concentração entre os subsistemas do SIN.',
  ANOMALIAS: 'Desvios acima do limiar e as evidências que os explicam.',
};

export const ROTULOS_SUBSISTEMA: Record<string, string> = {
  N: 'Norte',
  NE: 'Nordeste',
  S: 'Sul',
  SE: 'Sudeste/Centro-Oeste',
};
