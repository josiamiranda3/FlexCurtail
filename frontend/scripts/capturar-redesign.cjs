// Captura a landing em desktop e mobile para inspecao visual.
const { chromium } = require('playwright');
const path = require('path');

const BASE = 'http://127.0.0.1:4300';
const SAIDA = path.resolve(__dirname, '..', '_evidencias');

(async () => {
  const browser = await chromium.launch();

  // ---------- desktop
  const ctxD = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
  });
  const d = await ctxD.newPage();
  await d.goto(BASE, { waitUntil: 'networkidle' });
  await d.waitForTimeout(2500);
  await d.screenshot({ path: path.join(SAIDA, 'landing-hero-desktop.png') });
  console.log('hero desktop capturado');

  // Rola até os capítulos.
  await d.evaluate(() => {
    document.querySelector('#capitulos')?.scrollIntoView({ behavior: 'instant' });
  });
  await d.waitForTimeout(2000);
  await d.screenshot({ path: path.join(SAIDA, 'landing-capitulos-desktop.png') });
  console.log('capitulos desktop capturado');

  // Metade da página, para ver a transição entre seções.
  await d.evaluate(() => {
    window.scrollTo(0, document.documentElement.scrollHeight * 0.45);
  });
  await d.waitForTimeout(1500);
  await d.screenshot({ path: path.join(SAIDA, 'landing-meio-desktop.png') });
  console.log('meio desktop capturado');

  // ---------- mobile
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(2500);
  await m.screenshot({ path: path.join(SAIDA, 'landing-hero-mobile.png') });
  console.log('hero mobile capturado');

  await m.evaluate(() => {
    document.querySelector('#capitulos')?.scrollIntoView({ behavior: 'instant' });
  });
  await m.waitForTimeout(2000);
  await m.screenshot({ path: path.join(SAIDA, 'landing-capitulos-mobile.png') });
  console.log('capitulos mobile capturado');

  // ---------- verificacoes objetivas
  await d.goto(BASE, { waitUntil: 'networkidle' });
  await d.waitForTimeout(2000);

  const info = await d.evaluate(() => {
    const hero = document.querySelector('#hero');
    const video = document.querySelector('#hero video');
    const capitulos = document.querySelectorAll('.capitulo');
    const midias = document.querySelectorAll('fc-midia-fundo');
    const marca = document.querySelector('.hero__marca')?.textContent?.trim();
    const titulo = document.querySelector('#hero-titulo')?.textContent?.trim();
    const h1 = document.querySelectorAll('h1');
    return {
      temHero: !!hero,
      temVideoHero: !!video,
      videoSrc: video?.getAttribute('src') ?? null,
      videoPausado: video?.paused ?? null,
      capitulos: capitulos.length,
      midias: midias.length,
      marca,
      h1Count: h1.length,
      tituloLen: titulo?.length ?? 0,
      alturaHero: hero?.getBoundingClientRect().height ?? 0,
      hackBrasil: document.body.textContent.includes('Hack Brasil'),
    };
  });

  console.log('\n=== verificacoes ===');
  for (const [k, v] of Object.entries(info)) {
    console.log(`  ${k}: ${v}`);
  }

  await browser.close();
})();
