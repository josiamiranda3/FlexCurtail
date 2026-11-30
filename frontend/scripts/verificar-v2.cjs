// Auditoria objetiva da V2 — mede o que nao pode ser visto neste modelo.
const { chromium } = require('playwright');
const path = require('path');

const BASE = 'http://127.0.0.1:4300';
const SAIDA = path.resolve(__dirname, '..', '_evidencias');
let falhas = 0;

function check(nome, ok, det = '') {
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${nome}${det ? ' — ' + det : ''}`);
  if (!ok) falhas++;
}

(async () => {
  const browser = await chromium.launch();

  console.log('='.repeat(74));
  console.log('AUDITORIA V2');
  console.log('='.repeat(74));

  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(3000);

  // ------------------------------------------------------ 1. IDENTIDADE
  console.log('\n=== 1. IDENTIDADE ===');
  const corpo = await p.locator('body').textContent();
  check('sem "Hack Brasil"', !/Hack Brasil/i.test(corpo || ''));
  const marca = await p.locator('.hero__marca').textContent();
  check('marca correta', /FlexCurtail\s*·\s*Energy Intelligence/.test(marca || ''),
    (marca || '').trim());
  const pulso = await p.locator('.hero__pulso, .status-dot, [class*="pulso"]').count();
  check('sem bolinha pulsante', pulso === 0, `${pulso} elemento(s)`);
  const animPulso = await p.evaluate(() => {
    const els = [...document.querySelectorAll('*')];
    return els.filter((e) => {
      const a = getComputedStyle(e).animationName;
      return a && a !== 'none' && /puls|pulse|blink/i.test(a);
    }).length;
  });
  check('sem animacao de pulso no CSS', animPulso === 0, `${animPulso}`);

  // ---------------------------------------------------------- 2. HERO
  console.log('\n=== 2. HERO ===');
  const videoHero = p.locator('#hero video');
  check('video no hero', (await videoHero.count()) === 1);
  if (await videoHero.count()) {
    const est = await videoHero.evaluate((v) => ({
      src: v.getAttribute('src'), poster: v.getAttribute('poster'),
      paused: v.paused, w: v.videoWidth, muted: v.muted,
      temAudioStream: v.webkitAudioDecodedByteCount ?? 0,
    }));
    check('video e a turbina', /turbina/.test(String(est.src)), String(est.src));
    check('poster local', /turbina/.test(String(est.poster)));
    check('video decodificou', est.w > 0, `${est.w}px`);
    check('video tocando', est.paused === false);
  }
  const alturaHero = await p.locator('#hero').evaluate(
    (el) => el.getBoundingClientRect().height);
  check('hero ocupa viewport', alturaHero >= 780, `${Math.round(alturaHero)}px`);

  // ------------------------------------------------- 3. CENAS E VIDEOS
  console.log('\n=== 3. CENAS ===');
  const cenas = await p.locator('.cena-capitulo').count();
  check('tres cenas', cenas === 3, `${cenas}`);
  const videosMontados = await p.locator('fc-midia-cena video').count();
  check('nao monta todos os videos', videosMontados < 4,
    `${videosMontados} de 4 montados`);

  // Rolando, os videos devem montar sob demanda.
  await p.evaluate(() => document.querySelector('#capitulo-infrastructure')
    ?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2500);
  const montados2 = await p.locator('fc-midia-cena video').count();
  check('video monta ao entrar em viewport', montados2 > videosMontados,
    `${videosMontados} -> ${montados2}`);

  const srcInfra = await p.locator('#capitulo-infrastructure video')
    .getAttribute('src').catch(() => null);
  check('infra = subestacao', /subestacao/.test(String(srcInfra)), String(srcInfra));

  await p.evaluate(() => document.querySelector('#capitulo-intelligence')
    ?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2500);
  const srcIntel = await p.locator('#capitulo-intelligence video')
    .getAttribute('src').catch(() => null);
  check('intel = sala de controle', /sala-controle/.test(String(srcIntel)),
    String(srcIntel));

  const srcWind = await p.locator('#capitulo-wind video')
    .getAttribute('src').catch(() => null);
  check('wind usa o mesmo arquivo do hero', /turbina/.test(String(srcWind)),
    String(srcWind));

  // ------------------------------------------------ 4. NARRATIVA/GSAP
  console.log('\n=== 4. NARRATIVA (ScrollTrigger) ===');
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(3000);
  const temGsap = await p.evaluate(() => !!window.gsap || !!window.ScrollTrigger);
  const temCssGsap = await p.evaluate(() => {
    // O GSAP aplica transform inline nos elementos animados.
    const el = document.querySelector('.cena-capitulo__midia');
    const t = el ? el.style.transform || getComputedStyle(el).transform : '';
    return t && t !== 'none';
  });
  check('GSAP aplica transform na midia', temCssGsap);

  // Mede o deslocamento real ao rolar: a midia deve mudar de escala/posicao.
  const antes = await p.locator('.cena-capitulo__midia').first().evaluate(
    (el) => getComputedStyle(el).transform);
  await p.evaluate(() => window.scrollTo(0, window.innerHeight * 1.4));
  await p.waitForTimeout(1400);
  const depois = await p.locator('.cena-capitulo__midia').first().evaluate(
    (el) => getComputedStyle(el).transform);
  check('midia muda com a rolagem', antes !== depois,
    `${antes.slice(0, 28)} -> ${depois.slice(0, 28)}`);

  const textoAntes = await p.locator('.cena-capitulo__texto').first().evaluate(
    (el) => getComputedStyle(el).opacity);
  await p.evaluate(() => window.scrollTo(0, window.innerHeight * 2.2));
  await p.waitForTimeout(1400);
  const textoDepois = await p.locator('.cena-capitulo__texto').first().evaluate(
    (el) => getComputedStyle(el).opacity);
  check('texto da cena transiciona', textoAntes !== textoDepois,
    `opacity ${textoAntes} -> ${textoDepois}`);

  // ------------------------------------------------------- 5. AUDIO
  console.log('\n=== 5. AUDIO ===');
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(3000);
  const controle = p.locator('.audio__btn');
  const temControle = (await controle.count()) > 0;
  check('controle de audio visivel no hero (tem audio)', temControle);
  if (temControle) {
    const rotulo = await controle.first().getAttribute('aria-label');
    check('controle tem nome acessivel', !!rotulo, rotulo || '');
    const antesMudo = await p.locator('#hero video').evaluate((v) => v.muted);
    check('video comeca mudo', antesMudo === true);
    await controle.first().click();
    await p.waitForTimeout(500);
    const depoisMudo = await p.locator('#hero video').evaluate((v) => v.muted);
    check('botao ativa o som', depoisMudo === false);
    const volumeVisivel = await p.locator('.audio__volume input').count();
    check('controle de volume aparece', volumeVisivel === 1);
    // Desliga de novo.
    await controle.first().click();
    await p.waitForTimeout(300);
    const voltouMudo = await p.locator('#hero video').evaluate((v) => v.muted);
    check('botao silencia de novo', voltouMudo === true);
  }

  // Uma trilha por vez: ao rolar para cena sem audio, o controle some.
  await p.evaluate(() => document.querySelector('#capitulo-infrastructure')
    ?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2000);
  const controleNaInfra = await p.locator('.audio__btn').count();
  check('cena sem audio nao mostra controle', controleNaInfra === 0,
    `${controleNaInfra}`);

  // ------------------------------------------------- 6. TRANSICAO DE ROTA
  console.log('\n=== 6. TRANSICAO ENTRE ROTAS ===');
  const temCortina = await p.locator('fc-transicao-rota .cortina').count();
  check('cortina montada', temCortina === 1, `${temCortina}`);
  // A cortina inativa deve estar deslocada para a direita (translateX positivo).
  const cortinaX = await p.locator('fc-transicao-rota .cortina').evaluate((el) => {
    const m = new DOMMatrixReadOnly(getComputedStyle(el).transform);
    return m.m41;
  });
  check('cortina fora da tela quando inativa', cortinaX > 1000,
    `translateX=${Math.round(cortinaX)}px`);

  await p.goto(BASE + '/design-system', { waitUntil: 'networkidle' });
  await p.waitForTimeout(900);
  const dsOk = (await p.locator('app-root').count()) === 1;
  check('rota /design-system carrega', dsOk);
  await p.goBack();
  await p.waitForTimeout(1200);
  check('voltar restaura a landing', (await p.locator('#hero').count()) === 1);

  // ------------------------------------------------------ 7. CONTADORES
  console.log('\n=== 7. CONTADORES ===');
  // Verifica no design-system se o componente existe; nos cenarios precisa login.
  const numeroExiste = await p.evaluate(() => {
    return customElements.get('fc-numero-animado') !== undefined ||
      document.querySelector('fc-numero-animado') !== null;
  });
  console.log(`  componente registrado/lazy: ${numeroExiste} (esperado false fora dos cenarios)`);

  // ------------------------------------------------ 8. REDUCED MOTION
  console.log('\n=== 8. REDUCED MOTION ===');
  const ctxR = await browser.newContext({
    viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
  const r = await ctxR.newPage();
  await r.goto(BASE, { waitUntil: 'networkidle' });
  await r.waitForTimeout(2500);
  const videoRm = await r.locator('#hero video').count();
  check('reduced-motion: sem video montado', videoRm === 0, `${videoRm}`);
  const cortinaRm = await r.locator('fc-transicao-rota .cortina').count();
  check('reduced-motion: sem cortina', cortinaRm === 0, `${cortinaRm}`);
  const posterRm = await r.locator('#hero fc-midia-cena .cena').evaluate(
    (el) => getComputedStyle(el).backgroundImage.includes('url'));
  check('reduced-motion: poster visivel', posterRm);
  const opacidadeRm = await r.locator('.hero__titulo').evaluate(
    (el) => getComputedStyle(el).opacity);
  check('reduced-motion: titulo visivel (opacity=1)', opacidadeRm === '1', opacidadeRm);

  // ------------------------------------------------ 9. MOBILE
  console.log('\n=== 9. MOBILE ===');
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(2500);
  const overflow = await m.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  check('sem overflow horizontal', overflow <= 0, `${overflow}px`);
  const srcMovel = await m.locator('#hero video').getAttribute('src').catch(() => null);
  check('mobile usa variante retrato', /turbina-mobile/.test(String(srcMovel)),
    String(srcMovel));
  const ctaM = await m.locator('.btn-hero--primario').evaluate(
    (el) => el.getBoundingClientRect().width);
  check('CTA tocavel', ctaM > 200, `${Math.round(ctaM)}px`);

  await browser.close();

  console.log('\n' + '='.repeat(74));
  if (falhas) {
    console.log(`RESULTADO: ${falhas} FALHA(S)`);
    process.exit(1);
  }
  console.log('RESULTADO: TODAS AS VERIFICACOES PASSARAM');
  console.log('='.repeat(74));
})();
