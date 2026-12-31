"""Ferramenta de cortes do acervo (mudanca 5 da estrategia dos 7 canais, 21/12/2026). Roda no PC do Edson.

Transforma os programas gravados (H:\\HD VÍDEOS GRAVADOS, 45 a 110 min cada) em cortes de 12 a 20 min por tema,
com filtro de palavras sensíveis e uma FILA para o Edson aprovar antes de qualquer coisa sair. Custo zero:
transcrição local (faster-whisper, sem internet depois de baixar o modelo), sem IA paga, sem enviar nada.

Passos (cada um retoma de onde parou):
  python cortes.py transcrever "H:\\HD VÍDEOS GRAVADOS"   # grava o texto de cada vídeo (demora: deixe rodando à noite)
  python cortes.py propor                                 # divide em capítulos, sugere tema/canal/título, marca alertas
  python cortes.py fila                                   # abre a fila no navegador: assistir, ajustar, aprovar/recusar
  python cortes.py cortar                                 # corta só os aprovados -> Documents\\robo-youtube\\cortes\\prontos

A triagem de QUAIS vídeos entram (inédito / no ar / privado) é feita em outra conversa; esta ferramenta só corta.
Regras: nada com termo bloqueado vai para o YouTube (fica "só site"); termo de cuidado vai para "revisar";
título factual, sem sensacionalismo; o Edson aprova um por um.
"""
import argparse, hashlib, html, json, os, re, shutil, subprocess, sys, threading, unicodedata, webbrowser
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE = Path.home() / "Documents" / "robo-youtube" / "cortes"
TRANS = BASE / "transcricoes"
FILA = BASE / "fila.json"
PRONTOS = BASE / "prontos"
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".wmv", ".flv", ".webm", ".mts", ".ts"}
MIN_S, MAX_S, ALVO_S = 12 * 60, 20 * 60, 15 * 60

# ---------------------------------------------------------------- temas e filtro (editar aqui)
TEMAS = {
    "saude": ("@sauderedeglobal", "saúde nutrição alimentação vitamina proteína açúcar intestino sono médico doença coração pressão diabetes "
              "colesterol obesidade emagrecer exercício treino ansiedade depressão mente cérebro chá planta remédio natural imunidade"),
    "economia": ("@redeglobaleconomia", "economia dólar real inflação juros selic banco central dívida imposto preço mercado bolsa investimento "
                 "dinheiro renda salário poupança crédito pib comércio exportação agronegócio petróleo commodities"),
    "trabalho": ("@redeglobaltrabalho", "trabalho emprego carreira empresa empreender empreendedor vendas cliente negócio clt currículo profissão "
                 "liderança equipe produtividade marketing"),
    "geopolitica": ("@redeglobaldecomunicacao", "guerra rússia china estados unidos eua ucrânia israel irã otan brics europa eleição governo "
                    "presidente diplomacia sanções conflito militar fronteira geopolítica"),
    "ia": ("@escolaredeglobalai", "inteligência artificial ia chatgpt claude gemini robô automação algoritmo prompt dados tecnologia aplicativo "
           "software computador internet digital ferramenta"),
}
BLOQUEAR = ["coronatech", "nova ordem mundial", "nom ", "tribulação", "grande tribulação", "anticristo", "marca da besta", "apocalipse",
            "plandemia", "microchip", "reptiliano", "illuminati", "agenda 2030", "despovoamento", "genocídio", "fim dos tempos",
            "vacina mata", "chip na vacina", "gwen"]
CUIDADO = ["vacina", "cura", "câncer", "cancer", "fim do mundo", "bomba atômica", "nuclear", "terceira guerra", "satanás", "profecia",
           "conspiração", "big bang", "mentira", "golpe", "fraude", "ataque", "morte", "remédio", "tratamento"]
PARADAS = set("""a o e é de da do das dos em no na nos nas um uma uns umas para pra por com sem que se não mas mais muito muita
muitos muitas como quando onde porque então isso isto esse essa este esta aquele aquela ele ela eles elas eu você vocês nós
gente ser estar ter haver foi era são está estão tem têm vai vão vou já também só ou ao aos à às pelo pela pelos pelas
lá aqui aí ali sobre entre até depois antes ainda bem tudo todo toda todos todas coisa coisas aí né tá tô ok então assim
dizer disse diz fazer faz fez pode podem vamos vai sim agora hoje ontem amanhã ano anos dia dias vez vezes""".split())


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg  # pip install imageio-ffmpeg (traz o ffmpeg pronto)
    return imageio_ffmpeg.get_ffmpeg_exe()


def chave(p: Path):
    return hashlib.sha1(str(p.resolve()).encode("utf-8")).hexdigest()[:12]


def ler_fila():
    return json.loads(FILA.read_text(encoding="utf-8")) if FILA.exists() else {"cortes": []}


def gravar_fila(f):
    tmp = FILA.with_suffix(".tmp")
    tmp.write_text(json.dumps(f, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(FILA)


def mmss(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


# ---------------------------------------------------------------- 1. transcrever
def transcrever(pasta, modelo, limite):
    from faster_whisper import WhisperModel  # pip install faster-whisper
    TRANS.mkdir(parents=True, exist_ok=True)
    videos = sorted(p for p in Path(pasta).rglob("*") if p.suffix.lower() in VIDEO_EXT)
    faltam = [v for v in videos if not (TRANS / f"{chave(v)}.json").exists()]
    print(f"{len(videos)} vídeos na pasta, {len(videos) - len(faltam)} já transcritos, {len(faltam)} faltam.")
    if not faltam:
        return
    m = WhisperModel(modelo, device="cpu", compute_type="int8")
    for i, v in enumerate(faltam[:limite or None], 1):
        print(f"[{i}/{min(len(faltam), limite or len(faltam))}] {v.name}", flush=True)
        try:
            segs, info = m.transcribe(str(v), language="pt", vad_filter=True, beam_size=1)
            out = [{"ini": round(s.start, 2), "fim": round(s.end, 2), "texto": s.text.strip()} for s in segs]
        except Exception as e:
            print("   não deu para transcrever:", str(e)[:200])
            continue
        (TRANS / f"{chave(v)}.json").write_text(json.dumps({"arquivo": str(v), "duracao": round(info.duration, 1), "modelo": modelo,
                                                            "segmentos": out}, ensure_ascii=False), encoding="utf-8")
        print(f"   ok: {mmss(info.duration)}, {len(out)} trechos", flush=True)


# ---------------------------------------------------------------- 2. propor
def palavras(txt):
    return [w for w in re.findall(r"[a-zà-ú]{4,}", txt.lower()) if w not in PARADAS]


def dividir(segs, dur):
    """Capítulos de 12 a 20 min, cortando na pausa (silêncio entre falas) onde o assunto mais muda."""
    if dur <= MAX_S + 60:
        return [(0.0, dur)] if dur >= MIN_S * 0.75 else []
    pausas = [(segs[i]["fim"], segs[i + 1]["ini"]) for i in range(len(segs) - 1) if segs[i + 1]["ini"] - segs[i]["fim"] >= 0.6]
    caps, ini = [], 0.0
    while dur - ini > MAX_S:
        cands = [(a, b) for a, b in pausas if ini + MIN_S <= a <= ini + MAX_S and dur - b >= MIN_S * 0.6]
        if not cands:
            corte = ini + ALVO_S
        else:
            def nota(p):
                a, b = p
                antes = Counter(palavras(" ".join(s["texto"] for s in segs if a - 180 <= s["ini"] < a)))
                depois = Counter(palavras(" ".join(s["texto"] for s in segs if b <= s["ini"] < b + 180)))
                comum = sum((antes & depois).values()) / (1 + min(sum(antes.values()), sum(depois.values())))
                return (b - a) * 0.6 + (1 - comum) * 2 - abs(a - (ini + ALVO_S)) / 600
            a, b = max(cands, key=nota)
            corte = (a + b) / 2
        caps.append((ini, corte))
        ini = corte
    caps.append((ini, dur))
    return caps


def classificar(txt):
    t = sem_acento(txt)
    notas = {k: sum(t.count(" " + sem_acento(w)) for w in lista.split()) for k, (_, lista) in TEMAS.items()}
    tema = max(notas, key=notas.get)
    return (tema if notas[tema] >= 3 else "geral"), notas


def alertas(txt):
    t = " " + sem_acento(txt) + " "
    blq = sorted({w for w in BLOQUEAR if sem_acento(w) in t})
    cui = sorted({w for w in CUIDADO if " " + sem_acento(w) in t})
    return blq, cui


def titulo_sugerido(segs_cap, chaves):
    frases = re.split(r"(?<=[.!?])\s+", " ".join(s["texto"] for s in segs_cap))
    boas = [f for f in frases if 40 <= len(f) <= 110 and "?" not in f[:-1]]
    if not boas:
        return " · ".join(w.capitalize() for w in chaves[:4])
    melhor = max(boas, key=lambda f: sum(w in f.lower() for w in chaves) - len(f) / 400)
    return melhor.rstrip(".!").strip()[:95]


def propor():
    fila = ler_fila()
    ja = {(c["arquivo"], round(c["ini"])) for c in fila["cortes"]}
    novos = 0
    for tj in sorted(TRANS.glob("*.json")):
        t = json.loads(tj.read_text(encoding="utf-8"))
        segs = t["segmentos"]
        if not segs:
            continue
        for k, (ini, fim) in enumerate(dividir(segs, t["duracao"]), 1):
            if (t["arquivo"], round(ini)) in ja:
                continue
            sc = [s for s in segs if ini <= s["ini"] < fim]
            txt = " ".join(s["texto"] for s in sc)
            tema, notas = classificar(txt)
            blq, cui = alertas(txt)
            chaves = [w for w, _ in Counter(palavras(txt)).most_common(12)]
            fila["cortes"].append({
                "id": f"{chave(Path(t['arquivo']))}_{k:02d}", "arquivo": t["arquivo"], "ini": round(ini, 1), "fim": round(fim, 1),
                "tema": tema, "canal": TEMAS.get(tema, ("@redeglobaldecomunicacao",))[0], "palavras": chaves,
                "alerta_bloqueio": blq, "alerta_cuidado": cui,
                "situacao": "so_site" if blq else ("revisar" if cui else "pendente"),
                "titulo": titulo_sugerido(sc, chaves), "texto": txt[:6000], "decisao": None, "cortado": None})
            novos += 1
    gravar_fila(fila)
    c = Counter(x["situacao"] for x in fila["cortes"])
    print(f"{novos} cortes novos na fila. Total {len(fila['cortes'])}: " + ", ".join(f"{k} {v}" for k, v in c.items()))


# ---------------------------------------------------------------- 3. fila (navegador local, só neste PC)
PAGINA = """<!doctype html><html lang=pt-BR><meta charset=utf-8><title>Fila de cortes · Rede Global</title>
<style>body{font:16px system-ui;margin:0;background:#0b0e14;color:#e9edf5}header{position:sticky;top:0;background:#121826;padding:12px 20px;display:flex;gap:12px;align-items:center;flex-wrap:wrap;z-index:2}
.c{border:1px solid #263047;border-radius:12px;margin:14px 20px;padding:14px;display:grid;grid-template-columns:420px 1fr;gap:16px}
video{width:420px;border-radius:8px;background:#000}.t{font-weight:700;font-size:18px;width:100%;background:#0b0e14;color:#fff;border:1px solid #33405e;border-radius:6px;padding:6px}
.tag{display:inline-block;padding:2px 8px;border-radius:999px;font-size:13px;margin:2px;background:#22304d}.blq{background:#7a1d24}.cui{background:#6b5a12}
button{font:inherit;padding:8px 14px;border-radius:8px;border:0;cursor:pointer;margin-right:6px}.ok{background:#16b39a;color:#032}.no{background:#38425c;color:#fff}
.txt{max-height:120px;overflow:auto;font-size:14px;color:#b7bfd0;margin-top:8px}.dec{font-weight:700}input.n{width:90px}</style>
<header><b>Fila de cortes</b><select id=f><option value=abertos>Pendentes e revisar</option><option value=todos>Todos</option><option value=aprovado>Aprovados</option><option value=so_site>Só site</option></select><span id=cont></span></header>
<div id=lista></div>
<script>
let F=[];const $=s=>document.querySelector(s);const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const hms=t=>{t=Math.round(t);return Math.floor(t/3600)+':'+String(Math.floor(t%3600/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0')};
async function carregar(){F=(await (await fetch('/dados')).json()).cortes;mostrar()}
function mostrar(){const f=$('#f').value;const L=F.filter(c=>f==='todos'||(f==='abertos'?!c.decisao&&c.situacao!=='so_site':(f==='aprovado'?c.decisao==='aprovado':c.situacao===f)));
$('#cont').textContent=L.length+' de '+F.length;
$('#lista').innerHTML=L.slice(0,40).map(c=>`<div class=c id="${c.id}"><div><video controls preload=none src="/video/${c.id}#t=${c.ini},${c.fim}"></video>
<div>Início <input class=n value="${hms(c.ini)}" data-k=ini> Fim <input class=n value="${hms(c.fim)}" data-k=fim> (${Math.round((c.fim-c.ini)/60)} min)</div></div>
<div><input class=t value="${esc(c.titulo)}"><div><span class=tag>${esc(c.tema)} → ${esc(c.canal)}</span>${c.alerta_bloqueio.map(w=>`<span class="tag blq">bloqueado: ${esc(w)}</span>`).join('')}${c.alerta_cuidado.map(w=>`<span class="tag cui">cuidado: ${esc(w)}</span>`).join('')}
<span class=tag>${esc(c.arquivo.split(/[\\\\/]/).pop())}</span></div><div class=txt>${esc(c.texto)}</div>
<div style=margin-top:10px>${c.situacao==='so_site'?'<i>Tem termo bloqueado: fica só no site.</i> ':`<button class=ok onclick="dec('${c.id}','aprovado')">Aprovar</button>`}<button class=no onclick="dec('${c.id}','recusado')">Recusar</button><span class=dec>${c.decisao||''}</span></div></div></div>`).join('')}
const seg=s=>s.split(':').reduce((a,b)=>a*60+(+b||0),0);
async function dec(id,d){const el=document.getElementById(id);const b={id,decisao:d,titulo:el.querySelector('.t').value};el.querySelectorAll('input.n').forEach(i=>b[i.dataset.k]=seg(i.value));
const r=await (await fetch('/decidir',{method:'POST',body:JSON.stringify(b)})).json();if(!r.ok){alert(r.erro);return}Object.assign(F.find(c=>c.id===id),r.corte);mostrar()}
$('#f').onchange=mostrar;carregar();
</script></html>"""


class Fila(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, o, code=200):
        b = json.dumps(o, ensure_ascii=False).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            b = PAGINA.encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(b)
        elif u.path == "/dados":
            self._json(ler_fila())
        elif u.path.startswith("/video/"):
            cid = unquote(u.path[7:])
            c = next((x for x in ler_fila()["cortes"] if x["id"] == cid), None)
            if not c or not Path(c["arquivo"]).exists():
                return self._json({"erro": "vídeo não encontrado (o HD H: está ligado?)"}, 404)
            self._arquivo(Path(c["arquivo"]))
        else:
            self._json({"erro": "nada aqui"}, 404)

    def _arquivo(self, p: Path):  # com Range, para o navegador pular direto para o início do corte
        tam = p.stat().st_size
        rg = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        ini, fim = (int(rg.group(1) or 0), int(rg.group(2) or tam - 1)) if rg else (0, tam - 1)
        fim = min(fim, tam - 1, ini + 8 * 1024 * 1024)
        self.send_response(206 if rg else 200)
        self.send_header("Content-Type", "video/mp4"); self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range", f"bytes {ini}-{fim}/{tam}"); self.send_header("Content-Length", str(fim - ini + 1)); self.end_headers()
        with open(p, "rb") as f:
            f.seek(ini)
            try:
                self.wfile.write(f.read(fim - ini + 1))
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self):
        if urlparse(self.path).path != "/decidir":
            return self._json({"ok": False}, 404)
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        fila = ler_fila()
        c = next((x for x in fila["cortes"] if x["id"] == b.get("id")), None)
        if not c:
            return self._json({"ok": False, "erro": "corte não encontrado"})
        if b.get("decisao") == "aprovado" and c["situacao"] == "so_site":
            return self._json({"ok": False, "erro": "Este corte tem termo bloqueado: não vai para o YouTube."})
        ini, fim = float(b.get("ini", c["ini"])), float(b.get("fim", c["fim"]))
        if not (0 <= ini < fim) or fim - ini < 60:
            return self._json({"ok": False, "erro": "início/fim inválidos"})
        c.update({"decisao": b.get("decisao"), "titulo": str(b.get("titulo") or c["titulo"])[:100], "ini": ini, "fim": fim})
        gravar_fila(fila)
        self._json({"ok": True, "corte": c})


def fila_web(porta):
    srv = ThreadingHTTPServer(("127.0.0.1", porta), Fila)
    url = f"http://127.0.0.1:{porta}/"
    print("Fila aberta em", url, "(feche esta janela para parar)")
    threading.Timer(1, lambda: webbrowser.open(url)).start()
    srv.serve_forever()


# ---------------------------------------------------------------- 4. cortar
def nome_arquivo(s):
    s = re.sub(r'[<>:"/\\|?*\n\r]+', " ", s).strip()
    return re.sub(r"\s+", " ", s)[:90] or "corte"


def cortar():
    fila = ler_fila()
    PRONTOS.mkdir(parents=True, exist_ok=True)
    ff = ffmpeg()
    feitos = 0
    for c in fila["cortes"]:
        if c["decisao"] != "aprovado" or c["situacao"] == "so_site" or (c.get("cortado") and Path(c["cortado"]).exists()):
            continue
        if not Path(c["arquivo"]).exists():
            print("pulei (vídeo não encontrado):", c["arquivo"])
            continue
        destino = PRONTOS / f"{c['id']} {nome_arquivo(c['titulo'])}.mp4"
        print("cortando", destino.name, flush=True)
        r = subprocess.run([ff, "-y", "-ss", str(c["ini"]), "-i", c["arquivo"], "-t", str(c["fim"] - c["ini"]),
                            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(destino)], capture_output=True, text=True)
        if r.returncode != 0:
            print("   falhou:", r.stderr[-300:])
            continue
        desc = (f"{c['titulo']}\n\nTrecho do programa Rede Global de Comunicação Conhecimento é Poder, com Edson.\n"
                f"Canal sugerido: {c['canal']} · tema {c['tema']}\n"
                f"Assine nosso conteúdo em reais: redeglobaldecomunicacao.com.br (botão Assine Já).\n")
        destino.with_suffix(".txt").write_text(desc, encoding="utf-8")
        c["cortado"] = str(destino)
        gravar_fila(fila)
        feitos += 1
    print(f"{feitos} corte(s) prontos em {PRONTOS}")


def main():
    ap = argparse.ArgumentParser(description="Cortes do acervo da Rede Global")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("transcrever"); t.add_argument("pasta", nargs="?", default=r"H:\HD VÍDEOS GRAVADOS")
    t.add_argument("--modelo", default="base", help="base (rápido, bom para triagem) ou small (mais preciso, ~3x mais lento)")
    t.add_argument("--limite", type=int, default=0, help="quantos vídeos nesta rodada (0 = todos)")
    sub.add_parser("propor")
    f = sub.add_parser("fila"); f.add_argument("--porta", type=int, default=8765)
    sub.add_parser("cortar")
    a = ap.parse_args()
    BASE.mkdir(parents=True, exist_ok=True)
    {"transcrever": lambda: transcrever(a.pasta, a.modelo, a.limite), "propor": propor,
     "fila": lambda: fila_web(a.porta), "cortar": cortar}[a.cmd]()


if __name__ == "__main__":
    main()
