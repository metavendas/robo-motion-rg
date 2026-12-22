"""Coletor de visualizacoes dos motions (21/12/2026). Roda no GitHub Actions (workflow metricas-diarias, 22h35 de Brasilia),
antes do relatorio diario das 23h15 (e-mail + bot Rede Global no Telegram).

POR QUE aqui e nao no Supabase: os tokens do YouTube e da Meta so existem nos segredos do repositorio.
O que mede (publicacoes dos ultimos 7 dias, para o relatorio mostrar o acumulado):
  YouTube  -> videos.list statistics.viewCount (token do proprio canal; vale para qualquer canal novo em YT_TOKENS)
  Instagram-> /{media}/insights?metric=views
  Facebook -> /{video}/video_insights?metric=blue_reels_play_count (token da Pagina)
  Threads  -> /{post}/insights?metric=views
LinkedIn (perfil pessoal), Telegram, App e TikTok nao informam visualizacao por API: o relatorio mostra "n/d".
Tambem tira a FOTO DO DIA de cada canal (seguidores e views acumuladas), para o relatorio comparar real x meta
(tabela rg_metas): todos os canais de YT_TOKENS (canal novo entra sozinho), Paginas do Facebook, Instagram e Threads.
Nunca publica nada. Uma rede que falha nao derruba as outras.
"""
import json, os, sys, urllib.request

import redes

RELATORIO = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion-relatorio"
ROBO = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion"


def _post(url, corpo):
    req = urllib.request.Request(url, data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=120) as r:
        j = json.load(r)
    if j.get("ok") is False:
        raise RuntimeError(j.get("erro"))
    return j


def edge(acao, **corpo):  # mesma Edge do robo (segredo do Threads)
    return _post(ROBO, {"acao": acao, **corpo})


def youtube(itens, linhas, erros):
    tokens = {k.lower(): v for k, v in json.loads(os.environ.get("YT_TOKENS") or "{}").items()}
    por_canal = {}
    for it in itens:
        for v in it.get("youtube") or []:
            por_canal.setdefault(v["canal"].lower(), []).append((it["log_id"], v["video_id"]))
    if not por_canal:
        return
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    sec = json.loads(os.environ["YT_CLIENT_SECRET"])
    sec = sec.get("installed") or sec.get("web")
    for canal, vids in por_canal.items():
        tok = tokens.get(canal)
        if not tok:
            erros.append(f"youtube {canal}: sem token em YT_TOKENS")
            continue
        try:
            cred = Credentials(None, refresh_token=tok["refresh_token"], token_uri="https://oauth2.googleapis.com/token",
                               client_id=sec["client_id"], client_secret=sec["client_secret"])
            yt = build("youtube", "v3", credentials=cred, cache_discovery=False)
            ids = [v for _, v in vids]
            stats = {}
            for i in range(0, len(ids), 50):
                r = yt.videos().list(part="statistics", id=",".join(ids[i:i + 50])).execute()
                stats.update({x["id"]: x.get("statistics", {}) for x in r.get("items", [])})
            for log_id, vid in vids:
                s = stats.get(vid)
                if s is not None:
                    linhas.append({"log_id": log_id, "rede": "youtube", "ref": vid, "views": int(s.get("viewCount", 0)),
                                   "extra": {"likes": int(s.get("likeCount", 0)), "comentarios": int(s.get("commentCount", 0)), "canal": canal}})
        except Exception as e:
            erros.append(f"youtube {canal}: {str(e)[:200]}")


def _valor(dados):
    for m in dados.get("data", []):
        v = (m.get("values") or [{}])[0].get("value")
        if v is None and "total_value" in m:
            v = m["total_value"].get("value")
        if isinstance(v, (int, float)):
            return int(v)
    return None


def meta(itens, linhas, erros):
    tok = os.environ.get("META_TOKEN", "").strip()
    if not tok:
        erros.append("instagram/facebook: sem META_TOKEN")
        return
    for it in itens:
        if it.get("instagram"):
            try:
                d, _ = redes._http(f"{redes.GRAPH}/{it['instagram']}/insights?metric=views&access_token={tok}")
                linhas.append({"log_id": it["log_id"], "rede": "instagram", "ref": it["instagram"], "views": _valor(d)})
            except Exception as e:
                erros.append(f"instagram {it['instagram']}: {redes._sem_token(str(e))[:200]}")
    paginas = [p for it in itens for p in (it.get("facebook") or [])]
    if not paginas:
        return
    try:
        contas = redes._http(f"{redes.GRAPH}/me/accounts?fields=id,name,access_token&limit=50&access_token={tok}")[0].get("data", [])
        pt = {c["name"]: c["access_token"] for c in contas}
    except Exception as e:
        erros.append(f"facebook: {redes._sem_token(str(e))[:200]}")
        return
    for it in itens:
        for p in it.get("facebook") or []:
            t = pt.get(p.get("pagina"))
            if not t or not p.get("video_id"):
                continue
            try:
                d, _ = redes._http(f"{redes.GRAPH}/{p['video_id']}/video_insights?metric=blue_reels_play_count&access_token={t}")
                linhas.append({"log_id": it["log_id"], "rede": "facebook", "ref": p["video_id"], "views": _valor(d), "extra": {"pagina": p["pagina"]}})
            except Exception as e:
                erros.append(f"facebook {p.get('pagina')}: {redes._sem_token(str(e))[:200]}")


def threads(itens, linhas, erros):
    alvo = [it for it in itens if it.get("threads")]
    if not alvo:
        return
    try:
        tok = redes._threads_token(edge)
    except Exception as e:
        erros.append(f"threads: {str(e)[:200]}")
        return
    for it in alvo:
        try:
            d, _ = redes._http(f"{redes.THREADS}/{it['threads']}/insights?metric=views&access_token={tok}")
            linhas.append({"log_id": it["log_id"], "rede": "threads", "ref": it["threads"], "views": _valor(d)})
        except Exception as e:
            erros.append(f"threads {it['threads']}: {redes._sem_token(str(e))[:200]}")


def canais(erros):
    """Foto do dia de cada canal: [{rede, canal, seguidores, views_total, extra}]."""
    fotos = []
    tokens = json.loads(os.environ.get("YT_TOKENS") or "{}")
    if tokens:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        sec = json.loads(os.environ["YT_CLIENT_SECRET"])
        sec = sec.get("installed") or sec.get("web")
        for handle, tok in tokens.items():
            try:
                cred = Credentials(None, refresh_token=tok["refresh_token"], token_uri="https://oauth2.googleapis.com/token",
                                   client_id=sec["client_id"], client_secret=sec["client_secret"])
                yt = build("youtube", "v3", credentials=cred, cache_discovery=False)
                c = yt.channels().list(part="statistics", mine=True).execute()["items"][0]
                st = c.get("statistics", {})
                fotos.append({"rede": "youtube", "canal": handle.lower(), "seguidores": int(st.get("subscriberCount", 0)),
                              "views_total": int(st.get("viewCount", 0)), "extra": {"videos": int(st.get("videoCount", 0)), "canal_id": c["id"]}})
            except Exception as e:
                erros.append(f"foto youtube {handle}: {str(e)[:200]}")
    tok = os.environ.get("META_TOKEN", "").strip()
    if tok:
        try:
            d, _ = redes._http(f"{redes.GRAPH}/me/accounts?fields=name,followers_count,fan_count,instagram_business_account{{username,followers_count,media_count}}&limit=50&access_token={tok}")
            for pg in d.get("data", []):
                fotos.append({"rede": "facebook", "canal": pg["name"], "seguidores": pg.get("followers_count") or pg.get("fan_count"),
                              "extra": {"curtidas": pg.get("fan_count")}})
                ig = pg.get("instagram_business_account")
                if ig and ig.get("username"):
                    fotos.append({"rede": "instagram", "canal": "@" + ig["username"], "seguidores": ig.get("followers_count"),
                                  "extra": {"posts": ig.get("media_count")}})
        except Exception as e:
            erros.append(f"foto facebook/instagram: {redes._sem_token(str(e))[:200]}")
    try:
        t = redes._threads_token(edge)
        me, _ = redes._http(f"{redes.THREADS}/me?fields=username&access_token={t}")
        d, _ = redes._http(f"{redes.THREADS}/me/threads_insights?metric=followers_count&access_token={t}")
        fotos.append({"rede": "threads", "canal": "@" + me.get("username", "threads"), "seguidores": _valor(d)})
    except Exception as e:
        erros.append(f"foto threads: {redes._sem_token(str(e))[:200]}")
    # o mesmo IG pode vir por mais de uma Pagina: fica um so
    unicos = {(f["rede"], f["canal"].lower()): f for f in fotos}
    return list(unicos.values())


def main():
    itens = _post(RELATORIO, {"acao": "a_medir", "dias": 7})["itens"]
    print(f"{len(itens)} motions publicados nos ultimos 7 dias")
    linhas, erros = [], []
    for fn in (youtube, meta, threads):
        try:
            fn(itens, linhas, erros)
        except Exception as e:
            erros.append(f"{fn.__name__}: {str(e)[:200]}")
    for i in range(0, len(linhas), 400):
        print("gravadas:", _post(RELATORIO, {"acao": "metricas", "linhas": linhas[i:i + 400]}).get("gravadas"))
    fotos = canais(erros)
    if fotos:
        print("fotos dos canais:", _post(RELATORIO, {"acao": "canais", "fotos": fotos}).get("gravadas"))
    por_rede = {}
    for l in linhas:
        por_rede[l["rede"]] = por_rede.get(l["rede"], 0) + (l["views"] or 0)
    print("visualizacoes por rede:", json.dumps(por_rede))
    for e in erros:
        print("AVISO:", e)
    # so falha o workflow se nada foi medido (assim o Edson ve o X vermelho no Actions)
    sys.exit(1 if (itens and not linhas) or not fotos else 0)


if __name__ == "__main__":
    main()
