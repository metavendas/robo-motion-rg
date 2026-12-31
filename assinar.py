"""Publicacao UNICA do motion "Assine a Rede Global" v2 (24/12/2026). Edson aprovou: "aprovado pode postar em todos os canais".
Peca so em portugues -> todos os canais em portugues. Fora da grade do robo: roda so pelo workflow assinar.yml.
Mesmas funcoes e credenciais do robo (redes.py / robo.py), mesmo molde do comunicado.py. Nao grava robo_motion_log
nem destino_resultado (nao conta como motion do dia nem pausa rede).

  python assinar.py                    # publica tudo
  python assinar.py --so instagram     # refaz so o que falhou (nunca repetir o que deu certo)

Videos: baixados do bucket publico robo-motion/2026-12-24/assinar/ (masters conferidos por md5 no workflow).
APP: o video vai so para a conversa de anotacoes do Edson (sobe o arquivo sem disparar as diretas). O grupo Debate e as
diretas SO DE QUEM NAO ASSINA sao feitos depois, pelo banco (regra do Edson 23/12: nao pedir assinatura a quem ja assina).
"""
import argparse, json, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import redes
import robo

DIA = "2026-12-24"
TEMA = "assinar"
SITE = "https://www.redeglobaldecomunicacao.com.br"
NOTA_EDSON = "17a81c88-adc2-4b60-8f1d-2304ade27076"  # conversa de anotacoes do Edson no app
TEMATICOS = ["@jornalredeglobaldecomunicacao", "@redeglobaleconomia", "@redeglobaltrabalho",
             "@sauderedeglobal", "@escolaredeglobalai"]  # canais da RG que recebem motions: so o Short curto
TAGS = ["Rede Global", "Rede Global de Comunicação Conhecimento é Poder", "assinatura", "jornalismo independente", "geopolítica",
        "Rede Global Responde", "live", "podcast", "Vale a pena rever", "notícias do Brasil"]

TIT = "Assine a Rede Global: jornalismo independente, geopolítica e análise de poder"
TIT_CURTO = "Assine a Rede Global"
RES = ("Jornalismo independente, geopolítica e análise de poder: 430 vídeos no acervo, jornal todo dia e podcasts.\n\n"
       "A live é aberta a todos enquanto acontece: Rede Global Responde, 30 minutos, de segunda a sexta, às 13h. "
       "Depois que termina, a gravação completa fica 30 dias disponível para os assinantes.\n\n"
       "E todo dia tem \"Vale a pena rever\": um programa do nosso acervo entra no site para os assinantes, "
       "e um recorte de 2 minutos dele sai para todos, no app e nas nossas redes.")
ESTREIA = ("📺 ESTREIA 01.01.2027 · Rede Global Responde · seg a sex, 13h00 "
           "(ao vivo para todos; gravação completa por 30 dias para assinantes)")
PRECO = "✅ Comece por R$ 9,99 (7 dias, cancele quando quiser). Mensal R$ 24,99, no Pix, cartão ou boleto."
CURTA = ("430 vídeos, jornal diário e a live do Rede Global Responde: ao vivo para todos, e a gravação completa fica "
         "30 dias para assinantes. Estreia 01.01, seg a sex, 13h. Comece por R$ 9,99.")
HS = "#RedeGlobal #Geopolítica #Jornalismo #AoVivo #ValeAPenaRever"


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def u(rede, extra=""):
    return redes.utm(SITE + "/", rede, TEMA, DIA, extra)


def textos():
    return {
        "titulo": TIT, "resumo": RES,
        "yt_desc": lambda ex: f"👉 Assine: {u('youtube', ex)}\n\n{RES}\n\n{ESTREIA}\n{PRECO}\n\n{HS}",
        "yt_desc_curta": lambda ex: f"👉 Assine: {u('youtube', ex)}\n\n{CURTA}\n\n{HS}",
        "reel": f"{TIT_CURTO}.\n\n{RES}\n\n{ESTREIA}\n{PRECO}\n👉 Link na bio: redeglobaldecomunicacao.com.br\n\n{HS}",
        "facebook": lambda i: (f"{['Assine a Rede Global.', '📺 Estreia 01.01: Rede Global Responde.'][i % 2]}\n\n{RES}\n\n"
                               f"{ESTREIA}\n{PRECO}\n👉 Assine: {u('facebook', f'pagina{i + 1}')}\n\n{HS}"),
        "threads": f"{TIT_CURTO}.\n\n{CURTA}\n\n👉 {u('threads')}"[:500],
        "linkedin": f"{TIT}\n\n{RES}\n\n{ESTREIA}\n{PRECO}\n👉 Assine: {u('linkedin')}\n\n{HS}",
        "telegram": (f"<b>Assine a Rede Global</b>\n\n{redes._esc(CURTA)}\n\n"
                     f"👉 <a href=\"{redes._esc(u('telegram'))}\">Assine: comece por R$ 9,99</a>"),
        "app": f"🎬 {TIT_CURTO}\n\n{CURTA}\n\n👉 Assine: {u('app')}",
        "site_desc": f"{RES}\n\n{ESTREIA}\n{PRECO}\n👉 Assine: {u('site')}",
        "pacote": (f"PACOTE DO MOTION ASSINE (TikTok e Kwai)\nVídeo 9:16 curto (21 s) acima. Qualidade máxima no seu PC: "
                   f"Downloads\\Motion Canais RG\\Assinantes\\Assine-RG-21s-9x16.mp4\n\n"
                   f"— TIKTOK —\n{TIT_CURTO}: {CURTA} {HS} #fyp #noticias\nLink da bio: {u('tiktok', 'bio')}\n\n"
                   f"— KWAI —\n{TIT_CURTO}\n{CURTA}\n{HS} #kwai\n\n"
                   f"— FACEBOOK, SEU PERFIL —\n{TIT_CURTO}.\n\n{RES}\n\n{ESTREIA}\n{PRECO}\n1º comentário: {u('facebook', 'fb_perfil')}"),
    }


def ffmpeg(orig, dest, esc, crf, extra, ab):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig)] + (["-vf", f"scale={esc}"] if esc else []) +
                   ["-c:v", "libx264", "-preset", "medium", "-crf", crf] + extra +
                   ["-c:a", "aac", "-b:a", ab, "-movflags", "+faststart", str(dest)], check=True)


def arquivos(ent, pasta):
    """Versoes do robo (redes ~4,5 Mbps; leves 720p) no bucket, com nome proprio desta peca."""
    perf = {"9x16": (ent["39_9x16"], None, "23", ["-maxrate", "4500k", "-bufsize", "9000k"], "160k"),
            "9x16_leve": (ent["39_9x16"], "720:1280", "27", [], "112k"),
            "curto_9x16_leve": (ent["21_9x16"], "720:1280", "27", [], "112k"),
            "16x9_leve": (ent["39_16x9"], "1280:720", "27", [], "112k"),
            "16x9_redes": (ent["39_16x9"], None, "21", ["-maxrate", "8000k", "-bufsize", "16000k"], "160k")}
    loc, urls = {}, {}
    for nome, (o, esc, crf, ex, ab) in perf.items():
        loc[nome] = pasta / f"{nome}.mp4"
        ffmpeg(o, loc[nome], esc, crf, ex, ab)
    loc["capa_16x9"] = pasta / "capa_16x9.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(ent["capa_16x9"]), "-vf", "scale=1280:720", "-q:v", "3",
                    str(loc["capa_16x9"])], check=True)
    for nome, arq in loc.items():
        ext = "jpg" if nome.startswith("capa") else "mp4"
        r = robo.edge("upload_url", caminho=f"{DIA}/{TEMA}/{'capa_site' if ext == 'jpg' else 'assinar_' + nome}.{ext}")
        req = urllib.request.Request(r["upload"], data=arq.read_bytes(), method="PUT",
                                     headers={"Content-Type": "image/jpeg" if ext == "jpg" else "video/mp4", "x-upsert": "true"})
        with urllib.request.urlopen(req, timeout=600) as x:
            x.read()
        urls[nome] = r["publico"]
        log("bucket:", nome, arq.stat().st_size // 1024, "KB")
    return loc, urls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--so", default="", help="youtube,site,telegram,app,instagram,threads,linkedin,facebook,pacote")
    ap.add_argument("--entrada", default="entrada")
    a = ap.parse_args()
    so = {x.strip() for x in a.so.split(",") if x.strip()}
    quer = lambda n: not so or n in so
    E = Path(a.entrada)
    ent = {"39_16x9": E / "master_39s_16x9.mp4", "39_9x16": E / "master_39s_9x16.mp4",
           "21_9x16": E / "master_21s_9x16.mp4", "capa_16x9": E / "capa_master_16x9.jpg"}
    for p in ent.values():
        if not p.exists():
            sys.exit(f"falta {p}")
    pasta = Path("saida"); pasta.mkdir(exist_ok=True)
    tx = textos()
    res = {}
    loc, urls = arquivos(ent, pasta)
    res["arquivos"] = urls
    hora_brt = (datetime.now(timezone.utc) - timedelta(hours=3)).hour
    com_som = 8 <= hora_brt < 22  # madrugada: Telegram sem som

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
    if quer("youtube"):
        r = {}
        try:  # principal: video 39 s 16:9 com a capa + Short 39 s
            yt = robo.youtube(robo.PRINCIPAL)
            v = robo.subir(yt, ent["39_16x9"], TIT, tx["yt_desc"]("principal_video"), TAGS, None, ent["capa_16x9"])
            s = robo.subir(yt, ent["39_9x16"], TIT_CURTO + " #shorts", tx["yt_desc"]("principal_short") + " #shorts", TAGS)
            r[robo.PRINCIPAL] = {"video": f"https://youtu.be/{v}", "video_id": v, "short": f"https://youtube.com/shorts/{s}"}
        except Exception as e:
            r[robo.PRINCIPAL] = {"erro": str(e)[:300]}
        log("youtube", robo.PRINCIPAL, r[robo.PRINCIPAL])
        for h in TEMATICOS:  # tematicos: so o Short curto (21 s)
            try:
                s = robo.subir(robo.youtube(h), ent["21_9x16"], TIT_CURTO + " #shorts",
                               tx["yt_desc_curta"](h.lstrip("@") + "_short") + " #shorts", TAGS)
                r[h] = {"short": f"https://youtube.com/shorts/{s}"}
            except Exception as e:
                r[h] = {"erro": str(e)[:300]}
            log("youtube", h, r[h])
        res["youtube"] = r
        yt_principal = (r.get(robo.PRINCIPAL) or {}).get("video_id")
    dest = {x["destino"]: x for x in robo.edge("destinos", dia=DIA)["destinos"]}
    passo("site", lambda: robo.edge("site", tema=TEMA, titulo=TIT, descricao=tx["site_desc"], youtube_id=yt_principal,
                                    video_url=urls["16x9_leve"], capa_url=urls["capa_16x9"], duracao=39,
                                    tags=["redeglobal", "assinatura", "rede-global-responde"]))
    passo("telegram", lambda: robo.edge("telegram", para="canal", video_url=urls["9x16_leve"], capa_url=urls["capa_16x9"],
                                        texto=tx["telegram"], silencioso=not com_som))
    passo("app", lambda: redes.app({"conversa_id": NOTA_EDSON}, urls, tx, False))  # so sobe; Debate e diretas pelo banco
    passo("instagram", lambda: redes.instagram((dest.get("instagram") or {}).get("config") or {}, urls, tx))
    passo("threads", lambda: redes.threads(robo.edge, urls, tx))
    passo("linkedin", lambda: redes.linkedin(robo.edge, {"16x9": loc["16x9_redes"]}, tx, SITE))
    passo("facebook", lambda: redes.facebook({}, urls, tx))
    passo("pacote", lambda: robo.edge("telegram", para="edson", video_url=urls["curto_9x16_leve"],
                                      texto="📦 Motion Assine: pacote TikTok e Kwai", silencioso=True, texto_extra=tx["pacote"]))

    Path("assinar_pt.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    linhas = []
    for h, v in (res.get("youtube") or {}).items():
        linhas.append(f"YouTube {h}: " + (" | ".join(x for x in (v.get("video"), v.get("short")) if x) or "FALHOU " + v.get("erro", "")[:120]))
    for k, v in res.items():
        if k in ("arquivos", "youtube"):
            continue
        det = v.get("link") or v.get("slug") or v.get("post") or v.get("id") or v.get("message_id") or ", ".join(p["pagina"] for p in v.get("paginas", [])) or ""
        linhas.append(f"{k}: " + (f"ok {det}" if v.get("ok") else "FALHOU " + v.get("erro", "")[:150]))
    try:
        robo.edge("avisar", titulo="Motion Assine a Rede Global publicado", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
