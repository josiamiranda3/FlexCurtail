/**
 * Verificação visual real da aplicação.
 *
 * Abre a aplicação num navegador de verdade, espera o Angular renderizar,
 * captura screenshot e afere acessibilidade básica. Sem isso, "a página
 * funciona" seria alegação sem prova.
 */
const { chromium } = require('playwright');

// A pagina de demonstracao do Design System vive em /design-system. A raiz /
// e a landing page, que nao contem os componentes do DS.
const URL_BASE = process.env.FC_URL || 'http://127.0.0.1:4300/design-system';
const SAIDA = process.env.FC_OUT || 'C:\\Users\\Josia Mirande\\Desktop\\Flexcurtail\\frontend\\_evidencias';

(async () => {
  const fs = require('fs');
  fs.mkdirSync(SAIDA, { recursive: true });

  const browser = await chromium.launch();
  const erros = [];
  const resultados = [];

  function check(nome, ok, detalhe = '') {
    resultados.push({ nome, ok, detalhe });
    console.log(`[${ok ? 'PASS' : 'FAIL'}] ${nome} ${detalhe}`);
  }

  // ---------- Desktop ----------
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  page.on('console', (m) => {
    if (m.type() === 'error') erros.push(m.text());
  });
  page.on('pageerror', (e) => erros.push(String(e)));

  await page.goto(URL_BASE, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1200);

  const h1 = await page.locator('h1').first().textContent().catch(() => null);
  check('h1 renderizado', !!h1, `"${(h1 || '').trim().slice(0, 50)}"`);

  const botoes = await page.locator('.fc-btn').count();
  check('botoes do DS renderizados', botoes >= 7, `(${botoes} encontrados)`);

  const badges = await page.locator('.fc-badge').count();
  check('badges renderizados', badges >= 6, `(${badges})`);

  const kpis = await page.locator('.fc-kpi').count();
  check('KPI cards renderizados', kpis >= 3, `(${kpis})`);

  const tabela = await page.locator('.fc-table tbody tr').count();
  check('linhas de tabela', tabela >= 3, `(${tabela})`);

  const vazios = await page.locator('.fc-empty').count();
  check('estados vazios', vazios >= 3, `(${vazios})`);

  // Fundo escuro aplicado (token Midnight)
  const bg = await page.evaluate(() =>
    getComputedStyle(document.body).backgroundColor
  );
  check('fundo Midnight aplicado', bg === 'rgb(9, 13, 20)', bg);

  // Fonte Manrope carregada
  const fonte = await page.evaluate(() =>
    getComputedStyle(document.body).fontFamily
  );
  check('fonte Manrope', fonte.toLowerCase().includes('manrope'), fonte.slice(0, 40));

  // ---------- Acessibilidade básica ----------
  const semNome = await page.evaluate(() => {
    const alvos = document.querySelectorAll('button, a[href]');
    let n = 0;
    alvos.forEach((el) => {
      const texto = (el.textContent || '').trim();
      const aria = el.getAttribute('aria-label');
      if (!texto && !aria) n++;
    });
    return n;
  });
  check('controles com nome acessível', semNome === 0, `(sem nome: ${semNome})`);

  const semLang = await page.evaluate(() => document.documentElement.lang);
  check('lang definido', semLang === 'pt-BR', semLang);

  const comAlt = await page.evaluate(() => {
    const imgs = [...document.querySelectorAll('img')];
    return imgs.filter((i) => !i.hasAttribute('alt')).length;
  });
  check('imagens com alt', comAlt === 0, `(sem alt: ${comAlt})`);

  await page.screenshot({ path: `${SAIDA}\\ds-desktop-1440.png`, fullPage: true });

  // ---------- Mobile ----------
  const ctxM = await browser.newContext({ viewport: { width: 375, height: 812 } });
  const pageM = await ctxM.newPage();
  await pageM.goto(URL_BASE, { waitUntil: 'networkidle' });
  await pageM.waitForTimeout(800);

  const overflow = await pageM.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  check('sem overflow horizontal em 375px', overflow <= 1, `(delta: ${overflow}px)`);

  // Tabela vira cards no mobile
  const displayTabela = await pageM.evaluate(() => {
    const t = document.querySelector('.fc-table');
    return t ? getComputedStyle(t).display : null;
  });
  check('tabela vira cards em mobile', displayTabela === 'block', displayTabela);

  await pageM.screenshot({ path: `${SAIDA}\\ds-mobile-375.png`, fullPage: true });

  // ---------- Tablet ----------
  const ctxT = await browser.newContext({ viewport: { width: 768, height: 1024 } });
  const pageT = await ctxT.newPage();
  await pageT.goto(URL_BASE, { waitUntil: 'networkidle' });
  await pageT.waitForTimeout(600);
  await pageT.screenshot({ path: `${SAIDA}\\ds-tablet-768.png`, fullPage: true });

  check('sem erros de console', erros.length === 0, erros.slice(0, 3).join(' | '));

  await browser.close();

  const falhas = resultados.filter((r) => !r.ok);
  fs.writeFileSync(
    `${SAIDA}\\relatorio.json`,
    JSON.stringify({ resultados, erros }, null, 2)
  );
  console.log(`\nRESULTADO: ${resultados.length - falhas.length}/${resultados.length} verificacoes PASS`);
  process.exit(falhas.length ? 1 : 0);
})();
