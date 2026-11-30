// Evidencias V2.2 — capturas e gravacoes conforme a lista do pedido.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = process.env.FC_URL || 'http://127.0.0.1:4320';
const SAIDA = path.resolve(__dirname, '..', '_evidencias', 'landing-v2-2');
fs.mkdirSync(SAIDA, { recursive: true });

(async () => {
  const browser = await chromium.launch();
  console.log('=== CAPTURAS ===');

  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(3500);

  await p.screenshot({ path: path.join(SAIDA, '01-hero-audio.png') });
  console.log('  01 hero');

  const rolar = async (sel, espera = 2600) => {
    await p.evaluate((s) =>
      document.querySelector(s)?.scrollIntoView({ behavior: 'instant' }), sel);
    await p.waitForTimeout(espera);
  };

  await rolar('fc-digital-grid');
  await p.screenshot({ path: path.join(SAIDA, '03-digital-grid.png') });
  console.log('  03 digital grid');

  await rolar('fc-inner-energy', 3200);
  await p.screenshot({ path: path.join(SAIDA, '05-inner-energy.png') });
  console.log('  05 inner energy');

  await rolar('#capitulo-wind', 3200);
  await p.screenshot({ path: path.join(SAIDA, '06-wind-energy.png') });
  console.log('  06 wind energy');

  await rolar('#rastreabilidade', 2000);
  await p.screenshot({ path: path.join(SAIDA, '12-rastreabilidade.png') });
  console.log('  12 rastreabilidade');

  // Memoria de calculo (aside + flip aberto)
  const flipMemoria = p.locator('#rastreabilidade fc-flip-card').nth(1);
  if ((await flipMemoria.count()) > 0) {
    await flipMemoria.locator('.flip').click();
    await p.waitForTimeout(900);
  }
  await p.screenshot({ path: path.join(SAIDA, '13-memoria-calculo.png') });
  console.log('  13 memoria de calculo');

  // Mobile
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    deviceScaleFactor: 2,
  });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(3000);
  await m.screenshot({ path: path.join(SAIDA, '14-mobile.png') });
  await m.evaluate(() =>
    document.querySelector('fc-digital-grid')?.scrollIntoView({ behavior: 'instant' }));
  await m.waitForTimeout(2500);
  await m.screenshot({ path: path.join(SAIDA, '14-mobile-grid.png') });
  console.log('  14 mobile');

  // ====================================================== GRAVACOES
  console.log('\n=== GRAVACOES ===');

  const nomes = [];
  const gravar = async (nome, roteiro, viewport = { width: 1280, height: 720 }) => {
    const c = await browser.newContext({
      viewport, recordVideo: { dir: SAIDA, size: viewport } });
    const pg = await c.newPage();
    await pg.goto(BASE, { waitUntil: 'networkidle' });
    await pg.waitForTimeout(2200);
    await roteiro(pg);
    await pg.waitForTimeout(700);
    await pg.close();
    await c.close();
    nomes.push(nome);
    console.log(`  ${nome}`);
  };

  // 02 — hero + estado do audio (sem controle, midia muda)
  await gravar('02-hero-audio', async (pg) => {
    await pg.waitForTimeout(1200);
    await pg.mouse.move(700, 400);
    await pg.evaluate(() => window.scrollTo(0, window.innerHeight * 0.35));
    await pg.waitForTimeout(1400);
    await pg.evaluate(() => window.scrollTo(0, 0));
    await pg.waitForTimeout(1000);
  });

  // 04 — digital grid em movimento
  await gravar('04-digital-grid', async (pg) => {
    const y = await pg.evaluate(
      () => document.querySelector('fc-digital-grid')?.offsetTop ?? 0);
    for (let i = 0; i <= 24; i++) {
      await pg.evaluate((v) => window.scrollTo(0, v), y - 500 + i * 34);
      await pg.waitForTimeout(130);
    }
    await pg.waitForTimeout(1800);
  });

  // 07 — fluxo de energia
  await gravar('07-energy-flow', async (pg) => {
    await pg.evaluate(() =>
      document.querySelector('#capitulo-wind')?.scrollIntoView({ behavior: 'instant' }));
    await pg.waitForTimeout(3500);
    await pg.evaluate(() =>
      document.querySelector('fc-fluxo-energia')?.scrollIntoView(
        { behavior: 'smooth', block: 'center' }));
    await pg.waitForTimeout(3000);
  });

  // 08 — transicoes entre secoes
  await gravar('08-transitions', async (pg) => {
    const alvo = await pg.evaluate(
      () => document.querySelector('fc-digital-grid')?.offsetTop ?? 0);
    for (let i = 0; i <= 40; i++) {
      await pg.evaluate((v) => window.scrollTo(0, v), alvo - 900 + i * 90);
      await pg.waitForTimeout(110);
    }
    await pg.waitForTimeout(1200);
  });

  // 09/10 — pipeline descendo e subindo
  const posPipe = { y: 0 };
  await gravar('09-pipeline-descendo', async (pg) => {
    const y = await pg.evaluate(
      () => document.querySelector('#pipeline')?.offsetTop ?? 0);
    const h = await pg.evaluate(() => window.innerHeight);
    for (let i = 0; i <= 32; i++) {
      await pg.evaluate((v) => window.scrollTo(0, v), y - h * 0.75 + i * (h * 0.055));
      await pg.waitForTimeout(170);
    }
    await pg.waitForTimeout(800);
  }, { width: 1280, height: 720 });

  await gravar('10-pipeline-subindo', async (pg) => {
    const y = await pg.evaluate(
      () => document.querySelector('#pipeline')?.offsetTop ?? 0);
    const h = await pg.evaluate(() => window.innerHeight);
    await pg.evaluate((v) => window.scrollTo(0, v), y + h * 1.9);
    await pg.waitForTimeout(900);
    for (let i = 32; i >= 0; i--) {
      await pg.evaluate((v) => window.scrollTo(0, v), y - h * 0.75 + i * (h * 0.055));
      await pg.waitForTimeout(170);
    }
    await pg.waitForTimeout(800);
  });

  // 11 — cenarios dinamicos (precisa login; grava a seção publica equivalente)
  await gravar('11-cenarios-dinamicos', async (pg) => {
    await pg.evaluate(() =>
      document.querySelector('#inteligencia')?.scrollIntoView({ behavior: 'instant' }));
    await pg.waitForTimeout(3000);
    await pg.evaluate(() => window.scrollBy(0, 260));
    await pg.waitForTimeout(1800);
  });

  // 13 — memoria de calculo (flip cards virando)
  await gravar('13-memoria-calculo', async (pg) => {
    await pg.evaluate(() =>
      document.querySelector('#rastreabilidade')?.scrollIntoView({ behavior: 'instant' }));
    await pg.waitForTimeout(1800);
    const flips = pg.locator('#rastreabilidade fc-flip-card .flip');
    for (let i = 0; i < 4; i++) {
      await flips.nth(i).click();
      await pg.waitForTimeout(850);
    }
    await pg.waitForTimeout(1400);
  });

  // 15 — reduced motion
  const cRm = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    reducedMotion: 'reduce',
    recordVideo: { dir: SAIDA, size: { width: 1280, height: 720 } },
  });
  const pgRm = await cRm.newPage();
  await pgRm.goto(BASE, { waitUntil: 'networkidle' });
  await pgRm.waitForTimeout(2200);
  const alvoRm = await pgRm.evaluate(
    () => document.querySelector('fc-digital-grid')?.offsetTop ?? 0);
  for (let i = 0; i <= 18; i++) {
    await pgRm.evaluate((v) => window.scrollTo(0, v), alvoRm - 400 + i * 70);
    await pgRm.waitForTimeout(150);
  }
  await pgRm.waitForTimeout(1200);
  await pgRm.close();
  await cRm.close();
  nomes.push('15-reduced-motion');
  console.log('  15-reduced-motion');

  await browser.close();

  // Renomeia os webm gerados na ordem em que foram gravados.
  const vids = fs.readdirSync(SAIDA)
    .filter((f) => f.startsWith('page@') && f.endsWith('.webm'))
    .sort((a, b) => fs.statSync(path.join(SAIDA, a)).mtimeMs - fs.statSync(path.join(SAIDA, b)).mtimeMs);
  vids.forEach((v, i) => {
    if (i < nomes.length) fs.renameSync(path.join(SAIDA, v), path.join(SAIDA, nomes[i] + '.webm'));
  });

  console.log('\n=== ARQUIVOS ===');
  for (const f of fs.readdirSync(SAIDA).sort()) {
    const st = fs.statSync(path.join(SAIDA, f));
    console.log(`  ${f} — ${(st.size / 1024).toFixed(0)} KB`);
  }
})();
