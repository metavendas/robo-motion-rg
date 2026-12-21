// Conferencia de layout antes do render: texto fora da tela, texto encostando na legenda,
// sobreposicao entre blocos e, no 9:16, nada importante na faixa dos botoes do Shorts.
// Uso: node checar.mjs <pasta_trabalho> <fmt>  -> imprime JSON com a lista de erros (vazia = ok)
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
const req = (await import('module')).createRequire(import.meta.url);
let chromium;
try { ({ chromium } = req('playwright')); } catch { ({ chromium } = await import('/opt/node22/lib/node_modules/playwright/index.mjs')); }
const [,, work, fmt] = process.argv;
const AQUI = path.dirname(fileURLToPath(import.meta.url));
const dados = JSON.parse(fs.readFileSync(path.join(work, 'dados.json'), 'utf8'));
dados.fmt = fmt; dados.capa = 'file://' + path.resolve(work, 'capa.jpg');
const V = fmt === '9x16'; const [W, H] = V ? [1080, 1920] : [1920, 1080];
const b = await chromium.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', args: ['--allow-file-access-from-files'] });
const p = await b.newPage({ viewport: { width: W, height: H } });
await p.addInitScript(`window.DADOS = ${JSON.stringify(dados)};`);
await p.goto('file://' + path.join(AQUI, 'motion.html'));
await p.evaluate(() => window.READY);
const erros = [];
for (const [i, c] of dados.cenas.entries()) {
  const t = c.ini + Math.min(c.dur - 0.45, 2.6);
  const r = await p.evaluate(([i, t, V, W, H]) => {
    window.render(t, Math.round(t * 30));
    const sc = document.getElementById('sc' + i);
    const out = [];
    const boxes = [...sc.querySelectorAll('.titulo,.tela,.destaque,.cta-url,.card,.pill,.num,.meta,.assine')].map(e => {
      let r = e.getBoundingClientRect();
      if (!e.classList.contains('card') && !e.classList.contains('pill')) { const rg = document.createRange(); rg.selectNodeContents(e); r = rg.getBoundingClientRect(); }
      return { c: e.className.split(' ').pop(), x: r.left, y: r.top, r: r.right, b: r.bottom, sw: e.scrollWidth, cw: e.clientWidth };
    });
    const cap = document.getElementById('cap').getBoundingClientRect();
    const m = 60;
    for (const k of boxes) {
      if (k.x < m || k.y < m || k.r > W - m || k.b > H - m) out.push(`${k.c} sai da tela (${k.x|0},${k.y|0},${k.r|0},${k.b|0})`);
      if (['titulo','tela','destaque','cta-url'].includes(k.c)) {
        const capTop = V ? 1290 : 905;
        if (k.b > capTop) out.push(`${k.c} encosta na legenda (base ${k.b|0} > ${capTop})`);
        if (V && k.r > 1010) out.push(`${k.c} na faixa dos botoes do Shorts`);
      }
    }
    const txt = boxes.filter(k => ['titulo','tela','destaque','card','num','meta','btn','cta-url'].includes(k.c));
    for (let a = 0; a < txt.length; a++) for (let z = a + 1; z < txt.length; z++) {
      const A = txt[a], B = txt[z];
      const ix = Math.min(A.r, B.r) - Math.max(A.x, B.x), iy = Math.min(A.b, B.b) - Math.max(A.y, B.y);
      if (ix > 8 && iy > 8) out.push(`${A.c} sobre ${B.c}`);
    }
    if (cap.right > W - 30 || cap.left < 30) out.push('legenda larga demais');
    return out;
  }, [i, t, V, W, H]);
  for (const e of r) erros.push(`cena ${c.id}: ${e}`);
}
await b.close();
console.log(JSON.stringify(erros));
