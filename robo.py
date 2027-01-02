"""Robo de motions diarios do YouTube da Rede Global (fase 1, 21/12/2026).

Grade de 2 em 2 horas (8h a 22h de Brasilia): cada rodada faz NO MAXIMO 1 motion, do primeiro tema
(Saude, Economia, Investimentos e Trabalho; Geopolitica a partir das 14h) que ja tem artigo do jornal
Rede Global publicado NAQUELE DIA e ainda nao virou video. Para esse artigo: escreve o roteiro
com checagem de fatos, grava a voz, monta o motion em 16:9 e 9:16, confere e publica:
  canal do tema  -> video 16:9 + Short 9:16
  canal principal (@redeglobaldecomunicacao) -> video 16:9 + Short 9:16
Regras do Edson: nunca repetir noticia nem video; sem noticia do dia nao publica; se a conferencia
falhar, o tema pausa sozinho e o sininho do admin acende. Monetizacao: padrao de upload do Studio.

Uso:
  python robo.py                       # dia de hoje (Brasilia), todos os temas, publica
  python robo.py --dia 2026-12-20 --tema saude --sem-publicar --saida piloto/
Segredos (variaveis de ambiente): ROBO_MOTION_KEY, e para publicar YT_CLIENT_SECRET e YT_TOKENS.
Outras redes (redes.py): META_TOKEN, THREADS_TOKEN, LINKEDIN_TOKEN, LINKEDIN_EXPIRA. Conferir sem publicar: --checar-redes
"""
import argparse, base64, json, os, re, shutil, subprocess, sys, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import redes
import rodizio  # 01/01/2027: rodizio de canais (cada rede e cada canal do YouTube so nos dias dele)
# 25/12/2026: canal do Telegram de cada idioma, logo depois do link da materia (o clique e contado em /tg/<lg>/?o=youtube)
TG_CONVITE = {"en": "📲 Telegram: https://www.redeglobaldecomunicacao.com.br/tg/en/?o=youtube",
              "es": "📲 Telegram: https://www.redeglobaldecomunicacao.com.br/tg/es/?o=youtube"}
import podcast_yt  # 25/12/2026: o Short do dia aponta para o episodio do podcast do mesmo dia (link na descricao)

AQUI = Path(__file__).resolve().parent
RENDER = AQUI / "render"
EDGE = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion"
PRINCIPAL = "@redeglobaldecomunicacao"
SITE = "redeglobaldecomunicacao.com.br"
# 22/12/2026: ponte com o Jornal e os Videos internacionais (/en e /es). Escreve so em videos_i18n.
EDGE_I18N = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion-i18n"
# 02/01/2027 (Edson: "inclua @redeglobaldecomunicacao na programacao diaria"): a pausa de 21/12 acabou. O principal recebe
# todo motion do dia (16:9 + Short), alem do canal do tema. Religar a pausa sem codigo: variavel PRINCIPAL_PAUSADO=sim.
PRINCIPAL_SHORT = (os.environ.get("PRINCIPAL_SHORT") or "nao").strip().lower() in ("sim", "true", "1")
PRINCIPAL_PAUSADO = (os.environ.get("PRINCIPAL_PAUSADO") or "nao").strip().lower() in ("sim", "true", "1")
# Fecho de todo motion (pedido do Edson 21/12): assinatura. Moedas em ASSINATURA_MOEDAS (padrao "reais";
# "reais ou dólar" so depois de confirmar o PayPal). A URL vai escrita por extenso para a voz ler certo.
def fala_cta():
    # 21/12/2026 (Edson aprovou): o fecho leva a oferta com o preco (ASSINATURA_PRECO_FALA); o site segue escrito por extenso
    return f"Assine nosso conteúdo por {redes.preco_fala()}: acesse rede global de comunicação ponto com ponto bê erre e clique em Assine Já."
# 02/01/2027 (Edson aprovou "convite para seguir pelo app no fim de cada video do canal principal", so videos novos;
# regra 26 do projeto: site + Google Play). Cena curta "app" depois do fecho (3 a 5 s) + linhas do app na descricao.
# Desligar sem codigo: variavel APP_CONVITE=nao no GitHub (os videos voltam a terminar no fecho de assinatura).
APP_CONVITE = (os.environ.get("APP_CONVITE") or "sim").strip().lower() not in ("nao", "não", "false", "0")
APP_GP = "https://play.google.com/store/apps/details?id=br.com.redeglobal.app"
APP_FALA = "Siga a Rede Global pelo app: no Google Play ou no site."  # ~4,2 s no Chirp 3 HD (medido 02/01)
def app_links(rede, tema, dia, extra):
    """Links do app com rastreio: pagina /app do site (c = origem, como no N10) e Google Play com referrer UTM."""
    c = re.sub(r"[^a-z0-9_-]+", "-", f"{rede}-{tema}-{extra}".lower())[:80]
    site = f"https://www.{SITE}/app/?instalar=1&c={c}"
    ref = urllib.parse.quote(f"utm_source={rede}&utm_medium=video&utm_campaign={tema}&utm_content={dia}_{extra}", safe="")
    return site, f"{APP_GP}&referrer={ref}"
APP_TXT = {"pt": "📲 Siga a Rede Global pelo app:", "en": "📲 Follow Rede Global on our app:", "es": "📲 Sigue a Rede Global en nuestra app:"}
APP_GP_TXT = {"pt": "Google Play:", "en": "Google Play:", "es": "Google Play:"}
APP_SITE_TXT = {"pt": "Pelo site:", "en": "On our website:", "es": "En el sitio:"}
def app_txt(rede, tema, dia, extra, lg="pt"):
    if not APP_CONVITE:
        return ""
    s, g = app_links(rede, tema, dia, extra)
    return f"{APP_TXT[lg]}\n{APP_GP_TXT[lg]} {g}\n{APP_SITE_TXT[lg]} {s}\n\n"
AVISOS = {
    "saude": "Conteúdo informativo. Não substitui a orientação de um médico ou nutricionista.",
    "economia": "Conteúdo informativo. Não é recomendação de investimento.",
    "trabalho": "Conteúdo informativo. Não é recomendação de investimento.",
    "geopolitica": "",
    "ia": "Conteúdo informativo, conferido com a matéria publicada.",
    "especialistas": "Conteúdo informativo, conferido com a matéria publicada.",
}
BPM = {"saude": 92, "economia": 100, "trabalho": 104, "geopolitica": 96, "ia": 98, "especialistas": 94}
# Mudanca 6 (21/12/2026): 4 moldes que se alternam, para os motions nao terem cara de fabrica.
# 0 Painel · 1 Manchete · 2 Ficha · 3 Linha do tempo. Cada molde muda composicao, corte, ritmo (folga apos a fala
# e andamento da trilha) e, por consequencia, a capa. Variavel MOLDES do GitHub restringe (ex.: "0,2").
MOLDE_NOME = ["Painel", "Manchete", "Ficha", "Linha do tempo"]
MOLDE_FOLGA = [0.35, 0.22, 0.5, 0.3]
MOLDE_BPM = [0, 6, -6, 3]


def molde_do_dia(dia, ordem):
    """Gira 1 molde por dia em cada canal; no mesmo dia, canais diferentes ficam com moldes diferentes."""
    ok = [int(x) for x in re.findall(r"[0-3]", os.environ.get("MOLDES") or "0,1,2,3")] or [0]
    n = datetime.strptime(dia, "%Y-%m-%d").toordinal() + int(ordem or 0)
    return ok[n % len(ok)]
CATEGORIA_YT = "25"  # Noticias e politica
# Mudanca 3 (estrategia dos 7 canais, aprovada 21/12/2026): cada motion vai SO para o canal do proprio tema
# (e para o principal quando ele for despausado). Esta lista e a trava: mesmo que alguem troque o canal_handle
# no banco, o robo recusa publicar um tema num canal que nao e dele. Geopolitica nunca entra na Escola AI nem na Saude.
CANAIS_DO_TEMA = {
    "saude": {"@sauderedeglobal"},
    "economia": {"@redeglobaleconomia"},
    "trabalho": {"@redeglobaltrabalho"},
    "geopolitica": {"@jornalredeglobaldecomunicacao"},
    # 22/12/2026 (Edson, "Ligar agora" + "inclua IA, tecnologia e Educação"): 1 motion/dia na Escola AI
    "ia": {"@escolaredeglobalai"},
    # 01/01/2027 (programacao nova aprovada): Especialistas AI volta, com ciencia, espaco, quantica, energia e ciberseguranca
    "especialistas": {"@especialistasai"},
}
NUNCA_GEO = {"@escolaredeglobalai", "@sauderedeglobal", "@especialistasai"}


def canais_permitidos(tema, handle_banco):
    """Canais em que este tema pode sair nesta rodada. Erro se o banco apontar para canal de outro tema."""
    h = (handle_banco or "").lower()
    if h not in CANAIS_DO_TEMA.get(tema, set()) or (tema_base(tema) == "geopolitica" and h in NUNCA_GEO):
        raise RuntimeError(f"trava de canal: tema {tema} nao pode sair em {handle_banco} (estrategia dos 7 canais)")
    return [h] if PRINCIPAL_PAUSADO else [h, PRINCIPAL]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def edge(acao, **corpo):
    req = urllib.request.Request(EDGE, data=json.dumps({"acao": acao, **corpo}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    for tent in range(3):
        try:
            with urllib.request.urlopen(req, timeout=400) as r:
                j = json.load(r)
            if j.get("ok") is False and acao not in ("roteiro", "localizar", "versao"):  # estes devolvem a reprovacao para o robo decidir
                raise RuntimeError(j.get("erro"))
            return j
        except Exception as e:
            if tent == 2:
                raise
            log("edge", acao, "falhou, tentando de novo:", e)
            time.sleep(10 * (tent + 1))


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} falhou: {r.stderr[-800:]}")
    return r.stdout + r.stderr


def dur_audio(p):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip())


def limpa(s):
    s = str(s or "").replace("\u2011", "-").replace("\u00a0", " ")
    s = re.sub(r"\s*[\u2013\u2014]\s*", ", ", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def dia_brt():
    return (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%d")


# ------------------------------------------------------------------ montagem
def mixar(pasta: Path, cenas, duracao, bpm, semente):
    """Audio: voz de cada cena no seu tempo + trilha por codigo (abaixa sob a voz) + mix -14 LUFS -> mix.wav"""
    cortes = ",".join(str(c["ini"]) for c in cenas[1:])
    run([sys.executable, str(RENDER / "trilha.py"), str(pasta / "trilha.wav"), str(bpm),
         str(semente), str(duracao), cortes, str(cenas[-1]["ini"])])
    ent, fil = [], []
    for i, c in enumerate(cenas):
        ent += ["-i", str(pasta / "voz" / f"{c['id']}.mp3")]
        ms = int(c["vini"] * 1000)
        fil.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,atempo=1.0,adelay={ms}|{ms}[v{i}]")
    k = len(cenas)
    fil.append("".join(f"[v{i}]" for i in range(k)) + f"amix=inputs={k}:normalize=0,apad,atrim=0:{duracao}[voz]")
    fil.append(f"[{k}:a]aresample=44100,volume=0.55[mus]")
    fil.append("[voz]asplit=2[voz1][vozsc]")
    fil.append("[mus][vozsc]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[duck]")
    fil.append(f"[voz1][duck]amix=inputs=2:normalize=0,atrim=0:{duracao}[mix]")
    run(["ffmpeg", "-y", *ent, "-i", str(pasta / "trilha.wav"), "-filter_complex", ";".join(fil),
         "-map", "[mix]", str(pasta / "mix_bruto.wav")])
    medida = run(["ffmpeg", "-i", str(pasta / "mix_bruto.wav"), "-af", "loudnorm=I=-14:TP=-2:LRA=11:print_format=json", "-f", "null", "-"])
    m = json.loads(medida[medida.rindex("{"):medida.rindex("}") + 1])
    run(["ffmpeg", "-y", "-i", str(pasta / "mix_bruto.wav"), "-af",
         f"loudnorm=I=-14:TP=-2:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
         "-ar", "48000", str(pasta / "mix.wav")])


def foto_da_materia(art, pasta: Path):
    """25/12/2026: foto grande (1280 px) da propria materia para a capa do motion. Regra 17: cada materia tem a sua foto,
    entao a capa do motion repete so a foto da mesma materia, nunca a de outra. Fica de fora a capa da SECAO e a NEUTRA
    (iguais em varias materias) e capa sem credito. Falhou = sem foto_capa.jpg, a capa sai sem foto como antes."""
    u = str(art.get("thumbnail_url") or "")
    if not art.get("capa_credito") or "/secao/" in u or "/neutra/" in u or not u.strip().startswith("http"):  # 01/01/2027: endereco vazio nem tenta
        return None
    for url in dict.fromkeys([re.sub(r"_640(\.jpe?g)$", r"\1", u), u]):
        try:
            urllib.request.urlretrieve(url, pasta / "foto_capa.jpg")
            return pasta / "foto_capa.jpg"
        except Exception as e:
            log("foto da materia indisponivel:", url[-60:], str(e)[:80])
    return None


def montar(item, dia, pasta: Path, nw=3, lg="pt", formatos=("16x9", "9x16")):
    """lg (21/12/2026): "pt" = motion de sempre; "en"/"es" = versao narrada no idioma (canal proprio, sem estreia nem preco em reais).
    formatos (22/12/2026): a abertura B do teste A/B renderiza so o que vai usar (9:16, e o 16:9 nos dias B)."""
    tema, cfg, art, rot = item["tema"], item["config"], item["artigo"], item["roteiro"]
    vt = VERSAO_TXT.get(lg)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "roteiro.json").write_text(json.dumps(rot, ensure_ascii=False, indent=2), encoding="utf-8")
    # capa do artigo (Pixabay, credito na descricao)
    if not str(art.get("thumbnail_url") or "").startswith("http"):  # 24/12/2026: log 17 caiu com "unknown url type: ''"
        raise RuntimeError("materia ainda sem capa (o cron de capas grava em ate 10 min); fica para a proxima rodada")
    urllib.request.urlretrieve(art["thumbnail_url"], pasta / "capa.jpg")
    foto_da_materia(art, pasta)

    falas = [{"id": "gancho", "tipo": "gancho", "fala": limpa(rot["gancho"]["fala"]), "tela": limpa(rot["gancho"]["tela"])}]
    n = len(rot["pontos"])
    for k, p in enumerate(rot["pontos"]):
        falas.append({"id": f"p{k+1}", "tipo": "ponto", "k": k, "n": n, "fala": limpa(p["fala"]),
                      "tela": limpa(p["tela"]), "destaque": limpa(p["destaque"])[:1].upper() + limpa(p["destaque"])[1:]})
    falas.append({"id": "fecho", "tipo": "fecho", "fala": limpa(rot["fecho"]["fala"]), "tela": limpa(rot["fecho"]["tela"])})
    falas.append({"id": "cta", "tipo": "cta", "fala": vt["cta_fala"] if vt else fala_cta(), "tela": ""})
    est = None if vt else redes.estreia()  # 21/12/2026 (Edson): anuncio da estreia do Rede Global Responde no fim; some sozinho apos 01/01 13h
    if est:
        falas.append({"id": "estreia", "tipo": "estreia", "fala": est["fala"], "tela": ""})
    if APP_CONVITE:  # 02/01/2027: convite do app fecha o video (3 a 5 s)
        falas.append({"id": "app", "tipo": "app", "fala": vt["app_fala"] if vt else APP_FALA, "tela": ""})

    log(tema, "voz", cfg["voz"])
    vz = edge("voz", voz=cfg["voz"], itens=[{"id": f["id"], "texto": f["fala"]} for f in falas])
    (pasta / "voz").mkdir(exist_ok=True)
    for it in vz["itens"]:
        (pasta / "voz" / f"{it['id']}.mp3").write_bytes(base64.b64decode(it["audio"]))

    # tempos na grade de batidas (cortes no compasso da trilha); folga e andamento mudam com o molde
    molde = molde_do_dia(dia, cfg.get("ordem"))
    bpm = BPM.get(tema, 96) + MOLDE_BPM[molde]
    beat = 60 / bpm
    t, cenas = 0.0, []
    for f in falas:
        vd = dur_audio(pasta / "voz" / f"{f['id']}.mp3")
        alvo = vd + 0.3 + (0.4 if f["tipo"] == "app" else MOLDE_FOLGA[molde] if f["tipo"] not in ("cta", "estreia") else 1.1)
        d = max(2, round(alvo / beat + 0.49)) * beat
        cenas.append({**f, "ini": round(t, 3), "dur": round(d, 3), "vini": round(t + 0.3, 3), "vdur": round(vd, 3)})
        t += d
    duracao = round(t, 3)
    dados = {"dia": dia, "tema": {"nome": cfg["nome"], "cor": cfg["cor"]}, "handle": cfg["canal_handle"],
             "aviso": FIXO[lg]["aviso"].get(tema, "") if vt else AVISOS.get(tema, ""), "cenas": cenas, "duracao": duracao,
             "semente": int(dia.replace("-", "")) + cfg["ordem"], "molde": molde, "molde_nome": MOLDE_NOME[molde],
             "assinar": ({"moedas": "", "preco": "", "acervo": vt["acervo"], "url": SITE} if vt else
                         {"moedas": redes.moedas(), "preco": redes.preco(), "acervo": redes.acervo(), "url": SITE}),
             "estreia": est, "app": {"url": SITE + "/app"}, "link": art["link"], "titulo": limpa(rot["titulo_youtube"])}
    if vt:
        dados.update(trad=vt["trad"], data_tela=vt["data"](dia))
    (pasta / "dados.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")

    log(tema, "molde", MOLDE_NOME[molde])
    mixar(pasta, cenas, duracao, bpm, dados["semente"])

    saidas = {}
    for fmt in formatos:
        erros = json.loads(run(["node", str(RENDER / "checar.mjs"), str(pasta), fmt]).strip().splitlines()[-1])
        if erros:
            raise RuntimeError(f"layout {fmt}: " + "; ".join(erros[:6]))
        q = pasta / f"q_{fmt}"
        log(tema, "render", fmt, f"{duracao:.1f}s")
        run(["node", str(RENDER / "shot.mjs"), str(pasta), fmt, str(q), str(nw)])
        mp4 = pasta / f"{tema}_{dia}_{fmt}.mp4"
        run(["ffmpeg", "-y", "-framerate", "30", "-i", str(q / "f_%05d.jpg"), "-i", str(pasta / "mix.wav"),
             "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", "30",
             "-af", "alimiter=limit=0.8:level=false", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(mp4)])
        shutil.rmtree(q)
        saidas[fmt] = mp4
    # capa (quadro do gancho com titulo inteiro). 21/12/2026: o gancho comeca 0,7 s adiantado (legivel no 1o quadro) e some
    # nos ultimos 0,3 s da cena; o quadro antigo (fim - 0,4 s) caia no apagado e a capa saia vazia. Agora: fim - 1,1 s.
    t_capa = str(round(max(0.25, cenas[0]["dur"] - 1.1), 2))
    if "16x9" not in formatos:  # abertura B so em 9:16: sem capa nem foto (usa as da A)
        conferir(saidas, duracao, pasta)
        return saidas, dados
    run(["node", str(RENDER / "shot.mjs"), str(pasta), "16x9", str(pasta), "1", t_capa])
    capa = next(pasta.glob("s_16x9_*.jpg"))
    capa.rename(pasta / "thumb_16x9.jpg")
    # arte de FOTO 4:5 para o perfil do Facebook (21/12/2026: no perfil a foto faz 37% das views e a monetizacao paga foto).
    # Mesmo quadro do gancho, no 9:16, recortado em 1080x1350 a partir do selo (sem legenda nem botoes do Shorts).
    try:
        run(["node", str(RENDER / "shot.mjs"), str(pasta), "9x16", str(pasta), "1", t_capa])
        s9 = next(pasta.glob("s_9x16_*.jpg"))
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(s9), "-vf", "crop=1080:1350:0:160", "-q:v", "2", str(pasta / "foto_4x5.jpg")])
        s9.unlink()
    except Exception as e:  # a foto e um extra: nunca derruba o motion
        log("foto 4:5 nao saiu:", str(e)[:150])
    conferir(saidas, duracao, pasta)
    return saidas, dados


def conferir(saidas, duracao, pasta):
    """Prova por efeito: duracao, resolucao, audio, volume e quadros nao pretos."""
    for fmt, mp4 in saidas.items():
        j = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)]))
        v = [s for s in j["streams"] if s["codec_type"] == "video"][0]
        a = [s for s in j["streams"] if s["codec_type"] == "audio"]
        d = float(j["format"]["duration"])
        esperado = (1920, 1080) if fmt == "16x9" else (1080, 1920)
        if (v["width"], v["height"]) != esperado:
            raise RuntimeError(f"{fmt}: resolucao {v['width']}x{v['height']}")
        if not a:
            raise RuntimeError(f"{fmt}: sem audio")
        if abs(d - duracao) > 0.5 or not (30 <= d <= 175):
            raise RuntimeError(f"{fmt}: duracao {d:.1f}s (esperado {duracao:.1f}s)")
        lo = run(["ffmpeg", "-i", str(mp4), "-af", "loudnorm=print_format=json", "-f", "null", "-"])
        li = float(json.loads(lo[lo.rindex("{"):lo.rindex("}") + 1])["input_i"])
        if not (-16.5 <= li <= -12):
            raise RuntimeError(f"{fmt}: volume {li} LUFS")
        for frac in (.05, .3, .55, .8, .97):
            s = run(["ffmpeg", "-ss", f"{d*frac:.2f}", "-i", str(mp4), "-frames:v", "1", "-vf", "scale=64:-1,signalstats,metadata=print", "-f", "null", "-"])
            yavg = float(re.search(r"YAVG=([\d.]+)", s).group(1))
            if yavg < 12:
                raise RuntimeError(f"{fmt}: quadro escuro em {frac:.0%}")
    log("conferencia ok")


# ------------------------------------------------------------------ YouTube
def youtube(handle):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    sec = json.loads(os.environ["YT_CLIENT_SECRET"])
    sec = sec.get("installed") or sec.get("web")
    tok = json.loads(os.environ["YT_TOKENS"])[handle.lower()]
    cred = Credentials(None, refresh_token=tok["refresh_token"], token_uri="https://oauth2.googleapis.com/token",
                       client_id=sec["client_id"], client_secret=sec["client_secret"])
    yt = build("youtube", "v3", credentials=cred, cache_discovery=False)
    meu = yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    if meu != tok["canal_id"]:
        raise RuntimeError(f"token de {handle} aponta para outro canal")
    return yt


def subir(yt, mp4, titulo, descricao, tags, publicar_em=None, thumb=None, idiomas=None, lingua="pt-BR"):
    """idiomas (21/12/2026): {"en": {"title", "description"}, "es": {...}} vira localizations do video. Quem assiste
    com o YouTube em ingles ou espanhol ve o titulo e a descricao no idioma dele (o audio continua em portugues,
    com a dublagem automatica do YouTube por cima). O escopo youtube.upload ja permite; nada a reautorizar."""
    from googleapiclient.http import MediaFileUpload
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False}
    if publicar_em:
        status = {**status, "privacyStatus": "private", "publishAt": publicar_em}
    corpo = {"snippet": {"title": titulo[:100], "description": descricao[:4900], "tags": tags[:15],
                         "categoryId": CATEGORIA_YT, "defaultLanguage": lingua, "defaultAudioLanguage": lingua},
             "status": status}
    partes = "snippet,status"
    if idiomas:
        corpo["localizations"] = {lg: {"title": v["title"][:100], "description": v["description"][:4900]} for lg, v in idiomas.items()}
        partes += ",localizations"
    req = yt.videos().insert(part=partes, body=corpo, media_body=MediaFileUpload(str(mp4), chunksize=8 << 20, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    if thumb:
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()
        except Exception as e:  # canal sem verificacao por telefone nao aceita capa propria
            log("capa nao aplicada:", str(e)[:120])
    return vid


# ------------------------------------------------------------------ idiomas (21/12/2026, camada 1 da expansao global)
# Variaveis do GitHub: IDIOMAS (padrao "en,es"; "nao" desliga) e LEGENDA_EN (padrao "16x9"; "todos" poe tambem no
# Short; "nao" desliga). Nada aqui derruba a publicacao: se a IA ou a legenda falharem, o video sai so em portugues.
IDIOMA_YT = {"en": "en", "es": "es-419"}  # es-419 = espanhol da America Latina
FIXO = {
    "en": {"materia": "Full story (in Portuguese) on Rede Global:",
           "audio": "Narrated in Portuguese. English dub (when available) in the audio track menu, and English subtitles in CC.",
           "audio_sem_cc": "Narrated in Portuguese. English dub (when available) in the audio track menu.",
           "semana": "Full video of the week:", "imagem": "Image:",
           "assine": "Subscribe to Rede Global:",
           "materia_lg": "Full story on Rede Global:", "mais": "More news from Brazil:",
           "aviso": {"saude": "For information only. Not a substitute for advice from a doctor or nutritionist.",
                     "economia": "For information only. Not investment advice.",
                     "trabalho": "For information only. Not investment advice.", "geopolitica": "",
                     "ia": "For information only. Checked against the published article.",
                     "especialistas": "For information only. Checked against the published article."}},
    "es": {"materia": "Nota completa (en portugués) en Rede Global:",
           "audio": "Narrado en portugués. Doblaje al español (cuando esté disponible) en el menú de pista de audio.",
           "audio_sem_cc": "Narrado en portugués. Doblaje al español (cuando esté disponible) en el menú de pista de audio.",
           "semana": "Video completo de la semana:", "imagem": "Imagen:",
           "assine": "Suscríbete a Rede Global:",
           "materia_lg": "Nota completa en Rede Global:", "mais": "Más noticias de Brasil:",
           "aviso": {"saude": "Contenido informativo. No reemplaza la orientación de un médico o nutricionista.",
                     "economia": "Contenido informativo. No es una recomendación de inversión.",
                     "trabalho": "Contenido informativo. No es una recomendación de inversión.", "geopolitica": "",
                     "ia": "Contenido informativo, verificado con la nota publicada.",
                     "especialistas": "Contenido informativo, verificado con la nota publicada."}},
}


def idiomas_ligados():
    v = (os.environ.get("IDIOMAS") or "en,es").strip().lower()
    return [] if v in ("nao", "não", "0", "false") else [x for x in re.findall(r"[a-z]{2}", v) if x in IDIOMA_YT]


def localizar(item, dados, pasta):
    """Pede a Edge titulo e descricao com angulo proprio em ingles e espanhol + a legenda EN fala a fala."""
    if not idiomas_ligados():
        return None
    rot = item["roteiro"]
    falas = [{"id": c["id"], "fala": c["fala"]} for c in dados["cenas"] if c.get("fala")]
    try:
        r = edge("localizar", titulo=limpa(rot["titulo_youtube"]), descricao=limpa(rot.get("descricao", "")), falas=falas)
    except Exception as e:
        log("idiomas: edge falhou, video sai so em portugues:", str(e)[:150])
        return None
    if not r.get("ok"):
        log("idiomas reprovados, video sai so em portugues:", "; ".join(r.get("problemas") or [])[:300])
        return None
    (pasta / "idiomas.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    log("idiomas ok:", r["en"]["titulo"], "|", r["es"]["titulo"])
    return r


def _ts(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _quebrar(txt, max_c=84):
    """Divide a fala em blocos equilibrados de ate ~2 linhas (nenhum bloco de 1 palavra sobrando no fim)."""
    palavras = txt.split()
    k = max(1, -(-len(txt) // max_c))
    alvo, partes, atual = len(txt) / k, [], ""
    for w in palavras:
        if atual and len(partes) < k - 1 and len(atual) + 1 + len(w) > alvo:
            partes.append(atual)
            atual = w
        else:
            atual = f"{atual} {w}".strip()
    if atual:
        partes.append(atual)
    return partes


def srt_en(dados, loc, destino):
    """Legenda EN no tempo da voz de cada cena (vini/vdur), dividida em blocos pelo tamanho do texto."""
    linhas, n = [], 0
    for c in dados["cenas"]:
        txt = (loc["en"]["falas"].get(c["id"]) or "").strip()
        if not txt:
            continue
        blocos = _quebrar(txt)
        total = sum(len(b) for b in blocos) or 1
        t = c["vini"]
        for b in blocos:
            d = c["vdur"] * len(b) / total
            n += 1
            linhas += [str(n), f"{_ts(t)} --> {_ts(t + d)}", b, ""]
            t += d
    destino.write_text("\n".join(linhas), encoding="utf-8")
    return destino


def legenda(yt, video_id, srt):
    """captions.insert custa 400 unidades (cota 10.000/dia) e pede o escopo youtube.force-ssl. Token antigo sem esse
    escopo = so registra no log; o resto da publicacao segue."""
    from googleapiclient.http import MediaFileUpload
    try:
        yt.captions().insert(part="snippet", body={"snippet": {"videoId": video_id, "language": "en", "name": "English", "isDraft": False}},
                             media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()
        return True
    except Exception as e:
        log("legenda EN nao aplicada (canal precisa reautorizar com youtube.force-ssl?):", str(e)[:160])
        return False


def _segundos(iso_dur):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_dur or "")
    if not m:
        return 0
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


LONGO_MIN_S = 240   # acima de 4 min: nunca confunde com um motion (que tem no maximo ~3 min)
LONGO_JANELA = 30   # dias: o "longo da semana" e o mais recente publicado nos ultimos 30 dias


def longo_da_semana(yt):
    """Video longo PUBLICO mais recente do canal (ex.: compilacao de domingo, tutorial, live).
    So leitura (escopo youtube.readonly que o robo ja tem). Sem longo recente = None (o motion sai sem a linha)."""
    try:
        up = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in
               yt.playlistItems().list(part="contentDetails", playlistId=up, maxResults=50).execute().get("items", [])]
        if not ids:
            return None
        limite = datetime.now(timezone.utc) - timedelta(days=LONGO_JANELA)
        vs = yt.videos().list(part="snippet,contentDetails,status", id=",".join(ids)).execute().get("items", [])
        bons = []
        for v in vs:
            pub = datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
            if (v["status"].get("privacyStatus") == "public" and v["snippet"].get("liveBroadcastContent", "none") == "none"
                    and _segundos(v["contentDetails"].get("duration")) >= LONGO_MIN_S and pub >= limite):
                bons.append((pub, v))
        if not bons:
            return None
        pub, v = max(bons, key=lambda x: x[0])
        return {"id": v["id"], "titulo": limpa(v["snippet"]["title"])[:90], "segundos": _segundos(v["contentDetails"]["duration"])}
    except Exception as e:  # nunca derruba a publicacao
        log("longo da semana nao encontrado:", str(e)[:150])
        return None


# Nome oficial e apoio (regra imutavel do Edson, 31/12/2026)
ASSINATURA_RG = ("Rede Global de Comunicação Conhecimento é Poder\n"
                 "Apoio: Rede Global Consultoria e Assessoria em Inteligência Artificial, Marketing e Planejamento Estratégico")


def _norm(s):
    return re.sub(r"[^a-z0-9à-ú]+", " ", (s or "").lower()).strip()


def ja_no_principal(yt, titulo, n=50):
    """True se um dos ultimos n envios do principal ja tem este titulo (o lote do acervo e o robo diario dividem o canal).
    Custo: 2 unidades da cota geral. Falha aberta (erro = publica)."""
    try:
        c = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
        up = c["contentDetails"]["relatedPlaylists"]["uploads"]
        alvo = _norm(titulo)[:60]
        r = yt.playlistItems().list(part="snippet", playlistId=up, maxResults=n).execute()
        return bool(alvo) and any(alvo in _norm(i["snippet"].get("title")) for i in r.get("items", []))
    except Exception as e:
        log("principal: conferencia de repeticao falhou (segue):", str(e)[:150])
        return False


def publicar(item, saidas, dados, pasta):
    tema, cfg, art, rot = item["tema"], item["config"], item["artigo"], item["roteiro"]
    tags = [limpa(x) for x in rot.get("tags", [])][:12] + ["Rede Global", cfg["nome"]]
    credito = f"Imagem: {art.get('capa_credito')}." if art.get("capa_credito") else ""
    def base(handle, fmt):  # link com rastreio por canal e formato (utm_content = dia_canal_formato)
        ex = f"{handle.lstrip('@')}_{fmt}"
        est = redes.estreia_txt('youtube', tema, dados['dia'], ex)
        return (f"⭐ {redes.assinar_txt('youtube', tema, dados['dia'], ex)}\n" + (f"{est}\n" if est else "") + "\n"
                f"{limpa(rot['descricao'])}\n\nMatéria completa no jornal Rede Global:\n{redes.utm(art['link'], 'youtube', tema, dados['dia'], ex)}\n\n"
                f"{app_txt('youtube', tema, dados['dia'], ex)}"
                f"{AVISOS.get(tema, '')}\n{credito}\nNarração com voz sintética. Roteiro conferido com a matéria publicada.\n\n"
                f"{ASSINATURA_RG}\n\n"
                f"#RedeGlobal #{re.sub(r'[^A-Za-zÀ-ú]', '', cfg['nome'])}")
    titulo = limpa(rot["titulo_youtube"])
    loc = localizar(item, dados, pasta)
    srt = srt_en(dados, loc, pasta / "legenda_en.srt") if loc else None
    leg = (os.environ.get("LEGENDA_EN") or "16x9").strip().lower()
    def idiomas(handle, fmt, ver_longo):
        """Pagina do video em ingles/espanhol: titulo e descricao proprios + linhas fixas no idioma (link com UTM)."""
        if not loc:
            return None
        def cred_lg(f): return f"{f['imagem']} {art.get('capa_credito')}." if art.get("capa_credito") else ""
        out = {}
        for lg in idiomas_ligados():
            f, v = FIXO[lg], loc[lg]
            ex = f"{handle.lstrip('@')}_{fmt}_{lg}"
            tit = v["titulo"] if fmt == "video" else (v["titulo"][:88] + " #shorts")
            com_cc = bool(srt) and (fmt == "video" and leg in ("16x9", "todos", "sim") or leg == "todos")
            desc = (f"{v['descricao']}\n\n{f['audio'] if com_cc else f['audio_sem_cc']}\n\n{(f['semana'] + ' ' + ver_longo) if ver_longo else ''}{f['materia']}\n{redes.utm(art['link'], 'youtube', tema, dados['dia'], ex)}\n\n"
                    f"{f['assine']} {redes.utm('https://www.' + SITE + '/', 'youtube', tema, dados['dia'], ex + '_assine')}\n\n"
                    f"{app_txt('youtube', tema, dados['dia'], ex, lg)}{f['aviso'].get(tema, '')}\n{cred_lg(f)}\n#RedeGlobal")
            out[IDIOMA_YT[lg]] = {"title": tit, "description": desc + (" #shorts" if fmt == "short" else "")}
        return out
    agora = datetime.now(timezone.utc)
    feitos = []
    for handle in canais_permitidos(tema, cfg["canal_handle"]):
        if not rodizio.pode("pt", "youtube", handle):  # 01/01/2027: canal fora do dia no rodizio (o motion segue no site, app e redes do dia)
            log(tema, handle, "fora do dia no rodizio: sem YouTube hoje")
            continue
        if handle.lower() not in {k.lower() for k in json.loads(os.environ.get("YT_TOKENS") or "{}")}:
            log(tema, handle, "sem token deste canal em YT_TOKENS: sem YouTube, segue nas outras redes")
            continue
        yt = youtube(handle)
        # 02/01/2027 (Edson: "postou duas vezes o mesmo video... nao pode fazer isto"): em TODO canal, nao so no principal.
        # A peca ja tem livro no banco (robo_motion_log: materia publicada nao volta); esta e a 2a trava, no proprio canal.
        if ja_no_principal(yt, titulo):
            log(tema, handle, "ja esta neste canal (mesmo titulo nos ultimos envios): pulado")
            continue
        longo = longo_da_semana(yt)  # mudanca 1: o motion aponta para o video longo da semana do mesmo canal
        principal = handle == PRINCIPAL
        t16 = agora + timedelta(minutes=(12 if principal else 2))
        t9 = agora + timedelta(minutes=(52 if principal else 42))
        def iso(t): return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        # o principal recebe titulo e abertura diferentes (regra de conteudo repetido do YouTube)
        tit = f"{cfg['nome']} | {titulo}" if principal and len(titulo) + len(cfg["nome"]) < 92 else titulo
        abre = f"Rede Global {cfg['nome']}: a notícia do dia em 1 minuto.\n\n" if principal else ""
        ver = (f"▶ Vídeo completo da semana: {longo['titulo']}\nhttps://youtu.be/{longo['id']}\n\n") if longo else ""
        ver_lg = (f"https://youtu.be/{longo['id']}\n\n") if longo else ""
        i16, i9 = idiomas(handle, "video", ver_lg), idiomas(handle, "short", ver_lg)
        pod = podcast_yt.episodio_recente(yt, "pt", log)  # episodio das 7h BRT: o Short abre com o link dele
        # 16:9: o link da descricao e clicavel (no Short o YouTube nao deixa clicar desde 08/2023; la ele e so texto)
        v1 = subir(yt, saidas["16x9"], tit, podcast_yt.linha_short("pt", pod) + abre + ver + base(handle, "video"), tags, iso(t16), pasta / "thumb_16x9.jpg", i16)
        l1 = bool(srt) and leg in ("16x9", "todos", "sim") and legenda(yt, v1, srt)
        feitos.append({"canal": handle, "formato": "16x9", "video_id": v1, "publica_em": iso(t16),
                       **({"idiomas": sorted(i16), "legenda_en": l1} if i16 else {})})
        if principal and not PRINCIPAL_SHORT:  # 02/01/2027: no principal, cada peca uma vez so, em 16:9 (PRINCIPAL_SHORT=sim volta o Short)
            log(tema, handle, "enviado", v1, "(sem Short no principal)")
            continue
        v2 = subir(yt, saidas["9x16"], (tit[:88] + " #shorts"), podcast_yt.linha_short("pt", pod) + abre + ver + base(handle, "short") + " #shorts", tags, iso(t9), None, i9)
        l2 = bool(srt) and leg == "todos" and legenda(yt, v2, srt)
        feitos.append({"canal": handle, "formato": "9x16", "video_id": v2, "publica_em": iso(t9),
                       **({"relacionado": longo} if longo else {}), **({"podcast": pod} if pod else {}),
                       **({"idiomas": sorted(i9), "legenda_en": l2} if i9 else {})})
        log(tema, handle, "enviado", v1, v2)
    return feitos


# ------------------------------------------------------------------ teste de abertura A/B (22/12/2026, passo 3 da agenda)
# A = abertura do roteiro (fato direto). B = outra abertura com os MESMOS fatos, no estilo "pergunta que toca a vida de
# quem assiste", feita pela Edge robo-motion-pacote (trava de numero e de vacina). Onde vai cada uma:
#   A: Shorts, Reel do Instagram, Threads, canal do Telegram, app;  B: pacote TikTok/Kwai e perfil do Facebook (Telegram
#   privado do Edson) e copia 9x16_b no bucket (pasta do PC);  Paginas do Facebook: uma recebe A e a outra B, trocando
#   a cada dia (comparacao justa, mesma rede);  16:9 do YouTube: alterna por dia (dia impar = B), porque o "Testar e
#   comparar" do YouTube so testa titulo/miniatura e nao tem API.
# Variavel GANCHO_AB (padrao "nao"; "sim" liga). QUALQUER falha na B = o motion sai com a abertura A em todo lugar.
EDGE_PACOTE = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion-pacote"


def ab_ligado():
    return (os.environ.get("GANCHO_AB") or "nao").strip().lower() in ("sim", "1", "true", "ligado")


def edge_pacote(acao, timeout=100, **corpo):
    req = urllib.request.Request(EDGE_PACOTE, data=json.dumps({"acao": acao, **corpo}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def abertura_b(it, dia, pasta: Path, nw):
    """Monta a variante B. Devolve None (e o motion segue so com a A) se estiver desligado ou se qualquer passo falhar."""
    if not ab_ligado():
        return None
    if (it.get("roteiro") or {}).get("gancho_da_materia"):
        # 01/01/2027 (Edson aprovou): o gancho e o paragrafo "O que esta por tras" da materia, palavra por palavra.
        # A abertura B reescreve o gancho pela IA, entao esses motions saem so com a A (a propria materia) em todo lugar.
        log(it["tema"], "abertura B pulada: gancho copiado da materia")
        return None
    try:
        rot = it["roteiro"]
        r = edge_pacote("gancho_b", artigo_id=it["artigo"]["id"], gancho=rot["gancho"], tema=it["tema"])
        if not r.get("ok"):
            log(it["tema"], "abertura B nao saiu:", r.get("motivo") or r.get("erro"))
            return None
        dia_b = int(dia[-2:]) % 2 == 1  # dia impar: o 16:9 do YouTube tambem leva a B
        saidas_b, _ = montar({**it, "roteiro": {**rot, "gancho": r["gancho"]}}, dia, pasta / "b", nw,
                             formatos=("16x9", "9x16") if dia_b else ("9x16",))
        log(it["tema"], "abertura B pronta:", r["gancho"]["tela"])
        return {"gancho_a": rot["gancho"], "gancho_b": r["gancho"], "modelo": r.get("modelo"),
                "v16x9": "B" if dia_b else "A", "saidas": saidas_b, "pasta": pasta / "b", "pagina_b": 1 if dia_b else 0}
    except Exception as e:
        log(it["tema"], "abertura B falhou (segue com A):", str(e)[:200])
        return None


def ab_registro(ab, outras):
    """O que vai para robo_motion_log.videos.ab (le-se em robo_ab_semana)."""
    if not ab:
        return None
    pags = {p["pagina"]: p.get("variante", "A") for p in ((outras or {}).get("facebook") or {}).get("paginas", [])}
    return {"gancho_a": ab["gancho_a"], "gancho_b": ab["gancho_b"], "modelo": ab.get("modelo"), "v16x9": ab["v16x9"],
            "paginas": pags, "b_em": ["tiktok", "kwai", "facebook_perfil", "pasta"] + (["youtube_16x9", "linkedin", "site"] if ab["v16x9"] == "B" else []),
            "b_arquivo": ((outras or {}).get("arquivos") or {}).get("9x16_b")}


# ------------------------------------------------------------------ versoes EN e ES (21/12/2026, pedido do Edson)
# "os proximos ter versoes em ingles e espanhol": depois do motion em portugues, o robo monta o MESMO motion narrado em
# ingles e em espanhol (roteiro inteiro traduzido pela Edge acao `versao`, com trava de numero e de vacina) e publica no
# canal do idioma. Variaveis do GitHub: VERSOES (padrao "nao"; "en,es" liga) e CANAL_EN / CANAL_ES (handle do canal novo,
# que precisa estar em YT_TOKENS). Uma versao que falha nunca derruba o motion em portugues nem a outra versao.
MESES = {"en": ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"],
         "es": ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]}
def _data_en(dia): a, m, d = dia.split("-"); return f"{MESES['en'][int(m) - 1]} {int(d)}, {a}"
def _data_es(dia): a, m, d = dia.split("-"); return f"{int(d)} {MESES['es'][int(m) - 1]} {a}"
VERSAO_TXT = {
    "en": {"locale": "en-US", "lingua": "en", "data": _data_en, "acervo": "Daily news from Brazil",
           "nome": {"saude": "Health", "economia": "Economy", "trabalho": "Work & Investing", "geopolitica": "Geopolitics",
                    "ia": "AI, Tech & Education", "especialistas": "Experts: Science & Tech"},
           "cta_fala": "For the full story, visit the Rede Global website. The link is in the description. And subscribe for daily news from Brazil.",
           "app_fala": "Follow Rede Global on our app: Google Play or our website.",
           "sintetica": "Narrated with a synthetic voice. Script checked against the published article.",
           "trad": {"NOTÍCIAS": "NEWS", "EM RESUMO": "THE BOTTOM LINE", "HOJE EM": "TODAY IN", "PONTOS": "POINTS", "DE": "OF",
                    "GOSTOU? APOIE O JORNALISMO": "ENJOYED IT? SUPPORT INDEPENDENT NEWS", "Assine nosso conteúdo": "Get the full story",
                    "EM": "", "POR": "", "acesse ": "visit ", "clique em Assine Já": "Link in the description", "INSCREVA-SE": "SUBSCRIBE",
                    "Inscreva-se": "Subscribe", "MATÉRIA COMPLETA NO SITE": "FULL STORY ON OUR WEBSITE", "A SEGUIR": "UP NEXT",
                    "A SEMANA EM": "THE WEEK IN", "SIGA PELO APP": "FOLLOW US ON THE APP",
                    "Rede Global no seu celular": "Rede Global on your phone", "Baixe no Google Play": "Get it on Google Play",
                    "ou acesse ": "or visit "}},
    "es": {"locale": "es-US", "lingua": "es-419", "data": _data_es, "acervo": "Noticias de Brasil todos los días",
           "nome": {"saude": "Salud", "economia": "Economía", "trabalho": "Trabajo e Inversiones", "geopolitica": "Geopolítica",
                    "ia": "IA, Tecnología y Educación", "especialistas": "Expertos: Ciencia y Tecnología"},
           "cta_fala": "Para leer la nota completa, visita el sitio de Rede Global. El enlace está en la descripción. Y suscríbete para recibir las noticias de Brasil todos los días.",
           "app_fala": "Sigue a Rede Global en nuestra app: en Google Play o en el sitio web.",
           "sintetica": "Narrado con voz sintética. Guion verificado con la nota publicada.",
           "trad": {"NOTÍCIAS": "NOTICIAS", "EM RESUMO": "EN RESUMEN", "HOJE EM": "HOY EN", "PONTOS": "PUNTOS", "DE": "DE",
                    "GOSTOU? APOIE O JORNALISMO": "¿TE GUSTÓ? APOYA EL PERIODISMO", "Assine nosso conteúdo": "Lee la nota completa",
                    "EM": "", "POR": "", "acesse ": "visita ", "clique em Assine Já": "Enlace en la descripción", "INSCREVA-SE": "SUSCRÍBETE",
                    "Inscreva-se": "Suscríbete", "MATÉRIA COMPLETA NO SITE": "NOTA COMPLETA EN EL SITIO", "A SEGUIR": "A CONTINUACIÓN",
                    "A SEMANA EM": "LA SEMANA EN", "SIGA PELO APP": "SÍGUENOS EN LA APP",
                    "Rede Global no seu celular": "Rede Global en tu celular", "Baixe no Google Play": "Disponible en Google Play",
                    "ou acesse ": "o visita "}},
}


# 28/12/2026 Plantao Geopolitico (aprovado pelo Edson 28/12 16h34 UTC: "so noticia forte, ate 1/h", motions 3/dia PT/EN/ES).
# No banco, robo_motion_tema tem plantaoum/plantaodois/plantaotres (tag_obrigatoria 'plantao', mesma config da geopolitica).
# O nome do tema so separa pasta, bucket e log (os 3 do dia nao se sobrescrevem; o caminho do bucket so aceita [a-z]+);
# todo o resto (canal, aviso, BPM, hashtags, nome EN/ES) vem da geopolitica. EN/ES do plantao saem na hora (noticia quente)
# e nao contam no limite de 1 versao/dia dos temas comuns.
PLANTAO = ("plantaoum", "plantaodois", "plantaotres")


def eh_plantao(tema):
    return str(tema or "") in PLANTAO


def tema_base(tema):
    return "geopolitica" if eh_plantao(tema) else tema


for _p in PLANTAO:
    AVISOS[_p] = AVISOS["geopolitica"]
    BPM[_p] = BPM["geopolitica"]
    CANAIS_DO_TEMA[_p] = CANAIS_DO_TEMA["geopolitica"]
    for _lg in FIXO:
        FIXO[_lg]["aviso"][_p] = FIXO[_lg]["aviso"]["geopolitica"]
    VERSAO_TXT["en"]["nome"][_p] = "Geopolitics Alert"
    VERSAO_TXT["es"]["nome"][_p] = "Alerta Geopolítica"
    redes.HASHTAGS[_p] = redes.HASHTAGS["geopolitica"]


def versoes_ligadas():
    v = (os.environ.get("VERSOES") or "nao").strip().lower()
    return [] if v in ("nao", "não", "0", "false", "") else [x for x in re.findall(r"[a-z]{2}", v) if x in VERSAO_TXT]


def edge_i18n(acao, **corpo):
    req = urllib.request.Request(EDGE_I18N, data=json.dumps({"acao": acao, **corpo}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.load(r)
    if j.get("ok") is False:
        raise RuntimeError(j.get("erro"))
    return j


# 22/12/2026 (agenda internacional, passo 5): 1 versao por dia em cada idioma, no horario nobre do publico.
# VERSOES_TEMAS = temas preferidos (o primeiro que sair no dia leva a versao); a partir de VERSOES_TARDE (hora BRT)
# qualquer tema serve, para o idioma nao ficar sem video. VERSOES_MAX_DIA (padrao 1) por idioma.
# Horario nobre (UTC): EN 22h = 17h Nova York; ES 00h = 18h Cidade do Mexico. Se ja passou, sai em 5 minutos.
HORA_NOBRE_UTC = {"en": 22, "es": 24}


def versoes_temas():
    v = (os.environ.get("VERSOES_TEMAS") or "economia,geopolitica,trabalho,ia").strip().lower()
    return [x for x in re.split(r"[,\s]+", v) if x]


# 01/01/2027 (teste EUA de 14 dias aprovado pelo Edson): a versao EN do dia prefere Brasil para o publico americano,
# Poder e Vigilancia e Empresarial (RPC i18n_foco_en no banco do site) ou os temas economia/geopolitica/plantao.
# Antes de VERSOES_TARDE espera um desses; depois, qualquer tema serve (o idioma nao fica sem video). ES nao muda.
TEMAS_EN_FOCO = ("economia", "geopolitica")


def foco_en(artigo_id):
    """Caderno-foco da materia (brasil, poder, empresarial) ou None. Falha fechada: sem banco, vale so o tema."""
    try:
        req = urllib.request.Request(rodizio.URL.replace("rodizio_hoje", "i18n_foco_en"), data=json.dumps({"p_artigo": artigo_id}).encode(),
                                     method="POST", headers={"Content-Type": "application/json", "apikey": rodizio.ANON, "Authorization": f"Bearer {rodizio.ANON}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r) or None
    except Exception as e:
        print("foco_en: banco sem resposta:", str(e)[:150], flush=True)
        return None


def hora_nobre(lg, agora):
    """Proxima hora nobre do idioma, se cair entre 15 min e 20 h a partir de agora; senao, em 5 minutos."""
    h = HORA_NOBRE_UTC.get(lg)
    alvo = agora.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=h or 0)
    if h is None or not (timedelta(minutes=15) < alvo - agora <= timedelta(hours=20)):  # 22/12: rodada das 5h BRT soltava o ES as 5h40; 20 h cobre o dia inteiro
        return agora + timedelta(minutes=5)
    return alvo


def leve(orig, dest, largura=None):
    """Copia comprimida para o bucket (o master crf19 passa de 150 MB e o bucket recusava com 400 em 21/12)."""
    vf = ["-vf", f"scale={largura}:-2"] if largura else []
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig), *vf, "-c:v", "libx264", "-preset", "medium",
         "-crf", "23" if not largura else "26", "-maxrate", "4500k" if not largura else "1800k", "-bufsize", "9000k",
         "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dest)])
    return dest


def bucket_versao(dia, tema, lg, saidas, pasta):
    urls = {}
    arqs = ((f"{lg}_9x16.mp4", leve(saidas["9x16"], pasta / "b_9x16.mp4"), "video/mp4"),
            (f"{lg}_16x9.mp4", leve(saidas["16x9"], pasta / "b_16x9.mp4"), "video/mp4"),
            (f"{lg}_16x9_leve.mp4", leve(saidas["16x9"], pasta / "b_16x9_leve.mp4", 1280), "video/mp4"),
            (f"{lg}_capa_16x9.jpg", pasta / "thumb_16x9.jpg", "image/jpeg"))
    for nome, arq, tipo in arqs:
        u = edge("upload_url", caminho=f"{dia}/{tema}/{nome}")
        req = urllib.request.Request(u["upload"], data=Path(arq).read_bytes(), method="PUT", headers={"Content-Type": tipo, "x-upsert": "true"})
        with urllib.request.urlopen(req, timeout=600) as r:
            r.read()
        urls[nome] = u["publico"]
    log(tema, lg, "arquivos no bucket:", ", ".join(f"{n} {Path(a).stat().st_size // 1024} KB" for n, a, _ in arqs))
    return urls


# 24/12/2026 (Edson: "por que nao esta postando os videos em en e es nos canais do facebook"; regra 12: todo conteudo EN/ES
# vai a todos os canais do idioma). Cada versao vai SO para a Pagina do seu idioma, no mesmo horario nobre do YouTube.
# A Pagina e achada em me/accounts pelo nome exato ou pelo id (trocar sem mexer no codigo: FB_PAGINA_EN / FB_PAGINA_ES,
# nome ou id, separados por virgula). O portugues continua indo so para redes.PAGINAS_FB (filtro por nome no redes.py).
# Desligar sem mexer no codigo: FB_VERSOES=nao.
FB_PAGINA_PADRAO = {"en": "Rede Global News Brazil", "es": "Rede Global Noticias Brasil"}  # nome exato; id so por FB_PAGINA_<LG> (24/12: id ES lido com duvida)


def fb_paginas_lg(lg):
    v = (os.environ.get(f"FB_PAGINA_{lg.upper()}") or FB_PAGINA_PADRAO.get(lg, "")).strip()
    return [x.strip() for x in v.split(",") if x.strip()]


def facebook_versao(lg, url_9x16, texto, quando):
    """Reel da versao EN/ES so na(s) Pagina(s) do idioma. Agenda para `quando` (SCHEDULED); perto demais, publica ja."""
    if (os.environ.get("FB_VERSOES") or "sim").strip().lower() in ("nao", "não", "0", "false"):
        return {"status": "desligado"}
    tok = (os.environ.get("META_TOKEN") or "").strip()
    if not tok:
        raise RuntimeError("META_TOKEN ausente")
    alvo = fb_paginas_lg(lg)
    if not alvo:
        return {"status": "sem_pagina"}
    pt = {redes._norm(n) for n in redes.PAGINAS_FB}
    todas = redes._http(f"{redes.GRAPH}/me/accounts?fields=id,name,access_token&limit=50&access_token={tok}")[0].get("data", [])
    norm = {redes._norm(a) for a in alvo}
    # trava: nunca uma Pagina do portugues, mesmo que alguem a ponha em FB_PAGINA_<LG> por engano
    paginas = [pg for pg in todas if (redes._norm(pg.get("name")) in norm or pg.get("id") in alvo) and redes._norm(pg.get("name")) not in pt]
    if not paginas:
        raise RuntimeError(f"o token ainda nao enxerga a Pagina {lg.upper()} ({', '.join(alvo)}); enxerga: "
                           + ", ".join(pg.get("name", "?") for pg in todas)[:300])
    agora = datetime.now(timezone.utc)
    agendar = quando is not None and quando - agora > timedelta(minutes=20)  # a Meta pede folga minima para agendar
    versao = redes.GRAPH.rsplit("/", 1)[1]
    feitos, erros = [], []
    for pg in paginas:
        try:
            ptk = pg["access_token"]
            ini, _ = redes._http(f"{redes.GRAPH}/{pg['id']}/video_reels", {"upload_phase": "start", "access_token": ptk}, form=True)
            vid = ini["video_id"]
            up = ini.get("upload_url") or f"https://rupload.facebook.com/video-upload/{versao}/{vid}"
            redes._http(up, {}, cab={"Authorization": f"OAuth {ptk}", "file_url": url_9x16}, metodo="POST")
            fim_d = {"upload_phase": "finish", "video_id": vid, "description": texto[:2200], "access_token": ptk}
            if agendar:
                fim_d.update(video_state="SCHEDULED", scheduled_publish_time=str(int(quando.timestamp())))
            else:
                fim_d.update(video_state="PUBLISHED")
            fim, _ = redes._http(f"{redes.GRAPH}/{pg['id']}/video_reels", fim_d, form=True)
            if not fim.get("success", True):
                raise RuntimeError(str(fim)[:200])
            feitos.append({"pagina": pg["name"], "pagina_id": pg["id"], "video_id": vid,
                           "publica_em": quando.strftime("%Y-%m-%dT%H:%M:%SZ") if agendar else "agora"})
        except Exception as e:
            erros.append(f"{pg.get('name')}: {str(e)[:200]}")
    if not feitos:
        raise RuntimeError("Pagina do idioma nao publicou: " + " | ".join(erros)[:400])
    return {"status": "agendado" if agendar else "publicado", "paginas": feitos, "falhas": erros}


def texto_fb_versao(lg, rot, tema, dia, mat, home, art, cfg2):
    f, vt = FIXO[lg], VERSAO_TXT[lg]
    link = redes.utm(mat, "facebook", tema, dia, f"pagina_{lg}") if mat else redes.utm(art["link"], "facebook", tema, dia, f"pagina_{lg}")
    rot_mat = f["materia_lg"] if mat else f["materia"]
    mais = f"\n{f['mais']} {redes.utm(home, 'facebook', tema, dia, f'pagina_{lg}_home')}" if home else ""
    aviso = f["aviso"].get(tema, "")
    tag = re.sub(r"[^A-Za-zÀ-ú]", "", cfg2["nome"])
    return re.sub(r"\n{3,}", "\n\n", f"{rot['titulo_youtube'].strip()}\n\n{rot['descricao'].strip()}\n\n{rot_mat} {link}{mais}\n\n"
                  f"{aviso}\n{vt['sintetica']}\n\n#RedeGlobal #{tag} #{'Brazil' if lg == 'en' else 'Brasil'}")


class _ForaDoDia(Exception):
    pass


def versoes(it, dia, pasta: Path, nw, publicar_agora, pt_videos=None):
    """Monta (e publica, se publicar_agora) as versoes EN/ES do motion que acabou de sair em portugues."""
    tema, cfg, art = it["tema"], it["config"], it["artigo"]
    out = []
    lgs = versoes_ligadas()
    if not lgs:
        return out
    ctx = {"feitos": {}, "materia": {}, "home": {}}
    try:
        ctx = edge_i18n("contexto", dia=dia, artigo_id=art["id"])
    except Exception as e:  # sem contexto: segue com a trava pelo log local (nenhuma) e links em portugues
        log(tema, "versao: contexto i18n indisponivel:", str(e)[:200])
    hora = (datetime.now(timezone.utc) - timedelta(hours=3)).hour
    tarde = int(os.environ.get("VERSOES_TARDE") or 18)
    maxdia = int(os.environ.get("VERSOES_MAX_DIA") or 1)
    pt_yt = next((v.get("video_id") for v in (pt_videos or []) if v.get("formato") == "16x9" and v.get("video_id")), None)
    for lg in lgs:
        vt = VERSAO_TXT[lg]
        handle = (os.environ.get(f"CANAL_{lg.upper()}") or "").strip().lower()
        if publicar_agora and not eh_plantao(tema) and (ctx.get("feitos") or {}).get(lg, 0) >= maxdia:
            log(tema, lg, f"versao do dia ja saiu ({maxdia}/dia): pulando")
            continue
        if lg == "en" and publicar_agora and not eh_plantao(tema) and hora < tarde and tema not in TEMAS_EN_FOCO:
            cad = foco_en(art.get("id"))
            if not cad:
                log(tema, lg, f"EN espera Brasil, Poder e Vigilancia, Empresarial ou economia/geopolitica antes das {tarde}h: pulando")
                continue
            log(tema, lg, "EN: materia do caderno", cad)
        elif publicar_agora and not eh_plantao(tema) and tema not in versoes_temas() and hora < tarde:
            log(tema, lg, f"tema fora de VERSOES_TEMAS antes das {tarde}h: pulando (espera um tema preferido)")
            continue
        try:
            # sem canal do idioma ainda: monta e manda para a pasta do PC (bucket), so nao vai ao YouTube
            tem_canal = bool(handle) and handle in {k.lower() for k in json.loads(os.environ.get("YT_TOKENS") or "{}")}
            yt_dia = rodizio.pode(lg, "youtube")  # 01/01/2027: YouTube do idioma so nos dias dele
            fb_dia = rodizio.pode(lg, "facebook")
            if publicar_agora and not yt_dia and not fb_dia:
                log(tema, lg, "rodizio: nem YouTube nem Facebook do idioma hoje, versao pulada")
                continue
            r = edge("versao", lg=lg, roteiro=it["roteiro"])
            if not r.get("ok"):  # 28/12: a IA as vezes devolve JSON torto (ES do tema IA caiu assim); 2a tentativa antes de desistir
                log(tema, lg, "traducao reprovada na 1a tentativa, tentando de novo:", str(r.get("problemas") or r.get("erro"))[:150])
                time.sleep(20)
                r = edge("versao", lg=lg, roteiro=it["roteiro"])
            if not r.get("ok"):
                raise RuntimeError("traducao reprovada: " + "; ".join(str(x) for x in (r.get("problemas") or [r.get("erro", "?")]))[:300])
            rot = r["roteiro"]
            cfg2 = {**cfg, "nome": vt["nome"].get(tema, cfg["nome"]), "canal_handle": handle or cfg["canal_handle"],
                    "voz": re.sub(r"^[a-z]{2}-[A-Z]{2}", vt["locale"], cfg["voz"])}
            saidas, dados = montar({**it, "config": cfg2, "roteiro": rot}, dia, pasta / lg, nw, lg)
            (pasta / lg / "roteiro_versao.json").write_text(json.dumps(rot, ensure_ascii=False, indent=1), encoding="utf-8")
            item = {"idioma": lg, "canal": handle, "titulo": rot["titulo_youtube"], "duracao": dados["duracao"]}
            if not publicar_agora:
                out.append({**item, "status": "montado", "arquivos": [str(p) for p in saidas.values()]})
                continue
            # 21/12/2026 (Edson: "suba os videos em ingles e espanhol para a pasta motion canais rg"): arquivos no bucket
            # como <dia>/<tema>/<lg>_9x16.mp4, <lg>_16x9.mp4 e <lg>_capa_16x9.jpg; o baixar_motions.ps1 do PC leva para
            # a pasta <dia>_<hora>_<tema>_<lg>. Os mp4 saem do bucket em 3 dias (limpar), o _leve e a capa ficam.
            arq = bucket_versao(dia, tema, lg, saidas, pasta / lg)
            item.update(descricao=rot["descricao"], tags=rot.get("tags", []), arquivos=arq)
            # Facebook do idioma: independente do YouTube (sai mesmo sem canal YT) e nunca derruba nada
            fb = {}
            try:
                if not fb_dia:
                    raise _ForaDoDia()
                t_fb = (datetime.now(timezone.utc) + timedelta(minutes=5)) if eh_plantao(tema) else hora_nobre(lg, datetime.now(timezone.utc))
                fb = facebook_versao(lg, arq.get(f"{lg}_9x16.mp4"),
                                     texto_fb_versao(lg, rot, tema, dia, (ctx.get("materia") or {}).get(lg), (ctx.get("home") or {}).get(lg), art, cfg2),
                                     t_fb)
                log(tema, lg, "facebook:", fb.get("status"), ", ".join(p["pagina"] for p in fb.get("paginas", [])))
            except _ForaDoDia:
                fb = {"status": "pulado", "motivo": "fora do dia no rodizio"}
            except Exception as e:
                log(tema, lg, "facebook FALHOU:", str(e)[:300])
                fb = {"status": "falhou", "erro": str(e)[:300]}
                try:
                    edge("avisar", titulo=f"Facebook {lg.upper()} não publicou o motion", texto=f"{tema} {dia}: {str(e)[:300]}. YouTube e português seguem normais.")
                except Exception:
                    pass
            item["facebook"] = fb
            if tem_canal and not yt_dia:
                log(tema, lg, "YouTube do idioma fora do dia no rodizio: so arquivos e Facebook")
                out.append({**item, "status": "so_arquivos", "motivo": "rodizio"})
                continue
            if not tem_canal:
                log(tema, lg, "sem canal do idioma ainda: so arquivos para a pasta do PC")
                out.append({**item, "status": "so_arquivos"})
                continue
            f = FIXO[lg]
            ex = f"{handle.lstrip('@')}_{lg}"
            credito = f"{f['imagem']} {art.get('capa_credito')}." if art.get("capa_credito") else ""
            mat = (ctx.get("materia") or {}).get(lg)
            home = (ctx.get("home") or {}).get(lg)
            linha_mat = lambda fmt: ((f"{f['materia_lg']}\n{redes.utm(mat, 'youtube', tema, dia, ex + '_' + fmt)}" if mat else
                                      f"{f['materia']}\n{redes.utm(art['link'], 'youtube', tema, dia, ex + '_' + fmt)}")
                                     + "\n" + TG_CONVITE[lg])  # 25/12/2026: convite do Telegram do idioma, contado na porta youtube
            # sem convite de assinatura paga fora do Brasil ate o teste do PayPal em US$ (agenda, passo 8)
            # 24/12/2026 (plano YouTube, acao 1): o link da casa EN/ES tambem leva UTM, para contar as visitas vindas dos canais do idioma
            linha_mais = f"{f['mais']} {redes.utm(home, 'youtube', tema, dia, ex + '_home')}" if home else ""
            desc = lambda fmt: (f"{rot['descricao']}\n\n{linha_mat(fmt)}\n\n{linha_mais}\n\n{app_txt('youtube', tema, dia, ex + '_' + fmt, lg)}{f['aviso'].get(tema, '')}\n{credito}\n{vt['sintetica']}\n\n"
                                f"#RedeGlobal #{re.sub(r'[^A-Za-zÀ-ú]', '', cfg2['nome'])} #Brazil")
            tags = [limpa(x) for x in rot.get("tags", [])][:12] + ["Rede Global", cfg2["nome"], "Brazil" if lg == "en" else "Brasil"]
            yt = youtube(handle)
            agora = datetime.now(timezone.utc)
            iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%S.000Z")
            t16 = (agora + timedelta(minutes=5)) if eh_plantao(tema) else hora_nobre(lg, agora)  # plantao: noticia quente sai ja
            t9 = t16 + timedelta(minutes=40)
            pod = podcast_yt.episodio_recente(yt, lg, log)  # episodio semanal EN/ES (domingo): 16:9 com link clicavel
            v1 = subir(yt, saidas["16x9"], rot["titulo_youtube"], podcast_yt.linha_short(lg, pod) + re.sub(r"\n{3,}", "\n\n", desc("video")), tags, iso(t16), pasta / lg / "thumb_16x9.jpg", None, vt["lingua"])
            v2 = subir(yt, saidas["9x16"], rot["titulo_youtube"][:88] + " #shorts", podcast_yt.linha_short(lg, pod) + re.sub(r"\n{3,}", "\n\n", desc("short")) + " #shorts", tags, iso(t9), None, None, vt["lingua"])
            log(tema, lg, handle, "agendado", v1, iso(t16), v2, iso(t9))
            site = {}
            for vid, fmt, quando, mp4 in ((v1, "16x9", t16, arq.get(f"{lg}_16x9_leve.mp4")), (v2, "9x16", t9, arq.get(f"{lg}_9x16.mp4"))):
                try:  # aba Videos internacionais (/en/videos, /es/videos); aparece so na hora em que o YouTube solta
                    site[fmt] = edge_i18n("site", idioma=lg, artigo_id=art["id"], titulo=rot["titulo_youtube"], descricao=rot["descricao"],
                                          youtube_id=vid, video_mp4_url=mp4, thumbnail_url=arq.get(f"{lg}_capa_16x9.jpg"),
                                          duracao=dados["duracao"], short=(fmt == "9x16"), publicado_em=iso(quando), pt_youtube_id=pt_yt).get("id")
                except Exception as e:  # o site e extra: nunca derruba a versao
                    log(tema, lg, "site i18n falhou:", str(e)[:200])
                    site[fmt] = "erro: " + str(e)[:150]
            out.append({**item, "status": "publicado", "site": site,
                        "youtube": [{"formato": "16x9", "video_id": v1, "publica_em": iso(t16)},
                                    {"formato": "9x16", "video_id": v2, "publica_em": iso(t9), **({"podcast": pod} if pod else {})}]})
        except Exception as e:  # nunca derruba o motion em portugues
            log(tema, "versao", lg, "FALHOU:", str(e)[:300])
            out.append({"idioma": lg, "canal": handle, "status": "falhou", "erro": str(e)[:400]})
            if publicar_agora:
                try:
                    edge("avisar", titulo=f"Versão {lg.upper()} do motion não saiu", texto=f"{tema} {dia}: {str(e)[:300]}. O motion em português saiu normal.")
                except Exception:
                    pass
    return out


# ------------------------------------------------------------------ principal
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dia")
    ap.add_argument("--tema")
    ap.add_argument("--sem-publicar", action="store_true")
    ap.add_argument("--saida", default="saida")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--max", type=int, default=1, help="motions por rodada (grade de 2 em 2 horas = 1)")
    ap.add_argument("--checar-redes", action="store_true", help="so confere as credenciais das redes, sem publicar nada")
    a = ap.parse_args()
    if a.checar_redes:
        r = redes.checar(edge)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        sys.exit(0 if all(v.get("ok") or v.get("pulado") for v in r.values()) else 1)
    dia = a.dia or dia_brt()
    saida = Path(a.saida)
    esc = edge("escolher", dia=dia)
    # 01/01/2027: temas cujo canal do YouTube publica hoje vao na frente; os outros completam a grade so no site, app e redes
    yt_hoje = set(rodizio.yt_pt_hoje(dia if a.dia else None))
    if yt_hoje:
        esc["itens"].sort(key=lambda it: 0 if str((it.get("config") or {}).get("canal_handle") or "").lower() in yt_hoje else 1)
    relatorio = {"dia": dia, "itens": []}
    hora = (datetime.now(timezone.utc) - timedelta(hours=3)).hour
    feitos = 0
    tentativas = 0
    tentados = set()  # 28/12: os 3 temas do plantao podem trazer a mesma materia na mesma rodada
    for it in esc["itens"]:
        if a.tema and it["tema"] != a.tema:
            continue
        if feitos >= a.max or tentativas >= a.max + 1:
            break
        if it["tema"] == "geopolitica" and not a.dia and hora < 14:
            relatorio["itens"].append({"tema": it["tema"], "status": "pulado", "motivo": "geopolitica sai a partir das 14h"})
            continue
        if it.get("pulado"):
            log(it["tema"], "pulado:", it["pulado"])
            relatorio["itens"].append({"tema": it["tema"], "status": "pulado", "motivo": it["pulado"]})
            continue
        art = it["artigo"]
        if art["id"] in tentados:
            relatorio["itens"].append({"tema": it["tema"], "status": "pulado", "motivo": "materia ja tentada nesta rodada"})
            continue
        if not str(art.get("thumbnail_url") or "").startswith("http"):
            # 24/12/2026: materia recem-publicada ainda sem capa (o cron de capas grava em ate 10 min). Em 22/12 23h04 isso
            # derrubou o tema economia com "unknown url type: ''" (log 17). Agora pula sem registrar falha; sai na proxima rodada.
            log(it["tema"], "pulado: materia ainda sem capa:", art["titulo"])
            relatorio["itens"].append({"tema": it["tema"], "status": "pulado", "motivo": "materia ainda sem capa"})
            continue
        log(it["tema"], "artigo:", art["titulo"])
        tentados.add(art["id"])
        tentativas += 1
        try:
            r = edge("roteiro", artigo_id=art["id"])
            if not r.get("ok"):
                raise RuntimeError("conferencia de fatos reprovou: " + "; ".join(r.get("problemas") or [r.get("erro", "?")]))
            it["roteiro"] = r["roteiro"]
            saidas, dados = montar(it, dia, saida / it["tema"], a.workers)
            ab = abertura_b(it, dia, saida / it["tema"], a.workers)  # 22/12/2026: teste A/B (None = so A)
            if ab and ab["v16x9"] == "B":
                saidas = {**saidas, "16x9": ab["saidas"]["16x9"]}
                shutil.copy(ab["pasta"] / "thumb_16x9.jpg", saida / it["tema"] / "thumb_16x9.jpg")
            # 21/12: so conta a rodada depois do video pronto. Se a conferencia ou o layout reprovarem um tema,
            # a mesma rodada tenta o proximo tema (no maximo 2 tentativas), em vez de terminar sem publicar nada.
            feitos += 1
            if a.sem_publicar:
                relatorio["itens"].append({"tema": it["tema"], "status": "montado", "artigo": art["titulo"],
                                           "arquivos": [str(p) for p in saidas.values()] + ([str(p) for p in ab["saidas"].values()] if ab else []),
                                           "versoes": versoes(it, dia, saida / it["tema"], a.workers, False)})
                continue
            videos = publicar(it, saidas, dados, saida / it["tema"])
            # fase 2: as outras redes. Nunca derruba o YouTube; cada rede pausa sozinha se falhar 3x.
            outras = redes.distribuir(edge, it, saidas, dados, saida / it["tema"], dia, videos, ab)
            vers = versoes(it, dia, saida / it["tema"], a.workers, True, videos)  # 21/12/2026: EN e ES nos canais do idioma (VERSOES)
            edge("registrar", dia=dia, tema=it["tema"], artigo_id=art["id"], status="publicado", roteiro=r["roteiro"],
                 videos={"youtube": videos, "redes": outras, "cta_ini": next(c["ini"] for c in dados["cenas"] if c["tipo"] == "cta"), "duracao": dados["duracao"],
                         "titulo": limpa(r["roteiro"]["titulo_youtube"]), "run_id": os.environ.get("GITHUB_RUN_ID"),
                         **({"versoes": vers} if vers else {}), **({"ab": ab_registro(ab, outras)} if ab else {})})
            relatorio["itens"].append({"tema": it["tema"], "status": "publicado", "artigo": art["titulo"], "videos": videos, "redes": outras})
        except Exception as e:
            log(it["tema"], "FALHOU:", e)
            relatorio["itens"].append({"tema": it["tema"], "status": "falhou", "erro": str(e)[:500]})
            if not a.sem_publicar:
                edge("registrar", dia=dia, tema=it["tema"], artigo_id=art["id"], status="falhou", erro=str(e)[:1500])
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "relatorio.json").write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    if any(i["status"] == "falhou" for i in relatorio["itens"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
