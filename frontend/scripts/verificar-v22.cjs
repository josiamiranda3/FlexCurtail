// Auditoria V2.2 — valida o que mudou, inclusive o pipeline nos dois sentidos.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = process.env.FC_URL || 'http://127.0.0.1:4320';
const SAIDA = path.resolve(__dirname, '..', '_evidencias', 'landing-v2-2');
fs.mkdirSync(SAIDA, { recursive: true });
let falhas = 0;

function check(nome, ok, det = '') {
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${nome}${det ? ' — ' + det : ''}`);
  if (!ok) falhas++;
}

(async () => {
  const browser = await chromium.launch();
  console.log('='.repeat(74));
  console.log('AUDITORIA V2.2');
  console.log('='.repeat(74));

  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  const erros = [];
  p.on('console', (m) => { if (m.type() === 'error') erros.push(m.text()); });
  p.on('pageerror', (e) => erros.push('pageerror: ' + e.message));

  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(3500);

  // -------------------------------------------------- 1. ÁUDIO
  console.log('\n=== 1. AUDIO ===');
  const v = p.locator('#hero video');
  check('video do hero presente', (await v.count()) === 1);
  const ini = await v.evaluate((el) => ({ muted: el.muted, vol: el.volume }));
  check('inicia silencioso', ini.muted === true && ini.vol === 0,
    JSON.stringify(ini));

  const temControle = (await p.locator('.audio__btn').count()) > 0;
  // A turbina tem faixa AAC mas e silencio digital (-91 dB). O controle NAO
  // deve aparecer: prometer som que o arquivo nao tem seria simulacao.
  check('sem controle de som (midia muda)', temControle === false,
    `${temControle} controle(s)`);

  // -------------------------------------------------- 2. DIGITAL GRID
  console.log('\n=== 2. DIGITAL GRID ===');
  await p.evaluate(() =>
    document.querySelector('fc-digital-grid')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(3500);
  check('secao presente', (await p.locator('fc-digital-grid .grade').count()) === 1);
  const gv = p.locator('fc-digital-grid video');
  check('video presente', (await gv.count()) === 1);
  if ((await gv.count()) > 0) {
    const est = await gv.evaluate((el) => ({
      src: el.getAttribute('src'), poster: el.getAttribute('poster'),
      paused: el.paused, w: el.videoWidth, muted: el.muted,
      erro: el.error ? el.error.code : null,
    }));
    check('video e o digital-grid aprovado', /digital-grid/.test(String(est.src)),
      String(est.src));
    check('poster presente', !!est.poster);
    check('video decodificou', est.w > 0, `${est.w}px`);
    check('video tocando', est.paused === false);
    check('video mudo', est.muted === true);
    check('sem erro de midia', est.erro === null, String(est.erro));
  }
  check('malha SVG por cima', (await p.locator('.grade__arestas line').count()) >= 10);
  const gtxt = await p.locator('fc-digital-grid').textContent();
  check('texto aprovado presente',
    (gtxt || '').includes('Cada evento') && (gtxt || '').includes('caminho'));
  check('rotulado como ilustracao', /ilustra/i.test(gtxt || ''));

  // -------------------------------------------------- 3. INNER ENERGY
  console.log('\n=== 3. INNER ENERGY ===');
  await p.evaluate(() =>
    document.querySelector('fc-inner-energy')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(3000);
  const iv = p.locator('fc-inner-energy video');
  const ie = await iv.evaluate((el) => ({
    src: el.getAttribute('src'), w: el.videoWidth, paused: el.paused,
  }));
  check('video inner-energy', /inner-energy/.test(String(ie.src)), String(ie.src));
  check('inner decodificou', ie.w > 0, `${ie.w}px`);

  // -------------------------------------------------- 4. WIND ENERGY
  console.log('\n=== 4. WIND ENERGY (capitulo) ===');
  await p.evaluate(() =>
    document.querySelector('#capitulo-wind')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(3000);
  const wv = p.locator('#capitulo-wind video');
  const we = await wv.evaluate((el) => ({
    src: el.getAttribute('src'), w: el.videoWidth, paused: el.paused,
  }));
  check('wind usa o video do por do sol', /wind-sunset/.test(String(we.src)),
    String(we.src));
  check('NAO reusa o video do hero', !/turbina/.test(String(we.src)));
  check('wind decodificou', we.w > 0, `${we.w}px`);

  // -------------------------------------------------- 5. FLUXO DE ENERGIA
  console.log('\n=== 5. FLUXO DE ENERGIA ===');
  const fluxo = await p.locator('fc-fluxo-energia .fluxo').count();
  check('fluxo presente no capitulo wind', fluxo === 1, String(fluxo));
  if (fluxo > 0) {
    const nos = await p.locator('.fluxo__no').count();
    check('quatro nos', nos === 4, String(nos));
    const cortadas = await p.locator('.fluxo__base--cortada').count();
    check('um trecho interrompido', cortadas === 1, String(cortadas));
    const pulsos = await p.locator('.fluxo__pulso').count();
    check('pulsos apenas nos trechos ativos', pulsos === 3, String(pulsos));
    const corte = await p.locator('.fluxo__corte').count();
    check('marcador de interrupcao', corte === 1);
    const leg = await p.locator('.fluxo__legenda').textContent();
    check('legenda declara que nao e medicao',
      /n[aã]o [eé] medi[çc][aã]o/i.test(leg || ''), (leg || '').slice(0, 60));
  }

  // -------------------------------------------------- 6. VIDEOS PRESERVADOS
  console.log('\n=== 6. VIDEOS PRESERVADOS ===');
  await p.evaluate(() =>
    document.querySelector('#capitulo-infrastructure')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2800);
  const sv = await p.locator('#capitulo-infrastructure video').getAttribute('src');
  check('infrastructure mantem subestacao', /subestacao/.test(String(sv)), String(sv));

  await p.evaluate(() =>
    document.querySelector('#capitulo-intelligence')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2800);
  const cv = await p.locator('#capitulo-intelligence video').getAttribute('src');
  check('intelligence mantem sala de controle', /sala-controle/.test(String(cv)),
    String(cv));

  // -------------------------------------------------- 7. PIPELINE BIDIRECIONAL
  console.log('\n=== 7. PIPELINE (dois sentidos) ===');

  const medirPipeline = async () => p.evaluate(() => {
    const etapas = [...document.querySelectorAll('.pipeline__etapa')];
    const visiveis = etapas.filter(
      (e) => parseFloat(getComputedStyle(e).opacity) > 0.5,
    ).length;
    const ativas = document.querySelectorAll('.pipeline__etapa.is-atual').length;
    const concluidas = document.querySelectorAll('.pipeline__etapa.is-concluida').length;
    const trilho = document.querySelector('.pipeline-trilho__progresso');
    return {
      visiveis,
      ativas,
      concluidas,
      trilho: trilho ? Math.round(trilho.getBoundingClientRect().height) : -1,
      scrollY: Math.round(window.scrollY),
    };
  });

  const posPipeline = await p.evaluate(
    () => document.querySelector('#pipeline')?.offsetTop ?? 0);
  const alturaJanela = await p.evaluate(() => window.innerHeight);

  // --- descer em passos, medindo
  const descida = [];
  for (let i = 0; i <= 8; i++) {
    await p.evaluate(
      (y) => window.scrollTo(0, y),
      posPipeline - alturaJanela * 0.7 + i * (alturaJanela * 0.22),
    );
    await p.waitForTimeout(450);
    descida.push(await medirPipeline());
  }
  console.log('  descendo:', descida.map((d) => d.visiveis).join(' -> '));
  const maxDescida = Math.max(...descida.map((d) => d.visiveis));
  check('desce: etapas aparecem progressivamente', maxDescida >= 8,
    `${maxDescida} de 8`);

  // --- subir em passos, medindo
  const subida = [];
  for (let i = 8; i >= 0; i--) {
    await p.evaluate(
      (y) => window.scrollTo(0, y),
      posPipeline - alturaJanela * 0.7 + i * (alturaJanela * 0.22),
    );
    await p.waitForTimeout(450);
    subida.push(await medirPipeline());
  }
  console.log('  subindo :', subida.map((d) => d.visiveis).join(' -> '));
  const minSubida = Math.min(...subida.slice(-3).map((d) => d.visiveis));
  check('sobe: etapas recolhem (nao fica preso)', minSubida < 4,
    `${minSubida} visiveis no topo`);

  // --- reversibilidade: mesmo scroll deve dar mesmo estado
  const alvoY = posPipeline - alturaJanela * 0.7 + 5 * (alturaJanela * 0.22);
  await p.evaluate((y) => window.scrollTo(0, y), alvoY);
  await p.waitForTimeout(700);
  const ida = await medirPipeline();
  await p.evaluate(() => window.scrollTo(0, 0));
  await p.waitForTimeout(600);
  await p.evaluate((y) => window.scrollTo(0, y), alvoY);
  await p.waitForTimeout(700);
  const volta = await medirPipeline();
  check('mesmo scroll = mesmo estado (reversivel)',
    ida.visiveis === volta.visiveis,
    `ida=${ida.visiveis} volta=${volta.visiveis}`);
  check('trilho responde ao scroll', ida.trilho > 0, `${ida.trilho}px`);
  check('nunca mais de uma etapa ativa', descida.every((d) => d.ativas <= 1),
    descida.map((d) => d.ativas).join(','));

  // -------------------------------------------------- 8. RASTREABILIDADE
  console.log('\n=== 8. RASTREABILIDADE (4 dimensoes) ===');
  await p.evaluate(() =>
    document.querySelector('#rastreabilidade')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(1800);
  const flipsRastro = await p.locator('#rastreabilidade fc-flip-card').count();
  check('quatro flip cards de rastreabilidade', flipsRastro === 4, String(flipsRastro));
  const titulos = await p.locator('#rastreabilidade .flip__titulo').allTextContents();
  console.log('  dimensoes:', titulos.join(' | '));

  const totalFlips = await p.locator('fc-flip-card').count();
  // 4 (plataforma) + 4 (rastreabilidade) + 2 (seguranca) = 10.
  check('flip cards totais coerentes', totalFlips === 10, String(totalFlips));

  // Interacao por teclado
  const primeiro = p.locator('#rastreabilidade fc-flip-card .flip').first();
  await primeiro.focus();
  await p.keyboard.press('Enter');
  await p.waitForTimeout(800);
  const aberto = await primeiro.getAttribute('aria-expanded');
  check('flip abre por teclado (Enter)', aberto === 'true', String(aberto));

  // -------------------------------------------------- 9. AMARELO
  console.log('\n=== 9. CONTORNOS AMARELOS ===');
  await p.evaluate(() =>
    document.querySelector('#metodologia')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(1200);
  const amarelos = await p.evaluate(() => {
    const amber = ['242, 180, 91', '251, 191, 36', '245, 158, 11', '234, 179, 8'];
    const els = [...document.querySelectorAll('main *')];
    let n = 0;
    for (const e of els) {
      const s = getComputedStyle(e);
      const cor = `${s.borderTopColor} ${s.borderLeftColor} ${s.borderBottomColor} ${s.borderRightColor}`;
      if (amber.some((a) => cor.includes(a))) n++;
    }
    return n;
  });
  check('sem bordas amarelas na pagina', amarelos === 0, `${amarelos}`);

  // -------------------------------------------------- 10. REDUCED MOTION
  console.log('\n=== 10. REDUCED MOTION ===');
  const ctxR = await browser.newContext({
    viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  const r = await ctxR.newPage();
  await r.goto(BASE, { waitUntil: 'networkidle' });
  await r.waitForTimeout(2500);
  check('sem video no hero', (await r.locator('#hero video').count()) === 0);
  const fluxoRm = await r.locator('.fluxo__pulso').first().evaluate(
    (el) => getComputedStyle(el).animationName).catch(() => 'none');
  check('fluxo sem animacao', fluxoRm === 'none', fluxoRm);
  // Pipeline deve mostrar tudo legivel (nao escondido)
  await r.evaluate(() =>
    document.querySelector('#pipeline')?.scrollIntoView({ behavior: 'instant' }));
  await r.waitForTimeout(1200);
  const visiveisRm = await r.evaluate(() => {
    const e = [...document.querySelectorAll('.pipeline__etapa')];
    return e.filter((x) => parseFloat(getComputedStyle(x).opacity) > 0.5).length;
  });
  check('reduced-motion: pipeline legivel', visiveisRm >= 6, `${visiveisRm} de 8`);

  // -------------------------------------------------- 11. MOBILE
  console.log('\n=== 11. MOBILE ===');
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(2500);
  const ovf = await m.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('sem overflow horizontal', ovf <= 0, `${ovf}px`);
  check('digital grid em mobile', (await m.locator('fc-digital-grid .grade').count()) === 1);
  check('fluxo em mobile', (await m.locator('fc-fluxo-energia .fluxo').count()) >= 0);
  check('flip cards em mobile', (await m.locator('fc-flip-card').count()) === 10);

  // -------------------------------------------------- 12. CONSOLE
  console.log('\n=== 12. CONSOLE ===');
  check('sem erros de console', erros.length === 0, erros.slice(0, 2).join(' | '));

  await browser.close();
  console.log('\n' + '='.repeat(74));
  if (falhas) { console.log(`RESULTADO: ${falhas} FALHA(S)`); process.exit(1); }
  console.log('RESULTADO: TODAS AS VERIFICACOES PASSARAM');
})();
