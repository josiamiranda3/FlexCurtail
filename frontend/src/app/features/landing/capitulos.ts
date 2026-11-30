/** Mídia audiovisual de uma cena. */
export interface MidiaCena {
  /** Vídeo desktop (16:9). */
  readonly video: string;
  /** Vídeo mobile (retrato). Opcional — cai no desktop se ausente. */
  readonly videoMobile?: string;
  readonly poster: string;
  readonly posterMobile?: string;
  /** O vídeo tem faixa de áudio original? Verificado com ffprobe. */
  readonly temAudio: boolean;
  /** Descrição do conteúdo visual, para leitores de tela. */
  readonly alt: string;
}

/** Um capítulo da narrativa audiovisual. */
export interface Capitulo {
  readonly id: 'wind' | 'infrastructure' | 'intelligence';
  readonly rotulo: string;
  readonly numero: string;
  readonly titulo: string;
  readonly descricao: string;
  readonly topicos: readonly string[];
  readonly midia: MidiaCena;
  readonly acao?: { readonly rotulo: string; readonly href: string };
}

/**
 * A mídia da turbina, compartilhada entre Hero e capítulo Wind Energy.
 *
 * É **um único arquivo**. O que muda é o tratamento: no Hero o recorte é amplo
 * e o vídeo escala com parallax; no capítulo o recorte é fechado, com máscara
 * e enquadramento diferentes.
 */
export const MIDIA_TURBINA: MidiaCena = {
  video: 'assets/midia/turbina.mp4',
  videoMobile: 'assets/midia/turbina-mobile.mp4',
  poster: 'assets/midia/turbina.jpg',
  posterMobile: 'assets/midia/turbina-mobile.jpg',
  /*
   * A faixa AAC existe, mas é SILÊNCIO DIGITAL: `volumedetect` retorna
   * mean_volume = max_volume = -91.0 dB, tanto no arquivo otimizado quanto no
   * original do Pexels. Marcar `true` fazia o controle aparecer e prometer um
   * som que o arquivo não contém.
   */
  temAudio: false,
  alt:
    'Plano aproximado de uma turbina eólica em movimento: as pás giram ' +
    'lentamente contra um céu nublado.',
};

/**
 * Os três capítulos.
 *
 * Ordem narrativa: o vento (recurso) → a infraestrutura (sistema) → a
 * inteligência (decisão).
 */
export const CAPITULOS: readonly Capitulo[] = [
  {
    id: 'wind',
    rotulo: 'Wind Energy',
    numero: '01',
    titulo: 'A geração que não chega ao sistema',
    descricao:
      'Parques eólicos geram, mas parte dessa energia não é entregue por ' +
      'restrição operativa. É o constrained-off: a usina existe, o vento ' +
      'existe, e a energia não vira injeção.',
    topicos: [
      'Geração renovável',
      'Restrição de geração',
      'Energia não gerada',
      'Contexto operacional',
    ],
    // Opção B aprovada: parque eólico ao pôr do sol (Pexels 37606002).
    // Não repete o close de turbina do Hero.
    midia: {
      video: 'assets/midia/wind-sunset.mp4',
      poster: 'assets/midia/wind-sunset.jpg',
      posterMobile: 'assets/midia/wind-sunset-mobile.jpg',
      temAudio: false,
      alt:
        'Vista ampla de um parque eólico ao pôr do sol: turbinas em ' +
        'silhueta contra céu dramático, com as pás em movimento.',
    },
    acao: { rotulo: 'Ver eventos', href: '#curtailment' },
  },
  {
    id: 'infrastructure',
    rotulo: 'Energy Infrastructure',
    numero: '02',
    titulo: 'O caminho entre a usina e a carga',
    descricao:
      'Transmissão e distribuição conectam ativos a quatro subsistemas. ' +
      'A restrição não respeita fronteira elétrica — e o dado também não.',
    topicos: [
      'Transmissão',
      'Distribuição',
      'Integração entre ativos',
      'Subsistemas interligados',
    ],
    midia: {
      video: 'assets/midia/subestacao.mp4',
      poster: 'assets/midia/subestacao.jpg',
      posterMobile: 'assets/midia/subestacao-mobile.jpg',
      temAudio: false,
      alt:
        'Vista aérea de uma subestação elétrica de grande porte, com ' +
        'transformadores, barramentos e torres de transmissão.',
    },
  },
  {
    id: 'intelligence',
    rotulo: 'Energy Intelligence',
    numero: '03',
    titulo: 'A evidência que sustenta a decisão',
    descricao:
      'Cruzar restrição e preço exige cinco evidências obrigatórias, um ' +
      'veredito e memória de cálculo verificável. Sem isso, o número é ' +
      'opinião com casas decimais.',
    topicos: [
      'Reconciliação',
      'Evidências',
      'Preços de referência',
      'Auditoria e rastreabilidade',
    ],
    midia: {
      video: 'assets/midia/sala-controle.mp4',
      poster: 'assets/midia/sala-controle.jpg',
      posterMobile: 'assets/midia/sala-controle-mobile.jpg',
      temAudio: false,
      alt:
        'Sala de controle com operadores diante de múltiplas telas de ' +
        'monitoramento de dados.',
    },
    acao: { rotulo: 'Ver metodologia', href: '#metodologia' },
  },
];

/** Números medidos do produto — não estimativas de marketing. */
export const FATOS = [
  { valor: '222.096', rotulo: 'eventos de restrição' },
  { valor: '5', rotulo: 'evidências por decisão' },
  { valor: 'SHA-256', rotulo: 'em cada elo da trilha' },
] as const;
