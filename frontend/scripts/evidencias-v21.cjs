// Evidencias do refinamento V2.1: 17 pontos + gravacoes das animacoes.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = process.env.FC_URL || 'http://127.0.0.1:4310';
const SAIDA = path.resolve(__dirname, '..', '_evidencias', 'landing-v2-1');
fs.mkdirSync(SAIDA, { recursive: true });

const snap = (n) => path.join(SAIDA, n + '.png');
const rolarPara = async (p, sel, espera = 2000) => {
  await p.evaluate((s) => {
    document.querySelector(s)?.scrollIntoView({ behavior: 'instant' });
  }, sel);
  await p.waitForTimeout(espera);
};

(async () => {
  const browser = await chromium.launch();

  // ======================================================== CAPTURAS
  console.log('=== CAPTURAS ===');
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(3500);

  // 01 hero
  await p.screenshot({ path: snap('01-hero') });
  console.log('  01 hero');

  // 02 controle de audio (com som ativo)
  const btn = p.locator('.audio__btn').first();
  if ((await btn.count()) > 0) {
    await btn.click();
    await p.waitForTimeout(700);
    await p.screenshot({
      path: snap('02-controle-audio'),
      clip: { x: 1010, y: 755, width: 420, height: 135 },
    });
    console.log('  02 controle de audio');
    await btn.click();
  }

  // 03 digital grid
  await rolarPara(p, 'fc-digital-grid');
  await p.screenshot({ path: snap('03-digital-grid') });
  console.log('  03 digital grid');

  // 04 inner energy (video + fluxo)
  await rolarPara(p, 'fc-inner-energy', 3500);
  await p.screenshot({ path: snap('04-inner-energy') });
  console.log('  04 inner energy');

  // 05 entrada nos tres capitulos
  await rolarPara(p, '#capitulos', 2500);
  await p.screenshot({ path: snap('05-entrada-capitulos') });
  console.log('  05 entrada capitulos');

  // 06 capitulo 1
  await rolarPara(p, '#capitulo-wind', 2500);
  await p.screenshot({ path: snap('06-capitulo-1-wind') });
  console.log('  06 capitulo 1');

  // 07 capitulo 3 (flip cards na rastreabilidade)
  await rolarPara(p, '#rastreabilidade', 2000);
  await p.screenshot({ path: snap('07-capitulo-3-rastreabilidade') });
  console.log('  07 capitulo 3');

  // 08 plataforma (flip cards) — com um virado
  await rolarPara(p, '#plataforma', 2000);
  const primeiroFlip = p.locator('fc-flip-card .flip').first();
  if ((await primeiroFlip.count()) > 0) {
    await primeiroFlip.click();
    await p.waitForTimeout(1000);
  }
  await p.screenshot({ path: snap('08-plataforma-flip') });
  console.log('  08 plataforma');

  // 09 restricao e valor de referencia
  await rolarPara(p, '#como-funciona', 2000);
  await p.screenshot({ path: snap('09-valor-referencia') });
  console.log('  09 valor de referencia');

  // 10 pipeline
  await rolarPara(p, '#pipeline', 2500);
  await p.screenshot({ path: snap('10-pipeline-8-etapas') });
  console.log('  10 pipeline');

  // 11 inteligencia / cenarios
  await rolarPara(p, '#inteligencia', 2000);
  await p.screenshot({ path: snap('11-inteligencia-cenarios') });
  console.log('  11 inteligencia');

  // 12 metodologia sem amarelos
  await rolarPara(p, '#metodologia', 2000);
  await p.screenshot({ path: snap('12-metodologia-sem-amarelos') });
  console.log('  12 metodologia');

  // 13 estados com cores distintas
  await rolarPara(p, '#fontes', 2000);
  await p.screenshot({ path: snap('13-estados') });
  console.log('  13 estados');

  // 14 seguranca
  await rolarPara(p, '#seguranca', 2000);
  await p.screenshot({ path: snap('14-seguranca') });
  console.log('  14 seguranca');

  // 15 limitacoes
  await rolarPara(p, '.aviso-limite', 2000);
  await p.screenshot({ path: snap('15-limitacoes') });
  console.log('  15 limitacoes');

  // 16 hero durante a rolagem
  await p.evaluate(() => window.scrollTo(0, window.innerHeight * 0.4));
  await p.waitForTimeout(1200);
  await p.screenshot({ path: snap('16-hero-rolagem') });
  console.log('  16 hero em rolagem');

  // 17 mobile
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    deviceScaleFactor: 2,
  });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(3000);
  await m.screenshot({ path: snap('17-mobile-hero') });
  await m.evaluate(() =>
    document.querySelector('fc-inner-energy')?.scrollIntoView({ behavior: 'instant' }));
  await m.waitForTimeout(2500);
  await m.screenshot({ path: snap('17-mobile-inner') });
  await m.evaluate(() =>
    document.querySelector('#pipeline')?.scrollIntoView({ behavior: 'instant' }));
  await m.waitForTimeout(2000);
  await m.screenshot({ path: snap('17-mobile-pipeline') });
  console.log('  17 mobile');

  // ====================================================== GRAVACOES
  console.log('\n=== GRAVACOES ===');

  const gravar = async (nome, roteiro, viewport = { width: 1280, height: 720 }) => {
    const c = await browser.newContext({
      viewport,
      recordVideo: { dir: SAIDA, size: viewport },
    });
    const pg = await c.newPage();
    await pg.goto(BASE, { waitUntil: 'networkidle' });
    await pg.waitForTimeout(2200);
    await roteiro(pg);
    await pg.waitForTimeout(800);
    await pg.close();
    const v = await c.close();
    return v;
  };

  // g1 — audio: ativar, ajustar volume, desativar
  await gravar('g1-audio', async (pg) => {
    const b = pg.locator('.audio__btn').first();
    if ((await b.count()) > 0) {
      await b.click();
      await pg.waitForTimeout(1400);
      const s = pg.locator('.audio__volume input');
      if ((await s.count()) > 0) {
        for (const v of ['80', '40', '90']) {
          await s.fill(v);
          await s.dispatchEvent('input');
          await pg.waitForTimeout(700);
        }
      }
      await b.click();
      await pg.waitForTimeout(900);
    }
  });
  console.log('  g1 audio');

  // g2 — digital grid + inner energy
  await gravar('g2-grid-inner', async (pg) => {
    const alvo = await pg.evaluate(
      () => document.querySelector('fc-digital-grid')?.offsetTop ?? 0);
    for (let i = 0; i <= 26; i++) {
      await pg.evaluate((y) => window.scrollTo(0, y), alvo * 0.55 + i * 26);
      await pg.waitForTimeout(120);
    }
    await pg.waitForTimeout(1500);
  });
  console.log('  g2 grid + inner');

  // g3 — flip cards
  await gravar('g3-flip-cards', async (pg) => {
    await pg.evaluate(() =>
      document.querySelector('#plataforma')?.scrollIntoView({ behavior: 'instant' }));
    await pg.waitForTimeout(1500);
    const flips = pg.locator('fc-flip-card .flip');
    const n = await flips.count();
    for (let i = 0; i < Math.min(4, n); i++) {
      await flips.nth(i).click();
      await pg.waitForTimeout(900);
    }
    for (let i = 0; i < Math.min(4, n); i++) {
      await flips.nth(i).click();
      await pg.waitForTimeout(500);
    }
  });
  console.log('  g3 flip cards');

  // g4 — pipeline sequencial
  await gravar('g4-pipeline', async (pg) => {
    const alvo = await pg.evaluate(
      () => document.querySelector('#pipeline')?.offsetTop ?? 0);
    for (let i = 0; i <= 30; i++) {
      await pg.evaluate((y) => window.scrollTo(0, y), alvo - 500 + i * 40);
      await pg.waitForTimeout(130);
    }
    await pg.waitForTimeout(1200);
  });
  console.log('  g4 pipeline');

  await browser.close();

  // Renomeia os webm gerados para os nomes logicos.
  const vids = fs.readdirSync(SAIDA).filter((f) => f.startsWith('page@') && f.endsWith('.webm'));
  const nomes = ['g1-audio.webm', 'g2-grid-inner.webm', 'g3-flip-cards.webm', 'g4-pipeline.webm'];
  vids.sort((a, b) => fs.statSync(path.join(SAIDA, a)).mtimeMs - fs.statSync(path.join(SAIDA, b)).mtimeMs);
  vids.forEach((v, i) => {
    if (i < nomes.length) fs.renameSync(path.join(SAIDA, v), path.join(SAIDA, nomes[i]));
  });

  console.log('\n=== ARQUIVOS ===');
  for (const f of fs.readdirSync(SAIDA).sort()) {
    const st = fs.statSync(path.join(SAIDA, f));
    console.log(`  ${f} — ${(st.size / 1024).toFixed(0)} KB`);
  }
})();
