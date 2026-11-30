/**
 * Formatação de valores.
 *
 * Regra do produto: valores monetários e de energia chegam como STRING decimal.
 * Nunca convertemos para `number` antes de exibir — `Number("1014.69")` já
 * introduz erro em somas. Aqui formatamos a string diretamente.
 */

const LOCALE = 'pt-BR';

/** Insere separador de milhar e preserva as casas decimais originais. */
function agrupar(valor: string): string {
  const negativo = valor.startsWith('-');
  const semSinal = negativo ? valor.slice(1) : valor;
  const [inteiro, decimal] = semSinal.split('.');
  const inteiroAgrupado = inteiro.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const corpo =
    decimal !== undefined ? `${inteiroAgrupado},${decimal}` : inteiroAgrupado;
  return negativo ? `-${corpo}` : corpo;
}

/** Decimal genérico, com unidade opcional. */
export function formatarDecimal(
  valor: string | null | undefined,
  casas = 2,
  unidade = '',
): string {
  if (valor === null || valor === undefined || valor === '') return '—';
  const negativo = valor.startsWith('-');
  const semSinal = negativo ? valor.slice(1) : valor;
  const partes = semSinal.split('.');
  let inteiro = partes[0] || '0';
  let decimal = partes[1] ?? '';
  if (decimal.length > casas) {
    // Trunca visualmente; o valor real permanece intacto no backend.
    decimal = decimal.slice(0, casas);
  } else {
    decimal = decimal.padEnd(casas, '0');
  }
  inteiro = inteiro.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const corpo = casas > 0 ? `${inteiro},${decimal}` : inteiro;
  const comSinal = negativo && corpo !== '0'.padEnd(casas + 2, '0') ? `-${corpo}` : corpo;
  return unidade ? `${comSinal} ${unidade}` : comSinal;
}

/** Energia em MWh. */
export function formatarEnergia(valor: string | null | undefined): string {
  return formatarDecimal(valor, 3, 'MWh');
}

/** Valor monetário em BRL. */
export function formatarMoeda(valor: string | null | undefined): string {
  const formatado = formatarDecimal(valor, 2, '');
  return formatado === '—' ? formatado : `R$ ${formatado}`;
}

/** Preço por MWh — sem símbolo R$, porque pode ser CMO em R$/MWh. */
export function formatarPreco(valor: string | null | undefined): string {
  return formatarDecimal(valor, 2, 'R$/MWh');
}

/** Percentual. */
export function formatarPercentual(valor: string | null | undefined): string {
  return formatarDecimal(valor, 2, '%');
}

/** Data e hora curtas, no fuso do usuário. */
export function formatarDataHora(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return new Intl.DateTimeFormat(LOCALE, {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(d);
}

/** Apenas data. */
export function formatarData(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return new Intl.DateTimeFormat(LOCALE, {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  }).format(d);
}

/** Hora:minuto, para granularidade semi-horária. */
export function formatarHora(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return new Intl.DateTimeFormat(LOCALE, {
    hour: '2-digit',
    minute: '2-digit',
  }).format(d);
}

/** Intervalo no formato `dd/MM HH:mm – HH:mm`. */
export function formatarIntervalo(inicio: string, fim: string): string {
  return `${formatarDataHora(inicio)} → ${formatarHora(fim)}`;
}

/** Número inteiro com milhar. */
export function formatarInteiro(valor: number | null | undefined): string {
  if (valor === null || valor === undefined) return '—';
  return new Intl.NumberFormat(LOCALE).format(valor);
}

/** Duração em ms para texto legível. */
export function formatarDuracao(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—';
  if (ms < 1000) return `${ms} ms`;
  const segundos = ms / 1000;
  if (segundos < 60) return `${segundos.toFixed(1)} s`;
  const minutos = Math.floor(segundos / 60);
  return `${minutos} min ${Math.round(segundos % 60)} s`;
}

/** Hash abreviado para exibição em tabela. */
export function abreviarHash(hash: string | null | undefined, tamanho = 12): string {
  if (!hash) return '—';
  return hash.length <= tamanho ? hash : `${hash.slice(0, tamanho)}…`;
}

/** Rótulos legíveis para os enums do domínio. */
export const ROTULOS = {
  veredito: {
    ASSOCIATED: 'Associado',
    NO_MATCH: 'Sem correspondência',
    INCOMPATIBLE: 'Incompatível',
    INSUFFICIENT_INFORMATION: 'Informação insuficiente',
    SYNTHETIC: 'Sintético',
  } as Record<string, string>,
  motivo: {
    REL: 'Restrição de transmissão',
    CNF: 'Confiabilidade',
    ENE: 'Energia',
    PAR: 'Parada',
    UNKNOWN: 'Não classificado',
  } as Record<string, string>,
  origem: { REAL: 'Real', SYNTHETIC: 'Sintético' } as Record<string, string>,
  evidencia: {
    IDENTIFIER: 'Identificador',
    PERIOD: 'Período',
    UNIT: 'Unidade',
    SEMANTICS: 'Semântica',
    DATA: 'Dado',
  } as Record<string, string>,
  resultado: { PASS: 'Conforme', FAIL: 'Falhou', WARN: 'Atenção' } as Record<string, string>,
  ingestao: {
    COMPLETED: 'Concluída',
    COMPLETED_WITH_ERRORS: 'Concluída com erros',
    FAILED: 'Falhou',
    DUPLICATE: 'Duplicada',
    RUNNING: 'Em execução',
  } as Record<string, string>,
  confianca: { HIGH: 'Alta', MEDIUM: 'Média', LOW: 'Baixa' } as Record<string, string>,
  papel: {
    VIEWER: 'Visualizador',
    ANALYST: 'Analista',
    AUDITOR: 'Auditor',
    ADMIN: 'Administrador',
  } as Record<string, string>,
  tipoPreco: { CMO: 'CMO', PLD: 'PLD', OTHER: 'Outro' } as Record<string, string>,
};

/** Cor/tom do badge por veredito. Nunca só cor: sempre com rótulo. */
export function tomVeredito(veredito: string): 'success' | 'warning' | 'danger' | 'info' | 'synthetic' | 'neutral' {
  switch (veredito) {
    case 'ASSOCIATED':
      return 'success';
    case 'NO_MATCH':
      return 'info';
    case 'INCOMPATIBLE':
      return 'danger';
    case 'INSUFFICIENT_INFORMATION':
      return 'warning';
    case 'SYNTHETIC':
      return 'synthetic';
    default:
      return 'neutral';
  }
}

/** Rotulo legivel de cada estado de fonte. */
export const ROTULO_ESTADO_FONTE: Record<string, string> = {
  AVAILABLE: 'Operacional',
  DEGRADED: 'Degradada',
  BLOCKED_AUTH: 'Bloqueada por acesso',
  NETWORK_ERROR: 'Falha de rede',
  SCHEMA_CHANGED: 'Contrato alterado',
  STALE: 'Dados defasados',
  NOT_CONFIGURED: 'Nao verificada',
  UNAVAILABLE: 'Indisponivel',
};

/** Tom do badge por estado de fonte. Nunca so cor: sempre com rotulo. */
export function tomEstadoFonte(
  estado: string,
): 'success' | 'warning' | 'danger' | 'info' | 'neutral' {
  switch (estado) {
    case 'AVAILABLE':
      return 'success';
    case 'DEGRADED':
    case 'STALE':
      return 'warning';
    case 'BLOCKED_AUTH':
      return 'danger';
    case 'NETWORK_ERROR':
      return 'danger';
    case 'SCHEMA_CHANGED':
      return 'warning';
    case 'NOT_CONFIGURED':
      return 'info';
    default:
      return 'neutral';
  }
}

export function tomEstadoIngestao(estado: string): 'success' | 'warning' | 'danger' | 'neutral' {
  switch (estado) {
    case 'COMPLETED':
      return 'success';
    case 'COMPLETED_WITH_ERRORS':
    case 'DUPLICATE':
      return 'warning';
    case 'FAILED':
      return 'danger';
    default:
      return 'neutral';
  }
}

/** `datetime-local` exige `YYYY-MM-DDTHH:mm`. */
export function paraInputDateTime(data: Date): string {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${data.getFullYear()}-${p(data.getMonth() + 1)}-${p(data.getDate())}T${p(
    data.getHours(),
  )}:${p(data.getMinutes())}`;
}
