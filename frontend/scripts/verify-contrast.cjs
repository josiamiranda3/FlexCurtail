/**
 * Auditoria de contraste WCAG 2.2 medida no navegador real.
 *
 * Percorre elementos de texto visíveis, calcula a razão de contraste entre a
 * cor computada do texto e o fundo efetivo, e reporta violações AA.
 */
const { chromium } = require('playwright');

const URL_BASE = process.env.FC_URL || 'http://127.0.0.1:4300';

function luminancia([r, g, b]) {
  const canal = (c) => {
    const v = c / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b);
}

function contraste(a, b) {
  const l1 = luminancia(a);
  const l2 = luminancia(b);
  const [claro, escuro] = l1 > l2 ? [l1, l2] : [l2, l1];
  return (claro + 0.05) / (escuro + 0.05);
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(URL_BASE, { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  const amostras = await page.evaluate(() => {
    const parse = (s) => {
      const m = s.match(/rgba?\(([^)]+)\)/);
      if (!m) return null;
      const p = m[1].split(',').map((x) => parseFloat(x.trim()));
      return { rgb: [p[0], p[1], p[2]], alpha: p.length > 3 ? p[3] : 1 };
    };

    const fundoEfetivo = (el) => {
      let atual = el;
      while (atual && atual !== document.documentElement) {
        const cs = getComputedStyle(atual);
        const bg = parse(cs.backgroundColor);
        if (bg && bg.alpha > 0.85) return bg.rgb;
        atual = atual.parentElement;
      }
      const body = getComputedStyle(document.body).backgroundColor;
      const b = parse(body);
      return b ? b.rgb : [9, 13, 20];
    };

    const out = [];
    const vistos = new Set();
    document.querySelectorAll('h1,h2,h3,p,span,td,th,button,a,code').forEach((el) => {
      const texto = (el.textContent || '').trim();
      if (!texto || texto.length > 120) return;
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) return;
      const cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none') return;
      const cor = parse(cs.color);
      if (!cor) return;
      const chave = `${cs.color}|${cs.fontSize}|${cs.fontWeight}`;
      if (vistos.has(chave)) return;
      vistos.add(chave);
      out.push({
        amostra: texto.slice(0, 40),
        tag: el.tagName.toLowerCase(),
        classe: el.className && el.className.toString().slice(0, 40),
        cor: cor.rgb,
        fundo: fundoEfetivo(el),
        fontSize: parseFloat(cs.fontSize),
        fontWeight: parseInt(cs.fontWeight, 10) || 400,
      });
    });
    return out;
  });

  let violacoes = 0;
  let verificados = 0;
  console.log('--- auditoria de contraste (WCAG AA) ---');
  for (const a of amostras) {
    const razao = contraste(a.cor, a.fundo);
    const grande = a.fontSize >= 18.66 || (a.fontSize >= 14 && a.fontWeight >= 700);
    const minimo = grande ? 3.0 : 4.5;
    verificados++;
    if (razao < minimo) {
      violacoes++;
      console.log(
        `[FAIL] ${razao.toFixed(2)}:1 (min ${minimo}) <${a.tag}> "${a.amostra}" ` +
          `cor=${a.cor} fundo=${a.fundo} ${a.fontSize}px/${a.fontWeight}`
      );
    }
  }
  console.log(
    `\nRESULTADO: ${verificados - violacoes}/${verificados} combinações conformes`
  );

  await browser.close();
  process.exit(violacoes ? 1 : 0);
})();
