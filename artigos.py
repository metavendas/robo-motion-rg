"""Artigos resumidos nas redes de texto (23/12/2026). 1 materia do Jornal por rodada, disparada de hora em hora
(8h-22h BRT) pela Edge artigos-redes do Supabase do site, que escolhe a materia, escreve os textos e guarda a fila.

Canais: Facebook (as 2 Paginas do robo, post com link = cartao com a foto da materia), Threads (texto com cartao do
link), LinkedIn (perfil, artigo com foto; teto diario na Edge), App Rede Global (grupo Rede Global Debate, sem push,
pula o que ja esta na Edicao do dia). Telegram fica de fora: o canal ja recebe 1 artigo por hora (telegram-autopost).
Segredos: os mesmos do robo de motions (ROBO_MOTION_KEY, META_TOKEN, THREADS_TOKEN, LINKEDIN_TOKEN, LINKEDIN_EXPIRA).
Uma rede que falha NAO derruba as outras. Uso: python artigos.py [--checar]  (--checar so le a fila, nao publica)
"""
import json, os, sys, time, urllib.parse, urllib.request

import gastro
import redes
from redes import _http, _norm, GRAPH, THREADS

EDGE_ARTIGOS = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/artigos-redes"
EDGE_MOTION = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion"
EDGE_APP = "https://jaumxizczfkuitqrgbhp.supabase.co/functions/v1/robo-artigo-app"
CHAVE = os.environ.get("ROBO_MOTION_KEY", "").strip()


def log(*a):
    print(time.strftime("%H:%M:%S"), "[artigos]", *a, flush=True)


def _post(url, corpo, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json", "x-robo-key": CHAVE})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.rsplit('/', 1)[1]}: {e.read().decode(errors='replace')[:200]}")


def edge_motion(acao, **corpo):  # mesma Edge do robo de motions (token do Threads guardado no Supabase)
    j = _post(EDGE_MOTION, {"acao": acao, **corpo})
    if j.get("ok") is False:
        raise RuntimeError(j.get("erro"))
    return j


def facebook(it):
    tok = os.environ["META_TOKEN"].strip()
    todas = _http(f"{GRAPH}/me/accounts?fields=id,name,access_token&limit=50&access_token={tok}")[0].get("data", [])
    alvo = [_norm(n) for n in (it.get("paginas_fb") or redes.PAGINAS_FB)]
    paginas = [pg for pg in todas if _norm(pg.get("name")) in alvo]
    if not paginas:
        raise RuntimeError("o token nao enxerga as Paginas escolhidas")
    feitos, erros = [], []
    for i, pg in enumerate(paginas):
        try:
            # Paginas diferentes nao recebem o texto identico: a 2a ganha uma abertura curta
            msg = it["textos"]["facebook"] if i == 0 else f"{redes.ABERTURAS[i % len(redes.ABERTURAS)]} {it['textos']['facebook']}"
            p, _ = _http(f"{GRAPH}/{pg['id']}/feed", {"message": msg[:2000], "link": it["links"]["facebook"], "access_token": pg["access_token"]}, form=True)
            feitos.append({"pagina": pg["name"], "post": p.get("id")})
        except Exception as e:
            erros.append(f"{pg.get('name')}: {str(e)[:160]}")
        if i < len(paginas) - 1:
            time.sleep(60)
    if not feitos:
        raise RuntimeError(" | ".join(erros)[:300])
    return {"paginas": feitos, "falhas": erros}


def threads(it):
    tok = redes._threads_token(edge_motion)
    texto = it["textos"]["threads"][:480]
    try:  # texto + cartao do link (foto e titulo da materia)
        c, _ = _http(f"{THREADS}/me/threads", {"media_type": "TEXT", "text": texto, "link_attachment": it["links"]["threads"], "access_token": tok}, form=True)
        modo = "texto+link"
    except RuntimeError:  # reserva: foto da materia com o link no texto
        c, _ = _http(f"{THREADS}/me/threads", {"media_type": "IMAGE", "image_url": it["imagem"], "access_token": tok,
                                              "text": (texto[:500 - len(it["links"]["threads"]) - 2] + "\n\n" + it["links"]["threads"])}, form=True)
        modo = "foto+link"
    time.sleep(5)
    for _ in range(12):
        st, _ = _http(f"{THREADS}/{c['id']}?fields=status,error_message&access_token={tok}")
        if st.get("status") in ("FINISHED", None):
            break
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"threads: {st.get('error_message')}")
        time.sleep(5)
    p, _ = _http(f"{THREADS}/me/threads_publish", {"creation_id": c["id"], "access_token": tok}, form=True)
    return {"id": p["id"], "modo": modo}


def linkedin(it):
    tok = os.environ["LINKEDIN_TOKEN"].strip()
    redes._avisar_validade_linkedin(edge_motion)
    sub = _http("https://api.linkedin.com/v2/userinfo", cab={"Authorization": f"Bearer {tok}"})[0]["sub"]
    autor = f"urn:li:person:{sub}"
    with urllib.request.urlopen(urllib.request.Request(it["imagem"], headers={"User-Agent": "rg-artigos"}), timeout=60) as r:
        foto = r.read()
    ultimo = ""
    for ver in redes._li_versoes():
        cab = {"Authorization": f"Bearer {tok}", "LinkedIn-Version": ver, "X-Restli-Protocol-Version": "2.0.0"}
        try:
            ini, _ = _http("https://api.linkedin.com/rest/images?action=initializeUpload", {"initializeUploadRequest": {"owner": autor}}, cab=cab)
        except RuntimeError as e:
            ultimo = str(e)
            if "VERSION" in ultimo.upper() or "426" in ultimo:
                continue
            raise
        v = ini["value"]
        with urllib.request.urlopen(urllib.request.Request(v["uploadUrl"], data=foto, method="PUT", headers={"Content-Type": "application/octet-stream"}), timeout=120):
            pass
        corpo = {"author": autor, "commentary": redes._li_escapar(it["textos"]["linkedin"])[:2900], "visibility": "PUBLIC",
                 "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                 "content": {"article": {"source": it["links"]["linkedin"], "title": it["titulo"][:200], "thumbnail": v["image"]}},
                 "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}
        req = urllib.request.Request("https://api.linkedin.com/rest/posts", method="POST", headers={**cab, "Content-Type": "application/json"}, data=json.dumps(corpo).encode())
        with urllib.request.urlopen(req, timeout=120) as r:
            return {"post": r.headers.get("x-restli-id", ""), "versao": ver}
    raise RuntimeError("nenhuma versao da API do LinkedIn aceitou: " + ultimo[:200])


def app(it):
    j = _post(EDGE_APP, {"texto": it["textos"]["app"], "link": it["links"]["app"], "link_base": it["link"]}, timeout=60)
    if not j.get("ok"):
        raise RuntimeError(f"app: {j.get('erro')}")
    return j


CANAIS = {"facebook": (facebook, "META_TOKEN"), "threads": (threads, None), "linkedin": (linkedin, "LINKEDIN_TOKEN"), "app": (app, None)}


def main():
    if not CHAVE:
        sys.exit("falta ROBO_MOTION_KEY")
    j = _post(EDGE_ARTIGOS, {"acao": "proximo"})
    it = j.get("item")
    if not it:
        log("nada a publicar:", j.get("motivo") or "fila vazia")
        return
    log(f"materia {it['id']}: {it['titulo'][:80]} ({it.get('editoria')}) canais={it['canais']}")
    if "--checar" in sys.argv:
        log("modo checar: nao publica (a materia volta para a fila na proxima rodada so se alguem reabrir)")
        return
    # 23/12/2026: receita-destaque da Gastronomia = motion + artigo no MESMO post (Reel no Facebook, video no Threads
    # e no app, com o texto e o link do artigo). Se o motion falhar, cada rede cai no post de sempre.
    g = gastro.preparar(it, edge_motion)
    com_video = {"facebook": lambda x: gastro.facebook_video(x, g), "threads": lambda x: gastro.threads_video(x, g, edge_motion),
                 "app": lambda x: gastro.app_video(x, g)} if g else {}
    res = {}
    for nome, (fn, segredo) in CANAIS.items():
        if nome not in it["canais"]:
            res[nome] = {"pulado": True, "motivo": "desligado ou teto do dia"}
            continue
        if segredo and not os.environ.get(segredo, "").strip():
            res[nome] = {"pulado": True, "motivo": f"sem {segredo}"}
            continue
        try:
            if nome in com_video:
                try:
                    r = com_video[nome](it)
                except Exception as e:
                    log(nome, "com motion falhou, vai o post de sempre:", str(e)[:200])
                    r = fn(it)
            else:
                r = fn(it)
            res[nome] = {"ok": True, **(r if isinstance(r, dict) else {})}
            if r.get("pulado"):
                res[nome] = {"pulado": True, "motivo": r.get("motivo")}
            log(nome, "ok")
        except Exception as e:
            res[nome] = {"ok": False, "erro": str(e)[:300]}
            log(nome, "falhou:", str(e)[:300])
    if g:
        res["gastro_motion"] = {"ok": True, "urls": g["urls"], "duracao": g["duracao"], "receita": g["receita"].get("id"),
                                **gastro.extras(it, g, edge_motion)}
    fim = _post(EDGE_ARTIGOS, {"acao": "resultado", "id": it["id"], "canais": res})
    log("registrado:", fim.get("status"))
    with open(f"artigos_{it['id']}.json", "w", encoding="utf-8") as f:
        json.dump({"item": it, "resultado": res}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
