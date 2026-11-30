// Valida o audio do Hero medindo o ESTADO REAL do HTMLVideoElement e o sinal
// de audio decodificado. Nao basta checar `muted` — precisa haver som.
const { chromium } = require('playwright');

const BASE = process.env.FC_URL || 'http://127.0.0.1:4310';
let falhas = 0;

function check(nome, ok, det = '') {
  console.log(`  [${ok ? 'PASS' : 'FAIL'}] ${nome}${det ? ' — ' + det : ''}`);
  if (!ok) falhas++;
}

(async () => {
  const browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });

  console.log('='.repeat(74));
  console.log('VALIDACAO DO AUDIO DO HERO');
  console.log('='.repeat(74));

  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const p = await ctx.newPage();
  const erros = [];
  p.on('console', (m) => { if (m.type() === 'error') erros.push(m.text()); });

  await p.goto(BASE, { waitUntil: 'networkidle' });
  await p.waitForTimeout(4000);

  const v = p.locator('#hero video');
  check('video do hero presente', (await v.count()) === 1);

  // --- estado inicial
  const inicial = await v.evaluate((el) => ({
    muted: el.muted, volume: el.volume, paused: el.paused,
    temAudio: el.webkitAudioDecodedByteCount > 0 || el.mozHasAudio || false,
  }));
  console.log(`  inicial: ${JSON.stringify(inicial)}`);
  check('inicia silencioso (muted=true)', inicial.muted === true);
  check('inicia com volume 0 aplicado', inicial.volume === 0, String(inicial.volume));
  check('inicia tocando', inicial.paused === false);

  // --- botao presente?
  const btn = p.locator('.audio__btn').first();
  check('controle de audio presente', (await btn.count()) > 0);
  if ((await btn.count()) === 0) { await browser.close(); process.exit(1); }

  const rotuloInicial = await btn.getAttribute('aria-label');
  check('rotulo indica ativacao', /ativar/i.test(rotuloInicial || ''), rotuloInicial);

  // --- ativar
  await btn.click();
  await p.waitForTimeout(1800);

  const ativo = await v.evaluate((el) => ({
    muted: el.muted, volume: el.volume, paused: el.paused,
    decoded: el.webkitAudioDecodedByteCount,
  }));
  console.log(`  apos ativar: ${JSON.stringify(ativo)}`);
  check('som ativado (muted=false)', ativo.muted === false);
  check('volume > 0 aplicado', ativo.volume > 0, String(ativo.volume));
  check('continua tocando', ativo.paused === false);
  check('audio decodificado (>0 bytes)', ativo.decoded > 0, `${ativo.decoded} bytes`);

  const rotuloAtivo = await btn.getAttribute('aria-label');
  check('rotulo indica silenciar', /silenciar/i.test(rotuloAtivo || ''), rotuloAtivo);
  const pressionado = await btn.getAttribute('aria-pressed');
  check('aria-pressed=true', pressionado === 'true', String(pressionado));

  // --- volume
  const slider = p.locator('.audio__volume input');
  check('slider de volume visivel', (await slider.count()) === 1);
  if ((await slider.count()) > 0) {
    await slider.fill('20');
    await slider.dispatchEvent('input');
    await p.waitForTimeout(500);
    const vol20 = await v.evaluate((el) => el.volume);
    check('volume 20% aplicado ao elemento', Math.abs(vol20 - 0.2) < 0.06,
      String(vol20));

    await slider.fill('80');
    await slider.dispatchEvent('input');
    await p.waitForTimeout(500);
    const vol80 = await v.evaluate((el) => el.volume);
    check('volume 80% aplicado ao elemento', Math.abs(vol80 - 0.8) < 0.06,
      String(vol80));
  }

  // --- desativar
  await btn.click();
  await p.waitForTimeout(700);
  const desativado = await v.evaluate((el) => ({
    muted: el.muted, volume: el.volume,
  }));
  check('silencia imediatamente (muted=true)', desativado.muted === true);
  check('volume zerado', desativado.volume === 0, String(desativado.volume));

  // --- o estado nao pode ser revertido pelo ciclo do Angular
  await p.waitForTimeout(1500);
  const depois = await v.evaluate((el) => el.muted);
  check('estado persiste (Angular nao reverte)', depois === true);

  // --- trocar de cena nao ativa audio inesperado
  await btn.click(); // liga
  await p.waitForTimeout(800);
  await p.evaluate(() =>
    document.querySelector('#capitulo-infrastructure')?.scrollIntoView({ behavior: 'instant' }));
  await p.waitForTimeout(2500);

  const heroFora = await v.evaluate((el) => el.muted).catch(() => null);
  const infraV = p.locator('#capitulo-infrastructure video');
  const infraMudo = (await infraV.count()) > 0
    ? await infraV.evaluate((el) => el.muted) : null;
  check('cena sem audio permanece muda', infraMudo === null || infraMudo === true,
    String(infraMudo));
  check('hero silenciado ao sair de foco', heroFora === true, String(heroFora));
  const controleFora = await p.locator('.audio__btn').count();
  check('controle some na cena sem audio', controleFora === 0, `${controleFora}`);

  // --- voltar ao hero: permanece silencioso (nao retoma sozinho)
  //
  // O spec exige "interrupcao ou silenciamento ao sair da secao". Retomar o
  // audio automaticamente ao voltar seria uma reproducao inesperada — o
  // usuario nao pediu som de novo. O botao volta a oferecer a ativacao.
  await p.evaluate(() => window.scrollTo(0, 0));
  await p.waitForTimeout(2500);
  const voltou = await v.evaluate((el) => ({ muted: el.muted }));
  check('voltar ao hero permanece silencioso', voltou.muted === true,
    String(voltou.muted));
  const controleVolta = await p.locator('.audio__btn').count();
  check('controle reaparece no hero', controleVolta > 0, String(controleVolta));

  check('sem erros de console', erros.length === 0, erros.slice(0, 2).join(' | '));

  await browser.close();
  console.log('\n' + '='.repeat(74));
  if (falhas) { console.log(`RESULTADO: ${falhas} FALHA(S)`); process.exit(1); }
  console.log('RESULTADO: AUDIO VALIDADO');
})();
