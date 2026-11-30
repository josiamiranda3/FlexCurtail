// Gera as 12 evidencias exigidas: capturas + gravacoes de video.
// As gravacoes demonstram movimento; capturas estaticas nao bastam.
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const BASE = 'http://127.0.0.1:4300';
const SAIDA = path.resolve(__dirname, '..', '_evidencias-v2');
fs.mkdirSync(SAIDA, { recursive: true });

const snap = (nome) => path.join(SAIDA, nome + '.png');
const vid = (nome) => path.join(SAIDA, nome + '.webm');

(async () => {
  const browser = await chromium.launch();

  // ======================================================== CAPTURAS
  console.log('=== CAPTURAS ===');
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(3500);

  await p.screenshot({ path: snap('01-hero-turbina') });
  console.log('  01 hero');

  // Hero durante a rolagem (texto se afastando, parallax ativo).
  await p.evaluate(() => window.scrollTo(0, window.innerHeight * 0.45));
  await p.waitForTimeout(1200);
  await p.screenshot({ path: snap('02-hero-rolagem') });
  console.log('  02 hero em rolagem');

  // Transicao hero -> wind (meio da passagem).
  await p.evaluate(() => window.scrollTo(0, window.innerHeight * 0.95));
  await p.waitForTimeout(1200);
  await p.screenshot({ path: snap('03-transicao-hero-wind') });
  console.log('  03 transicao hero->wind');

  // Capitulo wind com enquadramento diferente.
  await p.evaluate(() =>
    document.querySelector('#capitulo-wind')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2200);
  await p.screenshot({ path: snap('04-capitulo-wind') });
  console.log('  04 wind');

  // Transicao wind -> infrastructure.
  const cenas = await p.evaluate(() => {
    const w = document.querySelector('#capitulo-wind').getBoundingClientRect();
    const i = document.querySelector('#capitulo-infrastructure').getBoundingClientRect();
    return { windTop: w.top + window.scrollY, infraTop: i.top + window.scrollY };
  });
  await p.evaluate(
    (y) => window.scrollTo(0, y),
    (cenas.windTop + cenas.infraTop) / 2,
  );
  await p.waitForTimeout(1200);
  await p.screenshot({ path: snap('05-transicao-wind-infra') });
  console.log('  05 transicao wind->infra');

  await p.evaluate(() =>
    document.querySelector('#capitulo-infrastructure')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2200);
  await p.screenshot({ path: snap('06-capitulo-infra') });
  console.log('  06 infra');

  // Transicao infra -> intelligence.
  await p.evaluate(
    (y) => window.scrollTo(0, y),
    cenas.infraTop + 900,
  );
  await p.waitForTimeout(1200);
  await p.screenshot({ path: snap('07-transicao-infra-intel') });
  console.log('  07 transicao infra->intel');

  await p.evaluate(() =>
    document.querySelector('#capitulo-intelligence')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2200);
  await p.screenshot({ path: snap('08-capitulo-intel') });
  console.log('  08 intel');

  // Transicao entre paginas: captura no meio da cortina.
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(1500);
  const navPromessa = p.click('a[href="/entrar"]').catch(() => {});
  await p.waitForTimeout(140);
  await p.screenshot({ path: snap('09-transicao-paginas') });
  await navPromessa;
  await p.waitForTimeout(1500);
  console.log('  09 transicao de paginas');

  // Controle de audio (ativo, com volume).
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(2500);
  if ((await p.locator('.audio__btn').count()) > 0) {
    await p.locator('.audio__btn').first().click();
    await p.waitForTimeout(600);
    await p.screenshot({
      path: snap('10-controle-audio'),
      clip: { x: 1000, y: 760, width: 430, height: 130 },
    });
    console.log('  10 controle de audio');
  }

  // Mobile.
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    deviceScaleFactor: 2,
  });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(3000);
  await m.screenshot({ path: snap('12-mobile-hero') });
  await m.evaluate(() =>
    document.querySelector('#capitulo-wind')?.scrollIntoView({ behavior: 'instant' }));
  await m.waitForTimeout(2200);
  await m.screenshot({ path: snap('12-mobile-capitulo') });
  console.log('  12 mobile');

  // ====================================================== GRAVACOES
  console.log('\n=== GRAVACOES ===');

  // --- 1. Hero + rolagem (movimento do video e parallax)
  const ctxV1 = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    recordVideo: { dir: SAIDA, size: { width: 1280, height: 720 } },
  });
  const v1 = await ctxV1.newPage();
  await v1.goto(BASE, { waitUntil: 'networkidle' });
  await v1.waitForTimeout(2500);
  for (let i = 0; i <= 20; i++) {
    await v1.evaluate((f) => window.scrollTo(0, window.innerHeight * f), i * 0.12);
    await v1.waitForTimeout(160);
  }
  await v1.waitForTimeout(1200);
  await v1.close();
  await ctxV1.close();
  console.log('  gravacao 1: hero + rolagem');

  // --- 2. Narrativa completa entre os tres capitulos
  const ctxV2 = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    recordVideo: { dir: SAIDA, size: { width: 1280, height: 720 } },
  });
  const v2 = await ctxV2.newPage();
  await v2.goto(BASE, { waitUntil: 'networkidle' });
  await v2.waitForTimeout(2000);
  const alvo = await v2.evaluate(() => {
    return document.querySelector('#hero').getBoundingClientRect().height;
  });
  const passo = await v2.evaluate(() => window.innerHeight * 0.42);
  await v2.evaluate((y) => window.scrollTo(0, y), alvo);
  await v2.waitForTimeout(800);
  // Percorre as tres cenas devagar.
  for (let i = 0; i <= 60; i++) {
    await v2.evaluate(
      (y) => window.scrollTo(0, y),
      alvo + i * passo,
    );
    await v2.waitForTimeout(130);
  }
  await v2.waitForTimeout(1000);
  await v2.close();
  await ctxV2.close();
  console.log('  gravacao 2: narrativa dos capitulos');

  // --- 3. Transicao de rota
  const ctxV3 = await browser.newContext({
    viewport: { width: 1280, height: 720 },
    recordVideo: { dir: SAIDA, size: { width: 1280, height: 720 } },
  });
  const v3 = await ctxV3.newPage();
  await v3.goto(BASE, { waitUntil: 'networkidle' });
  await v3.waitForTimeout(2000);
  await v3.click('a[href="/entrar"]').catch(() => {});
  await v3.waitForTimeout(1800);
  await v3.goBack();
  await v3.waitForTimeout(1800);
  await v3.click('a[href="/entrar"]').catch(() => {});
  await v3.waitForTimeout(1500);
  await v3.close();
  await ctxV3.close();
  console.log('  gravacao 3: transicao de rota');

  // --- 4. Mobile
  const ctxV4 = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
    recordVideo: { dir: SAIDA, size: { width: 390, height: 844 } },
  });
  const v4 = await ctxV4.newPage();
  await v4.goto(BASE, { waitUntil: 'networkidle' });
  await v4.waitForTimeout(2500);
  for (let i = 0; i <= 24; i++) {
    await v4.evaluate((f) => window.scrollTo(0, window.innerHeight * f), i * 0.16);
    await v4.waitForTimeout(170);
  }
  await v4.waitForTimeout(1000);
  await v4.close();
  await ctxV4.close();
  console.log('  gravacao 4: mobile');

  await browser.close();

  console.log('\n=== ARQUIVOS ===');
  for (const f of fs.readdirSync(SAIDA)) {
    const st = fs.statSync(path.join(SAIDA, f));
    console.log(`  ${f} — ${(st.size / 1024).toFixed(0)} KB`);
  }
})();
