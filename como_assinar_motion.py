"""Publicacao UNICA do motion "Como assinar a Rede Global" (90 s, so PT). Pedido do Edson em 01/01/2027: "Envie este motion
para todos assinantes e leads ... poste ele em todos os canais da rede global"; no cartao ele confirmou que e o "Como assinar".
Molde: idiomas_motion.py. Todos os canais em portugues: YouTube @jornalredeglobaldecomunicacao (video + Short) e Short nos
tematicos, site, Telegram, Instagram, Threads, LinkedIn, Facebook. APP: so a conversa de anotacoes do Edson (regra de 23/12:
nao pedir assinatura a quem ja assina, por isso sem diretas). Entrada: bucket robo-motion/2027-01-01/assinar.
"""
import argparse, json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import redes
import robo

DIA = "2027-01-01"
TEMA = "como_assinar"
SITE = "https://www.redeglobaldecomunicacao.com.br"
PLAY = "https://play.google.com/store/apps/details?id=br.com.redeglobal.app"
NOTA_EDSON = "17a81c88-adc2-4b60-8f1d-2304ade27076"
YT_LONGO = "@jornalredeglobaldecomunicacao"
YT_SO_SHORT = ["@redeglobaleconomia", "@redeglobaltrabalho", "@sauderedeglobal", "@escolaredeglobalai"]
DUR = {"pt": 90}
CREDITO = {"pt": ""}
TAGS = {"pt": ["Rede Global", "Rede Global de Comunicação", "como assinar", "assinatura", "Pix", "jornalismo independente",
               "o que está por trás da notícia", "geopolítica", "notícias do Brasil"]}
NOBRE_UTC = {"en": (22, 0), "es": (0, 0)}
TX = {
    "pt": {
        "titulo": "Como assinar a Rede Global em menos de 2 minutos (passo a passo no PC e no celular)",
        "curto": "Como assinar a Rede Global em menos de 2 minutos",
        "resumo": ("Enquanto a grande mídia entrega só a manchete, a Rede Global mostra o que está por trás dela. Assinar leva "
                   "menos de 2 minutos: no computador, clique em Assinar; no celular, role até \"Escolha seu Plano\". Escolha o "
                   "plano (mensal por R$ 24,99 ou anual por R$ 199,99, R$ 16,67 por mês), crie sua conta grátis com nome, e-mail "
                   "e senha, informe nome e CPF uma única vez (vai direto para o Asaas; a Rede Global não guarda o número) e pague "
                   "no Pix, com acesso liberado na hora, ou no cartão ou boleto. São mais de 470 vídeos, mais de 1.600 matérias, "
                   "podcasts, livros e o app, por menos de R$ 1 por dia."),
        "condicoes": f"Siga também pelo app: {PLAY}",
        "chamada": "Assine no site:",
        "hashtags": "#RedeGlobal #ConhecimentoÉPoder #JornalismoIndependente",
    },
}

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def u(rede, extra=""):
    return redes.utm(SITE, rede, TEMA, DIA, extra)


def textos(lg):
    t = TX[lg]
    tit, res, cond, cham, hs, cr = t["titulo"], t["resumo"], t["condicoes"], t["chamada"], t["hashtags"], CREDITO[lg]
    corpo = f"{res}\n\n{cond}"
    tx = {
        "titulo": tit, "resumo": res,
        "yt_desc": lambda ex: f"{corpo}\n\n{cham} {u('youtube', ex)}\n\n{hs}",
        "facebook": lambda i: f"{tit}\n\n{corpo}\n\n{cham} {u('facebook', f'pagina{i + 1}' if lg == 'pt' else f'pagina_{lg}')}\n\n{hs}",
        "site_desc": f"{corpo}\n\n{cham} {u('site', lg)}",
    }
    if lg == "pt":
        tx.update({
            "reel": f"{tit}\n\n{corpo}\n\nAssine: link no perfil.\n\n{hs}",
            "threads": f"{t['curto']}: escolha o plano, crie a conta grátis e pague no Pix, com acesso na hora. Mais de 470 vídeos e 1.600 matérias por menos de R$ 1 por dia.\n\n{u('threads')}"[:500],
            "linkedin": (f"{tit}\n\n{corpo}\n\nJornalismo que questiona, sustentado por quem lê.\n\n{cham} {u('linkedin')}\n\n{hs}"),
            "telegram": (f"<b>{redes._esc(tit)}</b>\n\n{redes._esc(res)}\n\n{redes._esc(cond)}\n\n"
                         f"🌐 <a href=\"{redes._esc(u('telegram'))}\">Assine no site</a> · 📲 <a href=\"{redes._esc(PLAY)}\">App no Google Play</a>"),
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
        r = robo.edge("upload_url", caminho=f"2027-01-01/assinar/{lg}_{nome}.{ext}")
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
    ap.add_argument("--idiomas", default="pt")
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
            passo("pt_site", lambda: robo.edge("site", tema="assinar", titulo=tx["titulo"], descricao=tx["site_desc"],
                                               youtube_id=pt_yt, video_url=urls["16x9_leve"], capa_url=urls["capa_16x9"],
                                               duracao=DUR["pt"], tags=["redeglobal", "assinatura", "como-assinar"]))
            passo("pt_telegram", lambda: robo.edge("telegram", para="canal", video_url=urls["9x16_leve"], capa_url=urls["capa_16x9"],
                                                   texto=tx["telegram"], silencioso=True))
            passo("pt_app", lambda: redes.app({"conversa_id": NOTA_EDSON}, urls, tx, False))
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

    Path("como-assinar-motion.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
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
        robo.edge("avisar", titulo="Motion Como assinar publicado em todos os canais PT", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
