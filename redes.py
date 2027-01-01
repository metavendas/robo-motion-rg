"""Distribuicao do motion do dia nas outras redes (fase 2 do robo, 21/12/2026).

Depois do YouTube, cada motion vai para:
  Instagram @metavendas (Reel) . 6 Paginas do Facebook (Reel, texto variado e espacado) . Threads
  LinkedIn (perfil) . Telegram RG (som so nos 2 primeiros do dia) . Site (pagina Videos, que tambem
  entra sozinha no e-mail diario) . App Rede Global (grupo Rede Global Debate, push so nos 2 primeiros)
  . pacote no Telegram privado do Edson: perfil pessoal do Facebook (video + foto 4:5 + texto + 1o comentario com link),
    TikTok, Kwai e Bilibili (nenhum deles permite robo; ele posta). Paginas do Facebook: so 2 (PAGINAS_FB).

Regras: uma rede que falha NAO derruba as outras nem o YouTube; 3 falhas seguidas pausam aquela rede
(tabela robo_motion_destino) e o Edson e avisado no Telegram. Os videos sobem para o bucket publico
robo-motion do Supabase porque Instagram, Threads e Facebook buscam o arquivo por URL publica.

Segredos (variaveis de ambiente, opcionais: rede sem segredo e pulada):
  META_TOKEN       token do usuario do sistema PublicadorRG (Instagram + Paginas), nao vence
  THREADS_TOKEN    token inicial do Threads (o robo renova e guarda o novo no Supabase)
  LINKEDIN_TOKEN   token do LinkedIn (60 dias, sem renovacao) + LINKEDIN_EXPIRA (AAAA-MM-DD)
"""
import json, os, re, subprocess, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import rodizio

BRT = timezone(timedelta(hours=-3))

GRAPH = "https://graph.facebook.com/" + os.environ.get("META_GRAPH_VERSAO", "v24.0")
THREADS = "https://graph.threads.net/v1.0"
EDGE_APP = "https://jaumxizczfkuitqrgbhp.supabase.co/functions/v1/robo-motion-app"
HASHTAGS = {
    "saude": ["#saude", "#bemestar", "#qualidadedevida", "#nutricao"],
    "economia": ["#economia", "#dinheiro", "#financas", "#brasil"],
    "trabalho": ["#trabalho", "#carreira", "#empreendedorismo", "#emprego"],
    "geopolitica": ["#geopolitica", "#mundo", "#noticias", "#internacional"],
    "ia": ["#inteligenciaartificial", "#tecnologia", "#educacao", "#IA"],
    "especialistas": ["#ciencia", "#tecnologia", "#especialistas", "#futuro"],
}
# 01/01/2027: destinos do robo que entram no rodizio (site, app e o pacote do Edson saem todo dia)
RODIZIO_CANAL = {"telegram": "telegram", "instagram": "instagram", "threads": "threads", "linkedin": "linkedin", "facebook": "facebook"}
PAGINAS_FB = ["Conhecimento é Poder", "Canal Metavendas Brazil"]


def _norm(n):
    return re.sub(r"\s+", " ", str(n or "")).strip().lower()


# aberturas diferentes por Pagina do Facebook (mesmo video em 6 Paginas nao pode ter o mesmo texto)
ABERTURAS = ["A notícia do dia em 1 minuto:", "Você viu isso?", "Em 1 minuto, o que importa:",
             "Para entender rápido:", "Resumo da Rede Global:", "Fique por dentro:"]


# Assinatura (fecho de todo motion). "reais" ate o PayPal em dolar ser confirmado; depois: ASSINATURA_MOEDAS="reais ou dólar"
SITE_ASSINAR = "https://www.redeglobaldecomunicacao.com.br/"
MEIOS = {"youtube": "video", "instagram": "social", "facebook": "social", "threads": "social", "linkedin": "social",
         "telegram": "mensageiro", "app": "app", "site": "site", "tiktok": "social", "kwai": "social", "bilibili": "social"}


def moedas():
    return (os.environ.get("ASSINATURA_MOEDAS") or "reais").strip()


def preco():
    """Oferta no fecho (aprovada pelo Edson 21/12/2026): preco da assinatura mensal do site (lido em /planos: R$ 24,99/mes).
    Trocar sem mexer no codigo: gh variable set ASSINATURA_PRECO --body "R$ 19,99 por mês" (e ASSINATURA_PRECO_FALA)."""
    return (os.environ.get("ASSINATURA_PRECO") or "R$ 24,99 por mês").strip()


def preco_fala():
    return (os.environ.get("ASSINATURA_PRECO_FALA") or "24 reais e 99 centavos por mês").strip()


def oferta():
    return f"Assine nosso conteúdo por {preco()}"


def acervo():
    """Linha do acervo no fecho (pedido do Edson 21/12). Numero conferido no banco: tabela videos tinha 415 ativos em 21/12/2026.
    Trocar sem mexer no codigo: gh variable set ASSINATURA_ACERVO --body "Mais de N vídeos no acervo" (vazio = padrao)."""
    return (os.environ.get("ASSINATURA_ACERVO") or "Mais de 400 vídeos no acervo").strip()


# ------------------------------------------------------------------ estreia do programa ao vivo
# Pedido do Edson 21/12/2026: todo motion termina anunciando a estreia do "Rede Global Responde" (ao vivo,
# 01.01.2027 13h00, de segunda a sexta) com o link da agenda /lives. O anuncio sai SOZINHO ate o inicio da estreia
# e para sozinho depois (nao precisa mexer no codigo). Desligar antes: gh variable set ESTREIA_DESLIGADA --body sim
ESTREIA = {"nome": "Rede Global Responde", "quando": datetime(2027, 1, 1, 13, 0, tzinfo=BRT),
           "grade": "De segunda a sexta, às 13h", "url": "https://www.redeglobaldecomunicacao.com.br/lives",
           "url_tela": "redeglobaldecomunicacao.com.br/lives"}


def estreia(agora=None):
    """Dados do anuncio ou None quando ja passou (ou desligado). Na vespera e no dia, a fala muda para amanha/hoje."""
    if (os.environ.get("ESTREIA_DESLIGADA") or "").strip().lower() in ("sim", "1", "true"):
        return None
    agora = (agora or datetime.now(timezone.utc)).astimezone(BRT)
    q = ESTREIA["quando"]
    if agora >= q:
        return None
    faltam = (q.date() - agora.date()).days
    quando_fala = {0: "hoje", 1: "amanhã, dia primeiro de janeiro"}.get(faltam, "dia primeiro de janeiro")
    quando_tela = {0: "ESTREIA HOJE · 13H00", 1: "ESTREIA AMANHÃ · 01.01.2027"}.get(faltam, "ESTREIA 01.01.2027 · 13H00")
    return {**{k: v for k, v in ESTREIA.items() if k != "quando"}, "quando_tela": quando_tela,
            "fala": f"Não perca: {ESTREIA['nome']}, ao vivo, de segunda a sexta, às 13 horas. "
                    f"Estreia {quando_fala}. Agenda no site, em barra lives."}


def estreia_txt(rede, tema, dia, extra=""):
    """Linha do anuncio nos textos das redes ('' depois da estreia)."""
    e = estreia()
    if not e:
        return ""
    return (f"🔴 Estreia ao vivo: {e['nome']}, 01.01.2027 às 13h00. {e['grade']}. "
            f"Agenda: {utm(e['url'], rede, tema, dia, (extra + '_lives').strip('_') if extra else 'lives')}")


def utm(url, rede, tema, dia, extra=""):
    """Link com rastreio por rede: utm_source=rede, utm_medium=tipo, utm_campaign=motion_<tema>, utm_content=<dia>[_<extra>].
    No site, cada clique (e cada assinatura) mostra de qual rede, tema e dia veio."""
    pr = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(pr.query) if not k.startswith("utm_")]
    cont = re.sub(r"[^a-z0-9_-]+", "-", f"{dia}_{extra}".lower()).strip("-_") if extra else dia
    q += [("utm_source", rede), ("utm_medium", MEIOS.get(rede, "social")), ("utm_campaign", f"motion_{tema}"), ("utm_content", cont)]
    return urllib.parse.urlunsplit((pr.scheme, pr.netloc, pr.path, urllib.parse.urlencode(q), pr.fragment))


def assinar_txt(rede, tema, dia, extra=""):
    return f"{oferta()} ({acervo().lower()}): acesse {utm(SITE_ASSINAR, rede, tema, dia, extra)} e clique em Assine Já."


class SemSegredo(Exception):
    pass


def _log(*a):
    print(time.strftime("%H:%M:%S"), "[redes]", *a, flush=True)


def _http(url, dados=None, metodo=None, cab=None, form=False, timeout=120):
    cab = dict(cab or {})
    corpo = None
    if dados is not None:
        if form:
            corpo = urllib.parse.urlencode(dados).encode()
            cab.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            corpo = json.dumps(dados).encode()
            cab.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=corpo, headers=cab, method=metodo or ("POST" if corpo is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read().decode() or "{}"
            return json.loads(txt), dict(r.headers)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]}: {e.read().decode(errors='replace')[:300]}")


def _sem_token(url):
    return re.sub(r"access_token=[^&]+", "access_token=***", url)


# ------------------------------------------------------------------ arquivos
def capa_diaria(pasta: Path, video_9x16):
    """Capa 9:16 do motion diario (25/12/2026): titulo do dados.json em letra grande no padrao da serie, fundo = quadro
    do proprio video. Passa pela trava; se o fundo atrapalhar a leitura, refaz em fundo liso; se ainda reprovar, PARA."""
    import capa as _capa
    d = json.loads((pasta / "dados.json").read_text(encoding="utf-8"))
    t = _capa.partes_do_titulo(d.get("titulo", ""))
    rot = f"Rede Global · {d.get('tema', {}).get('nome', '')}".strip(" ·")
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video_9x16)],
                               capture_output=True, text=True, check=True).stdout.strip() or 30)
    fundo = pasta / "fundo_capa_9x16.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{dur * 0.35:.2f}", "-i", str(video_9x16), "-frames:v", "1",
                    str(fundo)], check=True)
    saida = pasta / "capa_9x16.jpg"
    # 25/12/2026 (Edson: "faca a capa bonita"): 1a opcao = foto real da propria materia (foto_capa.jpg, baixada em
    # robo.montar, 1280 px, ja conferida contra o assunto e com credito na descricao). Sem foto boa, segue como antes.
    tentativas = [(fundo, None), (None, None)]
    foto = pasta / "foto_capa.jpg"
    try:
        okf, mot = _capa.foto_ok(foto) if foto.exists() else (False, "materia sem foto propria")
    except Exception as e:
        okf, mot = False, str(e)[:100]
    _log("capa 9:16: foto da materia", "serve" if okf else "nao serve: " + mot)
    if okf:
        tentativas.insert(0, (None, foto))
    for f, ft in tentativas:
        try:
            _capa.gerar(saida, "9x16", f, rot, t["antes"], t["numero"], t["depois"], t["pergunta"], foto=ft)
            ok, motivos, med = _capa.conferir(saida, "9x16", quadro0=video_9x16)
        except Exception as e:
            if not ft:
                raise
            ok, motivos, med = False, [f"erro com foto: {str(e)[:100]}"], {}
        _log("capa 9:16", "com foto" if ft else "sem foto", "aprovada" if ok else "reprovada", med, "; ".join(motivos))
        if ok:
            return saida
    raise RuntimeError("TRAVA DA CAPA reprovou a capa 9:16 do motion: " + "; ".join(motivos))


def preparar_arquivos(edge, saidas, pasta: Path, dia, tema, saidas_b=None):
    """Gera as versoes leves e sobe tudo ao bucket publico. Devolve {nome: url_publica}.
    saidas_b (22/12/2026, teste A/B): 9:16 com a abertura B vira 9x16_b e 9x16_b_leve. Se falhar, segue sem a B."""
    # 25/12/2026: capa propria 9:16 (cover do Reel) + capa nos 2 primeiros quadros do 9:16 (TikTok/Buffer usa o quadro 0)
    capa9 = capa_diaria(pasta, saidas["9x16"])
    com_capa = pasta / "9x16_com_capa.mp4"
    import capa as _capa
    _capa.capa_no_inicio(saidas["9x16"], capa9, com_capa, crf="18", maxrate=None)
    saidas = {**saidas, "9x16": com_capa}
    if saidas_b and saidas_b.get("9x16"):  # a abertura B (teste A/B, vai ao TikTok em alguns dias) tambem abre com a capa
        try:
            b_capa = pasta / "9x16_b_com_capa.mp4"
            _capa.capa_no_inicio(saidas_b["9x16"], capa9, b_capa, crf="18", maxrate=None)
            saidas_b = {**saidas_b, "9x16": b_capa}
        except Exception as e:
            _log("abertura B: capa no inicio falhou (segue sem):", str(e)[:150])
    # versao "redes" do 9:16 (1080x1920, ate ~4,5 Mbps = ~35 MB por minuto): cabe no limite de upload do Supabase
    # e e o que Instagram/Threads/Facebook recomendam. Versoes leves (720p, ~5 MB): Telegram, app e site.
    perfis = {"9x16": (saidas["9x16"], None, "23", "-maxrate", "4500k", "-bufsize", "9000k", "160k"),
              "9x16_leve": (saidas["9x16"], "720:1280", "27", None, None, None, None, "112k"),
              "16x9_leve": (saidas["16x9"], "1280:720", "27", None, None, None, None, "112k")}
    arquivos = {}
    for nome, (orig, esc, crf, f1, v1, f2, v2, ab) in perfis.items():
        dest = pasta / f"rede_{nome}.mp4"
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(orig)] + (["-vf", f"scale={esc}"] if esc else []) + \
              ["-c:v", "libx264", "-preset", "medium", "-crf", crf] + ([f1, v1, f2, v2] if f1 else []) + \
              ["-c:a", "aac", "-b:a", ab, "-movflags", "+faststart", str(dest)]
        subprocess.run(cmd, check=True)
        arquivos[nome] = dest
    if saidas_b and saidas_b.get("9x16"):
        try:
            for nome, esc, crf, extra, ab_ in (("9x16_b", None, "23", ["-maxrate", "4500k", "-bufsize", "9000k"], "160k"),
                                               ("9x16_b_leve", "720:1280", "27", [], "112k")):
                dest = pasta / f"rede_{nome}.mp4"
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(saidas_b["9x16"])] + (["-vf", f"scale={esc}"] if esc else []) +
                               ["-c:v", "libx264", "-preset", "medium", "-crf", crf] + extra + ["-c:a", "aac", "-b:a", ab_, "-movflags", "+faststart", str(dest)], check=True)
                arquivos[nome] = dest
        except Exception as e:
            _log("abertura B: copia leve falhou (segue so com A):", str(e)[:150])
    arquivos["capa_16x9"] = pasta / "thumb_16x9.jpg"
    arquivos["capa_9x16"] = capa9
    if (pasta / "foto_4x5.jpg").exists():
        arquivos["capa_foto"] = pasta / "foto_4x5.jpg"
    urls = {}
    for nome, arq in arquivos.items():
        ext = "jpg" if nome.startswith("capa") else "mp4"
        try:
            u = edge("upload_url", caminho=f"{dia}/{tema}/{nome}.{ext}")
            req = urllib.request.Request(u["upload"], data=Path(arq).read_bytes(), method="PUT",
                                         headers={"Content-Type": "image/jpeg" if ext == "jpg" else "video/mp4", "x-upsert": "true"})
            with urllib.request.urlopen(req, timeout=600) as r:
                r.read()
            urls[nome] = u["publico"]
        except Exception as e:
            if "_b" not in nome:  # so a abertura B pode faltar sem derrubar a rodada
                raise
            _log("abertura B: upload falhou (segue so com A):", str(e)[:150])
    _log("arquivos no bucket:", ", ".join(f"{k} {Path(v).stat().st_size // 1024} KB" for k, v in arquivos.items()))
    return urls


# ------------------------------------------------------------------ textos
def textos(item, link, dia):
    tema, cfg, rot = item["tema"], item["config"], item["roteiro"]
    L = lambda rede, extra="": utm(link, rede, tema, dia, extra)      # materia com rastreio por rede
    A = lambda rede, extra="": assinar_txt(rede, tema, dia, extra)   # chamada de assinatura com rastreio
    E = lambda rede, extra="": (lambda x: f"\n\n{x}" if x else "")(estreia_txt(rede, tema, dia, extra))  # estreia ao vivo (some sozinho)
    est = estreia()
    E_tg = (f"\n🔴 <a href=\"{_esc(utm(est['url'], 'telegram', tema, dia, 'lives'))}\">Estreia ao vivo: {est['nome']}, 01.01.2027 às 13h00</a> "
            f"({est['grade'].lower()})") if est else ""
    titulo = rot["titulo_youtube"].strip()
    desc = rot["descricao"].strip()
    tags = HASHTAGS.get(tema, []) + ["#redeglobal"]
    pontos = [f"• {p['tela'].strip()}" for p in rot["pontos"]]
    # Reel do Instagram (21/12/2026): 2 a 3 palavras que o publico busca no comeco + 3 a 5 hashtags
    busca = " · ".join(w.strip().capitalize() for w in (rot.get("tags") or [])[:3] if w.strip())
    perfil = (f"{titulo}\n\n{desc}\n\n{oferta()}. Link no primeiro comentário.\n\n" + " ".join(tags[:4]))
    return {
        "titulo": titulo, "descricao": desc, "tags": tags,
        # Instagram nao tem link clicavel na legenda: o texto aponta o site e o Assine Ja (link da bio)
        "reel": f"{titulo}\n{busca}\n\n{desc}\n\nMatéria completa no site da Rede Global (link na bio).\n"
                f"{oferta()} ({acervo().lower()}): redeglobaldecomunicacao.com.br, botão Assine Já."
                + (f"\n🔴 Estreia ao vivo: {est['nome']}, 01.01.2027 às 13h00. {est['grade']}. Agenda em redeglobaldecomunicacao.com.br/lives." if est else "")
                + "\n\n" + " ".join(tags),
        "facebook": lambda i: (f"{ABERTURAS[i % len(ABERTURAS)]} {titulo}\n\n{desc}\n\nMatéria completa: {L('facebook', f'pagina{i + 1}')}\n\n"
                               f"{A('facebook', f'pagina{i + 1}')}{E('facebook', f'pagina{i + 1}')}\n\n" + " ".join(tags[:3])),
        "threads": (f"{titulo}\n\n{desc}"[:300] + f"\n\nMatéria completa: {L('threads')}")[:500],
        "linkedin": (f"{titulo}\n\n{desc}\n\n" + "\n".join(pontos) + f"\n\nMatéria completa no jornal Rede Global: {L('linkedin')}\n\n"
                     f"{A('linkedin')}{E('linkedin')}\n\n" + " ".join(tags)),
        "telegram": _tg_legenda(titulo, desc, f"\n\n▶️ <a href=\"{_esc(L('telegram'))}\">Matéria completa no site</a>\n"
                                f"⭐ <a href=\"{_esc(utm(SITE_ASSINAR, 'telegram', tema, dia))}\">{_esc(oferta())}</a> (botão Assine Já){E_tg}", tags),
        "app": f"🎬 {titulo}\n\n{desc}\n\nMatéria completa: {L('app')}{E('app')}",
        "site_desc": f"{desc}\n\n{L('site')}",
        "pacote": (f"PACOTE PARA POSTAR ({cfg['nome']})\nVídeo 9:16 e foto acima.\n\n"
                   f"— FACEBOOK, SEU PERFIL (o único que paga) —\nPoste o vídeo como Reel e, em outro horário, a foto.\n"
                   f"Texto (sem link, o Facebook entrega menos post com link):\n{perfil}\n\n"
                   f"1º comentário (cole logo depois de postar):\nMatéria completa: {utm(link, 'facebook', tema, dia, 'fb_perfil')}\n"
                   f"{oferta()}: {utm(SITE_ASSINAR, 'facebook', tema, dia, 'fb_perfil_assine')}{E('facebook', 'fb_perfil')}\n\n"
                   f"— TIKTOK, KWAI E BILIBILI —\n"
                   f"Link da bio do TikTok (com rastreio): {utm(SITE_ASSINAR, 'tiktok', 'bio', 'perfil')}\n\n"
                   f"— TIKTOK —\n{titulo} {' '.join(tags)} #fyp #noticias\n\n"
                   f"— KWAI —\n{titulo}\n{desc[:150]}\n{' '.join(tags)} #kwai\n\n"
                   f"— BILIBILI —\nTítulo: {titulo[:80]}\nDescrição: {desc}\nMatéria: {L('bilibili')}\n{A('bilibili')}\nTags: {', '.join(t[1:] for t in tags)}"),
    }


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _visivel(html):
    """Tamanho que o Telegram conta na legenda (depois de tirar as tags e desfazer &amp; etc.)."""
    t = re.sub(r"<[^>]+>", "", html)
    return len(t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&"))


def _tg_legenda(titulo, desc, meio, tags, limite=1000):
    """21/12/2026: a legenda do canal passava de 1024 e a Edge cortava no meio de uma tag <a> (HTTP 500).
    Agora fica abaixo de 1000 caracteres visiveis: as hashtags saem primeiro, depois a descricao encurta na frase."""
    def monta(d, tg):
        return f"<b>{_esc(titulo)}</b>\n\n{_esc(d)}{meio}" + (("\n\n" + " ".join(tg)) if tg else "")
    tg = list(tags)
    while tg and _visivel(monta(desc, tg)) > limite:
        tg.pop()
    d = desc
    while _visivel(monta(d, tg)) > limite and len(d) > 80:
        corte = d[:-1].rfind(". ")
        d = (d[:corte + 1] if corte > 60 else d[:len(d) - 40].rstrip() + "…")
    return monta(d, tg)


# ------------------------------------------------------------------ redes
IG_PRIORIDADE = ("geopolitica", "economia")
IG_OUTROS = ("saude", "ia", "trabalho", "especialistas")


def ig_tema_hoje(cfg, tema, dia):
    """27/12/2026, ordem do Edson: no Instagram geopolitica e economia tem mais audiencia (medido: alcance medio
    85 da geopolitica contra 45 dos outros temas desde 13/12). Os temas de prioridade saem todo dia; os outros
    continuam saindo (nao parar, so diminuir), em rodizio: cada um a cada N dias, com deslocamento por tema
    para que saia ~1 por dia. Trocar sem codigo: config do destino instagram no banco,
    {"prioridade": [...], "outros": [...], "outros_cada_n_dias": 3}; 1 = volta a postar todos todo dia."""
    prio = cfg.get("prioridade") or IG_PRIORIDADE
    if tema in prio or str(tema).startswith("plantao"):  # 28/12: Plantao Geopolitico (3/dia) sai sempre, como a geopolitica
        return True, "prioridade"
    n = int(cfg.get("outros_cada_n_dias", 3) or 1)
    if n <= 1:
        return True, "todos"
    outros = list(cfg.get("outros") or IG_OUTROS)
    desloc = outros.index(tema) if tema in outros else 0
    try:
        k = datetime.fromisoformat(str(dia)[:10]).toordinal()
    except Exception:
        k = datetime.now(timezone.utc).toordinal()
    return (k + desloc) % n == 0, f"rodizio 1 a cada {n} dias"


def instagram(cfg, urls, txt):
    tok, ig = os.environ["META_TOKEN"].strip(), cfg.get("ig_id", "17841404618162610")
    # 25/12/2026: sem cover_url o Instagram usa o 1o quadro como capa (os Reels da serie sairam pretos, so com o rotulo).
    # Regra do Edson: todo motion sai com capa propria. Sem capa_9x16 aprovada, o Reel NAO sai (a trava esta em capa.py).
    garantir_capa(urls, txt.get("reel", ""))
    c, _ = _http(f"{GRAPH}/{ig}/media", {"media_type": "REELS", "video_url": urls["9x16"], "caption": txt["reel"][:2200],
                                         "cover_url": urls["capa_9x16"], "share_to_feed": "true", "access_token": tok}, form=True)
    cid = c["id"]
    for _ in range(60):
        st, _ = _http(f"{GRAPH}/{cid}?fields=status_code,status&access_token={tok}")
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"instagram processou com erro: {st.get('status')}")
        time.sleep(10)
    else:
        raise RuntimeError("instagram nao terminou de processar em 10 min")
    p, _ = _http(f"{GRAPH}/{ig}/media_publish", {"creation_id": cid, "access_token": tok}, form=True)
    link = ""
    try:
        link = _http(f"{GRAPH}/{p['id']}?fields=permalink&access_token={tok}")[0].get("permalink", "")
    except Exception:
        pass
    return {"id": p["id"], "link": link}


def garantir_capa(urls, texto):
    """Todo Reel sai com capa propria (25/12/2026). Quem chama sem capa_9x16 (gastro, assinar, comunicado) ganha uma capa
    automatica: 1a linha do texto em letra grande sobre um quadro do proprio video, conferida pela trava e enviada ao
    bucket. Se a trava reprovar, levanta erro e o Reel NAO sai com o quadro 0."""
    if urls.get("capa_9x16"):
        return urls["capa_9x16"]
    import tempfile, hashlib
    import capa as _capa
    titulo = next((l.strip() for l in str(texto).splitlines() if l.strip()), "Rede Global")
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        video = t / "v.mp4"
        urllib.request.urlretrieve(urls["9x16"], video)
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                   capture_output=True, text=True, check=True).stdout.strip() or 20)
        fundo = t / "f.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{dur * 0.35:.2f}", "-i", str(video), "-frames:v", "1", str(fundo)], check=True)
        p = _capa.partes_do_titulo(titulo)
        saida, motivos = t / "capa_9x16.jpg", []
        for f in (fundo, None):
            _capa.gerar(saida, "9x16", f, "Rede Global", p["antes"], p["numero"], p["depois"], p["pergunta"])
            ok, motivos, _ = _capa.conferir(saida, "9x16", quadro0=video)
            if ok:
                break
        else:
            raise RuntimeError("TRAVA DA CAPA reprovou a capa automatica: " + "; ".join(motivos))
        dados = saida.read_bytes()
        nome = f"{datetime.now(timezone.utc):%Y-%m-%d}/capas/capa_{hashlib.md5(dados).hexdigest()[:12]}.jpg"
        import robo as _robo  # import tardio: robo importa redes
        u = _robo.edge("upload_url", caminho=nome)
        req = urllib.request.Request(u["upload"], data=dados, method="PUT", headers={"Content-Type": "image/jpeg", "x-upsert": "true"})
        with urllib.request.urlopen(req, timeout=120) as r:
            r.read()
    urls["capa_9x16"] = u["publico"]
    _log("capa automatica:", titulo[:60], "->", nome)
    return urls["capa_9x16"]


def fb_capa(video_id, page_token, capa_url):
    """25/12/2026: capa propria no Reel da Pagina (POST /{video}/thumbnails, is_preferred). Nunca derruba a publicacao:
    o video ja abre com a capa nos 2 primeiros quadros, entao sem isto o Facebook ainda mostra a capa certa."""
    if not capa_url:
        return "sem_capa"
    try:
        img = urllib.request.urlopen(capa_url, timeout=60).read()
        lim = "----rgcapa" + str(int(time.time()))
        corpo = (f"--{lim}\r\nContent-Disposition: form-data; name=\"is_preferred\"\r\n\r\ntrue\r\n"
                 f"--{lim}\r\nContent-Disposition: form-data; name=\"access_token\"\r\n\r\n{page_token}\r\n"
                 f"--{lim}\r\nContent-Disposition: form-data; name=\"source\"; filename=\"capa.jpg\"\r\n"
                 f"Content-Type: image/jpeg\r\n\r\n").encode() + img + f"\r\n--{lim}--\r\n".encode()
        for tentativa in range(3):  # o video recem-publicado pode ainda estar processando
            try:
                req = urllib.request.Request(f"{GRAPH}/{video_id}/thumbnails", data=corpo, method="POST",
                                             headers={"Content-Type": f"multipart/form-data; boundary={lim}"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    return "ok" if json.loads(r.read()).get("success") else "recusada"
            except Exception as e:
                if tentativa == 2:
                    raise
                time.sleep(20)
    except Exception as e:
        _log("facebook: capa nao aplicada (o video ja abre com a capa):", str(e)[:160])
        return "falhou"


def facebook(cfg, urls, txt, pagina_b=None):
    tok = os.environ["META_TOKEN"].strip()
    todas = _http(f"{GRAPH}/me/accounts?fields=id,name,access_token&limit=50&access_token={tok}")[0].get("data", [])
    # 21/12/2026 (Edson aprovou): so 2 Paginas recebem o motion. Nome EXATO (ha "Conhecimento é Poder 4" e "Canal Metavendas
    # Brazil 3/5/6", que ficam de fora). Trocar sem mexer no codigo: config {"paginas": [...]} do destino facebook no banco.
    alvo = [_norm(n) for n in (cfg.get("paginas") or PAGINAS_FB)]
    paginas = [pg for pg in todas if _norm(pg.get("name")) in alvo or pg.get("id") in (cfg.get("paginas") or [])]
    if not paginas:
        raise RuntimeError("o token nao enxerga as Paginas escolhidas: " + ", ".join(pg.get("name", "?") for pg in todas))
    feitos, erros = [], []
    versao = GRAPH.rsplit("/", 1)[1]
    for i, pg in enumerate(paginas):
        try:
            pt = pg["access_token"]
            ini, _ = _http(f"{GRAPH}/{pg['id']}/video_reels", {"upload_phase": "start", "access_token": pt}, form=True)
            vid = ini["video_id"]
            up = ini.get("upload_url") or f"https://rupload.facebook.com/video-upload/{versao}/{vid}"
            # teste A/B (22/12/2026): a Pagina de indice pagina_b recebe a abertura B; troca a cada dia
            var = "B" if pagina_b is not None and i % 2 == pagina_b and urls.get("9x16_b") else "A"
            _http(up, {}, cab={"Authorization": f"OAuth {pt}", "file_url": urls["9x16_b"] if var == "B" else urls["9x16"]}, metodo="POST")
            fim, _ = _http(f"{GRAPH}/{pg['id']}/video_reels", {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                                                             "description": txt["facebook"](i)[:2200], "access_token": pt}, form=True)
            if not fim.get("success", True):
                raise RuntimeError(str(fim)[:200])
            try:
                garantir_capa(urls, txt["facebook"](i) if callable(txt.get("facebook")) else txt.get("facebook", ""))
            except Exception as e:
                _log("facebook: sem capa propria:", str(e)[:160])
            capa_ok = fb_capa(vid, pt, urls.get("capa_9x16"))
            feitos.append({"pagina": pg["name"], "video_id": vid, "capa": capa_ok, **({"variante": var} if pagina_b is not None else {})})
            _log("facebook ok:", pg["name"])
        except Exception as e:
            erros.append(f"{pg.get('name')}: {str(e)[:160]}")
            _log("facebook falhou:", pg.get("name"), str(e)[:160])
        if i < len(paginas) - 1:
            time.sleep(int(cfg.get("intervalo_s", 60)))
    if not feitos:
        raise RuntimeError("nenhuma Pagina publicou: " + " | ".join(erros)[:400])
    return {"paginas": feitos, "falhas": erros}


def _threads_token(edge):
    tok = (edge("segredo_get", chave="robo_threads_token").get("valor") or os.environ.get("THREADS_TOKEN", "")).strip()
    if not tok:
        raise SemSegredo("THREADS_TOKEN")
    em = edge("segredo_get", chave="robo_threads_token_em").get("valor") or ""
    velho = not em or datetime.now(timezone.utc) - datetime.fromisoformat(em) > timedelta(days=6)
    if velho:  # token de 60 dias: renova toda semana e guarda o novo no Supabase
        try:
            r, _ = _http(f"{THREADS.rsplit('/', 1)[0]}/refresh_access_token?grant_type=th_refresh_token&access_token={tok}")
            if r.get("access_token"):
                tok = r["access_token"]
                edge("segredo_set", chave="robo_threads_token", valor=tok)
                edge("segredo_set", chave="robo_threads_token_em", valor=datetime.now(timezone.utc).isoformat())
                _log("threads: token renovado")
        except Exception as e:
            _log("threads: renovacao falhou (segue com o atual):", str(e)[:150])
    return tok


def threads(edge, urls, txt):
    tok = _threads_token(edge)
    c, _ = _http(f"{THREADS}/me/threads", {"media_type": "VIDEO", "video_url": urls["9x16"], "text": txt["threads"], "access_token": tok}, form=True)
    cid = c["id"]
    for _ in range(60):
        st, _ = _http(f"{THREADS}/{cid}?fields=status,error_message&access_token={tok}")
        if st.get("status") == "FINISHED":
            break
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"threads processou com erro: {st.get('error_message')}")
        time.sleep(10)
    else:
        raise RuntimeError("threads nao terminou de processar em 10 min")
    p, _ = _http(f"{THREADS}/me/threads_publish", {"creation_id": cid, "access_token": tok}, form=True)
    return {"id": p["id"]}


def _li_versoes():
    agora = datetime.now(timezone.utc)
    vs = []
    for k in range(1, 9):  # LinkedIn exige versao AAAAMM; tenta da mais nova para tras
        m = (agora.year * 12 + agora.month - 1) - k
        vs.append(f"{m // 12}{m % 12 + 1:02d}")
    return [os.environ["LINKEDIN_VERSAO"]] + vs if os.environ.get("LINKEDIN_VERSAO") else vs


def _li_escapar(s):  # caracteres reservados do campo commentary
    return re.sub(r"([\\|{}@\[\]()<>#*_~])", r"\\\1", s)


def linkedin(edge, saidas, txt, link):
    tok = os.environ["LINKEDIN_TOKEN"].strip()
    _avisar_validade_linkedin(edge)
    sub = _http("https://api.linkedin.com/v2/userinfo", cab={"Authorization": f"Bearer {tok}"})[0]["sub"]
    autor = f"urn:li:person:{sub}"
    ultimo = ""
    for ver in _li_versoes():
        cab = {"Authorization": f"Bearer {tok}", "LinkedIn-Version": ver, "X-Restli-Protocol-Version": "2.0.0"}
        mp4 = Path(saidas["16x9"])
        try:
            ini, _ = _http("https://api.linkedin.com/rest/videos?action=initializeUpload",
                           {"initializeUploadRequest": {"owner": autor, "fileSizeBytes": mp4.stat().st_size,
                                                        "uploadCaptions": False, "uploadThumbnail": False}}, cab=cab)
        except RuntimeError as e:
            ultimo = str(e)
            if "VERSION" in ultimo.upper() or "426" in ultimo:
                continue
            raise
        v = ini["value"]
        dados = mp4.read_bytes()
        etags = []
        for parte in v["uploadInstructions"]:
            req = urllib.request.Request(parte["uploadUrl"], data=dados[parte["firstByte"]:parte["lastByte"] + 1], method="PUT",
                                         headers={"Content-Type": "application/octet-stream"})
            with urllib.request.urlopen(req, timeout=600) as r:
                etags.append(r.headers.get("ETag"))
        _http("https://api.linkedin.com/rest/videos?action=finalizeUpload",
              {"finalizeUploadRequest": {"video": v["video"], "uploadToken": v.get("uploadToken", ""), "uploadedPartIds": etags}}, cab=cab)
        for _ in range(40):  # espera o LinkedIn processar
            st, _ = _http(f"https://api.linkedin.com/rest/videos/{urllib.parse.quote(v['video'])}", cab=cab)
            if st.get("status") == "AVAILABLE":
                break
            if st.get("status") == "PROCESSING_FAILED":
                raise RuntimeError("linkedin nao processou o video")
            time.sleep(10)
        req = urllib.request.Request("https://api.linkedin.com/rest/posts", method="POST", headers={**cab, "Content-Type": "application/json"},
                                     data=json.dumps({"author": autor, "commentary": _li_escapar(txt["linkedin"])[:2900], "visibility": "PUBLIC",
                                                      "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [], "thirdPartyDistributionChannels": []},
                                                      "content": {"media": {"title": txt["titulo"][:200], "id": v["video"]}},
                                                      "lifecycleState": "PUBLISHED", "isReshareDisabledByAuthor": False}).encode())
        with urllib.request.urlopen(req, timeout=120) as r:
            return {"post": r.headers.get("x-restli-id", ""), "versao": ver}
    raise RuntimeError("nenhuma versao da API do LinkedIn aceitou: " + ultimo[:200])


def _avisar_validade_linkedin(edge):
    exp = os.environ.get("LINKEDIN_EXPIRA", "")
    if not exp:
        return
    faltam = (datetime.fromisoformat(exp).date() - datetime.now(timezone.utc).date()).days
    hora = (datetime.now(timezone.utc) - timedelta(hours=3)).hour
    if faltam <= 7 and hora < 10:  # 1 aviso por dia, na primeira rodada
        edge("avisar", titulo=f"Token do LinkedIn vence em {max(faltam, 0)} dia(s)",
             texto="Gere um novo no LinkedIn (Token Generator do app RG Motion Diario), salve em Documents\\robo-youtube\\linkedin_token.txt e rode segredos-redes.ps1.",
             urgente=faltam <= 2)


def telegram_canal(edge, urls, txt, com_som):
    return edge("telegram", para="canal", video_url=urls["9x16_leve"], texto=txt["telegram"], silencioso=not com_som)


def ligar_relacionado(yt_videos):
    """Mudanca 1: a API do YouTube NAO tem campo para o "video relacionado" do Short (so o Studio tem).
    O robo escolhe o longo certo e manda ao Edson o link direto do Short no Studio: 1 toque para ligar."""
    linhas = []
    for v in yt_videos:
        r = v.get("relacionado")
        if v.get("formato") == "9x16" and r:
            linhas.append(f"🔗 LIGAR O SHORT AO VÍDEO LONGO ({v['canal']})\n1) Abra: https://studio.youtube.com/video/{v['video_id']}/edit\n"
                          f"2) Em \"Vídeo relacionado\", escolha: {r['titulo']} (youtu.be/{r['id']})\n3) Salvar.")
    return "\n\n".join(linhas)


def pacote_edson(edge, urls, txt, relacionado=""):
    extra = (relacionado + "\n\n" if relacionado else "") + txt["pacote"]
    return edge("telegram", para="edson", video_url=urls.get("9x16_b_leve") or urls["9x16_leve"], foto_url=urls.get("capa_foto"),
                texto="📦 Pacote do dia: seu perfil do Facebook, TikTok, Kwai e Bilibili", silencioso=False, texto_extra=extra)


def site(edge, item, urls, txt, yt_id, duracao):
    return edge("site", tema=("geopolitica" if str(item["tema"]).startswith("plantao") else item["tema"]), titulo=txt["titulo"], descricao=txt["site_desc"],
                youtube_id=yt_id, video_url=urls["16x9_leve"], capa_url=urls["capa_16x9"], duracao=duracao,
                tags=[t.lstrip("#") for t in txt["tags"]])


def app(cfg, urls, txt, push):
    req = urllib.request.Request(EDGE_APP, method="POST", headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()},
                                 data=json.dumps({"video_url": urls["9x16_leve"], "texto": txt["app"], "push": push,
                                                  "conversa_id": cfg.get("conversa_id"), "nome": "motion-rede-global.mp4"}).encode())
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            j = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"app HTTP {e.code}: {e.read().decode(errors='replace')[:200]}")
    if not j.get("ok"):
        raise RuntimeError(f"app: {j.get('erro')}")
    return j


# ------------------------------------------------------------------ orquestra
def distribuir(edge, item, saidas, dados, pasta, dia, yt_videos, ab=None):
    """Publica nas redes ligadas. Nunca levanta excecao: devolve {rede: resultado ou erro}."""
    res = {}
    try:
        d = edge("destinos", dia=dia)
    except Exception as e:
        return {"erro_geral": f"destinos: {e}"}
    dest = {x["destino"]: x for x in d["destinos"]}
    antes = d["publicados_hoje"]  # motions ja publicados hoje ANTES deste
    com_som = antes < 2
    try:
        urls = preparar_arquivos(edge, saidas, pasta, dia, item["tema"], (ab or {}).get("saidas"))
    except Exception as e:
        return {"erro_geral": f"arquivos: {str(e)[:300]}"}
    res["arquivos"] = urls
    link = item["artigo"]["link"]
    txt = textos(item, link, dia)
    yt_principal = next((v["video_id"] for v in yt_videos if v["formato"] == "16x9" and v["canal"] == "@redeglobaldecomunicacao"), None) or next((v["video_id"] for v in yt_videos if v["formato"] == "16x9"), None)

    passos = [
        ("site", lambda c: site(edge, item, urls, txt, yt_principal, dados["duracao"]), None),
        ("telegram", lambda c: telegram_canal(edge, urls, txt, com_som), None),
        ("app", lambda c: app(c, urls, txt, com_som), "ROBO_MOTION_KEY"),
        ("instagram", lambda c: instagram(c, urls, txt), "META_TOKEN"),
        ("threads", lambda c: threads(edge, urls, txt), None),
        ("linkedin", lambda c: linkedin(edge, saidas, txt, link), "LINKEDIN_TOKEN"),
        ("facebook", lambda c: facebook(c, urls, txt, (ab or {}).get("pagina_b")), "META_TOKEN"),
        ("tiktok", lambda c: pacote_edson(edge, urls, txt, rel), None),
    ]
    rel = ligar_relacionado(yt_videos)
    if rel and not (dest.get("tiktok") or {}).get("ativo"):  # sem o pacote no Telegram, o aviso vai pelo sininho
        try:
            edge("avisar", titulo="Ligar o Short ao vídeo longo", texto=rel)
        except Exception as e:
            _log("aviso do relacionado falhou:", e)
    for nome, fn, segredo in passos:
        info = dest.get(nome)
        if not info or not info["ativo"] or info["pausado"]:
            res[nome] = {"pulado": "desligado ou pausado"}
            continue
        if nome in RODIZIO_CANAL and not rodizio.pode("pt", RODIZIO_CANAL[nome]):
            res[nome] = {"pulado": "fora do dia no rodizio"}  # 01/01/2027: rodizio de canais
            continue
        if segredo and not os.environ.get(segredo, "").strip():
            res[nome] = {"pulado": f"sem segredo {segredo}"}
            continue
        if nome == "instagram":
            vai, motivo = ig_tema_hoje(info.get("config") or {}, item["tema"], dia)
            if not vai:
                res[nome] = {"pulado": f"tema fora da prioridade do Instagram hoje ({motivo})"}
                continue
        try:
            r = fn(info.get("config") or {})
            res[nome] = {"ok": True, **(r if isinstance(r, dict) else {})}
            edge("destino_resultado", destino=nome, ok=True)
            _log(nome, "ok")
        except SemSegredo as e:
            res[nome] = {"pulado": f"sem segredo {e}"}
        except Exception as e:
            msg = _sem_token(str(e))[:500]
            res[nome] = {"ok": False, "erro": msg}
            _log(nome, "FALHOU:", msg)
            try:
                edge("destino_resultado", destino=nome, ok=False, erro=msg)
            except Exception:
                pass
    try:
        edge("limpar", dias=3)
    except Exception as e:
        _log("limpeza falhou:", e)
    return res


def checar(edge):
    """Confere as credenciais de cada rede SEM publicar nada (so leitura). Avisa o Edson no Telegram privado."""
    r = {}
    def passo(nome, fn, segredo=None):
        if segredo and not os.environ.get(segredo, "").strip():
            r[nome] = {"pulado": f"sem segredo {segredo}"}
            return
        try:
            r[nome] = {"ok": True, **fn()}
        except SemSegredo as e:
            r[nome] = {"pulado": f"sem segredo {e}"}
        except Exception as e:
            r[nome] = {"ok": False, "erro": _sem_token(str(e))[:300]}
    meta = lambda: os.environ["META_TOKEN"].strip()
    passo("instagram", lambda: {"conta": _http(f"{GRAPH}/17841404618162610?fields=username&access_token={meta()}")[0].get("username")}, "META_TOKEN")
    passo("facebook", lambda: {"paginas": [p["name"] for p in _http(f"{GRAPH}/me/accounts?fields=name&limit=50&access_token={meta()}")[0].get("data", [])]}, "META_TOKEN")
    passo("threads", lambda: {"conta": _http(f"{THREADS}/me?fields=username&access_token={_threads_token(edge)}")[0].get("username")})
    passo("linkedin", lambda: {"nome": _http("https://api.linkedin.com/v2/userinfo", cab={"Authorization": f"Bearer {os.environ['LINKEDIN_TOKEN'].strip()}"})[0].get("name"),
                               "vence": os.environ.get("LINKEDIN_EXPIRA", "?")}, "LINKEDIN_TOKEN")
    passo("destinos", lambda: {"redes": {d["destino"]: ("ligada" if d["ativo"] and not d["pausado"] else "desligada") for d in edge("destinos")["destinos"]}})
    linhas = [f"{'✅' if v.get('ok') else ('⏭️' if v.get('pulado') else '❌')} {k}: " +
              json.dumps({x: y for x, y in v.items() if x != 'ok'}, ensure_ascii=False)[:180] for k, v in r.items()]
    try:
        edge("avisar", titulo="Conferência das redes do robô", texto="\n".join(linhas))
    except Exception:
        pass
    return r
