"""Corrige a legenda de Reels ja publicados na 2a Pagina do Facebook ("Canal Metavendas Brazil").
24/12/2026: o bug de textos() (ja corrigido no main) mandou "O que nao te contaram sobre o lucro dos bancos." para a
2a Pagina nos EP. 2 e EP. 9. Edson aprovou corrigir os dois (cartao "Corrigir os dois agora").
So troca a 1a linha do texto (POST /{video_id} description). NUNCA apaga nem republica video.
Workflow fb-legenda (Run workflow): aplicar vazio = so mostra antes/depois; aplicar = sim grava e confere."""
import json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import redes  # noqa: E402

ALVOS = [("ep02", "1531078649084627"), ("ep09", "1769699844582615")]
PAGINA = "Canal Metavendas Brazil"
aplicar = (os.environ.get("APLICAR") or "").strip().lower() == "sim"
tok = os.environ["META_TOKEN"].strip()
G = redes.GRAPH
H = redes._http


def curto(s):
    return (s or "")[:220].replace("\n", " / ")


todas = H(f"{G}/me/accounts?fields=id,name,access_token&limit=50&access_token={tok}")[0].get("data", [])
pg = [p for p in todas if redes._norm(p.get("name")) == redes._norm(PAGINA)]
if len(pg) != 1:
    sys.exit(f"esperava 1 Pagina '{PAGINA}', achei {len(pg)}: " + ", ".join(p.get("name", "?") for p in todas))
pt, pid = pg[0]["access_token"], pg[0]["id"]
print("modo:", "APLICAR" if aplicar else "so mostrar", "| pagina:", pg[0]["name"], pid, flush=True)
falhas = 0
for ep, vid in ALVOS:
    tc = json.loads(Path(f"serietom/{ep}.json").read_text(encoding="utf-8"))["titulo_curto"].strip()
    certo = f"O que não te contaram: {tc}"
    try:
        v = H(f"{G}/{vid}?fields=description,from,permalink_url&access_token={pt}")[0]
    except Exception as e:
        print(ep, "LEITURA FALHOU:", redes._sem_token(str(e))[:300]); falhas += 1; continue
    dono = (v.get("from") or {}).get("id")
    atual = v.get("description") or ""
    print(ep, vid, "| dono:", (v.get("from") or {}).get("name"), dono, "| link:", v.get("permalink_url"))
    print(ep, "ANTES :", curto(atual))
    if dono and dono != pid:
        print(ep, "video nao e desta Pagina: nada feito"); falhas += 1; continue
    linhas = atual.split("\n")
    if linhas and linhas[0].strip() == certo:
        print(ep, "ja esta certo"); continue
    if not linhas or "lucro dos bancos" not in linhas[0]:
        print(ep, "1a linha nao tem o texto errado: nada feito"); falhas += 1; continue
    novo = "\n".join([certo] + linhas[1:])
    print(ep, "DEPOIS:", curto(novo))
    if not aplicar:
        continue
    try:
        r = H(f"{G}/{vid}", {"description": novo, "access_token": pt}, form=True)[0]
        print(ep, "resposta da Meta:", json.dumps(r)[:200])
        chk = H(f"{G}/{vid}?fields=description&access_token={pt}")[0].get("description") or ""
        ok = chk.split("\n")[0].strip() == certo
        print(ep, "CONFERIDO" if ok else "NAO MUDOU", "|", curto(chk))
        falhas += 0 if ok else 1
    except Exception as e:
        print(ep, "EDICAO FALHOU:", redes._sem_token(str(e))[:300]); falhas += 1
sys.exit(1 if falhas else 0)
