// Auditoria objetiva do refinamento V2.1.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = process.env.FC_URL || 'http://127.0.0.1:4310';
const SAIDA = path.resolve(__dirname, '..', '_evidencias', 'landing-v2-1');
fs.mkdirSync(SAIDA, { recursive: true });
let falhas = 0;

function check(nome, ok, det = '') {
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${nome}${det ? ' — ' + det : ''}`);
  if (!ok) falhas++;
}

(async () => {
  const browser = await chromium.launch();
  console.log('='.repeat(74));
  console.log('AUDITORIA V2.1');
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
  const ini = await v.evaluate((el) => ({ muted: el.muted, vol: el.volume }));
  check('inicia silencioso', ini.muted === true && ini.vol === 0,
    JSON.stringify(ini));

  const btn = p.locator('.audio__btn').first();
  await btn.click();
  await p.waitForTimeout(1600);
  const ativo = await v.evaluate((el) => ({
    muted: el.muted, vol: el.volume, decoded: el.webkitAudioDecodedByteCount,
  }));
  check('ativacao produz som real', ativo.muted === false && ativo.vol > 0
    && ativo.decoded > 0, JSON.stringify(ativo));

  const slider = p.locator('.audio__volume input');
  await slider.fill('35');
  await slider.dispatchEvent('input');
  await p.waitForTimeout(400);
  const vol35 = await v.evaluate((el) => el.volume);
  check('volume aplicado ao elemento', Math.abs(vol35 - 0.35) < 0.06, String(vol35));
  await btn.click();
  await p.waitForTimeout(400);
  const off = await v.evaluate((el) => el.muted);
  check('desativacao imediata', off === true);

  // -------------------------------------------------- 2. DIGITAL GRID
  console.log('\n=== 2. DIGITAL GRID ===');
  const grade = await p.locator('fc-digital-grid .grade').count();
  check('secao presente', grade === 1, String(grade));
  const arestas = await p.locator('.grade__arestas line').count();
  check('malha com arestas', arestas >= 15, `${arestas} arestas`);
  const nos = await p.locator('.grade__nos circle').count();
  check('nos da malha', nos >= 13, `${nos}`);
  const pulsos = await p.locator('.grade__pulso').count();
  check('pulsos de fluxo', pulsos === 3, String(pulsos));
  const animGrade = await p.locator('.grade__arestas line').first().evaluate(
    (el) => getComputedStyle(el).animationName);
  check('fluxo animado', animGrade !== 'none', animGrade);
  const gradeTexto = await p.locator('fc-digital-grid').textContent();
  check('rotulado como ilustracao',
    /ilustra[cç][aã]o conceitual/i.test(gradeTexto || ''));

  // -------------------------------------------------- 3. INNER ENERGY
  console.log('\n=== 3. INNER ENERGY ===');
  const inner = await p.locator('fc-inner-energy .inner').count();
  check('secao presente', inner === 1, String(inner));
  await p.evaluate(() =>
    document.querySelector('fc-inner-energy')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(3000);
  const iv = p.locator('fc-inner-energy video');
  check('video presente', (await iv.count()) === 1);
  if ((await iv.count()) > 0) {
    const est = await iv.evaluate((el) => ({
      src: el.getAttribute('src'), poster: el.getAttribute('poster'),
      paused: el.paused, w: el.videoWidth, muted: el.muted,
    }));
    check('video e o eolico aprovado', /inner-energy/.test(String(est.src)),
      String(est.src));
    check('poster presente', !!est.poster);
    check('video decodificou', est.w > 0, `${est.w}px`);
    check('video mudo (decorativo)', est.muted === true);
  }
  const etapasFluxo = await p.locator('.fluxo-etapa').count();
  check('fluxo conceitual com 4 etapas', etapasFluxo === 4, String(etapasFluxo));
  const notaFluxo = await p.locator('.inner__nota').textContent();
  check('fluxo rotulado como conceitual',
    /n[aã]o representa telemetria/i.test(notaFluxo || ''));

  // -------------------------------------------------- 4. FLIP CARDS
  console.log('\n=== 4. FLIP CARDS ===');
  const flips = await p.locator('fc-flip-card').count();
  check('8 flip cards aplicados', flips === 8, String(flips));

  await p.evaluate(() =>
    document.querySelector('#plataforma')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(1800);
  const primeiro = p.locator('fc-flip-card').first();
  const antesFlip = await primeiro.locator('.flip').getAttribute('aria-expanded');
  check('inicia na frente', antesFlip === 'false', String(antesFlip));
  const tituloFrente = await primeiro.locator('.flip__titulo').textContent();
  await primeiro.locator('.flip').click();
  await p.waitForTimeout(900);
  const depoisFlip = await primeiro.locator('.flip').getAttribute('aria-expanded');
  check('clique revela o verso', depoisFlip === 'true', String(depoisFlip));
  const versoVisivel = await primeiro.locator('.flip__detalhe').isVisible();
  check('conteudo do verso visivel', versoVisivel);
  const detalheTxt = await primeiro.locator('.flip__detalhe').textContent();
  check('verso tem conteudo real', (detalheTxt || '').length > 80,
    `${(detalheTxt || '').length} chars`);
  await primeiro.locator('.flip').click();
  await p.waitForTimeout(700);
  const voltou = await primeiro.locator('.flip').getAttribute('aria-expanded');
  check('clique retorna a frente', voltou === 'false', String(voltou));

  // -------------------------------------------------- 5. PIPELINE
  console.log('\n=== 5. PIPELINE ===');
  const etapas = await p.locator('.pipeline__etapa').count();
  check('oito etapas', etapas === 8, String(etapas));
  await p.evaluate(() =>
    document.querySelector('#pipeline')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2500);
  const comTrilho = await p.locator('.pipeline-trilho__progresso').count();
  check('trilho de progresso', comTrilho === 1);
  const alturaTrilho = await p.locator('.pipeline-trilho__progresso').evaluate(
    (el) => el.getBoundingClientRect().height);
  check('trilho avancou com a rolagem', alturaTrilho > 5,
    `${Math.round(alturaTrilho)}px`);
  const comDestaque = await p.locator('.pipeline__etapa.is-atual').count();
  check('etapa atual destacada', comDestaque >= 1, String(comDestaque));
  // Ordem dos numeros deve ser 01..08
  const nums = await p.locator('.pipeline__n').allTextContents();
  check('ordem 01..08', nums.join(',') === '01,02,03,04,05,06,07,08',
    nums.join(','));

  // -------------------------------------------------- 6. AMARELO
  console.log('\n=== 6. CONTORNOS AMARELOS ===');
  await p.evaluate(() =>
    document.querySelector('#metodologia')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(1200);
  const amarelos = await p.evaluate(() => {
    const amber = ['242, 180, 91', '251, 191, 36', '245, 158, 11'];
    const els = [...document.querySelectorAll('#metodologia *, #seguranca *, .aviso-limite, .aviso-limite *')];
    let n = 0;
    for (const e of els) {
      const s = getComputedStyle(e);
      const cor = `${s.borderTopColor} ${s.borderLeftColor} ${s.borderBottomColor} ${s.borderRightColor}`;
      if (amber.some((a) => cor.includes(a))) n++;
    }
    return n;
  });
  check('sem bordas amarelas na metodologia/limites', amarelos === 0,
    `${amarelos} elemento(s)`);

  // -------------------------------------------------- 7. ESTADOS
  console.log('\n=== 7. PALETA DOS ESTADOS ===');
  // Os badges vivem na tabela de fontes: precisa rolar ate la para renderizar.
  await p.evaluate(() =>
    document.querySelector('#fontes')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(1500);
  // A classe vive no <span> interno, nao no host <fc-badge>.
  const tons = await p.evaluate(() => {
    const b = [...document.querySelectorAll('#fontes span.fc-badge')];
    const mapa = {};
    for (const el of b) {
      const cls = [...el.classList].find(
        (c) => c.startsWith('fc-badge--') && c !== 'fc-badge--sm' && c !== 'fc-badge--md',
      );
      if (cls && !mapa[cls]) mapa[cls] = getComputedStyle(el).color;
    }
    return mapa;
  });
  const tVal = tons['fc-badge--validada'];
  const tOp = tons['fc-badge--operacional'];
  check('badge validada existe', !!tVal, String(tVal));
  check('badge operacional existe', !!tOp, String(tOp));
  check('validada e operacional tem cores distintas',
    tVal !== tOp && !!tVal && !!tOp, `${tVal} vs ${tOp}`);
  const tSin = tons['fc-badge--synthetic'];
  check('sintetico sem violeta', !!tSin && !/138, 92, 246|167, 139, 250/.test(tSin),
    String(tSin));

  // -------------------------------------------------- 8. REDUCED MOTION
  console.log('\n=== 8. REDUCED MOTION ===');
  const ctxR = await browser.newContext({
    viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  const r = await ctxR.newPage();
  await r.goto(BASE, { waitUntil: 'networkidle' });
  await r.waitForTimeout(2500);
  check('sem video no hero', (await r.locator('#hero video').count()) === 0);
  check('sem cortina de rota', (await r.locator('fc-transicao-rota .cortina').count()) === 0);
  const gradeRm = await r.locator('.grade__pulso').first().evaluate(
    (el) => getComputedStyle(el).animationName).catch(() => 'none');
  check('sem pulso animado na grade', gradeRm === 'none', gradeRm);
  const flipRm = await r.locator('fc-flip-card .flip__interno').first().evaluate(
    (el) => getComputedStyle(el).transformStyle).catch(() => 'flat');
  check('flip sem 3D em reduced-motion', flipRm === 'flat', flipRm);

  // -------------------------------------------------- 9. MOBILE
  console.log('\n=== 9. MOBILE ===');
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(2500);
  const ovf = await m.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('sem overflow horizontal', ovf <= 0, `${ovf}px`);
  check('grade presente em mobile', (await m.locator('fc-digital-grid .grade').count()) === 1);
  check('inner energy presente', (await m.locator('fc-inner-energy .inner').count()) === 1);
  check('flip cards em mobile', (await m.locator('fc-flip-card').count()) === 8);

  // -------------------------------------------------- 10. CONSOLE
  console.log('\n=== 10. CONSOLE ===');
  check('sem erros de console', erros.length === 0, erros.slice(0, 2).join(' | '));

  await browser.close();
  console.log('\n' + '='.repeat(74));
  if (falhas) { console.log(`RESULTADO: ${falhas} FALHA(S)`); process.exit(1); }
  console.log('RESULTADO: TODAS AS VERIFICACOES PASSARAM');
})();
