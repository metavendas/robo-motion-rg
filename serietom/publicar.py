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

24/12/2026 (Edson: "por que ja nao deixa pronto um roteiro onde publicar todos os dias em todos os canais... cada dia as
coisas funcionam de uma forma"):
  ROTEIRO   os canais saem da tabela publicacao_roteiro (Edge robo-publicacao), nao de memoria. Canal 'auto' e ativo = publica.
  RESULTADO cada canal grava ok/falhou/pulado + link em publicacao_resultado (peca = ep03, ep03_en, ep03_es).
  SEM DUPLICAR canal que ja esta 'ok' no banco para a peca nunca e refeito, nem num Run workflow manual.
  CONFERENCIA no fim compara o que saiu com o roteiro, refaz UMA vez so o canal que falhou e manda ao Edson 1 mensagem curta.
  EN/ES     epNN_en.json / epNN_es.json ("idioma": "en"|"es"): YouTube do idioma (CANAL_EN/CANAL_ES) no horario nobre,
            Short +40 min, Reel na Pagina do idioma (robo.facebook_versao) e aba Videos /en ou /es (robo-motion-i18n).
            Canais EN/ES que ainda nao existem ficam 'falta_criar' no roteiro e nao sao tentados.
"""
import argparse, hashlib, json, os, re, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import capa  # noqa: E402
import redes  # noqa: E402
import robo  # noqa: E402

SITE = "https://www.redeglobaldecomunicacao.com.br"
JANELA_BRT = ((18, 45), (20, 15))  # sem IG/FB/Threads aqui
EDGE_PUB = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-publicacao"
RUN = f"github {os.environ.get('GITHUB_RUN_ID', 'local')}"


def edge_pub(acao, **corpo):
    """Roteiro e resultado no banco. Falha aqui nunca derruba a publicacao (cai no modo antigo: todos os canais)."""
    req = urllib.request.Request(EDGE_PUB, data=json.dumps({"acao": acao, **corpo}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.load(r)
    if j.get("ok") is False:
        raise RuntimeError(j.get("erro"))
    return j


def link_de(v):
    if not isinstance(v, dict):
        return None
    pg = ", ".join(f"{p.get('pagina')} {p.get('video_id')}" for p in v.get("paginas", []) or [])
    return v.get("link") or v.get("video") or v.get("slug") or v.get("post") or v.get("id") or v.get("message_id") or pg or None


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
        loc[re.search(r"((?:master|capa)_.+)\.", nome).group(1)] = p  # master_longo_16x9, capa_16x9 (ep03_ ou ep03_en_)
    log("masters conferidos por md5:", ", ".join(loc))
    return loc


def ffmpeg(orig, dest, esc, crf, extra, ab):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig)] + (["-vf", f"scale={esc}"] if esc else []) +
                   ["-c:v", "libx264", "-preset", "medium", "-crf", crf] + extra +
                   ["-c:a", "aac", "-b:a", ab, "-movflags", "+faststart", str(dest)], check=True)


ROTULO = {"pt": "O que não te contaram", "en": "What they didn't tell you", "es": "Lo que no te contaron"}


CRED_FOTO = {"pt": "Foto da capa: {autor} / {origem}, {licenca}.", "en": "Cover photo: {autor} / {origem}, {licenca}.",
             "es": "Foto de portada: {autor} / {origem}, {licenca}."}


def foto_capa(ep, pasta):
    """25/12/2026: foto real do assunto no fundo da capa. O json do episodio traz
    "capa_foto": {"url": <imagem 1280 px>, "autor": ..., "licenca": "CC BY 2.0", "origem": "Wikimedia Commons", "foco": [x, y]}
    (foto livre, escolhida para o assunto, sem marca de terceiros nem pessoa reconhecivel). Regra 17: a mesma foto nao pode
    estar em outro episodio (outro numero); a versao EN/ES do mesmo episodio repete a foto. Qualquer falha = None e a capa
    sai sem foto, sem atrasar a publicacao. O credito vai para a linha da fonte (todas as descricoes) quando ha autor."""
    cf = ep.get("capa_foto") or {}
    if not cf.get("url"):
        return None, (0.5, 0.5)
    try:
        for outro in Path(__file__).parent.glob("ep*.json"):
            o = json.loads(outro.read_text(encoding="utf-8"))
            if o.get("ep") != ep["ep"] and (o.get("capa_foto") or {}).get("url") == cf["url"]:
                log("foto da capa REPETIDA em", outro.name, "- capa sai sem foto")
                return None, (0.5, 0.5)
        arq = pasta / "foto_capa.jpg"
        req = urllib.request.Request(cf["url"], headers={"User-Agent": "RedeGlobalRoboMotion/1.0 (capa de video)"})
        with urllib.request.urlopen(req, timeout=60) as r:
            arq.write_bytes(r.read())
        ok, mot = capa.foto_ok(arq)
        if not ok:
            log("foto da capa nao serve:", mot, "- capa sai sem foto")
            return None, (0.5, 0.5)
        if cf.get("autor"):
            cred = CRED_FOTO.get(ep.get("idioma", "pt"), CRED_FOTO["pt"]).format(
                autor=cf["autor"], origem=cf.get("origem", "Wikimedia Commons"), licenca=cf.get("licenca", ""))
            if cred not in ep["fonte"]:
                ep["fonte"] = f"{ep['fonte']}\n{cred}"
        return arq, tuple(cf.get("foco") or (0.5, 0.5))
    except Exception as e:
        log("foto da capa falhou (segue sem foto):", str(e)[:150])
        return None, (0.5, 0.5)


def capas(ep, m, pasta):
    """25/12/2026 (Edson: "todo motion deve sair com capa correta e adequada e profissional"): capa PROPRIA 9:16 e 16:9.
    Texto: ep["capa"] = {antes, numero, depois, pergunta} quando o json traz; senao sai do titulo_curto.
    Fundo: quadro da cena principal do video (35% do longo), escurecido. A TRAVA reprova capa vazia/escura/sem texto
    grande/igual ao 1o quadro e PARA a publicacao antes de qualquer canal."""
    lg = ep.get("idioma", "pt")
    if ep.get("capa_pronta") and "capa_9x16" in m and "capa_16x9" in m:
        # 25/12/2026 (motion "Rede Global no Mundo", fora da serie): capas feitas na producao, sem "EP. N", vem do bucket
        # pelo md5. Passam pela MESMA trava; o 9:16 ja abre o video, por isso a comparacao com o quadro 0 so vale no 16:9.
        for fmt, q0 in (("9x16", None), ("16x9", m["master_longo_16x9"])):
            log(f"capa pronta {fmt} aprovada na trava:", capa.exigir(m[f"capa_{fmt}"], fmt, quadro0=q0))
        return {"9x16": m["capa_9x16"], "16x9": m["capa_16x9"]}
    t = ep.get("capa") or capa.partes_do_titulo(ep["titulo_curto"])
    num = int(re.sub(r"\D", "", ep["ep"]) or 0)
    rot = f"{ROTULO.get(lg, ROTULO['pt'])} · EP. {num}"
    saida = {}
    foto, foco = foto_capa(ep, pasta)
    for fmt, master in (("9x16", m["master_longo_9x16"]), ("16x9", m["master_longo_16x9"])):
        fundo = pasta / f"fundo_{fmt}.jpg"
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(master)],
                                   capture_output=True, text=True, check=True).stdout.strip() or 60)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{dur * 0.35:.2f}", "-i", str(master), "-frames:v", "1",
                        str(fundo)], check=True)
        args = (rot, t.get("antes", ""), t.get("numero", ""), t.get("depois", ""), t.get("pergunta", ""))
        if foto:  # com foto primeiro; se a trava reprovar (ou der erro), a capa de sempre (quadro do video)
            try:
                saida[fmt] = capa.gerar(pasta / f"capa_{fmt}.jpg", fmt, None, *args, foto=foto, foco=foco)
                ok, motivos, _ = capa.conferir(saida[fmt], fmt, quadro0=master)
            except Exception as e:
                ok, motivos = False, [f"erro: {str(e)[:100]}"]
            log(f"capa {fmt} com foto", "aprovada" if ok else "reprovada: " + "; ".join(motivos))
            if ok:
                continue
        saida[fmt] = capa.gerar(pasta / f"capa_{fmt}.jpg", fmt, fundo, *args)
        med = capa.exigir(saida[fmt], fmt, quadro0=master)  # levanta erro = nada publica
        log(f"capa {fmt} aprovada na trava:", med)
    return saida


def arquivos(ep, m, pasta):
    """Versoes do robo (redes ~4,5 Mbps, sob o limite de 50 MB; leves 720p) no bucket, com nome do episodio."""
    cp = capas(ep, m, pasta)
    # 25/12/2026: os 9:16 abrem com a capa nos 2 primeiros quadros (TikTok/Buffer, Facebook e players que usam o quadro 0)
    for k in ("master_corte_9x16", "master_longo_9x16"):
        novo = pasta / f"{k}_com_capa.mp4"
        capa.capa_no_inicio(m[k], cp["9x16"], novo, crf="18", maxrate=None)
        m[k] = novo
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
    loc["capa_site"] = cp["16x9"]  # 1280x720, a mesma capa vai ao YouTube, site e Telegram
    loc["capa_9x16"] = cp["9x16"]  # cover_url do Reel do Instagram
    for nome, arq in loc.items():
        ext = arq.suffix[1:]
        r = robo.edge("upload_url", caminho=f"{ep['dia']}/serietom/{ep['peca']}_{nome}.{ext}")
        req = urllib.request.Request(r["upload"], data=arq.read_bytes(), method="PUT",
                                     headers={"Content-Type": "image/jpeg" if ext == "jpg" else "video/mp4", "x-upsert": "true"})
        with urllib.request.urlopen(req, timeout=600) as x:
            x.read()
        urls[nome] = r["publico"]
        log("bucket:", nome, arq.stat().st_size // 1024, "KB")
    return loc, urls


def textos(ep):
    dia, tema = ep["dia"], ep["tema"]
    mat = ep.get("materia_url") or f"{SITE}/jornal/{ep['artigo_slug']}"  # peca fora da serie aponta para a pagina dela
    rotulo = ep.get("rotulo", "O que não te contaram")
    u = lambda rede, extra="": redes.utm(mat, rede, tema, dia, f"{ep['ep']}_{extra}" if extra else ep["ep"])
    g, c, f, hs = ep["gancho"], ep["corpo"], ep["fonte"], ep["hashtags"]
    tit, tc = ep["titulo"], ep["titulo_curto"]
    return {
        "yt_desc": f"📰 Matéria completa, com as fontes: {u('youtube', 'video')}\n\n{g}\n{c}\n\n{f}\n\n{hs}",
        "yt_short": f"📰 Matéria completa: {u('youtube', 'short')}\n\n{g}\n{c}\n\n{f}\n\n{hs} #shorts",
        "reel": f"{g}\n{c}\n\nMatéria completa, com as fontes, no Jornal Rede Global: link na bio.\n{f}\n\n{hs}",
        "facebook": lambda i: (f"{[g, rotulo + ': ' + tc][i % 2]}\n\n"
                               f"{c if i % 2 == 0 else g + chr(10) + c}\n\n📰 Matéria completa: {u('facebook', f'pagina{i + 1}')}\n{f}\n\n{hs}"),
        "threads": f"{g}\n\n{ep.get('threads_extra', '')}\n\n📰 {u('threads')}".replace("\n\n\n\n", "\n\n")[:500],
        "titulo": tit,  # redes.linkedin usa txt["titulo"] como titulo do video (KeyError no EP. 3, 24/12)
        "linkedin": f"{tit}\n\n{g}\n{c}\n\n📰 Matéria completa: {u('linkedin')}\n{f}\n\n{hs}",
        "telegram": (f"<b>{redes._esc(tit)}</b>\n\n{redes._esc(g)}\n{redes._esc(c)}\n\n"
                     f"📰 <a href=\"{redes._esc(u('telegram'))}\">Matéria completa, com as fontes</a>"),
        "app": f"🎬 {tc}\n\n{g}\n{c}\n\n📰 Matéria completa: {u('app')}",
        "site_desc": f"{g}\n{c}\n\n📰 Matéria completa: {u('site')}\n{f}",
        "pacote": (f"PACOTE DO {ep['ep'].upper()} (TikTok e Kwai). Vídeo acima = versão longa 9:16 ({ep['duracao_longo']} s; "
                   f"passa de 1 min, conta para o programa de recompensas do TikTok). Qualidade máxima no seu PC: "
                   f"Downloads\\Motion Canais RG\\{ep.get('pasta_pc') or 'O que nao te contaram' + chr(92) + ep['ep'].upper()}\n\n"
                   f"— TIKTOK —\n{tc} {g} {hs} #fyp #noticias\nLink da bio: {u('tiktok', 'bio')}\n\n"
                   f"— KWAI —\n{tc}\n{g}\n{hs} #kwai\n\n"
                   f"— FACEBOOK, SEU PERFIL —\n{g}\n{c}\n1º comentário: {u('facebook', 'fb_perfil')}"),
    }


TX_LG = {
    "en": {"materia": "Full story, with sources:", "sintetica": "Narrated with a synthetic voice. Script checked against the published article.",
           "tag": "#Brazil #RedeGlobal"},
    "es": {"materia": "Nota completa, con las fuentes:", "sintetica": "Narrado con voz sintética. Guion verificado con la nota publicada.",
           "tag": "#Brasil #RedeGlobal"},
}


def textos_lg(ep, lg):
    """Textos da versao EN/ES. Gancho, corpo, fonte, titulos e hashtags ja vem traduzidos no json do episodio."""
    dia, tema, f = ep["dia"], ep["tema"], TX_LG[lg]
    mat = ep.get("materia_url") or f"{SITE}/{lg}"
    u = lambda rede, extra: redes.utm(mat, rede, tema, dia, f"{ep['peca']}_{extra}")
    g, c, fo, hs = ep["gancho"], ep["corpo"], ep["fonte"], ep["hashtags"]
    base = f"{g}\n{c}\n\n{fo}\n{f['sintetica']}\n\n{hs} {f['tag']}"
    tg = robo.TG_CONVITE[lg]  # 25/12/2026: convite do Telegram do idioma logo depois do link da materia
    return {"yt_desc": f"📰 {f['materia']} {u('youtube', 'video')}\n{tg}\n\n{base}",
            "yt_short": f"📰 {f['materia']} {u('youtube', 'short')}\n{tg}\n\n{base} #shorts",
            "facebook": f"{ep['titulo']}\n\n{g}\n{c}\n\n📰 {f['materia']} {u('facebook', f'pagina_{lg}')}\n{fo}\n\n{hs} {f['tag']}",
            "site_desc": f"{g}\n{c}\n\n{fo}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("episodio")
    ap.add_argument("--so", default="", help="youtube,short,site,telegram,app,instagram,threads,linkedin,facebook,pacote")
    a = ap.parse_args()
    ep = json.loads(Path(a.episodio).read_text(encoding="utf-8"))
    lg = ep.get("idioma", "pt")
    ep["peca"] = ep["ep"] if lg == "pt" else f"{ep['ep']}_{lg}"
    so = {x.strip() for x in a.so.split(",") if x.strip()}

    # ROTEIRO do banco: o que e automatico e ativo neste idioma. Sem banco = modo antigo (todos os canais do codigo).
    try:
        rot = edge_pub("roteiro", idioma=lg, tipo="serie")["roteiro"]
        auto = {r["canal"] for r in rot if r["modo"] == "auto"}
        feitos = {x["roteiro_id"] for x in edge_pub("feitos", peca=ep["peca"])["feitos"]}
        log("roteiro", lg, "automaticos:", ", ".join(sorted(auto)), "| ja feitos:", ", ".join(sorted(feitos)) or "nenhum")
    except Exception as e:
        log("roteiro indisponivel, sigo com todos os canais do codigo:", e)
        rot, auto, feitos = None, None, set()

    def quer(n):
        if so and n not in so:
            return False
        if auto is not None and n not in auto and n != "pasta":
            return False
        return f"{lg}_{n}" not in feitos  # SEM DUPLICAR: o que ja saiu ok nunca e refeito

    pasta = Path("saida_" + ep["peca"]); pasta.mkdir(exist_ok=True)
    m = baixar(ep, pasta)
    loc, urls = arquivos(ep, m, pasta)
    res = {"arquivos": urls}
    cort = {"9x16": urls["corte_9x16"], "9x16_leve": urls["corte_9x16_leve"], "capa_9x16": urls["capa_9x16"]}
    longo = {"9x16": urls["longo_9x16"], "9x16_leve": urls["longo_9x16_leve"], "capa_9x16": urls["capa_9x16"]}

    def gravar(nome, v):
        if rot is None or not isinstance(v, dict):
            return
        st = "pulado" if "pulado" in v else ("ok" if v.get("ok") else "falhou")
        try:
            edge_pub("registrar", peca=ep["peca"], dia=ep["dia"], run=RUN,
                     itens=[{"roteiro_id": f"{lg}_{nome}", "status": st, "link": link_de(v), "erro": v.get("erro") or v.get("pulado")}])
        except Exception as e:
            log("registro no banco falhou:", nome, e)

    if lg == "pt":
        tx = textos(ep)
        d = robo.edge("destinos", dia=ep["dia"])
        dest = {x["destino"]: x for x in d["destinos"]}
        com_som = int(d.get("publicados_hoje") or 9) < 2  # som/push so nos 2 primeiros motions do dia (regra do robo)
    else:
        tx, dest, com_som = textos_lg(ep, lg), {}, False

    def passo(nome, fn, forcar=False):
        if not forcar and not quer(nome):
            return
        info = dest.get(nome) or {}
        if nome in dest and (not info.get("ativo") or info.get("pausado")):
            res[nome] = {"pulado": "desligado ou pausado no banco"}
        else:
            try:
                res[nome] = {"ok": True, **(fn((info.get("config") or {})) or {})}
                log(nome, "ok", json.dumps(res[nome], ensure_ascii=False)[:300])
            except Exception as e:
                res[nome] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
                log(nome, "FALHOU", res[nome]["erro"])
        gravar(nome, res[nome])

    estado = {"yt_id": None, "quando": None}

    def yt_longo(c):
        h = ep["canal_youtube"] if lg == "pt" else (os.environ.get(f"CANAL_{lg.upper()}") or ep.get("canal_youtube") or "").strip().lower()
        if not h:
            raise RuntimeError(f"CANAL_{lg.upper()} vazio")
        yt = robo.youtube(h)
        quando = None if lg == "pt" else robo.hora_nobre(lg, datetime.now(timezone.utc))
        iso = (lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")) if quando else (lambda t: None)
        lingua = "pt-BR" if lg == "pt" else robo.VERSAO_TXT[lg]["lingua"]
        v = robo.subir(yt, m["master_longo_16x9"], ep["titulo"], tx["yt_desc"], ep["tags_yt"], iso(quando) if quando else None,
                       loc["capa_site"], None, lingua)
        estado.update(yt_id=v, quando=quando, yt=yt, iso=iso, lingua=lingua, canal=h)
        return {"canal": h, "video": f"https://youtu.be/{v}", "video_id": v, "publica_em": iso(quando) if quando else "agora"}

    def yt_short(c):
        if not estado.get("yt"):
            raise RuntimeError("o longo nao subiu nesta rodada; Short espera o longo")
        q = estado["quando"] + timedelta(minutes=40) if estado["quando"] else None
        s = robo.subir(estado["yt"], m["master_corte_9x16"], ep["titulo_curto"][:88] + " #shorts", tx["yt_short"], ep["tags_yt"],
                       estado["iso"](q) if q else None, None, None, estado["lingua"])
        return {"canal": estado["canal"], "link": f"https://youtube.com/shorts/{s}", "short_id": s}

    passo("youtube", yt_longo)
    if quer("short") and not estado.get("yt") and f"{lg}_youtube" in feitos:
        log("short: o longo saiu numa rodada anterior; Short fica para refazer manual (precisa do canal aberto)")
    passo("short", yt_short)

    if lg == "pt":
        passo("site", lambda c: robo.edge("site", tema=ep["tema"], titulo=ep["titulo"], descricao=tx["site_desc"], youtube_id=estado["yt_id"],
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
        if (not so or "pacote" in so) and "pt_pacote" not in feitos:
            passo("pacote", lambda c: robo.edge("telegram", para="edson", video_url=longo["9x16_leve"], silencioso=True,
                                                texto=f"📦 {ep['ep'].upper()} {ep.get('rotulo', 'O que não te contaram')}: pacote TikTok, Kwai e seu perfil do Facebook",
                                                texto_extra=tx["pacote"]), forcar=True)  # manual no roteiro: o robo entrega, o Edson posta
    else:
        quando = estado["quando"] or robo.hora_nobre(lg, datetime.now(timezone.utc))
        passo("facebook", lambda c: robo.facebook_versao(lg, cort["9x16"], tx["facebook"], quando))
        passo("site", lambda c: {"id": robo.edge_i18n(
            "site", idioma=lg, artigo_id=ep.get("artigo_id"), titulo=ep["titulo"], descricao=tx["site_desc"], youtube_id=estado["yt_id"],
            video_mp4_url=urls["longo_16x9_leve"], thumbnail_url=urls["capa_site"], duracao=ep["duracao_longo"], short=False,
            publicado_em=quando.strftime("%Y-%m-%dT%H:%M:%SZ"), pt_youtube_id=ep.get("pt_youtube_id")).get("id")})

    # CONFERENCIA: compara com o roteiro e refaz UMA vez so o que falhou (nunca o que ja saiu)
    refeitos = []
    if rot is not None:
        try:
            pend = edge_pub("conferir", peca=ep["peca"], idioma=lg, tipo="serie")["pendentes"]
            alvo = [p["canal"] for p in pend if p["status"] == "falhou" and (not so or p["canal"] in so) and p["canal"] != "short"]
            if alvo:
                log("conferencia: refazendo uma vez", alvo, "em 90 s")
                time.sleep(90)
                refeitos.extend(alvo)
                if lg == "pt":
                    mapa = {"site": lambda: passo("site", lambda c: robo.edge("site", tema=ep["tema"], titulo=ep["titulo"], descricao=tx["site_desc"],
                                                                              youtube_id=estado["yt_id"], video_url=urls["longo_16x9_leve"],
                                                                              capa_url=urls["capa_site"], duracao=ep["duracao_longo"], tags=ep["tags_site"])),
                            "telegram": lambda: passo("telegram", lambda c: robo.edge("telegram", para="canal", video_url=cort["9x16_leve"],
                                                                                      capa_url=urls["capa_site"], texto=tx["telegram"], silencioso=True)),
                            "app": lambda: passo("app", lambda c: redes.app(c, cort, tx, False)),
                            "instagram": lambda: (esperar_janela(), passo("instagram", lambda c: redes.instagram(c, cort, tx))),
                            "threads": lambda: (esperar_janela(), passo("threads", lambda c: redes.threads(robo.edge, cort, tx))),
                            "linkedin": lambda: passo("linkedin", lambda c: redes.linkedin(robo.edge, {"16x9": loc["longo_16x9_redes"]}, tx, SITE)),
                            "facebook": lambda: (esperar_janela(), passo("facebook", lambda c: redes.facebook(c, longo, tx))),
                            "youtube": lambda: passo("youtube", yt_longo)}
                else:
                    q2 = estado["quando"] or robo.hora_nobre(lg, datetime.now(timezone.utc))
                    mapa = {"facebook": lambda: passo("facebook", lambda c: robo.facebook_versao(lg, cort["9x16"], tx["facebook"], q2)),
                            "youtube": lambda: passo("youtube", yt_longo)}
                for canal in alvo:
                    if canal in mapa:
                        mapa[canal]()
            pend = edge_pub("conferir", peca=ep["peca"], idioma=lg, tipo="serie")["pendentes"]
        except Exception as e:
            log("conferencia falhou:", e)
            pend = None
    else:
        pend = None

    Path(f"serietom_{ep['peca']}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    # MENSAGEM CURTA ao Edson: placar, o que foi refeito, o que ainda falta e o porque, e os links
    ok = [k for k, v in res.items() if k != "arquivos" and isinstance(v, dict) and v.get("ok")]
    linhas = [f"{ep['peca'].upper()} {lg.upper()}: {len(ok)} canais ok" + (f", refeito {', '.join(refeitos)}" if refeitos else "") + "."]
    if pend:
        linhas.append("Falta: " + "; ".join(f"{p['canal']} ({(p.get('erro') or p['status'])[:80]})" for p in pend))
    elif pend is not None:
        linhas.append("Conferido com o roteiro: tudo o que é automático saiu.")
    for k in ok:
        lk = link_de(res[k])
        if lk:
            linhas.append(f"{k}: {lk}")
    try:
        robo.edge("avisar", titulo=f"Motion {ep['peca'].upper()}: conferido com o roteiro", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print("\n".join(linhas))
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
