"""Publicacao UNICA do comunicado "nova Rede Global internacional" (22/12/2026, pedido do Edson:
"poste os videos em todos os canais"). Nao faz parte da grade do robo: roda so pelo workflow comunicado.yml.

Usa as MESMAS funcoes e credenciais do robo (redes.py / robo.py). Nao grava no robo_motion_log nem em
destino_resultado: a rodada das 8h continua com som no Telegram/app e sem risco de pausar rede.

  python comunicado.py --idioma pt                 # publica tudo do portugues
  python comunicado.py --idioma pt --so instagram  # refaz so o que falhou (nunca repetir o que deu certo)
  python comunicado.py --idioma en                 # YouTube EN + Pagina FB EN + site /en (depois do visual novo)

Entrada: entrada/Comunicado-RG-Internacional-<LG>-<9x16|16x9>.mp4 (baixados do release comunicado-2212).
Saida: comunicado_<lg>.json + aviso no sininho do admin com todos os links.
"""
import argparse, json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import redes
import robo

DIA = "2026-12-22"
TEMA = "comunicado"
SITE = "https://www.redeglobaldecomunicacao.com.br"
TEMATICOS = ["@jornalredeglobaldecomunicacao", "@redeglobaleconomia", "@redeglobaltrabalho",
             "@sauderedeglobal", "@escolaredeglobalai"]  # canais da RG que recebem motions: so o Short
TAGS = ["Rede Global", "Rede Global de Comunicação Conhecimento é Poder", "jornal", "notícias do Brasil", "Brasil", "internacional",
        "inglês", "espanhol", "app Rede Global", "jornalismo"]

TX = {
    "pt": {
        "titulo": "A nova Rede Global: do Brasil para o mundo",
        "resumo": ("A Rede Global mudou e agora fala com o mundo. Site novo com cara de jornal internacional: "
                   "manchetes, plantão 24 horas e o vídeo do dia na capa. O Jornal agora também em inglês e em espanhol, "
                   "e dois canais novos no YouTube. Tudo integrado às nossas redes sociais e ao app Rede Global, "
                   "com política editorial e correções públicas em três idiomas."),
        "hashtags": "#RedeGlobal #Jornalismo #NotíciasDoBrasil #Brasil",
    },
    "en": {
        "titulo": "The new Rede Global: from Brazil to the world",
        "resumo": ("Rede Global has changed and now speaks to the world. A new website that looks like an international "
                   "newspaper: headlines, a 24-hour news desk and the video of the day on the front page. Our newspaper is "
                   "now also in English and Spanish, with a public editorial policy and public corrections."),
        "hashtags": "#RedeGlobal #Brazil #BrazilNews",
    },
    "es": {
        "titulo": "La nueva Rede Global: de Brasil para el mundo",
        "resumo": ("Rede Global cambió y ahora le habla al mundo. Un sitio nuevo con cara de periódico internacional: "
                   "titulares, guardia de noticias las 24 horas y el video del día en la portada. El periódico ahora también "
                   "en inglés y en español, con política editorial y correcciones públicas."),
        "hashtags": "#RedeGlobal #Brasil #NoticiasDeBrasil",
    },
}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def u(caminho, rede, extra=""):
    return redes.utm(SITE + caminho, rede, TEMA, DIA, extra)


def textos(lg):
    t = TX[lg]
    tit, res, hs = t["titulo"], t["resumo"], t["hashtags"]
    if lg != "pt":
        home = "/en" if lg == "en" else "/es"
        site_txt = "Website" if lg == "en" else "Sitio"
        return {"titulo": tit, "resumo": res,
                "yt_desc": lambda ex: f"{res}\n\n{site_txt}: {u(home, 'youtube', ex)}\n\n{hs}",
                "facebook": lambda i: f"{tit}\n\n{res}\n\n{u(home, 'facebook', f'pagina_{lg}')}\n\n{hs}",
                "site_desc": f"{res}\n\n{u(home, 'site')}"}
    canais_lg = ("Em inglês: youtube.com/@RedeGlobalNewsBrazil\nEm espanhol: youtube.com/@RedeGlobalNoticiasBrasil")
    return {
        "titulo": tit, "resumo": res,
        "yt_desc": lambda ex: (f"{res}\n\nSite: {u('/', 'youtube', ex)}\nEnglish: {u('/en', 'youtube', ex + '_en')}\n"
                               f"Español: {u('/es', 'youtube', ex + '_es')}\nApp Rede Global: {u('/app', 'youtube', ex + '_app')}\n\n"
                               f"{canais_lg}\n\n{hs}"),
        "reel": (f"{tit}\nRede Global · Jornal · Internacional\n\n{res}\n\nSite novo em português, inglês e espanhol: "
                 f"redeglobaldecomunicacao.com.br (link na bio).\n\n{hs} #jornal #internacional"),
        "facebook": lambda i: (f"{['🌎 Novidade:', '📰 A Rede Global mudou:'][i % 2]} {tit}\n\n{res}\n\n"
                               f"Conheça o site novo: {u('/', 'facebook', f'pagina{i + 1}')}\n"
                               f"English: {u('/en', 'facebook', f'pagina{i + 1}_en')} · Español: {u('/es', 'facebook', f'pagina{i + 1}_es')}\n\n{hs}"),
        "threads": (f"{tit}\n\nSite novo com cara de jornal internacional, Jornal em inglês e espanhol, app integrado."
                    f"\n\n{u('/', 'threads')}")[:500],
        "linkedin": (f"{tit}\n\n{res}\n\n• Site novo: {u('/', 'linkedin')}\n• English: {u('/en', 'linkedin', 'en')}\n"
                     f"• Español: {u('/es', 'linkedin', 'es')}\n• App Rede Global: {u('/app', 'linkedin', 'app')}\n\n{hs}"),
        "telegram": (f"<b>{redes._esc(tit)}</b>\n\nSite novo com cara de jornal internacional, o Jornal também em inglês e em "
                     f"espanhol e tudo integrado às redes e ao app Rede Global.\n\n"
                     f"▶️ <a href=\"{redes._esc(u('/', 'telegram'))}\">Conheça o site novo</a>\n"
                     f"🌎 <a href=\"{SITE}/en\">English</a> · <a href=\"{SITE}/es\">Español</a> · <a href=\"{SITE}/app\">App</a>"),
        "app": f"🎬 {tit}\n\n{res}\n\nConheça o site novo: {u('/', 'app')}",
        "site_desc": f"{res}\n\n{u('/', 'site')}",
        "pacote": (f"PACOTE DO COMUNICADO (TikTok e Kwai)\nVídeo 9:16 acima (versão leve). A versão em qualidade máxima está no seu PC: "
                   f"Downloads\\Motion Canais RG\\Comunicado-RG-Internacional-PT-9x16.mp4\n\n"
                   f"— TIKTOK —\n{tit} {hs} #fyp #noticias\nLink da bio: {u('/', 'tiktok', 'bio')}\n\n"
                   f"— KWAI —\n{tit}\n{res[:150]}\n{hs} #kwai\n\n"
                   f"— FACEBOOK, SEU PERFIL —\n{tit}\n\n{res}\n\n{hs}\n1º comentário: {u('/', 'facebook', 'fb_perfil')}"),
    }


def ffmpeg(orig, dest, esc, crf, extra, ab):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig)] + (["-vf", f"scale={esc}"] if esc else []) +
                   ["-c:v", "libx264", "-preset", "medium", "-crf", crf] + extra +
                   ["-c:a", "aac", "-b:a", ab, "-movflags", "+faststart", str(dest)], check=True)


def arquivos(lg, ent, pasta):
    """Versoes do robo (redes ~4,5 Mbps; leves 720p) + capa, no bucket com nome proprio do comunicado.
    O nome unico importa: o app usa o nome do arquivo como ref das conversas diretas (nao colide com o robo)."""
    perf = {"9x16": (ent["9x16"], None, "23", ["-maxrate", "4500k", "-bufsize", "9000k"], "160k"),
            "9x16_leve": (ent["9x16"], "720:1280", "27", [], "112k"),
            "16x9_leve": (ent["16x9"], "1280:720", "27", [], "112k"),
            "16x9_redes": (ent["16x9"], None, "21", ["-maxrate", "8000k", "-bufsize", "16000k"], "160k")}
    loc, urls = {}, {}
    for nome, (o, esc, crf, ex, ab) in perf.items():
        loc[nome] = pasta / f"{lg}_{nome}.mp4"
        ffmpeg(o, loc[nome], esc, crf, ex, ab)
    loc["capa_16x9"] = pasta / f"{lg}_capa.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "3.2", "-i", str(ent["16x9"]), "-frames:v", "1", "-q:v", "3",
                    "-vf", "scale=1280:720", str(loc["capa_16x9"])], check=True)
    for nome, arq in loc.items():
        ext = "jpg" if nome.startswith("capa") else "mp4"
        r = robo.edge("upload_url", caminho=f"{DIA}/{TEMA}/comunicado_{lg}_{nome}.{ext}")
        req = urllib.request.Request(r["upload"], data=arq.read_bytes(), method="PUT",
                                     headers={"Content-Type": "image/jpeg" if ext == "jpg" else "video/mp4", "x-upsert": "true"})
        with urllib.request.urlopen(req, timeout=600) as x:
            x.read()
        urls[nome] = r["publico"]
        log("bucket:", nome, arq.stat().st_size // 1024, "KB")
    return loc, urls


def yt_canal(handle, ent, tx, so_short, lingua):
    yt = robo.youtube(handle)
    out = {}
    ex = handle.lstrip("@")
    if not so_short:
        v = robo.subir(yt, ent["16x9"], tx["titulo"], tx["yt_desc"](f"{ex}_video"), TAGS, None, None, None, lingua)
        out["video"] = f"https://youtu.be/{v}"
        out["video_id"] = v
    s = robo.subir(yt, ent["9x16"], tx["titulo"][:88] + " #shorts", tx["yt_desc"](f"{ex}_short") + " #shorts", TAGS, None, None, None, lingua)
    out["short"] = f"https://youtube.com/shorts/{s}"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--idioma", required=True, choices=["pt", "en", "es"])
    ap.add_argument("--so", default="", help="lista separada por virgula: youtube,site,telegram,app,instagram,threads,linkedin,facebook,pacote")
    ap.add_argument("--entrada", default="entrada")
    a = ap.parse_args()
    lg = a.idioma
    so = {x.strip() for x in a.so.split(",") if x.strip()}
    quer = lambda n: not so or n in so
    ent = {f: Path(a.entrada) / f"Comunicado-RG-Internacional-{lg.upper()}-{f}.mp4" for f in ("9x16", "16x9")}
    for p in ent.values():
        if not p.exists():
            sys.exit(f"falta {p}")
    pasta = Path("saida"); pasta.mkdir(exist_ok=True)
    tx = textos(lg)
    res = {}
    loc, urls = arquivos(lg, ent, pasta)
    res["arquivos"] = urls

    def passo(nome, fn):
        if not quer(nome):
            return
        try:
            res[nome] = {"ok": True, **(fn() or {})}
            log(nome, "ok", json.dumps(res[nome], ensure_ascii=False)[:300])
        except Exception as e:
            res[nome] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
            log(nome, "FALHOU", res[nome]["erro"])

    yt_principal = None
    if lg == "pt":
        lingua = "pt-BR"
        if quer("youtube"):
            r = {}
            for h, so_short in [(robo.PRINCIPAL, False)] + [(h, True) for h in TEMATICOS]:
                try:
                    r[h] = yt_canal(h, ent, tx, so_short, lingua)
                except Exception as e:
                    r[h] = {"erro": str(e)[:300]}
                log("youtube", h, r[h])
            res["youtube"] = r
            yt_principal = (r.get(robo.PRINCIPAL) or {}).get("video_id")
        dest = {x["destino"]: x for x in robo.edge("destinos", dia=DIA)["destinos"]}
        cfg_app = (dest.get("app") or {}).get("config") or {}
        passo("site", lambda: robo.edge("site", tema=TEMA, titulo=tx["titulo"], descricao=tx["site_desc"], youtube_id=yt_principal,
                                        video_url=urls["16x9_leve"], capa_url=urls["capa_16x9"], duracao=50,
                                        tags=["redeglobal", "comunicado", "internacional"]))
        # 01h30 em Brasilia: canal do Telegram e app SEM som nem notificacao
        passo("telegram", lambda: robo.edge("telegram", para="canal", video_url=urls["9x16_leve"], capa_url=urls["capa_16x9"],
                                            texto=tx["telegram"], silencioso=True))
        passo("app", lambda: redes.app(cfg_app, urls, tx, False))
        passo("instagram", lambda: redes.instagram((dest.get("instagram") or {}).get("config") or {}, urls, tx))
        passo("threads", lambda: redes.threads(robo.edge, urls, tx))
        passo("linkedin", lambda: redes.linkedin(robo.edge, {"16x9": loc["16x9_redes"]}, tx, SITE))
        passo("facebook", lambda: redes.facebook({}, urls, tx))
        passo("pacote", lambda: robo.edge("telegram", para="edson", video_url=urls["9x16_leve"], texto="📦 Comunicado: pacote TikTok e Kwai",
                                          silencioso=True, texto_extra=tx["pacote"]))
    else:
        canal = (os.environ.get("CANAL_EN" if lg == "en" else "CANAL_ES") or "").strip()
        lingua = "en-US" if lg == "en" else "es-US"
        if quer("youtube"):
            try:
                res["youtube"] = {canal: yt_canal(canal, ent, tx, False, lingua)}
                yt_principal = res["youtube"][canal].get("video_id")
            except Exception as e:
                res["youtube"] = {canal: {"erro": str(e)[:300]}}
            log("youtube", res["youtube"])
        if lg == "en":
            passo("facebook", lambda: redes.facebook({"paginas": ["Rede Global News Brazil"]}, urls, tx))
        passo("site", lambda: robo.edge_i18n("site", idioma=lg, titulo=tx["titulo"], descricao=tx["site_desc"], youtube_id=yt_principal,
                                             video_mp4_url=urls["16x9_leve"], thumbnail_url=urls["capa_16x9"], duracao=53, short=False,
                                             pt_youtube_id="LhcS0xur7yE"))

    Path(f"comunicado_{lg}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    linhas = []
    for h, v in (res.get("youtube") or {}).items():
        linhas.append(f"YouTube {h}: " + (" | ".join(x for x in (v.get("video"), v.get("short")) if x) or "FALHOU " + v.get("erro", "")[:120]))
    for k, v in res.items():
        if k in ("arquivos", "youtube"):
            continue
        det = v.get("link") or v.get("slug") or v.get("post") or v.get("id") or v.get("message_id") or ", ".join(p["pagina"] for p in v.get("paginas", [])) or ""
        linhas.append(f"{k}: " + (f"ok {det}" if v.get("ok") else "FALHOU " + v.get("erro", "")[:150]))
    try:
        robo.edge("avisar", titulo=f"Comunicado publicado ({lg.upper()})", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
