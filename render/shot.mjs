// Filma motion.html quadro a quadro (o relógio da página é o quadro, nunca o tempo real).
// Uso: node shot.mjs <pasta_trabalho> <fmt 16x9|9x16> <saida_quadros> [workers] [stills "t1,t2"]
// A pasta de trabalho tem dados.json e capa.jpg; motion.html e fonts/ ficam ao lado deste script.
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
const req = (await import('module')).createRequire(import.meta.url);
let chromium;
try { ({ chromium } = req('playwright')); } catch { ({ chromium } = await import('/opt/node22/lib/node_modules/playwright/index.mjs')); }

const [,, work, fmt, out, nw = '3', stills] = process.argv;
const AQUI = path.dirname(fileURLToPath(import.meta.url));
const dados = JSON.parse(fs.readFileSync(path.join(work, 'dados.json'), 'utf8'));
dados.fmt = fmt;
dados.capa = 'file://' + path.resolve(work, 'capa.jpg');
dados.foto = dados.capa; // gastro.html usa a foto da receita (baixada como capa.jpg)
if (stills) dados.sem_legenda = true; // capa/foto: sem a legenda da fala por cima
const [W, H] = fmt === '9x16' ? [1080, 1920] : [1920, 1080];
const FPS = 30;
const total = Math.round(dados.duracao * FPS);
fs.mkdirSync(out, { recursive: true });
const exe = process.env.CHROME_PATH || '/usr/bin/google-chrome';
const browser = await chromium.launch({ executablePath: exe, args: ['--allow-file-access-from-files', '--disable-web-security'] });

async function pagina() {
  const p = await browser.newPage({ viewport: { width: W, height: H } });
  await p.addInitScript(`window.DADOS = ${JSON.stringify(dados)};`);
  await p.goto('file://' + path.join(AQUI, process.env.MOTION_PAGINA || 'motion.html')); // gastro.html: receita do dia (23/12/2026)
  await p.evaluate(() => window.READY);
  return p;
}
if (stills) {
  const p = await pagina();
  for (const t of stills.split(',').map(Number)) {
    await p.evaluate(([t]) => window.render(t, Math.round(t * 30)), [t]);
    await p.screenshot({ path: path.join(out, `s_${fmt}_${t.toFixed(2)}.jpg`), type: 'jpeg', quality: 88 });
  }
} else {
  const n = Math.max(1, +nw);
  const fatia = Math.ceil(total / n);
  await Promise.all(Array.from({ length: n }, async (_, k) => {
    const p = await pagina();
    for (let f = k * fatia; f < Math.min(total, (k + 1) * fatia); f++) {
      await p.evaluate(([f]) => window.render(f / 30, f), [f]);
      await p.screenshot({ path: path.join(out, `f_${String(f).padStart(5, '0')}.jpg`), type: 'jpeg', quality: 90 });
    }
  }));
}
await browser.close();
console.log('quadros', stills ? 'stills' : total);
