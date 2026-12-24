"""Aviso do Catalogo de Videos 2027 (24/12/2026): Facebook (album de 7 fotos nas Paginas PT) e Threads (texto + tela 1).
Textos aprovados pelo Edson em /mnt/project-files/catalogo-carrossel-ig/textos-por-canal.md (itens 3 e 4).
Workflow catalogo-aviso: aplicar vazio = so mostra; aplicar = sim publica. Nunca repete (procura o link nos ultimos posts)."""
import json, os, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import redes  # noqa: E402

H, G, T = redes._http, redes.GRAPH, redes.THREADS
APLICAR = (os.environ.get("APLICAR") or "").strip().lower() == "sim"
SO = (os.environ.get("SO") or "").strip().lower()
MARCA = "catalogo-videos-rede-global"
BASE = "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/robo-motion/2026-12-24/instagram/"
FOTOS = [BASE + f"catalogo_c{i}.jpg" for i in range(1, 8)]
# Paginas em ingles/espanhol ficam de fora: o catalogo so existe em portugues
FORA = {redes._norm(n) for n in ("Rede Global News Brazil", "Rede Global Noticias Brasil")}

FB = """O noticiário esquece em 24 horas. A Rede Global guardou 422.

431 vídeos sobre o que está por trás da manchete, de abril de 2021 até hoje: guerra, juros, saúde, inteligência artificial e trabalho. Está tudo num catálogo grátis em PDF, com os 96 vídeos que você assiste sem pagar e o jeito de ver no celular, no computador e na TV.

👉 Baixe aqui: https://www.redeglobaldecomunicacao.com.br/catalogo-videos-rede-global.pdf?utm_source=facebook&utm_medium=social&utm_campaign=catalogo2027

Salve o link. Se apagar o arquivo, ele continua no mesmo endereço."""

TH = """O noticiário esquece em 24 horas. A gente guardou 422 horas de vídeo.

431 vídeos sobre quem ganha, quem paga e quem decide. Catálogo grátis em PDF, 10 páginas:
redeglobaldecomunicacao.com.br/catalogo-videos-rede-global.pdf

Qual tema a TV resume em 30 segundos e merecia uma hora inteira?"""

EDGE = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion"


def edge(acao, **corpo):
    req = urllib.request.Request(EDGE, data=json.dumps({"acao": acao, **corpo}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode() or "{}")


def trava():
    agora = datetime.now(timezone(timedelta(hours=-3)))
    m = agora.hour * 60 + agora.minute
    return 18 * 60 + 45 <= m < 20 * 60 + 15, agora.strftime("%d/%m %H:%M BRT")


def facebook():
    tok = os.environ["META_TOKEN"].strip()
    todas = H(f"{G}/me/accounts?fields=id,name,access_token&limit=50&access_token={tok}")[0].get("data", [])
    pgs = [p for p in todas if redes._norm(p.get("name")) not in FORA]
    print("facebook: Paginas PT:", ", ".join(p["name"] for p in pgs), "| fora:", ", ".join(p["name"] for p in todas if p not in pgs), flush=True)
    res = []
    for i, p in enumerate(pgs):
        pt, pid = p["access_token"], p["id"]
        try:
            ult = H(f"{G}/{pid}/posts?fields=message,permalink_url&limit=15&access_token={pt}")[0].get("data", [])
            ja = [u for u in ult if MARCA in (u.get("message") or "")]
            if ja:
                print("  ", p["name"], "JA TEM:", ja[0].get("permalink_url")); res.append({"pagina": p["name"], "link": ja[0].get("permalink_url"), "status": "ja"}); continue
            if not APLICAR:
                print("  ", p["name"], "publicaria album de 7 fotos"); continue
            ids = []
            for f in FOTOS:
                r, _ = H(f"{G}/{pid}/photos", {"url": f, "published": "false", "access_token": pt}, form=True)
                ids.append(r["id"])
            corpo = {"message": FB, "access_token": pt}
            for k, mid in enumerate(ids):
                corpo[f"attached_media[{k}]"] = json.dumps({"media_fbid": mid})
            r, _ = H(f"{G}/{pid}/feed", corpo, form=True)
            link = H(f"{G}/{r['id']}?fields=permalink_url&access_token={pt}")[0].get("permalink_url")
            print("  ", p["name"], "OK:", link, flush=True); res.append({"pagina": p["name"], "link": link, "status": "ok"})
            if i < len(pgs) - 1:
                time.sleep(45)
        except Exception as e:
            print("  ", p["name"], "FALHOU:", redes._sem_token(str(e))[:300], flush=True); res.append({"pagina": p["name"], "status": "falhou"})
    return res


def threads():
    tok = redes._threads_token(edge)
    ult = H(f"{T}/me/threads?fields=text,permalink&limit=15&access_token={tok}")[0].get("data", [])
    ja = [u for u in ult if MARCA in (u.get("text") or "")]
    if ja:
        print("threads JA TEM:", ja[0].get("permalink")); return [{"rede": "threads", "link": ja[0].get("permalink"), "status": "ja"}]
    if not APLICAR:
        print("threads: publicaria texto + tela 1 (", len(TH), "caracteres )"); return []
    c, _ = H(f"{T}/me/threads", {"media_type": "IMAGE", "image_url": FOTOS[0], "text": TH, "access_token": tok}, form=True)
    for _ in range(30):
        st, _ = H(f"{T}/{c['id']}?fields=status,error_message&access_token={tok}")
        if st.get("status") == "FINISHED":
            break
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"threads: {st.get('error_message')}")
        time.sleep(5)
    p, _ = H(f"{T}/me/threads_publish", {"creation_id": c["id"], "access_token": tok}, form=True)
    link = H(f"{T}/{p['id']}?fields=permalink&access_token={tok}")[0].get("permalink")
    print("threads OK:", link); return [{"rede": "threads", "link": link, "status": "ok"}]


preso, quando = trava()
print("modo:", "PUBLICAR" if APLICAR else "so mostrar", "|", quando, flush=True)
if APLICAR and preso:
    sys.exit("dentro da trava do robo (18h45-20h15 BRT): nada publicado, rode depois das 20h15")
saida, erro = [], False
for nome, f in (("facebook", facebook), ("threads", threads)):
    if SO and SO != nome:
        continue
    try:
        r = f(); saida += r; erro |= any(x.get("status") == "falhou" for x in r)
    except Exception as e:
        print(nome, "FALHOU:", redes._sem_token(str(e))[:300]); erro = True
print("RESULTADO", json.dumps(saida, ensure_ascii=False))
sys.exit(1 if erro else 0)
