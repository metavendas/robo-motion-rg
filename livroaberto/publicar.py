"""Livro Aberto T1 EP.1 "A vaga que nunca foi aberta" (aprovado pelo Edson em 27/12/2026 17h12 UTC: "excelente mesmo...
publique no site rede global e no canal que monetiza no youtube (nao esquece de ativar a monetizacao)... e faca recortes...
No canal Escola AI que monetiza.. sempre solte o mesmo video completo dez dias depois para que os assinantes nao se sintam
prejudicados. O recorte envie para todas as redes sociais").

Regra da serie (vale para todo episodio):
  - site primeiro: episodio completo so para assinantes + os recortes no canal de videos (feito por SQL, fora deste script);
  - Escola AI: o MESMO episodio completo 10 dias depois (sobe agora como privado com publishAt; monetizacao e mid-rolls
    2:38 e 5:31 se conferem no Studio antes da estreia, a API nao tem esse campo);
  - recortes 9:16: 1 por dia em todas as redes (Short na Escola AI, Instagram, Paginas do Facebook, Threads, LinkedIn, TikTok pela fila do Buffer,
    Telegram e app), sempre levando ao episodio no site e ao app.

Uso: python livroaberto/publicar.py --modo episodio      (sobe o completo agendado na Escola AI)
     python livroaberto/publicar.py --modo corte --n 1   (publica o recorte n)
     --so pt_youtube,pt_instagram,...  refaz so os passos listados (nunca repetir o que ja saiu).
"""
import argparse, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import redes  # noqa: E402
import robo   # noqa: E402

DIA = "2026-12-27"
TEMPORADA, EP = 1, 1
TEMA = "livroaberto"
SITE = "https://www.redeglobaldecomunicacao.com.br"
EP_URL = SITE + "/video/livro-aberto-t1-ep1-a-vaga-que-nunca-foi-aberta"
PLAY = "https://play.google.com/store/apps/details?id=br.com.redeglobal.app"
ESCOLA = "@escolaredeglobalai"
ESTREIA_ESCOLA = "2027-01-06T22:00:00Z"   # 19h de Brasilia, 10 dias depois da estreia no site (27/12)
BUCKET = "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/robo-motion/2026-12-27/livroaberto/"
TAGS = ["Livro Aberto", "Rede Global", "inteligência artificial", "primeiro emprego", "IA e emprego", "mercado de trabalho",
        "jovens", "FGV Ibre", "Pnad", "vaga de emprego", "estágio", "carreira"]
HS = "#LivroAberto #InteligenciaArtificial #PrimeiroEmprego #RedeGlobal"

CORTES = {
    1: {"titulo": "A IA não demite: ela fecha a porta de entrada",
        "resumo": "A vaga que desaparece não é a do profissional com dez anos de casa. É a de quem ainda nem entrou: o estágio "
                  "que não foi aberto, o júnior que a empresa decidiu não contratar. Não é um robô na sua cadeira. É uma "
                  "cadeira que nunca chegou a existir.", "dur": 63},
    2: {"titulo": "Como uma empresa corta custo com IA sem demitir ninguém",
        "resumo": "Um escritório com cinco assistentes. Todo ano um sai e alguém recém-formado entra no lugar, aprendendo o "
                  "ofício no trabalho repetitivo. Agora uma ferramenta faz esse trabalho. E quando o próximo assistente sair, "
                  "o dono vai fazer uma conta.", "dur": 45},
    3: {"titulo": "O dado brasileiro que a manchete sobre IA não te mostrou",
        "resumo": "FGV Ibre, Pnad Contínua 2022-2025: jovens de 18 a 29 anos nas ocupações mais expostas à IA têm cerca de 5% "
                  "menos chance de estar empregados e renda cerca de 7% menor. A conta da eficiência não é paga por quem já "
                  "está dentro. É paga por quem está na fila.", "dur": 66},
    4: {"titulo": "Por que a vaga que a IA fechou nunca vira notícia",
        "resumo": "Demissão em massa tem número, foto e entrevista com o sindicato. A vaga que não foi aberta não tem rosto, "
                  "não tem data, não tem culpado. E o efeito da IA sobre o emprego não se mede pelo que foi cortado: mede-se "
                  "pelo que deixou de ser criado.", "dur": 50},
}

EP_TITULO = "A IA não demite: ela fecha a porta de entrada | Livro Aberto EP. 1"
EP_DESC = """A demissão por inteligência artificial quase nunca vira manchete. O que acontece é mais silencioso: a vaga de entrada simplesmente não é reposta. Neste primeiro episódio de "Livro Aberto", a série em que a Rede Global transforma um livro inteiro em 10 episódios, abrimos "O Primeiro Emprego na Era da IA" e mostramos o que os dados brasileiros (FGV Ibre, Pnad 2022-2025) revelam sobre os jovens de 18 a 29 anos, e o que a manchete não te contou.

📲 Siga a Rede Global pelo app e receba cada episódio primeiro:
• Instalar pelo site: {app}
• Google Play: {play}
📘 Livro completo grátis (cadastro): {livros}

Capítulos
0:00 Abertura
0:30 A demissão que nunca vira manchete
1:37 Como cortar custo sem demitir ninguém
2:38 Intervalo
3:31 O que o dado brasileiro mostra
5:31 Intervalo
5:47 Por que isso é invisível
7:59 No próximo episódio

Fontes: FGV Ibre (Pnad Contínua/IBGE, 2022-2025); Stanford Digital Economy Lab, "Canaries in the Coal Mine". Cenas marcadas como "Ilustração" não são dados.

#LivroAberto #InteligenciaArtificial #PrimeiroEmprego"""


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def u(base, rede, extra=""):
    return redes.utm(base, rede, TEMA, DIA, extra)


def baixar(nome, pasta):
    p = pasta / nome
    if not p.exists():
        urllib.request.urlretrieve(BUCKET + nome, p)
    return p


def episodio(pasta, so):
    """Episodio completo na Escola AI, privado e agendado para 06/01 (a regra dos 10 dias)."""
    partes = [baixar(f"ep1_pt_1080_p{i}.mp4", pasta) for i in range(1, 9) if _existe(f"ep1_pt_1080_p{i}.mp4")]
    mp4 = pasta / "ep1_pt_1080.mp4"
    with open(mp4, "wb") as out:
        for p in partes:
            out.write(p.read_bytes())
    capa = baixar("ep1_capa_1280.jpg", pasta)
    log("episodio", mp4.stat().st_size // 1048576, "MB em", len(partes), "partes")
    desc = EP_DESC.format(app=u(SITE + "/app", "youtube", "escolaai_ep"), play=PLAY,
                          livros=u(SITE + "/livros", "youtube", "escolaai_ep"))
    yt = robo.youtube(ESCOLA)
    vid = robo.subir(yt, mp4, EP_TITULO, desc, TAGS, ESTREIA_ESCOLA, capa, None, "pt-BR")
    return {"video": f"https://youtu.be/{vid}", "video_id": vid, "publica_em": ESTREIA_ESCOLA,
            "falta": "Studio: monetizacao Ativada + mid-rolls 2:38 e 5:31"}


def _existe(nome):
    try:
        urllib.request.urlopen(urllib.request.Request(BUCKET + nome, method="HEAD"), timeout=30)
        return True
    except Exception:
        return False


def episodio_no_site():
    """REGRA 28 (Edson 27/12): nenhum recorte sai em rede nenhuma antes do episodio completo estar no site.
    O site responde 404 ("Conteudo nao encontrado") para video que nao existe ou esta inativo."""
    try:
        req = urllib.request.Request(EP_URL, headers={"User-Agent": "RG-livro-aberto/1"})
        with urllib.request.urlopen(req, timeout=30) as r:
            html = r.read(20000).decode("utf-8", "ignore")
        return r.status == 200 and "Conteúdo não encontrado" not in html
    except Exception as e:
        log("episodio no site: falhou a checagem:", e)
        return False


def tiktok(n, url, tx):
    """Fila do TikTok (Buffer). Quem posta e a Edge tiktok-buffer, no ritmo dela (teto 3/dia, janelas 11h/15h/21h BRT,
    faixa 18h-20h livre para o Edson, isAiGenerated true). A Edge livro-aberto-tiktok confere de novo a regra 28."""
    base = robo.EDGE.rsplit("/", 1)[0] + "/livro-aberto-tiktok"
    corpo = {"temporada": TEMPORADA, "ep": EP, "n": n, "ep_url": EP_URL, "video_url": url, "texto": tx["tiktok"]}
    req = urllib.request.Request(base, data=json.dumps(corpo).encode(), headers={
        "Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode("utf-8", "ignore")[:300])
    if not j.get("ok"):
        raise RuntimeError(j.get("erro"))
    return {"fila": j.get("log_id"), "ja_estava": j.get("ja_estava"), "quando": j.get("aviso")}


def textos(n):
    c = CORTES[n]
    tit, res = c["titulo"], c["resumo"]
    chamada = "Episódio completo (8 min) no site da Rede Global, para assinantes:"
    app_txt = "📲 Siga pelo app: Google Play"
    return {
        "titulo": f"{tit} | Livro Aberto EP. 1",
        "resumo": res,
        "yt_desc": lambda ex: (f"{res}\n\n{chamada} {u(EP_URL, 'youtube', ex)}\n\n{app_txt} {PLAY}\n"
                               f"Ou instale pelo site: {u(SITE + '/app', 'youtube', ex)}\n\n{HS}"),
        "reel": f"{tit}\n\n{res}\n\n{chamada} link no perfil.\n📲 Siga pelo app da Rede Global (Google Play).\n\n{HS}",
        "facebook": lambda i: (f"{tit}\n\n{res}\n\n{chamada} {u(EP_URL, 'facebook', f'pagina{i + 1}')}\n\n"
                               f"{app_txt} {PLAY}\n\n{HS}"),
        "threads": f"{tit}. {res[:250]}\n\nEpisódio completo: {u(EP_URL, 'threads')}"[:500],
        "linkedin": (f"{tit}\n\n{res}\n\nLivro Aberto é a série em que a Rede Global transforma um livro inteiro em 10 "
                     f"episódios. {chamada} {u(EP_URL, 'linkedin')}\n\n{app_txt} {PLAY}\n\n{HS}"),
        "telegram": (f"<b>{redes._esc(tit)}</b>\n\n{redes._esc(res)}\n\n"
                     f"🎬 <a href=\"{redes._esc(u(EP_URL, 'telegram'))}\">Episódio completo no site (assinantes)</a>\n"
                     f"📲 <a href=\"{redes._esc(PLAY)}\">Siga pelo app (Google Play)</a>"),
        "app": f"🎬 {tit}\n\n{res}\n\n{chamada} {u(EP_URL, 'app')}",
        "tiktok": (f"{tit}\n\nLivro Aberto, EP. {EP}, recorte {n}/{len(CORTES)}. {res}\n\n{chamada}\n"
                   f"{EP_URL.split('://', 1)[1].replace('www.', '')}\n\n📲 Siga pelo app da Rede Global: Google Play "
                   f"{PLAY.split('://', 1)[1]} ou pelo site. Link no perfil.\n\n"
                   "#livroaberto #inteligenciaartificial #primeiroemprego #mercadodetrabalho #oquenaotecontaram")[:2100],
    }


def corte(n, pasta, quer, res):
    tx = textos(n)
    nome = f"corte{n}_9x16_leve"
    loc = {"9x16": baixar(nome + ".mp4", pasta), "capa_9x16": baixar(f"corte{n}_capa_9x16.jpg", pasta)}
    urls = {"9x16": BUCKET + nome + ".mp4", "9x16_leve": BUCKET + nome + ".mp4",
            "capa_9x16": BUCKET + f"corte{n}_capa_9x16.jpg", "capa_16x9": BUCKET + "ep1_capa_1280.jpg"}

    def passo(nome_p, fn):
        if not quer(nome_p):
            return
        try:
            res[nome_p] = {"ok": True, **(fn() or {})}
            log(nome_p, "ok", json.dumps(res[nome_p], ensure_ascii=False)[:300])
        except Exception as e:
            res[nome_p] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
            log(nome_p, "FALHOU", res[nome_p]["erro"])

    def short():
        yt = robo.youtube(ESCOLA)
        s = robo.subir(yt, loc["9x16"], tx["titulo"][:88] + " #shorts", tx["yt_desc"](f"escolaai_corte{n}") + " #shorts",
                       TAGS, None, None, None, "pt-BR")
        return {"short": f"https://youtube.com/shorts/{s}", "short_id": s}
    passo("pt_youtube", short)
    dest = {x["destino"]: x for x in robo.edge("destinos", dia=DIA)["destinos"]}
    cfg = lambda k: (dest.get(k) or {}).get("config") or {}
    passo("pt_telegram", lambda: robo.edge("telegram", para="canal", video_url=urls["9x16"], capa_url=urls["capa_16x9"],
                                           texto=tx["telegram"], silencioso=True))
    passo("pt_app", lambda: redes.app(cfg("app"), urls, tx, False))
    passo("pt_instagram", lambda: redes.instagram(cfg("instagram"), urls, tx))
    passo("pt_threads", lambda: redes.threads(robo.edge, urls, tx))
    passo("pt_facebook", lambda: redes.facebook({}, urls, tx))
    passo("pt_linkedin", lambda: redes.linkedin(robo.edge, {"16x9": loc["9x16"]}, tx, SITE))
    passo("pt_tiktok", lambda: tiktok(n, urls["9x16"], tx))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modo", choices=["episodio", "corte"], required=True)
    ap.add_argument("--n", type=int, default=0)
    ap.add_argument("--so", default="")
    a = ap.parse_args()
    so = {x.strip() for x in a.so.split(",") if x.strip()}
    quer = lambda k: not so or k in so
    pasta = Path("entrada"); pasta.mkdir(exist_ok=True)
    res = {}
    if a.modo == "episodio":
        try:
            res["escola_episodio"] = {"ok": True, **episodio(pasta, so)}
        except Exception as e:
            res["escola_episodio"] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
        titulo = "Livro Aberto EP.1: episódio completo agendado na Escola AI (06/01 19h)"
    else:
        n = a.n
        if n not in CORTES:
            sys.exit(f"corte invalido: {n}")
        if not episodio_no_site():
            msg = (f"Livro Aberto EP.{EP}: recorte {n} SEGURADO. O episódio completo não está no ar no site ({EP_URL}). "
                   "Regra 28: o recorte só sai depois do completo publicado na Rede Global.")
            log(msg)
            try:
                robo.edge("avisar", titulo=f"Livro Aberto: recorte {n} segurado (regra 28)", texto=msg, urgente=True)
            except Exception as e:
                log("aviso falhou:", e)
            sys.exit(1)
        corte(n, pasta, quer, res)
        titulo = f"Livro Aberto EP.1: recorte {n}/4 publicado nas redes"
    Path("livroaberto.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    linhas = [f"{k}: " + ("ok " if v.get("ok") else "FALHOU ") +
              json.dumps({kk: vv for kk, vv in v.items() if kk != "ok"}, ensure_ascii=False)[:220] for k, v in res.items()]
    try:
        robo.edge("avisar", titulo=titulo, texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if not any(v.get("ok") for v in res.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
