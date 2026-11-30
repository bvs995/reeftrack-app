// Genera páginas legales en HTML estático (sin JavaScript) dentro de dist/ después de `vite build`.
//
// Google Play revisa la URL de la política de privacidad con herramientas que pueden no ejecutar
// JavaScript; la versión React (LegalPage) se vería vacía para ellas. Con cleanUrls de Vercel,
// /privacidad sirve dist/privacidad.html antes que la reescritura a la SPA.
//
// Fuentes: ../PRIVACY.md, ../TERMS.md y src/legal/eliminar-cuenta.md (las mismas que usa la app).
import { readFileSync, writeFileSync, existsSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const frontend = join(here, '..');
const repo = join(frontend, '..');
const dist = join(frontend, 'dist');

const PAGES = [
  { src: join(repo, 'PRIVACY.md'), out: 'privacidad.html', title: 'Política de Privacidad' },
  { src: join(repo, 'TERMS.md'), out: 'terminos.html', title: 'Términos de Uso' },
  { src: join(frontend, 'src', 'legal', 'eliminar-cuenta.md'), out: 'eliminar-cuenta.html', title: 'Eliminar tu cuenta' },
];

const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// Negritas, código y enlaces internos [texto](/ruta). El texto se escapa antes.
function inline(text) {
  let out = esc(text);
  out = out.replace(/\[([^\]]+)\]\((\/[^)\s]*)\)/g, '<a href="$2">$1</a>');
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/`([^`]+)`/g, '<code>$1</code>');
  return out;
}

export function markdownToHtml(md) {
  const lines = md.replace(/\r\n/g, '\n').replace(/<!--[\s\S]*?-->/g, '').split('\n');
  const html = [];
  let list = null; let para = []; let table = [];
  const flushPara = () => { if (para.length) { html.push(`<p>${inline(para.join(' '))}</p>`); para = []; } };
  const flushList = () => { if (list) { html.push(`<${list.tag}>${list.items.map((i) => `<li>${inline(i)}</li>`).join('')}</${list.tag}>`); list = null; } };
  const flushTable = () => {
    if (!table.length) return;
    const cells = (r) => r.replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
    const rows = table.filter((r) => !/^\|?\s*:?-{3,}/.test(r));
    const [head, ...body] = rows;
    html.push('<div class="table"><table><thead><tr>' + cells(head).map((c) => `<th>${inline(c)}</th>`).join('')
      + '</tr></thead><tbody>' + body.map((r) => '<tr>' + cells(r).map((c) => `<td>${inline(c)}</td>`).join('') + '</tr>').join('')
      + '</tbody></table></div>');
    table = [];
  };
  for (const raw of lines) {
    const line = raw.trim();
    if (line.startsWith('|')) { flushPara(); flushList(); table.push(line); continue; }
    flushTable();
    if (!line) { flushPara(); flushList(); continue; }
    if (/^(-{3,}|\*{3,})$/.test(line)) { flushPara(); flushList(); html.push('<hr>'); continue; }
    const h = line.match(/^(#{1,4})\s+(.*)$/);
    if (h) { flushPara(); flushList(); const n = h[1].length; html.push(`<h${n}>${inline(h[2])}</h${n}>`); continue; }
    const b = line.match(/^[*-]\s+(.*)$/); const o = line.match(/^\d+\.\s+(.*)$/);
    if (b || o) {
      flushPara();
      const tag = o ? 'ol' : 'ul';
      if (!list || list.tag !== tag) { flushList(); list = { tag, items: [] }; }
      list.items.push((b || o)[1]);
      continue;
    }
    flushList(); para.push(line);
  }
  flushPara(); flushList(); flushTable();
  return html.join('\n');
}

const CSS = `
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#020617;color:#cbd5e1;font:16px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
header{position:sticky;top:0;background:rgba(2,6,23,.92);border-bottom:1px solid #1e293b;backdrop-filter:blur(6px)}
.bar{max-width:760px;margin:0 auto;padding:12px 16px;display:flex;justify-content:space-between;align-items:center;gap:12px}
.brand{display:flex;align-items:center;gap:8px;color:#fff;font-weight:800;text-decoration:none}
.brand img{width:28px;height:28px;border-radius:8px}
nav a{color:#22d3ee;font-size:13px;font-weight:600;text-decoration:none;margin-left:14px}
main{max-width:760px;margin:0 auto;padding:28px 16px 48px}
h1{color:#fff;font-size:28px;line-height:1.25;margin:0 0 16px}
h2{color:#67e8f9;font-size:20px;margin:32px 0 12px}
h3,h4{color:#fff;font-size:16px;margin:20px 0 8px}
strong{color:#fff}
a{color:#22d3ee}
code{background:#1e293b;color:#67e8f9;padding:1px 5px;border-radius:5px;font-size:.92em;word-break:break-word}
hr{border:0;border-top:1px solid #1e293b;margin:24px 0}
ul,ol{padding-left:24px}
li{margin:4px 0}
.table{overflow-x:auto;border:1px solid #1e293b;border-radius:12px;margin:0 0 16px}
table{width:100%;border-collapse:collapse;font-size:14px}
th{background:#0f172a;color:#fff;text-align:left}
th,td{padding:8px 12px;vertical-align:top;border-top:1px solid #1e293b}
footer{max-width:760px;margin:0 auto;padding:0 16px 40px;font-size:14px}
`;

function page({ title, body }) {
  return `<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)} | AquaReef</title>
<meta name="description" content="${esc(title)} de AquaReef, app de Pixel Reef Studio.">
<link rel="icon" type="image/png" href="/icon-192.png">
<style>${CSS}</style>
</head>
<body>
<header><div class="bar">
<a class="brand" href="/"><img src="/icon-192.png" alt="">AquaReef</a>
<nav><a href="/privacidad">Privacidad</a><a href="/terminos">Términos</a><a href="/eliminar-cuenta">Eliminar cuenta</a></nav>
</div></header>
<main>
${body}
</main>
<footer><a href="/">← Volver a AquaReef</a></footer>
</body>
</html>
`;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  if (!existsSync(dist)) mkdirSync(dist, { recursive: true });
  for (const p of PAGES) {
    const html = page({ title: p.title, body: markdownToHtml(readFileSync(p.src, 'utf8')) });
    writeFileSync(join(dist, p.out), html, 'utf8');
    console.log(`páginas legales: dist/${p.out} (${html.length} bytes)`);
  }
}
