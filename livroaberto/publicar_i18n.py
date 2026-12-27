"""Livro Aberto T1 EP.1 em ingles ("Open Book") e espanhol ("Libro Abierto").

Pedido do Edson em 27/12/2026 17h12 UTC, ao aprovar o EP.1 em portugues: "No canal em ingles e espanhol pode enviar o
video de imediato para todas as redes. Coloque tambem nas paginas em ingles e espanhol... temos que fidelizar publico
fora do brasil em todo o mundo." (regra 12: tudo o que existe em EN/ES vai a todos os canais do idioma; OK no PT basta.)

Por que e diferente do portugues: os canais EN/ES nao estao no YPP e nao ha assinatura em ingles/espanhol para proteger,
entao o episodio completo sai PUBLICO e na hora (nao ha a regra dos 10 dias da Escola AI).

O que cada modo faz (por idioma):
  --modo episodio  YouTube do idioma (CANAL_EN / CANAL_ES): episodio completo publico agora, com capa e capitulos;
                   site /en ou /es (videos_i18n via robo-motion-i18n "site", short=false).
  --modo corte -n  Short do recorte n no mesmo canal; Reel na Pagina do Facebook do idioma (robo.facebook_versao, so a
                   Pagina do idioma); site /en ou /es (short=true).
Telegram EN/ES: a Edge telegram-intl pega sozinha cada linha nova de videos_i18n (1 por rodada de 15 min), sem codigo aqui.
Instagram/Threads/TikTok EN e ES: contas ainda nao existem (publicacao_roteiro = falta_criar).

Uso: python livroaberto/publicar_i18n.py --lg en --modo episodio
     python livroaberto/publicar_i18n.py --lg es --modo corte --n 2
     --so youtube,facebook,site   refaz so esses passos (nunca repetir o que ja saiu).
"""
import argparse, json, os, sys, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import redes  # noqa: E402
import robo   # noqa: E402

DIA = "2026-12-27"
TEMA = "livroaberto"
SITE = "https://www.redeglobaldecomunicacao.com.br"
PLAY = "https://play.google.com/store/apps/details?id=br.com.redeglobal.app"
BUCKET = "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/robo-motion/2026-12-27/livroaberto/"
LIVRO = {"en": "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/ebooks/mapa-de-agendas/the-first-job-in-the-age-of-ai.pdf",
         "es": "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/ebooks/mapa-de-agendas/el-primer-empleo-en-la-era-de-la-ia.pdf"}
DUR = {"en": 487, "es": 571}
# episodio completo ja publicado em cada idioma (preenchido depois da 1a rodada; os recortes 2-4 apontam para ele)
EP_YT = {"en": "eTNFProNS3g", "es": "l4OV5Mq8u3E"}  # publicados 27/12 19h10-19h12 UTC (run 52157230144)

T = {
    "en": {
        "lingua": "en",
        "titulo": "AI Doesn't Fire You: It Shuts the Entry Door | Open Book EP. 1",
        "tags": ["Open Book", "Rede Global", "artificial intelligence", "first job", "AI and jobs", "entry level jobs",
                 "Gen Z jobs", "Brazil", "labor market", "internship", "junior jobs", "careers"],
        "hs": "#OpenBook #AI #FirstJob #Brazil",
        "desc": """Layoffs caused by artificial intelligence almost never make the headlines. What happens is quieter: the entry-level job is simply never refilled. In this first episode of "Open Book", the series in which Rede Global turns a whole book into 10 episodes, we open "The First Job in the Age of AI" and show what Brazilian data (FGV Ibre, national household survey Pnad 2022-2025) reveals about workers aged 18 to 29, and what the headline didn't tell you.

📲 Follow Rede Global on our app and get every episode first:
• Install from our website: {app}
• Google Play: {play}
📘 Free book (PDF), "The First Job in the Age of AI": {livro}
🌎 News from Brazil in English: {site}

Chapters
0:00 Opening
0:23 The layoff that never makes the news
1:24 How to cut costs without firing anyone
2:18 Break
3:10 What the Brazilian data shows
5:03 Break
5:18 Why it stays invisible
7:22 Next episode

Sources: FGV Ibre (IBGE Pnad Contínua, 2022-2025); Stanford Digital Economy Lab, "Canaries in the Coal Mine". Scenes marked "Illustration" are not data. Narrated with a synthetic voice.

{hs}""",
        "cortes": {
            1: ("AI doesn't fire you: it shuts the entry door",
                "The job that disappears is not the one held by someone with ten years at the company. It belongs to someone "
                "who hasn't even walked in yet: the internship that was never posted, the junior hire the company decided "
                "not to make. It isn't a robot in your chair. It's a chair that never existed."),
            2: ("How a company cuts costs with AI without firing anyone",
                "An office with five assistants. Every year one leaves and a fresh graduate takes the seat, learning the trade "
                "through repetitive work. Now a tool does that work. And when the next assistant leaves, the owner will do the math."),
            3: ("The Brazilian data the AI headline didn't show you",
                "FGV Ibre, Pnad 2022-2025: workers aged 18 to 29 in the jobs most exposed to AI are about 5% less likely to be "
                "employed and earn about 7% less. The efficiency bill isn't paid by those already inside. It's paid by those in line."),
            4: ("Why the job AI closed never makes the news",
                "Mass layoffs have numbers, photos and union interviews. The job that was never posted has no face, no date "
                "and no one to blame. AI's effect on jobs isn't measured by what was cut, but by what was never created."),
        },
        "rotulo": "Open Book EP. 1",
        "completo": "Full episode (8 min), free:",
        "app": "📲 Follow on our app: Google Play",
        "site_lg": SITE + "/en",
        "videos": SITE + "/en/videos",
        "assista": "Watch it on Rede Global:",
    },
    "es": {
        "lingua": robo.VERSAO_TXT["es"]["lingua"],
        "titulo": "La IA no despide: cierra la puerta de entrada | Libro Abierto EP. 1",
        "tags": ["Libro Abierto", "Rede Global", "inteligencia artificial", "primer empleo", "IA y empleo", "jóvenes",
                 "Brasil", "mercado laboral", "pasantía", "empleo junior", "carrera", "trabajo"],
        "hs": "#LibroAbierto #InteligenciaArtificial #PrimerEmpleo #Brasil",
        "desc": """Los despidos por inteligencia artificial casi nunca llegan a los titulares. Lo que pasa es más silencioso: la vacante de entrada simplemente no se repone. En este primer episodio de "Libro Abierto", la serie en la que Rede Global convierte un libro entero en 10 episodios, abrimos "El Primer Empleo en la Era de la IA" y mostramos lo que revelan los datos de Brasil (FGV Ibre, encuesta de hogares Pnad 2022-2025) sobre los jóvenes de 18 a 29 años, y lo que el titular no te contó.

📲 Sigue a Rede Global en nuestra app y recibe cada episodio primero:
• Instálala desde el sitio: {app}
• Google Play: {play}
📘 Libro gratis (PDF), "El Primer Empleo en la Era de la IA": {livro}
🌎 Noticias de Brasil en español: {site}

Capítulos
0:00 Apertura
0:29 El despido que nunca es noticia
1:39 Cómo recortar costos sin despedir a nadie
2:45 Pausa
3:41 Lo que muestra el dato brasileño
5:55 Pausa
6:11 Por qué es invisible
8:35 Próximo episodio

Fuentes: FGV Ibre (Pnad Continua/IBGE, 2022-2025); Stanford Digital Economy Lab, "Canaries in the Coal Mine". Las escenas marcadas como "Ilustración" no son datos. Narrado con voz sintética.

{hs}""",
        "cortes": {
            1: ("La IA no despide: cierra la puerta de entrada",
                "La vacante que desaparece no es la de quien tiene diez años en la empresa. Es la de quien todavía ni entró: "
                "la pasantía que no se abrió, el junior que la empresa decidió no contratar. No es un robot en tu silla. "
                "Es una silla que nunca llegó a existir."),
            2: ("Cómo una empresa recorta costos con IA sin despedir a nadie",
                "Una oficina con cinco asistentes. Cada año uno se va y alguien recién graduado ocupa su lugar, aprendiendo el "
                "oficio con el trabajo repetitivo. Ahora una herramienta hace ese trabajo. Y cuando el próximo asistente se "
                "vaya, el dueño va a hacer una cuenta."),
            3: ("El dato brasileño que el titular sobre IA no te mostró",
                "FGV Ibre, Pnad 2022-2025: los jóvenes de 18 a 29 años en las ocupaciones más expuestas a la IA tienen cerca "
                "de un 5% menos de probabilidad de estar empleados y un ingreso cerca de un 7% menor. La cuenta de la "
                "eficiencia no la paga quien ya está adentro. La paga quien está en la fila."),
            4: ("Por qué la vacante que cerró la IA nunca es noticia",
                "Un despido masivo tiene números, fotos y entrevista con el sindicato. La vacante que no se abrió no tiene "
                "rostro, ni fecha, ni culpable. El efecto de la IA sobre el empleo no se mide por lo que se cortó, sino por "
                "lo que dejó de crearse."),
        },
        "rotulo": "Libro Abierto EP. 1",
        "completo": "Episodio completo (9 min), gratis:",
        "app": "📲 Síguenos en la app: Google Play",
        "site_lg": SITE + "/es",
        "videos": SITE + "/es/videos",
        "assista": "Míralo en Rede Global:",
    },
}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def u(base, rede, extra=""):
    return redes.utm(base, rede, TEMA, DIA, extra)


def baixar(nome, pasta):
    p = pasta / nome
    if not p.exists():
        urllib.request.urlretrieve(BUCKET + nome, p)
    return p


def _existe(nome):
    try:
        urllib.request.urlopen(urllib.request.Request(BUCKET + nome, method="HEAD"), timeout=30)
        return True
    except Exception:
        return False


def canal(lg):
    h = (os.environ.get(f"CANAL_{lg.upper()}") or "").strip().lower()
    if not h:
        raise RuntimeError(f"CANAL_{lg.upper()} vazio")
    return h


def agora_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ep_url_yt(vid):
    return f"https://youtu.be/{vid}"


def rodar(lg, modo, n, so, pasta, res):
    t = T[lg]
    quer = lambda k: not so or k in so

    def passo(nome, fn):
        if not quer(nome):
            return
        try:
            res[f"{lg}_{nome}"] = {"ok": True, **(fn() or {})}
            log(lg, nome, "ok", json.dumps(res[f"{lg}_{nome}"], ensure_ascii=False)[:300])
        except Exception as e:
            res[f"{lg}_{nome}"] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
            log(lg, nome, "FALHOU", res[f"{lg}_{nome}"]["erro"])

    capa16 = f"ep1_{lg}_capa_1280.jpg"
    leve16 = f"ep1_{lg}_720_leve.mp4"
    estado = {}

    if modo == "episodio":
        def yt():
            partes = [baixar(f"ep1_{lg}_1080_p{i}.mp4", pasta) for i in range(1, 9) if _existe(f"ep1_{lg}_1080_p{i}.mp4")]
            if not partes:
                raise RuntimeError("partes do episodio nao estao no bucket")
            mp4 = pasta / f"ep1_{lg}_1080.mp4"
            with open(mp4, "wb") as out:
                for p in partes:
                    out.write(p.read_bytes())
            log(lg, "episodio", mp4.stat().st_size // 1048576, "MB em", len(partes), "partes")
            desc = t["desc"].format(app=u(SITE + "/app", "youtube", f"{lg}_ep"), play=PLAY, livro=LIVRO[lg],
                                    site=u(t["site_lg"], "youtube", f"{lg}_ep"), hs=t["hs"])
            h = canal(lg)
            v = robo.subir(robo.youtube(h), mp4, t["titulo"], desc, t["tags"], None, baixar(capa16, pasta), None, t["lingua"])
            estado["yt"] = v
            return {"canal": h, "video": ep_url_yt(v), "video_id": v, "publica_em": "agora"}
        passo("youtube", yt)

        def site():
            if not estado.get("yt"):
                raise RuntimeError("o episodio nao subiu ao YouTube nesta rodada")
            j = robo.edge_i18n("site", idioma=lg, artigo_id=None, titulo=t["titulo"],
                               descricao=t["desc"].split("\n\n")[0], youtube_id=estado["yt"],
                               video_mp4_url=BUCKET + leve16, thumbnail_url=BUCKET + capa16, duracao=DUR[lg], short=False,
                               publicado_em=agora_iso(), pt_youtube_id=None)
            return {"id": j.get("id"), "repetido": j.get("repetido", False)}
        passo("site", site)
        return estado.get("yt")

    # recorte n. REGRA 28 (Edson 27/12/2026 18h50 UTC: "antes de divulgar os cortes o video deve estar postado na rede
    # global primeiro - isto deve ser regra sempre"): sem o episodio completo no site /en ou /es, nenhum recorte sai.
    if not (os.environ.get(f"EP_SITE_{lg.upper()}") == "ok" or EP_YT[lg]):
        raise SystemExit(f"regra 28: o episodio completo {lg.upper()} ainda nao esta no site; recorte nao sai")
    tit, resumo = t["cortes"][n]
    titulo = f"{tit} | {t['rotulo']}"
    ep = os.environ.get(f"EP_YT_{lg.upper()}", "").strip() or EP_YT[lg]
    site_ep = u(t["videos"], "youtube", f"{lg}_corte{n}")
    nome = f"corte{n}_{lg}_9x16_leve.mp4"
    capa9 = f"corte{n}_{lg}_capa_9x16.jpg"

    def short():
        h = canal(lg)
        d = (f"{resumo}\n\n{t['assista']} {site_ep}\n{t['completo']} {ep_url_yt(ep) if ep else ''}\n\n{t['app']} {PLAY}\n"
             f"{u(SITE + '/app', 'youtube', f'{lg}_corte{n}')}\n\n{t['hs']} #shorts")
        s = robo.subir(robo.youtube(h), baixar(nome, pasta), titulo[:88] + " #shorts", d, t["tags"], None, None, None, t["lingua"])
        estado["short"] = s
        return {"canal": h, "short": f"https://youtube.com/shorts/{s}", "short_id": s}
    passo("short", short)

    def facebook():
        texto = (f"{tit}\n\n{resumo}\n\n{t['assista']} {u(t['videos'], 'facebook', f'pagina_{lg}')}\n"
                 f"{t['completo']} {ep_url_yt(ep) if ep else ''}\n\n"
                 f"{t['app']} {PLAY}\n\n{t['hs']}")
        return robo.facebook_versao(lg, BUCKET + nome, texto, None)
    passo("facebook", facebook)

    def site():
        if not estado.get("short"):
            raise RuntimeError("o Short nao subiu nesta rodada")
        j = robo.edge_i18n("site", idioma=lg, artigo_id=None, titulo=titulo, descricao=resumo, youtube_id=estado["short"],
                           video_mp4_url=BUCKET + nome, thumbnail_url=BUCKET + capa9, duracao=60, short=True,
                           publicado_em=agora_iso(), pt_youtube_id=None)
        return {"id": j.get("id"), "repetido": j.get("repetido", False)}
    passo("site", site)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lg", choices=["en", "es"], required=True)
    ap.add_argument("--modo", choices=["episodio", "corte"], required=True)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--so", default="")
    a = ap.parse_args()
    so = {x.strip() for x in a.so.split(",") if x.strip()}
    pasta = Path("entrada"); pasta.mkdir(exist_ok=True)
    res = {}
    if a.modo == "corte" and a.n not in T[a.lg]["cortes"]:
        sys.exit(f"corte invalido: {a.n}")
    vid = rodar(a.lg, a.modo, a.n, so, pasta, res)
    if vid and os.environ.get("GITHUB_ENV"):  # o recorte da mesma rodada aponta para o episodio recem-publicado
        with open(os.environ["GITHUB_ENV"], "a") as f:
            f.write(f"EP_YT_{a.lg.upper()}={vid}\n")
            if (res.get(f"{a.lg}_site") or {}).get("ok"):  # regra 28: so com o completo no site o recorte pode sair
                f.write(f"EP_SITE_{a.lg.upper()}=ok\n")
    saida = Path(f"livroaberto_{a.lg}.json")
    antes = json.loads(saida.read_text()) if saida.exists() else {}
    antes[f"{a.modo}{a.n or ''}"] = res
    saida.write_text(json.dumps(antes, ensure_ascii=False, indent=1))
    rot = "episódio completo" if a.modo == "episodio" else f"recorte {a.n}/4"
    linhas = [f"{k}: " + ("ok " if v.get("ok") else "FALHOU ") +
              json.dumps({kk: vv for kk, vv in v.items() if kk != "ok"}, ensure_ascii=False)[:220] for k, v in res.items()]
    try:
        robo.edge("avisar", titulo=f"Livro Aberto EP.1 {a.lg.upper()}: {rot}", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if not any(v.get("ok") for v in res.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
