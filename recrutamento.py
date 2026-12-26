"""Publicacao UNICA do motion "Representante Nacional e Internacional" (v2 aprovada pelo Edson em 26/12/2026 03h18 UTC:
"agora ficou otimo"). Nao faz parte da grade do robo: roda so pelo workflow recrutamento.yml (molde do comunicado.py).

Uma rodada so publica os 3 idiomas:
  PT  agora: YouTube @redeglobaltrabalho (video + Short) e Short no @redeglobaleconomia (o principal esta PAUSADO ate a
      monetizacao), Instagram, Facebook (Paginas PT), Threads, LinkedIn, Telegram, app e aba Videos do site.
  EN  agendado no horario nobre (19h Brasilia = 22h UTC): YouTube do CANAL_EN (video + Short +40 min), Reel na Pagina EN,
      aba Videos /en (Telegram EN e Bluesky EN puxam dali sozinhos).
  ES  agendado (21h Brasilia = 00h UTC): YouTube do CANAL_ES, Reel na Pagina ES, aba Videos /es (Telegram ES puxa dali).
Instagram EN/ES nao existe (suspenso). TikTok PT vai pela fila tiktok_buffer_fila (gravada direto no banco).

  python recrutamento.py                    # tudo
  python recrutamento.py --so instagram     # refaz so o que falhou (nunca repetir o que deu certo)

Entrada: entrada/master_<lg>_<9x16|16x9>.mp4 e entrada/capa_<lg>_<9x16|16x9>.jpg (bucket robo-motion/2026-12-26/recrutamento,
md5 conferido no workflow; as 6 capas passaram na trava capa.py). Saida: recrutamento.json + aviso no sininho do admin.
SIGILO (pedido do Edson): nada aqui fala de quem faz as vendas por tras; so do programa de representantes.
"""
import argparse, json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import redes
import robo

DIA = "2026-12-26"
TEMA = "recrutamento"
SITE = "https://www.redeglobaldecomunicacao.com.br"
PAG = "/consultoria/representante"
YT_LONGO = "@redeglobaltrabalho"           # canal de tema que combina com trabalho e renda
YT_SO_SHORT = ["@redeglobaleconomia"]
DUR = {"pt": 83, "en": 76, "es": 90}
CREDITO = {
    "pt": "Foto da capa: European Commission (Christophe Licoppe) / Wikimedia Commons, CC BY 4.0.",
    "en": "Cover photo: European Commission (Christophe Licoppe) / Wikimedia Commons, CC BY 4.0.",
    "es": "Foto de portada: European Commission (Christophe Licoppe) / Wikimedia Commons, CC BY 4.0.",
}
TAGS = {
    "pt": ["representante comercial", "trabalho em casa", "renda recorrente", "vendas B2B", "Rede Global", "home office",
           "representante", "comissão recorrente", "trabalhe de casa", "renda extra"],
    "en": ["sales representative", "work from home", "recurring income", "B2B sales", "Rede Global", "remote work",
           "commission", "Brazil"],
    "es": ["representante comercial", "trabajo desde casa", "ingreso recurrente", "ventas B2B", "Rede Global",
           "trabajo remoto", "comisión", "Brasil"],
}
TX = {
    "pt": {
        "titulo": "Trabalhe de casa vendendo para empresas · Representante Nacional e Internacional Rede Global",
        "curto": "Trabalhe de casa vendendo para empresas",
        "resumo": ("Você oferece publicidade nos canais da Rede Global, mais consultoria e assessoria para a própria empresa, "
                   "e ganha duas vezes: o aporte na entrada de cada venda e a recorrência todo mês, por até 12 meses. "
                   "Simulação de trabalho contínuo, com 2 Presença + 1 Assessoria por mês: passa de R$ 5 mil no mês 11 e "
                   "soma R$ 43.990 no ano. É simulação, não garantia de ganho."),
        "condicoes": "Sem taxa para entrar. Com CORE ou CNPJ. Recrutamento abre em 15/02.",
        "chamada": "Inscreva-se:",
        "hashtags": "#RepresentanteComercial #TrabalheDeCasa #RendaRecorrente #VendasB2B #RedeGlobal",
    },
    "en": {
        "titulo": "Work from home selling to companies · Rede Global National and International Representative",
        "curto": "Work from home selling to companies",
        "resumo": ("Offer companies advertising on Rede Global channels plus consulting and advisory, and get paid twice: an "
                   "upfront commission on every sale and a recurring commission every month, for up to 12 months. "
                   "Steady-work simulation, with 2 Presence + 1 Strategic Advisory a month: it passes R$ 5,000 (BRL) in "
                   "month 11 and adds up to R$ 43,990 in the year. Simulation, not a guarantee."),
        "condicoes": "No fee to join. Recruiting opens Feb 15.",
        "chamada": "Sign up:",
        "hashtags": "#SalesRep #WorkFromHome #RecurringIncome #B2BSales #RedeGlobal",
    },
    "es": {
        "titulo": "Trabaja desde casa vendiendo a empresas · Representante Nacional e Internacional Rede Global",
        "curto": "Trabaja desde casa vendiendo a empresas",
        "resumo": ("Ofreces a las empresas publicidad en los canales de Rede Global, más consultoría y asesoría, y ganas dos "
                   "veces: comisión de entrada en cada venta y comisión recurrente cada mes, por hasta 12 meses. Simulación "
                   "de trabajo constante, con 2 Presencia + 1 Asesoría Estratégica al mes: pasa de R$ 5 mil (reales) en el "
                   "mes 11 y suma R$ 43.990 en el año. Simulación, no garantía."),
        "condicoes": "Sin pagar para entrar. El reclutamiento abre el 15/02.",
        "chamada": "Inscríbete:",
        "hashtags": "#RepresentanteComercial #TrabajoDesdeCasa #IngresoRecurrente #VentasB2B #RedeGlobal",
    },
}
# horario nobre das versoes (o mesmo do robo diario): EN 19h e ES 21h de Brasilia
NOBRE_UTC = {"en": (22, 0), "es": (0, 0)}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def u(rede, extra=""):
    return redes.utm(SITE + PAG, rede, TEMA, DIA, extra)


def textos(lg):
    t = TX[lg]
    tit, res, cond, cham, hs, cr = t["titulo"], t["resumo"], t["condicoes"], t["chamada"], t["hashtags"], CREDITO[lg]
    corpo = f"{res}\n\n{cond}"
    tx = {
        "titulo": tit, "resumo": res,
        "yt_desc": lambda ex: f"{corpo}\n\n{cham} {u('youtube', ex)}\n\n{hs}\n\n{cr}",
        "facebook": lambda i: f"{tit}\n\n{corpo}\n\n{cham} {u('facebook', f'pagina{i + 1}' if lg == 'pt' else f'pagina_{lg}')}\n\n{hs}\n\n{cr}",
        "site_desc": f"{corpo}\n\n{cham} {u('site', lg)}\n\n{cr}",
    }
    if lg == "pt":
        tx.update({
            "reel": f"{tit}\n\n{corpo}\n\nInscrição: link no perfil.\n\n{hs}\n\n{cr}",
            "threads": f"{t['curto']}: aporte na entrada + recorrência todo mês. Passa de R$ 5 mil no mês 11 (simulação, não garantia). Sem taxa. Com CORE ou CNPJ.\n\n{u('threads')}"[:500],
            "linkedin": (f"{tit}\n\n{corpo}\n\nPrograma para profissionais PJ, no Brasil e no exterior.\n\n{cham} {u('linkedin')}\n\n{hs}\n\n{cr}"),
            "telegram": (f"<b>{redes._esc(tit)}</b>\n\n{redes._esc(res)}\n\n{redes._esc(cond)}\n\n"
                         f"👉 <a href=\"{redes._esc(u('telegram'))}\">Inscreva-se</a>"),
            "app": f"🎬 {t['curto']}\n\n{corpo}\n\n{cham} {u('app')}",
        })
    return tx


def ffmpeg(orig, dest, esc, crf, extra, ab):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig)] + (["-vf", f"scale={esc}"] if esc else []) +
                   ["-c:v", "libx264", "-preset", "medium", "-crf", crf] + extra +
                   ["-c:a", "aac", "-b:a", ab, "-movflags", "+faststart", str(dest)], check=True)


def arquivos(lg, ent, pasta):
    """Versoes do robo (redes ~4,5 Mbps; leves 720p) + as 2 capas aprovadas, no bucket com nome proprio."""
    perf = {"9x16": (ent["9x16"], None, "23", ["-maxrate", "4500k", "-bufsize", "9000k"], "160k"),
            "9x16_leve": (ent["9x16"], "720:1280", "27", [], "112k"),
            "16x9_leve": (ent["16x9"], "1280:720", "27", [], "112k"),
            "16x9_redes": (ent["16x9"], None, "21", ["-maxrate", "8000k", "-bufsize", "16000k"], "160k")}
    loc, urls = {}, {}
    for nome, (o, esc, crf, ex, ab) in perf.items():
        loc[nome] = pasta / f"{lg}_{nome}.mp4"
        ffmpeg(o, loc[nome], esc, crf, ex, ab)
    loc["capa_16x9"], loc["capa_9x16"] = ent["capa_16x9"], ent["capa_9x16"]
    for nome, arq in loc.items():
        ext = "jpg" if nome.startswith("capa") else "mp4"
        r = robo.edge("upload_url", caminho=f"{DIA}/{TEMA}/rec_{lg}_{nome}.{ext}")
        req = urllib.request.Request(r["upload"], data=arq.read_bytes(), method="PUT",
                                     headers={"Content-Type": "image/jpeg" if ext == "jpg" else "video/mp4", "x-upsert": "true"})
        with urllib.request.urlopen(req, timeout=600) as x:
            x.read()
        urls[nome] = r["publico"]
        log("bucket:", lg, nome, arq.stat().st_size // 1024, "KB")
    return loc, urls


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def yt_canal(handle, ent, tx, so_short, lingua, quando=None):
    yt = robo.youtube(handle)
    out = {}
    ex = handle.lstrip("@")
    if not so_short:
        v = robo.subir(yt, ent["16x9"], tx["titulo"], tx["yt_desc"](f"{ex}_video"), TAGS[lingua[:2]],
                       iso(quando) if quando else None, ent["capa_16x9"], None, lingua)
        out["video"], out["video_id"] = f"https://youtu.be/{v}", v
    q2 = iso(quando + timedelta(minutes=40)) if quando else None
    s = robo.subir(yt, ent["9x16"], tx["titulo"][:88] + " #shorts", tx["yt_desc"](f"{ex}_short") + " #shorts", TAGS[lingua[:2]],
                   q2, None, None, lingua)
    out["short"], out["short_id"] = f"https://youtube.com/shorts/{s}", s
    if quando:
        out["publica_em"] = iso(quando)
    return out


def nobre(lg):
    h, m = NOBRE_UTC[lg]
    agora = datetime.now(timezone.utc)
    alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    while alvo - agora < timedelta(minutes=30):
        alvo += timedelta(days=1)
    return alvo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--so", default="", help="pt_youtube,pt_site,pt_telegram,pt_app,pt_instagram,pt_threads,pt_linkedin,"
                                             "pt_facebook,en_youtube,en_facebook,en_site,es_youtube,es_facebook,es_site")
    ap.add_argument("--idiomas", default="pt,en,es")
    ap.add_argument("--entrada", default="entrada")
    a = ap.parse_args()
    so = {x.strip() for x in a.so.split(",") if x.strip()}
    quer = lambda n: not so or n in so
    pasta = Path("saida"); pasta.mkdir(exist_ok=True)
    res = {}
    pt_yt = None

    def passo(nome, fn):
        if not quer(nome):
            return
        try:
            res[nome] = {"ok": True, **(fn() or {})}
            log(nome, "ok", json.dumps(res[nome], ensure_ascii=False)[:300])
        except Exception as e:
            res[nome] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
            log(nome, "FALHOU", res[nome]["erro"])

    for lg in [x.strip() for x in a.idiomas.split(",") if x.strip()]:
        ent = {f: Path(a.entrada) / f"master_{lg}_{f}.mp4" for f in ("9x16", "16x9")}
        ent.update({f"capa_{f}": Path(a.entrada) / f"capa_{lg}_{f}.jpg" for f in ("9x16", "16x9")})
        for p in ent.values():
            if not p.exists():
                sys.exit(f"falta {p}")
        tx = textos(lg)
        loc, urls = arquivos(lg, ent, pasta)
        res[f"{lg}_arquivos"] = urls
        if lg == "pt":
            if quer("pt_youtube"):
                r = {}
                for h, so_short in [(YT_LONGO, False)] + [(h, True) for h in YT_SO_SHORT]:
                    try:
                        r[h] = yt_canal(h, ent, tx, so_short, "pt-BR")
                    except Exception as e:
                        r[h] = {"erro": redes._sem_token(str(e))[:300]}
                    log("youtube", h, r[h])
                res["pt_youtube"] = r
                pt_yt = (r.get(YT_LONGO) or {}).get("video_id")
            dest = {x["destino"]: x for x in robo.edge("destinos", dia=DIA)["destinos"]}
            cfg = lambda n: (dest.get(n) or {}).get("config") or {}
            passo("pt_site", lambda: robo.edge("site", tema="trabalho", titulo=tx["titulo"], descricao=tx["site_desc"],
                                               youtube_id=pt_yt, video_url=urls["16x9_leve"], capa_url=urls["capa_16x9"],
                                               duracao=DUR["pt"], tags=["redeglobal", "representante", "trabalho"]))
            passo("pt_telegram", lambda: robo.edge("telegram", para="canal", video_url=urls["9x16_leve"], capa_url=urls["capa_16x9"],
                                                   texto=tx["telegram"], silencioso=True))
            passo("pt_app", lambda: redes.app(cfg("app"), urls, tx, False))
            passo("pt_instagram", lambda: redes.instagram(cfg("instagram"), urls, tx))
            passo("pt_threads", lambda: redes.threads(robo.edge, urls, tx))
            passo("pt_linkedin", lambda: redes.linkedin(robo.edge, {"16x9": loc["16x9_redes"]}, tx, SITE))
            passo("pt_facebook", lambda: redes.facebook({}, urls, tx))
        else:
            quando = nobre(lg)
            canal = (os.environ.get("CANAL_EN" if lg == "en" else "CANAL_ES") or "").strip()
            lingua = "en-US" if lg == "en" else "es-US"
            vid = {}
            if quer(f"{lg}_youtube"):
                try:
                    vid = yt_canal(canal, ent, tx, False, lingua, quando)
                    res[f"{lg}_youtube"] = {"ok": True, canal: vid}
                except Exception as e:
                    res[f"{lg}_youtube"] = {"ok": False, "erro": redes._sem_token(str(e))[:300]}
                log("youtube", lg, res[f"{lg}_youtube"])
            passo(f"{lg}_facebook", lambda: robo.facebook_versao(lg, urls["9x16"], tx["facebook"](0), quando))

            def site_i18n():
                ids = {}
                for fmt, yid, mp4, q in (("16x9", vid.get("video_id"), urls["16x9_leve"], quando),
                                         ("9x16", vid.get("short_id"), urls["9x16_leve"], quando + timedelta(minutes=40))):
                    ids[fmt] = robo.edge_i18n("site", idioma=lg, titulo=tx["titulo"], descricao=tx["site_desc"], youtube_id=yid,
                                              video_mp4_url=mp4, thumbnail_url=urls["capa_16x9"], duracao=DUR[lg],
                                              short=(fmt == "9x16"), publicado_em=iso(q), pt_youtube_id=pt_yt).get("id")
                return {"ids": ids, "publica_em": iso(quando)}
            passo(f"{lg}_site", site_i18n)

    Path("recrutamento.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    linhas = []
    for k, v in res.items():
        if k.endswith("_arquivos"):
            continue
        if k == "pt_youtube":
            for h, x in v.items():
                linhas.append(f"YouTube {h}: " + (" | ".join(y for y in (x.get("video"), x.get("short")) if y) or "FALHOU " + x.get("erro", "")[:120]))
            continue
        det = json.dumps({kk: vv for kk, vv in v.items() if kk not in ("ok",)}, ensure_ascii=False)[:200]
        linhas.append(f"{k}: " + ("ok " if v.get("ok") else "FALHOU ") + det)
    try:
        robo.edge("avisar", titulo="Motion de recrutamento publicado (PT agora, EN 19h, ES 21h)", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
