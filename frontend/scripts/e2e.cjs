/**
 * Teste end-to-end real: navegador -> frontend -> proxy -> API -> PostgreSQL.
 *
 * Percorre o fluxo completo descrito na especificação e falha se qualquer
 * etapa falhar. Não usa mock em nenhum ponto.
 */
const { chromium } = require('playwright');

const BASE = process.env.FC_URL || 'http://127.0.0.1:4300';

// ---------------------------------------------------------------------------
// Guarda de isolamento: aborta ANTES de qualquer escrita se a API apontar para
// o banco original. O E2E cria cenarios e calculos reais; rodar contra o
// original contamina o banco de referencia.
//
// Assinatura do original: 222.096 eventos + 7.546 reconciliacoes.
// Um banco isolado tem numeros diferentes (dump restaurado).
// ---------------------------------------------------------------------------
async function garantirBancoIsolado(page, BASE) {
  // Autentica ANTES de verificar. `/reconciliations` exige sessão: sem login a
  // resposta é 401, `total` fica null e a guarda passaria em branco — foi
  // exatamente o que aconteceu em 28/11 e contaminou o original duas vezes.
  const ctx = page.context();

  const login = await ctx.request.post(`${BASE}/api/v1/auth/login`, {
    data: { email: 'demo@flexcurtail.test', senha: 'demo12345' },
  });

  if (!login.ok()) {
    console.error('');
    console.error('='.repeat(70));
    console.error('ABORTADO: nao foi possivel autenticar para verificar o banco.');
    console.error(`  POST /auth/login -> HTTP ${login.status()}`);
    console.error('');
    console.error('Sem essa verificacao nao ha como garantir que o E2E nao');
    console.error('escrevera no banco original. Abortando por seguranca.');
    console.error('='.repeat(70));
    process.exit(2);
  }

  const r = await ctx.request.get(
    `${BASE}/api/v1/reconciliations?pageSize=1`,
  );

  if (!r.ok()) {
    console.error('');
    console.error('='.repeat(70));
    console.error(`ABORTADO: /reconciliations respondeu HTTP ${r.status()}.`);
    console.error('Nao ha como verificar qual banco esta em uso.');
    console.error('='.repeat(70));
    process.exit(2);
  }

  const corpo = await r.json();
  const total = corpo.total ?? null;

  // Assinatura do banco original: 7.546 reconciliacoes.
  if (total === 7546) {
    console.error('');
    console.error('='.repeat(70));
    console.error('ABORTADO: a API responde com a assinatura do BANCO ORIGINAL');
    console.error('  total de reconciliacoes = 7546 (original)');
    console.error('');
    console.error('O E2E escreve dados reais (cenarios, calculos, auditoria).');
    console.error('Rodar contra o original contamina o banco de referencia.');
    console.error('');
    console.error('Use o runner isolado:');
    console.error('  powershell -File scripts/e2e-isolado.ps1');
    console.error('='.repeat(70));
    process.exit(2);
  }

  return total;
}

const EMAIL = 'demo@flexcurtail.test';
const SENHA = 'demo12345';
const SAIDA = 'C:\\Users\\Josia Mirande\\Desktop\\Flexcurtail\\frontend\\_evidencias';

(async () => {
  const fs = require('fs');
  fs.mkdirSync(SAIDA, { recursive: true });

  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();

  const erros = [];
  page.on('console', (m) => {
    if (m.type() === 'error') erros.push(m.text());
  });
  page.on('pageerror', (e) => erros.push(String(e)));

  const resultados = [];
  function check(nome, ok, detalhe = '') {
    resultados.push({ nome, ok, detalhe });
    console.log(`[${ok ? 'PASS' : 'FAIL'}] ${nome}${detalhe ? ' — ' + detalhe : ''}`);
  }

  // ---------------------------------------------------- 1. LANDING
  await page.goto(BASE, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  // Guarda: aborta antes de qualquer escrita se a API for o banco original.
  const totalIsolado = await garantirBancoIsolado(page, BASE);
  console.log("  banco alvo: " + totalIsolado + " reconciliacoes");

  const h1Landing = await page.locator('main h1').first().textContent().catch(() => '');
  check('landing: hero renderizado', !!h1Landing && h1Landing.length > 20,
    `"${(h1Landing || '').trim().slice(0, 60)}…"`);

  // As secoes sao identificadas por `data-secao`. Contar <section> aceitaria
  // qualquer estrutura; nomear cada uma exige que TODAS existam.
  const SECOES_ESPERADAS = [
    'hero',
    'capitulos',
    'problema',
    'curtailment',
    'plataforma',
    'como-funciona',
    'pipeline',
    'inteligencia',
    'rastreabilidade',
    'metodologia',
    'fontes',
    'seguranca',
    'cta',
    'footer',
  ];

  const secoesEncontradas = [];
  for (const nome of SECOES_ESPERADAS) {
    const n = await page.locator(`[data-secao="${nome}"]`).count();
    if (n > 0) secoesEncontradas.push(nome);
    else console.log(`       secao ausente: ${nome}`);
  }
  check(
    'landing: 14 secoes nomeadas presentes',
    secoesEncontradas.length === 14,
    `${secoesEncontradas.length}/13: ${secoesEncontradas.join(', ')}`,
  );

  // Ordem visual: a primeira secao e o hero, a ultima e o footer.
  const ordem = await page.evaluate(() =>
    [...document.querySelectorAll('[data-secao]')].map((e) =>
      e.getAttribute('data-secao'),
    ),
  );
  check(
    'landing: ordem das secoes correta',
    ordem[0] === 'hero' && ordem[ordem.length - 1] === 'footer' && ordem.length === 14,
    `${ordem.length} secoes, primeira=${ordem[0]}, ultima=${ordem[ordem.length - 1]}`,
  );


  // Troca de experiencia
  // Vídeo do hero: mídia real, muda, em loop, com poster.
  const videoHero = page.locator('#hero video');
  const temVideo = (await videoHero.count()) === 1;
  check('hero: video presente', temVideo);
  if (temVideo) {
    const estado = await videoHero.evaluate((v) => ({
      src: v.getAttribute('src'),
      poster: v.getAttribute('poster'),
      muted: v.muted,
      loop: v.loop,
      playsinline: v.hasAttribute('playsinline'),
      paused: v.paused,
      largura: v.videoWidth,
    }));
    check('hero: video local', String(estado.src).startsWith('assets/midia/'),
      String(estado.src));
    check('hero: video com poster', !!estado.poster);
    check('hero: video mudo e em loop', estado.muted && estado.loop);
    check('hero: video com playsinline', estado.playsinline);
    check('hero: video decodificou', estado.largura > 0, `${estado.largura}px`);
  }

  // Controle de pausa acessível.
  const controle = page.locator('.cena__pausa').first();
  if ((await controle.count()) > 0) {
    const rotulo = await controle.getAttribute('aria-label');
    check('hero: controle de pausa tem nome acessivel', !!rotulo, rotulo || '');
    await controle.click();
    await page.waitForTimeout(300);
    const pausadoAgora = await videoHero.evaluate((v) => v.paused);
    check('hero: controle pausa o video', pausadoAgora === true,
      `paused=${pausadoAgora}`);
  } else {
    check('hero: controle de pausa presente', false);
  }

  // Capítulos: três, com mídia própria e navegação.
  const caps = await page.locator('.cena-capitulo').count();
  check('capitulos: tres capitulos', caps === 3, `${caps}`);
  const rotulosCaps = await page.locator('.cena-capitulo__rotulo').allTextContents();
  check('capitulos: Wind Energy', rotulosCaps.some((r) => /Wind Energy/i.test(r)),
    rotulosCaps.join(' | '));
  check('capitulos: Energy Infrastructure',
    rotulosCaps.some((r) => /Infrastructure/i.test(r)));
  check('capitulos: Energy Intelligence',
    rotulosCaps.some((r) => /Intelligence/i.test(r)));
  const navCaps = await page.locator('.capitulos__nav-item').count();
  check('capitulos: navegacao presente', navCaps === 3, `${navCaps}`);

  // Identidade: marca e ausência de referência promocional.
  const marca = await page.locator('.hero__marca').textContent();
  check('hero: marca FlexCurtail Energy Intelligence',
    /FlexCurtail\s*·\s*Energy Intelligence/.test(marca || ''), (marca || '').trim());
  const corpoTexto = await page.locator('body').textContent();
  check('landing: sem referencia ao Hack Brasil',
    !/Hack Brasil/i.test(corpoTexto || ''));

  await page.screenshot({ path: `${SAIDA}\\e2e-01-landing.png`, fullPage: false });

  // ---------------------------------------------------- 2. LOGIN
  await page.goto(`${BASE}/entrar`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(600);
  const tituloLogin = await page.locator('h1').first().textContent().catch(() => '');
  check('login: pagina carregada', (tituloLogin || '').includes('Acessar'), (tituloLogin || '').trim());

  await page.fill('input#email', EMAIL);
  await page.fill('input#senha', SENHA);
  await page.click('button[type=submit]');
  await page.waitForURL('**/app/overview', { timeout: 20000 }).catch(() => {});
  await page.waitForTimeout(1500);

  check('login: redirecionou para /app/overview', page.url().includes('/app/overview'), page.url());

  // ---------------------------------------------------- 3. OVERVIEW
  // Espera o primeiro KPI renderizar (dados chegam por HTTP).
  await page
    .waitForSelector('.fc-kpi', { timeout: 25000 })
    .catch(() => console.log('       timeout: nenhum .fc-kpi renderizou'));
  const kpis = await page.locator('.fc-kpi').count();
  check('overview: KPIs renderizados', kpis >= 4, `${kpis} KPIs`);

  const valorEventos = await page.locator('.fc-kpi__value').first().textContent().catch(() => '');
  check('overview: KPI reflete dados reais (>0)', (valorEventos || '').replace(/\D/g,'') !== '' && Number((valorEventos || '').replace(/\D/g,'')) > 0, (valorEventos || '').trim());

  await page.screenshot({ path: `${SAIDA}\\e2e-02-overview.png` });

  // ---------------------------------------------------- 4. EVENTOS
  await page.goto(`${BASE}/app/eventos`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);

  const linhas = await page.locator('.fc-table tbody tr').count();
  check('eventos: linhas carregadas da API', linhas > 0, `${linhas} linhas`);

  const totalTexto = await page.locator('.fc-pag__info').textContent().catch(() => '');
  check('eventos: paginacao com total', (totalTexto || '').includes('de'), (totalTexto || '').trim());

  // Filtro por subsistema (espera o select existir: a pagina carrega assincrona)
  await page.waitForSelector('select#filtro-subsistema', { timeout: 20000 });
  await page.selectOption('select#filtro-subsistema', 'NE');
  await page.waitForTimeout(1500);
  const totalNE = await page.locator('.fc-pag__info').textContent().catch(() => '');
  check('eventos: filtro altera resultado', (totalNE || '') !== (totalTexto || ''),
    `antes="${(totalTexto || '').trim()}" depois="${(totalNE || '').trim()}"`);

  // Busca
  await page.waitForSelector('input.fc-search__input', { timeout: 20000 });
  await page.fill('input.fc-search__input', 'CJU');
  await page.waitForTimeout(1800);
  const totalBusca = await page.locator('.fc-pag__info').textContent().catch(() => '');
  check('eventos: busca executada', !!totalBusca, (totalBusca || '').trim());

  await page.screenshot({ path: `${SAIDA}\\e2e-03-eventos.png` });

  // ---------------------------------------------------- 5. PRECOS
  await page.goto(`${BASE}/app/precos`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);
  const linhasPrecos = await page.locator('.fc-table tbody tr').count();
  check('precos: linhas carregadas', linhasPrecos > 0, `${linhasPrecos} linhas`);

  // O tipo de preco deve estar SEMPRE explicito e CMO/PLD nao se misturam.
  const corpoTodos = await page.locator('.fc-table tbody').textContent().catch(() => '');
  check(
    'precos: tipo explicito na listagem',
    /CMO|PLD/.test(corpoTodos || ''),
    (corpoTodos || '').trim().slice(0, 40),
  );

  // Filtra por PLD: todas as linhas devem ser PLD.
  await page.selectOption('select#preco-tipo', 'PLD');
  await page.waitForTimeout(1500);
  const corpoPld = await page.locator('.fc-table tbody').textContent().catch(() => '');
  check(
    'precos: filtro PLD retorna apenas PLD',
    (corpoPld || '').includes('PLD') && !(corpoPld || '').includes('CMO'),
    `linhas PLD: ${await page.locator('.fc-table tbody tr').count()}`,
  );

  // Filtra por CMO: todas as linhas devem ser CMO, e nenhuma PLD.
  await page.selectOption('select#preco-tipo', 'CMO');
  await page.waitForTimeout(1500);
  const corpoCmo = await page.locator('.fc-table tbody').textContent().catch(() => '');
  check(
    'precos: filtro CMO retorna apenas CMO',
    (corpoCmo || '').includes('CMO') && !(corpoCmo || '').includes('PLD'),
    `linhas CMO: ${await page.locator('.fc-table tbody tr').count()}`,
  );

  // ---------------------------------------------------- 6. RECONCILIACAO
  await page.goto(`${BASE}/app/reconciliacao`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);

  const abas = await page.locator('.fc-tabs__tab').count();
  check('reconciliacao: 6 abas (todas + 5 vereditos)', abas === 6, `${abas} abas`);

  const linhasRec = await page.locator('.fc-table tbody tr').count();
  check('reconciliacao: associacoes carregadas', linhasRec > 0, `${linhasRec} linhas`);

  // Abre detalhe e verifica evidencias
  await page
    .waitForSelector('.fc-table tbody tr', { timeout: 25000 })
    .catch(() => console.log('       timeout: nenhuma linha de reconciliacao'));
  await page.locator('.fc-table tbody tr').first().click();
  // Espera o drawer terminar de carregar as evidencias.
  await page
    .waitForSelector('.evid__item', { timeout: 25000 })
    .catch(() => console.log('       timeout: evidencias nao renderizaram'));
  await page.waitForTimeout(1200);
  const evidencias = await page.locator('.evid__item').count();
  check('reconciliacao: drawer com evidencias', evidencias > 0, `${evidencias} evidencias`);

  await page.screenshot({ path: `${SAIDA}\\e2e-04-reconciliacao.png` });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(400);

  // ---------------------------------------------------- 7. CENARIO + CALCULO
  await page.goto(`${BASE}/app/cenarios`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);

  await page.locator('fc-button').first().click();
  await page.waitForTimeout(2000);
  const modalAberto = await page.locator('.fc-modal').count();
  check('cenarios: modal de criacao abre', modalAberto > 0);

  // As associacoes vem por HTTP ao abrir o modal: esperar a lista popular.
  await page
    .waitForFunction(
      () => {
        const sel = document.querySelector('select#cen-assoc');
        return sel !== null && sel.options.length > 1;
      },
      { timeout: 25000 },
    )
    .catch(() => console.log('       timeout: seletor de associacoes vazio'));
  const opcoes = await page.locator('select#cen-assoc option').count();
  check('cenarios: associacoes reais no seletor', opcoes > 1, `${opcoes - 1} associacoes`);

  if (opcoes > 1) {
    const nomeUnico = 'E2E ' + Date.now();
    await page.fill('input#cen-nome', nomeUnico);
    const primeiraOpcao = await page.locator('select#cen-assoc option').nth(1).getAttribute('value');
    await page.selectOption('select#cen-assoc', primeiraOpcao);
    await page.fill('input#cen-percentual', '25');
    // Clica no botao do footer do modal
    await page.locator('.fc-modal__footer fc-button').last().click();
    // O toast e transitorio: um sleep fixo pode coincidir com a expiracao e
    // falhar sem defeito real. Espera o proprio elemento aparecer.
    const toastApareceu = await page
      .locator('.fc-toast')
      .first()
      .waitFor({ state: 'visible', timeout: 8000 })
      .then(() => true)
      .catch(() => false);
    const toast = await page.locator('.fc-toast').count();
    check(
      'cenarios: cenario criado (toast)',
      toastApareceu || toast > 0,
      `${toast} toast`,
    );

    // Executa calculo
    await page.goto(`${BASE}/app/cenarios`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(1200);
    const linhasCen = await page.locator('.fc-table tbody tr').count();
    check('cenarios: listagem atualizada', linhasCen > 0, `${linhasCen} cenarios`);

    if (linhasCen > 0) {
      await page.locator('.fc-table tbody tr').first().click();
      await page.waitForTimeout(1500);
      const drawer = await page.locator('.fc-modal').count();
      check('cenarios: drawer de detalhe abre', drawer > 0);

      const btnExec = page.locator('.fc-modal__body fc-button').last();
      await btnExec.click();
      await page.waitForTimeout(3000);
      const sucesso = await page.locator('.fc-alert--success').count();
      check('calculos: execucao retornou resultado', sucesso > 0, `${sucesso}`);
      await page.screenshot({ path: `${SAIDA}\\e2e-05-calculo.png` });
    }
  }

  // ---------------------------------------------------- 8. CALCULOS + MEMORIA
  await page.goto(`${BASE}/app/calculos`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);
  const linhasCalc = await page.locator('.fc-table tbody tr').count();
  check('calculos: listagem carregada', linhasCalc > 0, `${linhasCalc} calculos`);

  if (linhasCalc > 0) {
    await page.locator('.fc-table tbody tr').first().click();
    await page.waitForTimeout(1500);
    const hash = await page.locator('.detalhe__hash').textContent().catch(() => '');
    check('memoria: hash SHA-256 exibido', (hash || '').trim().length === 64,
      `${(hash || '').trim().length} chars`);

    const formula = await page.locator('.formula').textContent().catch(() => '');
    check('memoria: formula exibida', (formula || '').trim().length > 10,
      (formula || '').trim().slice(0, 40));

    const limitacoes = await page.locator('.limitacoes li').count();
    check('memoria: limitacoes declaradas', limitacoes > 0, `${limitacoes}`);

    await page.screenshot({ path: `${SAIDA}\\e2e-06-memoria.png` });
    await page.keyboard.press('Escape');
  }

  // ---------------------------------------------------- 9. AUDITORIA
  await page.goto(`${BASE}/app/auditoria`, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1800);
  const alertaAud = await page.locator('.fc-alert').first().textContent().catch(() => '');
  const textoAud = (alertaAud || '').trim();

  // Cadeia VALIDA COM ZERO EVENTOS nao comprova auditoria operacional.
  const eventosVerificados = Number((textoAud.match(/(\d+)\s+eventos?/) || [])[1] || 0);
  check(
    'auditoria: cadeia verificada com eventos reais',
    textoAud.includes('integra') && eventosVerificados > 0,
    `${eventosVerificados} eventos verificados`,
  );

  const linhasAud = await page.locator('.fc-table tbody tr').count();
  check('auditoria: eventos listados na interface', linhasAud > 0, `${linhasAud} linhas`);

  await page.screenshot({ path: `${SAIDA}\\e2e-07-auditoria.png` });

  // ------------------------------------------- 10. DEMAIS PAGINAS
  const PAGINAS_OPERACIONAIS = [
    ['/app/overview', 'Visao geral'],
    ['/app/eventos', 'Eventos'],
    ['/app/fontes', 'Fontes de dados'],
    ['/app/ingestoes', 'Ingestoes'],
    ['/app/precos', 'Precos'],
    ['/app/reconciliacao', 'Reconciliacao'],
    ['/app/cenarios', 'Cenarios'],
    ['/app/calculos', 'Calculos'],
    ['/app/execucoes', 'Execucoes'],
    ['/app/auditoria', 'Auditoria'],
    ['/app/configuracoes', 'Configuracoes'],
    ['/app/perfil', 'Perfil e permissoes'],
  ];

  const titulosVistos = new Map();
  for (const [rota, esperado] of PAGINAS_OPERACIONAIS) {
    await page.goto(BASE + rota, { waitUntil: 'networkidle' });
    await page.waitForTimeout(700);
    const h1 = (await page.locator('h1').first().textContent().catch(() => '')) || '';
    const temErro = await page.locator('.fc-alert--danger').count();
    titulosVistos.set(rota, h1.trim());
    check(
      `pagina ${rota}: funcional`,
      h1.trim().length > 0 && temErro === 0,
      h1.trim(),
    );
  }

  check(
    '12 paginas operacionais navegaveis',
    titulosVistos.size === 12,
    `${titulosVistos.size} rotas`,
  );

  // Rotas distintas NAO podem renderizar o mesmo titulo (fontes != ingestoes).
  const titulos = [...titulosVistos.values()];
  const unicos = new Set(titulos);
  check(
    'paginas operacionais sao distintas entre si',
    unicos.size === titulos.length,
    `${unicos.size} titulos unicos de ${titulos.length}`,
  );

  check(
    'fontes e ingestoes tem conteudo diferente',
    titulosVistos.get('/app/fontes') !== titulosVistos.get('/app/ingestoes'),
    `fontes="${titulosVistos.get('/app/fontes')}" ingestoes="${titulosVistos.get('/app/ingestoes')}"`,
  );

  // ------------------------------------------- 11. RESPONSIVO
  const ctxM = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const pageM = await ctxM.newPage();
  await pageM.goto(`${BASE}/entrar`, { waitUntil: 'networkidle' });
  await pageM.waitForTimeout(600);
  await pageM.fill('input#email', EMAIL);
  await pageM.fill('input#senha', SENHA);
  await pageM.click('button[type=submit]');
  await pageM.waitForURL('**/app/overview', { timeout: 20000 }).catch(() => {});
  await pageM.waitForTimeout(1800);

  const overflow = await pageM.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('mobile: sem overflow horizontal', overflow <= 1, `${overflow}px`);

  const menuBtn = await pageM.locator('.shell__menu-btn').isVisible().catch(() => false);
  check('mobile: botao de menu visivel', menuBtn === true);

  await pageM.screenshot({ path: `${SAIDA}\\e2e-08-mobile.png`, fullPage: false });

  // Drawer mobile
  if (menuBtn) {
    await pageM.click('.shell__menu-btn');
    await pageM.waitForTimeout(500);
    const drawer = await pageM.locator('.shell__drawer').count();
    check('mobile: drawer de navegacao abre', drawer > 0);
    await pageM.keyboard.press('Escape').catch(() => {});
  }

  // ------------------------------------------- 12. CONSOLE
  check('sem erros de console', erros.length === 0, erros.slice(0, 2).join(' | ').slice(0, 120));

  await browser.close();

  const falhas = resultados.filter((r) => !r.ok);
  fs.writeFileSync(`${SAIDA}\\e2e-relatorio.json`,
    JSON.stringify({ resultados, erros }, null, 2));

  console.log(`\n=========================================`);
  console.log(`RESULTADO E2E: ${resultados.length - falhas.length}/${resultados.length} PASS`);
  if (falhas.length) {
    console.log('FALHAS:');
    falhas.forEach((f) => console.log(`  - ${f.nome}: ${f.detalhe}`));
  }
  process.exit(falhas.length ? 1 : 0);
})();
