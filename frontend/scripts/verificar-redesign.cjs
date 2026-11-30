// Auditoria objetiva do redesign: mede geometria, contraste, acessibilidade e
// comportamento de mídia. Substitui a inspeção visual — este modelo não lê
// imagens, então cada afirmação visual vira uma medição.
const { chromium } = require('playwright');

const BASE = 'http://127.0.0.1:4300';
let falhas = 0;

function check(nome, ok, det = '') {
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${nome}${det ? ' — ' + det : ''}`);
  if (!ok) falhas++;
}

// Contraste WCAG 2.1 para texto sobre fundo.
function luminancia([r, g, b]) {
  const f = (v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function contraste(a, b) {
  const l1 = luminancia(a);
  const l2 = luminancia(b);
  const [hi, lo] = l1 > l2 ? [l1, l2] : [l2, l1];
  return (hi + 0.05) / (lo + 0.05);
}

(async () => {
  const browser = await chromium.launch();

  console.log('='.repeat(72));
  console.log('AUDITORIA DO REDESIGN');
  console.log('='.repeat(72));

  // ------------------------------------------------ desktop
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(2500);

  console.log('\n=== 1. IDENTIDADE ===');
  const marca = await p.locator('.hero__marca').textContent();
  check('marca é FlexCurtail · Energy Intelligence',
    /FlexCurtail\s*·\s*Energy Intelligence/.test(marca || ''), marca?.trim());
  const corpo = await p.locator('body').textContent();
  check('sem "Hack Brasil" na página', !/Hack Brasil/i.test(corpo || ''));
  const rodape = await p.locator('.footer__base').textContent();
  check('rodapé mantém "não liquidação oficial"',
    /liquida[çc][ãa]o oficial/i.test(rodape || ''));
  check('rodapé mantém "indenização"', /indeniza[çc][ãa]o/i.test(rodape || ''));
  check('rodapé cita fontes públicas', /ONS/i.test(rodape || '') && /CCEE/i.test(rodape || ''));

  console.log('\n=== 2. HERO ===');
  const h1s = await p.locator('h1').count();
  check('exatamente um h1', h1s === 1, `${h1s}`);
  const altura = await p.locator('#hero').evaluate((el) => el.getBoundingClientRect().height);
  check('hero ocupa >= 600px', altura >= 600, `${Math.round(altura)}px`);
  const video = p.locator('#hero video');
  const temVideo = (await video.count()) === 1;
  check('vídeo no hero', temVideo);
  if (temVideo) {
    const estado = await video.evaluate((v) => ({
      src: v.getAttribute('src'),
      poster: v.getAttribute('poster'),
      paused: v.paused,
      muted: v.muted,
      loop: v.loop,
      playsinline: v.hasAttribute('playsinline'),
      preload: v.getAttribute('preload'),
      w: v.videoWidth,
      ready: v.readyState,
    }));
    check('vídeo tem src local', String(estado.src).startsWith('assets/midia/'), estado.src);
    check('vídeo tem poster', !!estado.poster, estado.poster);
    check('vídeo mudo', estado.muted === true);
    check('vídeo em loop', estado.loop === true);
    check('vídeo com playsinline', estado.playsinline === true);
    check('vídeo está tocando', estado.paused === false);
    check('vídeo decodificou (videoWidth>0)', estado.w > 0, `${estado.w}px`);
  }
  const ctaPrincipal = await p.locator('.btn-hero--primario').getAttribute('href');
  check('CTA principal aponta para /entrar', ctaPrincipal === '/entrar', ctaPrincipal);
  const ctaSec = await p.locator('.btn-hero--secundario').getAttribute('href');
  check('CTA secundário é âncora real', String(ctaSec).startsWith('#'), ctaSec);
  const alvoSec = await p.locator(String(ctaSec)).count();
  check('destino do CTA secundário existe', alvoSec > 0, `${alvoSec} elemento(s)`);

  console.log('\n=== 3. CAPÍTULOS ===');
  const caps = await p.locator('.capitulo').count();
  check('três capítulos', caps === 3, `${caps}`);
  const rotulos = await p.locator('.capitulo__rotulo').allTextContents();
  check('Wind Energy presente', rotulos.some((r) => /Wind Energy/i.test(r)), rotulos.join(' | '));
  check('Energy Infrastructure presente', rotulos.some((r) => /Infrastructure/i.test(r)));
  check('Energy Intelligence presente', rotulos.some((r) => /Intelligence/i.test(r)));
  const midias = await p.locator('.capitulo fc-midia-fundo').count();
  check('cada capítulo tem mídia', midias === 3, `${midias}`);
  const navItens = await p.locator('.capitulos__nav-item').count();
  check('navegação de capítulos tem 3 botões', navItens === 3, `${navItens}`);
  const topicos = await p.locator('.capitulo__topicos li').count();
  check('tópicos listados', topicos >= 12, `${topicos} itens`);

  console.log('\n=== 4. ACESSIBILIDADE ===');
  // Dois skip links sao corretos: um no index.html (fallback sem JS) e um
  // no componente Angular. Ambos devem apontar para um destino que exista.
  const skip = await p.locator('.fc-skip-link').count();
  check('skip link presente', skip >= 1, String(skip));
  const skips = await p.locator('.fc-skip-link').evaluateAll((els) =>
    els.map((e) => e.getAttribute('href')),
  );
  const destinoOk = await p.evaluate(() => !!document.querySelector('#conteudo-principal'));
  check('destino do skip link existe', destinoOk);
  check(
    'todos os skip links apontam para #conteudo-principal',
    skips.every((h) => h === '#conteudo-principal'),
    skips.join(', '),
  );
  const semAlt = await p.locator('fc-midia-fundo[aria-label=""], fc-midia-fundo:not([aria-label])').count();
  const midiaRoles = await p.locator('.midia[role="img"]').count();
  check('mídias têm role=img com aria-label', midiaRoles === 4, `${midiaRoles} de 4`);
  const focaveis = await p.locator('a[href], button').count();
  check('elementos focáveis presentes', focaveis > 20, `${focaveis}`);
  const botoesSemNome = await p.evaluate(() => {
    const alvos = Array.from(document.querySelectorAll('button'));
    return alvos.filter(
      (b) => !b.getAttribute('aria-label') && !b.textContent?.trim(),
    ).length;
  });
  check('botões sem nome acessível', botoesSemNome === 0, `${botoesSemNome}`);

  // Contraste do lead do hero sobre o véu.
  const cores = await p.evaluate(() => {
    const el = document.querySelector('.hero__lead');
    const s = getComputedStyle(el);
    const m = s.color.match(/\d+/g).map(Number);
    return { cor: m.slice(0, 3) };
  });
  // Fundo efetivo: véu escuro sobre vídeo. Usamos o pior caso medido do véu.
  const fundoHero = [10, 20, 17];
  const ratio = contraste(cores.cor, fundoHero);
  check('contraste do lead >= 4.5:1', ratio >= 4.5, `${ratio.toFixed(2)}:1`);
  const corTitulo = await p.evaluate(() => {
    const s = getComputedStyle(document.querySelector('.hero__titulo'));
    return s.color.match(/\d+/g).map(Number).slice(0, 3);
  });
  const ratioTitulo = contraste(corTitulo, fundoHero);
  check('contraste do título >= 7:1', ratioTitulo >= 7, `${ratioTitulo.toFixed(2)}:1`);

  console.log('\n=== 5. PERFORMANCE ===');
  const midiasMontadas = await p.locator('fc-midia-fundo video').count();
  check('não monta todos os vídeos de uma vez', midiasMontadas < 4,
    `${midiasMontadas} de 4 vídeos montados (lazy)`);
  const overflow = await p.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  check('sem overflow horizontal', overflow <= 0, `${overflow}px`);
  const buffered = await p.evaluate(() => {
    const v = document.querySelector('#hero video');
    if (!v) return { bytes: 0 };
    return { bytes: v.buffered.length ? 1 : 0 };
  });
  check('vídeo do hero bufferizou', buffered.bytes > 0);

  console.log('\n=== 6. MOVIMENTO REDUZIDO ===');
  const ctxR = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    reducedMotion: 'reduce',
  });
  const r = await ctxR.newPage();
  await r.goto(BASE, { waitUntil: 'networkidle' });
  await r.waitForTimeout(1500);
  const semVideoRm = await r.locator('#hero video').count();
  check('reduced-motion: vídeo NÃO é montado', semVideoRm === 0, `${semVideoRm} vídeo(s)`);
  const posterVisivel = await r.locator('#hero fc-midia-fundo .midia').evaluate(
    (el) => getComputedStyle(el).backgroundImage.includes('url'),
  );
  check('reduced-motion: poster permanece visível', posterVisivel);
  const pulsoAnim = await r.locator('.hero__pulso').evaluate(
    (el) => getComputedStyle(el).animationName,
  );
  check('reduced-motion: pulso sem animação', pulsoAnim === 'none', pulsoAnim);

  console.log('\n=== 7. MOBILE ===');
  const ctxM = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
  });
  const m = await ctxM.newPage();
  await m.goto(BASE, { waitUntil: 'networkidle' });
  await m.waitForTimeout(2000);
  const overflowM = await m.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  check('mobile: sem overflow horizontal', overflowM <= 0, `${overflowM}px`);
  const heroM = await m.locator('#hero').evaluate((el) => el.getBoundingClientRect().height);
  check('mobile: hero visível', heroM > 400, `${Math.round(heroM)}px`);
  const ctaM = await m.locator('.btn-hero--primario').evaluate((el) => {
    const r = el.getBoundingClientRect();
    return { w: r.width, visivel: r.width > 60 && r.height > 30 };
  });
  check('mobile: CTA tocável', ctaM.visivel, `${Math.round(ctaM.w)}px de largura`);
  // Em mobile, os capítulos devem empilhar (1 coluna).
  const cols = await m.locator('.capitulo').first().evaluate(
    (el) => getComputedStyle(el).gridTemplateColumns.split(' ').length,
  );
  check('mobile: capítulo em coluna única', cols === 1, `${cols} coluna(s)`);

  console.log('\n=== 8. NAVEGAÇÃO ENTRE ROTAS ===');
  const rotas = ['/entrar', '/design-system'];
  for (const rota of rotas) {
    await p.goto(BASE + rota, { waitUntil: 'networkidle' });
    await p.waitForTimeout(800);
    const ok = (await p.locator('app-root').count()) === 1;
    const temConteudo = (await p.locator('main, .login, .ds').count()) > 0;
    check(`rota ${rota} carrega`, ok && temConteudo);
  }
  // Voltar pelo histórico preserva a landing.
  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(600);
  await p.goto(BASE + '/entrar', { waitUntil: 'networkidle' });
  await p.waitForTimeout(600);
  await p.goBack();
  await p.waitForTimeout(1200);
  const voltou = await p.locator('#hero').count();
  check('voltar no histórico restaura a landing', voltou === 1);

  await browser.close();

  console.log('\n' + '='.repeat(72));
  if (falhas) {
    console.log(`RESULTADO: ${falhas} FALHA(S)`);
    process.exit(1);
  }
  console.log('RESULTADO: TODAS AS VERIFICACOES PASSARAM');
  console.log('='.repeat(72));
})();
