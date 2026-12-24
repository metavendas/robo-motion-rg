"""Publicacao dos motions da serie "O que nao te contaram" (tom investigativo, padrao fixo do EP. 3, 24/12/2026).
Cada episodio = 1 arquivo serietom/epNN.json (textos + md5 dos masters no bucket publico robo-motion).
So entra no repositorio episodio que o Edson ja aprovou (motions NAO estao na excecao da regra 4).
Mesmas funcoes e credenciais do robo (redes.py / robo.py), molde do assinar.py.

Formato por canal (o que mais traz view em cada um):
  YouTube canal do tema: video longo 16:9 com capa + Short = corte 9:16 (Short curto segura mais ate o fim)
  Instagram Reel, Threads, Telegram, app: corte 9:16      Facebook (2 Paginas PT) e TikTok/Kwai: longo 9:16 (passa de 1 min)
  LinkedIn: longo 16:9                                     site: longo 16:9 leve + id do YouTube
Trava de horario: Instagram/Facebook/Threads nao saem entre 18h45 e 20h15 de Brasilia (carrossel e reels marcados ali);
o script espera a janela passar.

  python serietom/publicar.py serietom/ep03.json                 # tudo
  python serietom/publicar.py serietom/ep03.json --so instagram  # refaz so o que falhou (nunca repetir o que deu certo)
"""
import argparse, hashlib, json, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import redes  # noqa: E402
import robo  # noqa: E402

SITE = "https://www.redeglobaldecomunicacao.com.br"
JANELA_BRT = ((18, 45), (20, 15))  # sem IG/FB/Threads aqui


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def brt():
    return datetime.now(timezone.utc) - timedelta(hours=3)


def esperar_janela():
    a = brt()
    ini = a.replace(hour=JANELA_BRT[0][0], minute=JANELA_BRT[0][1], second=0, microsecond=0)
    fim = a.replace(hour=JANELA_BRT[1][0], minute=JANELA_BRT[1][1], second=0, microsecond=0)
    if ini <= a < fim:
        s = (fim - a).total_seconds()
        log(f"janela do carrossel/reels: esperando {int(s // 60)} min para Instagram/Facebook/Threads")
        time.sleep(s)


def baixar(ep, pasta):
    base = f"https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/robo-motion/{ep['bucket']}"
    loc = {}
    for nome, md5 in ep["md5"].items():
        p = pasta / nome
        urllib.request.urlretrieve(f"{base}/{nome}", p)
        if hashlib.md5(p.read_bytes()).hexdigest() != md5:
            sys.exit(f"md5 nao confere: {nome}")
        loc[nome.split("_", 1)[1].rsplit(".", 1)[0]] = p  # master_longo_16x9, capa_16x9...
    log("masters conferidos por md5:", ", ".join(loc))
    return loc


def ffmpeg(orig, dest, esc, crf, extra, ab):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig)] + (["-vf", f"scale={esc}"] if esc else []) +
                   ["-c:v", "libx264", "-preset", "medium", "-crf", crf] + extra +
                   ["-c:a", "aac", "-b:a", ab, "-movflags", "+faststart", str(dest)], check=True)


def arquivos(ep, m, pasta):
    """Versoes do robo (redes ~4,5 Mbps, sob o limite de 50 MB; leves 720p) no bucket, com nome do episodio."""
    rede = ["-maxrate", "4500k", "-bufsize", "9000k"]
    perf = {"corte_9x16": (m["master_corte_9x16"], None, "23", rede, "160k"),
            "longo_9x16": (m["master_longo_9x16"], None, "23", rede, "160k"),
            "corte_9x16_leve": (m["master_corte_9x16"], "720:1280", "27", [], "112k"),
            "longo_9x16_leve": (m["master_longo_9x16"], "720:1280", "27", [], "112k"),
            "longo_16x9_leve": (m["master_longo_16x9"], "1280:720", "27", [], "112k"),
            "longo_16x9_redes": (m["master_longo_16x9"], None, "21", ["-maxrate", "8000k", "-bufsize", "16000k"], "160k")}
    loc, urls = {}, {}
    for nome, (o, esc, crf, ex, ab) in perf.items():
        loc[nome] = pasta / f"{nome}.mp4"
        ffmpeg(o, loc[nome], esc, crf, ex, ab)
    loc["capa_site"] = pasta / "capa_site.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(m["capa_16x9"]), "-vf", "scale=1280:720", "-q:v", "3",
                    str(loc["capa_site"])], check=True)
    for nome, arq in loc.items():
        ext = arq.suffix[1:]
        r = robo.edge("upload_url", caminho=f"{ep['dia']}/serietom/{ep['ep']}_{nome}.{ext}")
        req = urllib.request.Request(r["upload"], data=arq.read_bytes(), method="PUT",
                                     headers={"Content-Type": "image/jpeg" if ext == "jpg" else "video/mp4", "x-upsert": "true"})
        with urllib.request.urlopen(req, timeout=600) as x:
            x.read()
        urls[nome] = r["publico"]
        log("bucket:", nome, arq.stat().st_size // 1024, "KB")
    return loc, urls


def textos(ep):
    dia, tema = ep["dia"], ep["tema"]
    mat = f"{SITE}/jornal/{ep['artigo_slug']}"
    u = lambda rede, extra="": redes.utm(mat, rede, tema, dia, f"{ep['ep']}_{extra}" if extra else ep["ep"])
    g, c, f, hs = ep["gancho"], ep["corpo"], ep["fonte"], ep["hashtags"]
    tit, tc = ep["titulo"], ep["titulo_curto"]
    return {
        "yt_desc": f"📰 Matéria completa, com as fontes: {u('youtube', 'video')}\n\n{g}\n{c}\n\n{f}\n\n{hs}",
        "yt_short": f"📰 Matéria completa: {u('youtube', 'short')}\n\n{g}\n{c}\n\n{f}\n\n{hs} #shorts",
        "reel": f"{g}\n{c}\n\nMatéria completa, com as fontes, no Jornal Rede Global: link na bio.\n{f}\n\n{hs}",
        "facebook": lambda i: (f"{[g, 'O que não te contaram sobre o lucro dos bancos.'][i % 2]}\n\n"
                               f"{c if i % 2 == 0 else g + chr(10) + c}\n\n📰 Matéria completa: {u('facebook', f'pagina{i + 1}')}\n{f}\n\n{hs}"),
        "threads": f"{g}\n\n{ep.get('threads_extra', '')}\n\n📰 {u('threads')}".replace("\n\n\n\n", "\n\n")[:500],
        "linkedin": f"{tit}\n\n{g}\n{c}\n\n📰 Matéria completa: {u('linkedin')}\n{f}\n\n{hs}",
        "telegram": (f"<b>{redes._esc(tit)}</b>\n\n{redes._esc(g)}\n{redes._esc(c)}\n\n"
                     f"📰 <a href=\"{redes._esc(u('telegram'))}\">Matéria completa, com as fontes</a>"),
        "app": f"🎬 {tc}\n\n{g}\n{c}\n\n📰 Matéria completa: {u('app')}",
        "site_desc": f"{g}\n{c}\n\n📰 Matéria completa: {u('site')}\n{f}",
        "pacote": (f"PACOTE DO {ep['ep'].upper()} (TikTok e Kwai). Vídeo acima = versão longa 9:16 ({ep['duracao_longo']} s; "
                   f"passa de 1 min, conta para o programa de recompensas do TikTok). Qualidade máxima no seu PC: "
                   f"Downloads\\Motion Canais RG\\O que nao te contaram\\{ep['ep'].upper()}\n\n"
                   f"— TIKTOK —\n{tc} {g} {hs} #fyp #noticias\nLink da bio: {u('tiktok', 'bio')}\n\n"
                   f"— KWAI —\n{tc}\n{g}\n{hs} #kwai\n\n"
                   f"— FACEBOOK, SEU PERFIL —\n{g}\n{c}\n1º comentário: {u('facebook', 'fb_perfil')}"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("--so", default="", help="youtube,site,telegram,app,instagram,threads,linkedin,facebook,pacote")
    a = ap.parse_args()
    ep = json.loads(Path(a.episodio).read_text(encoding="utf-8"))
    so = {x.strip() for x in a.so.split(",") if x.strip()}
    quer = lambda n: not so or n in so
    pasta = Path("saida_" + ep["ep"]); pasta.mkdir(exist_ok=True)
    m = baixar(ep, pasta)
    loc, urls = arquivos(ep, m, pasta)
    tx = textos(ep)
    res = {"arquivos": urls}
    d = robo.edge("destinos", dia=ep["dia"])
    dest = {x["destino"]: x for x in d["destinos"]}
    com_som = int(d.get("publicados_hoje") or 9) < 2  # som/push so nos 2 primeiros motions do dia (regra do robo)

    def passo(nome, fn):
        if not quer(nome):
            return
        info = dest.get(nome) or {}
        if nome in dest and (not info.get("ativo") or info.get("pausado")):
            res[nome] = {"pulado": "desligado ou pausado no banco"}
            return
        try:
            res[nome] = {"ok": True, **(fn((info.get("config") or {})) or {})}
            log(nome, "ok", json.dumps(res[nome], ensure_ascii=False)[:300])
        except Exception as e:
            res[nome] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
            log(nome, "FALHOU", res[nome]["erro"])

    yt_id = None
    if quer("youtube"):
        h = ep["canal_youtube"]
        r = {}
        try:
            yt = robo.youtube(h)
            v = robo.subir(yt, m["master_longo_16x9"], ep["titulo"], tx["yt_desc"], ep["tags_yt"], None, loc["capa_site"])
            r["video"], yt_id = f"https://youtu.be/{v}", v
            s = robo.subir(yt, m["master_corte_9x16"], ep["titulo_curto"] + " #shorts", tx["yt_short"], ep["tags_yt"])
            r["short"], r["short_id"] = f"https://youtube.com/shorts/{s}", s
            r["ok"] = True
        except Exception as e:
            r = {**r, "ok": bool(r), "erro": str(e)[:300]}
        res["youtube"] = {h: r}
        log("youtube", h, r)
    cort = {"9x16": urls["corte_9x16"], "9x16_leve": urls["corte_9x16_leve"]}
    longo = {"9x16": urls["longo_9x16"], "9x16_leve": urls["longo_9x16_leve"]}
    passo("site", lambda c: robo.edge("site", tema=ep["tema"], titulo=ep["titulo"], descricao=tx["site_desc"], youtube_id=yt_id,
                                      video_url=urls["longo_16x9_leve"], capa_url=urls["capa_site"], duracao=ep["duracao_longo"],
                                      tags=ep["tags_site"]))
    passo("telegram", lambda c: robo.edge("telegram", para="canal", video_url=cort["9x16_leve"], capa_url=urls["capa_site"],
                                          texto=tx["telegram"], silencioso=not com_som))
    passo("app", lambda c: redes.app(c, cort, tx, bool(com_som)))  # grupo Debate + diretas (motion_dm_ligado)
    esperar_janela()
    passo("instagram", lambda c: redes.instagram(c, cort, tx))
    passo("threads", lambda c: redes.threads(robo.edge, cort, tx))
    passo("linkedin", lambda c: redes.linkedin(robo.edge, {"16x9": loc["longo_16x9_redes"]}, tx, SITE))
    esperar_janela()
    passo("facebook", lambda c: redes.facebook(c, longo, tx))
    dest["pacote"] = dest.get("tiktok") or {"ativo": True}
    passo("pacote", lambda c: robo.edge("telegram", para="edson", video_url=longo["9x16_leve"], silencioso=True,
                                        texto=f"📦 {ep['ep'].upper()} O que não te contaram: pacote TikTok, Kwai e seu perfil do Facebook",
                                        texto_extra=tx["pacote"]))

    Path(f"serietom_{ep['ep']}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    linhas = [f"{ep['titulo']}", f"Matéria: {SITE}/jornal/{ep['artigo_slug']}", ""]
    for h, v in (res.get("youtube") or {}).items():
        linhas.append(f"YouTube {h}: " + (" | ".join(x for x in (v.get("video"), v.get("short")) if x) or "FALHOU " + v.get("erro", "")[:120]))
    for k, v in res.items():
        if k in ("arquivos", "youtube"):
            continue
        det = v.get("link") or v.get("slug") or v.get("post") or v.get("id") or v.get("message_id") or \
            ", ".join(p["pagina"] + " " + str(p.get("video_id")) for p in v.get("paginas", [])) or v.get("pulado", "")
        linhas.append(f"{k}: " + (f"ok {det}" if v.get("ok") else ("pulado " + det if "pulado" in v else "FALHOU " + v.get("erro", "")[:150])))
    try:
        robo.edge("avisar", titulo=f"Motion {ep['ep'].upper()} publicado: todos os links", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
