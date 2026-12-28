"""Programação diária da Rede Global (25/12/2026).

Todo dia: pede ao banco a grade do dia (Edge programacao-dia, que lê publicacao_roteiro), desenha o cartão 4:5 e o
Story 9:16 de cada idioma e publica:
  PT: Telegram (canal), Facebook (Páginas do PAGINAS_FB), Threads @metavendas e Story do Instagram @metavendas
  EN/ES: Facebook da Página do idioma (Instagram, Threads e Telegram EN/ES ainda não existem)
Trava: só publica se app_segredos.programacao_publicar_ligado = 'true' E o workflow pedir publicar=sim.
Fora disso manda a PRÉVIA (artes + textos) só para o Telegram do Edson e não toca em canal nenhum.
Env: ROBO_MOTION_KEY, META_TOKEN, IDIOMAS (pt | en,es | pt,en,es), PUBLICAR (sim|nao), DIA (opcional AAAA-MM-DD).
"""
import json, os, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

SUPA = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1"
GRAPH = "https://graph.facebook.com/" + os.environ.get("META_GRAPH_VERSAO", "v24.0")
THREADS = "https://graph.threads.net/v1.0"
IG_ID = os.environ.get("IG_ID", "17841404618162610")  # @metavendas
PAGINAS = {"pt": ["Conhecimento é Poder", "Canal Metavendas Brazil"],
           "en": ["Rede Global News Brazil"], "es": ["Rede Global Noticias Brasil"]}
FONTES = Path(__file__).resolve().parent / "render" / "fonts"
OURO, BRANCO, CINZA = (255, 176, 32), (238, 242, 249), (154, 168, 194)


def _log(*a):
    print("[programacao]", *a, flush=True)


def _http(url, dados=None, metodo=None, cab=None, form=False, timeout=90):
    cab = dict(cab or {})
    corpo = None
    if dados is not None:
        if form:
            corpo = urllib.parse.urlencode(dados).encode()
            cab.setdefault("Content-Type", "application/x-www-form-urlencoded")
        else:
            corpo = json.dumps(dados).encode()
            cab.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=corpo, method=metodo or ("POST" if corpo is not None else "GET"), headers=cab)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            t = r.read().decode() or "{}"
            return json.loads(t) if t.strip().startswith(("{", "[")) else {"texto": t}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode()[:300]}")


def edge(nome, acao, **kw):
    return _http(f"{SUPA}/{nome}", {"acao": acao, **kw}, cab={"x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})


# ---------- arte ----------
def fonte(peso, px):
    nome = {900: "InterDisplay-Black.otf", 800: "InterDisplay-ExtraBold.otf", 700: "InterDisplay-Bold.otf",
            600: "InterDisplay-SemiBold.otf"}[peso]
    p = FONTES / nome
    if not p.exists():
        p = FONTES / "InterDisplay-Bold.otf"
    return ImageFont.truetype(str(p), px)


def _quebra(d, texto, f, largura):
    linhas, atual = [], ""
    for pal in texto.replace(" am", "\u00a0am").replace(" pm", "\u00a0pm").split(" "):  # hora e am/pm nunca se separam
        prova = (atual + " " + pal).strip()
        if d.textlength(prova, font=f) <= largura:
            atual = prova
        else:
            if atual:
                linhas.append(atual)
            atual = pal
    if atual:
        linhas.append(atual)
    return linhas


def _fundo(w, h):
    # degradê azul-noite do Jornal (mesma família da prévia aprovada)
    topo, base = (13, 27, 58), (5, 8, 16)
    col = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / (h - 1)
        col.putpixel((0, y), tuple(int(topo[i] + (base[i] - topo[i]) * t) for i in range(3)))
    return col.resize((w, h))


def desenhar(g, formato, saida):
    """g = grade de um idioma (dados do banco). formato '9x16' (Story) ou '4x5' (cartão do feed)."""
    w, h = (1080, 1920) if formato == "9x16" else (1080, 1350)
    im = _fundo(w, h)
    d = ImageDraw.Draw(im)
    m = 90
    d.rectangle([0, 0, w, 14], fill=OURO)
    y = 150 if formato == "9x16" else 100
    simb = Path(__file__).resolve().parent / "render" / "simbolo_fundo_escuro.png"
    if simb.exists():  # símbolo da marca, se estiver no repositório
        s_im = Image.open(simb).convert("RGBA"); s_im.thumbnail((64, 64))
        im.paste(s_im, (m, y - 10), s_im); d.text((m + 84, y), g["story"]["marca"], font=fonte(800, 40), fill=OURO)
    else:
        d.text((m, y), g["story"]["marca"], font=fonte(800, 40), fill=OURO)
    y += 80
    ft = fonte(900, 96 if formato == "9x16" else 84)
    for ln in _quebra(d, g["story"]["titulo"], ft, w - 2 * m):
        d.text((m, y), ln, font=ft, fill=BRANCO)
        y += int(ft.size * 1.08)
    y += 16
    d.text((m, y), g["dia_rotulo"], font=fonte(600, 46), fill=CINZA)
    y += 150 if formato == "9x16" else 120
    story = formato == "9x16"
    topo_lista, limite = y, h - 240

    def _montar(itens):
        for reduz in range(0, 24, 3):  # diminui a letra até a grade caber
            fh, fx = fonte(800, (52 if story else 42) - reduz), fonte(600, (48 if story else 40) - reduz)
            gap, sep = (62 if story else 44) - reduz, (34 if story else 24)
            col_h = min(max((d.textlength(i["hora"], font=fh) for i in itens), default=0), 300 if story else 280)
            blocos, yy = [], topo_lista
            for it in itens:
                hl = _quebra(d, it["hora"], fh, col_h + 2)
                tl = _quebra(d, it["texto"], fx, w - 2 * m - col_h - 40)
                alt = max(len(hl) * int(fh.size * 1.2), len(tl) * int(fx.size * 1.25))
                blocos.append((yy, hl, tl)); yy += alt + gap
            if yy <= limite:
                return fh, fx, sep, col_h, blocos
        return None

    # 27/12: a grade cresceu (podcast, Livro Aberto, Caderno, vídeos extras) e o EN caiu com "grade nao coube".
    # Agora a arte NUNCA derruba o robô: 1) tudo; 2) sem os itens de outros dias da semana; 3) os primeiros
    # itens do dia + uma linha "+N na página". O texto do post e a página continuam com a grade inteira.
    todos = g["itens"]
    hoje = [i for i in todos if not i.get("semanal")]
    mais = {"en": "more on the full schedule", "es": "más en la programación completa"}.get(g.get("idioma"), "na programação completa")
    r = _montar(todos) or _montar(hoje)
    k = len(hoje)
    while r is None and k > 1:
        k -= 1
        r = _montar(hoje[:k] + [{"hora": "+" + str(len(hoje) - k), "texto": mais}])
    if r is None:
        raise RuntimeError(f"grade nao coube no {formato}")
    fh, fx, sep, col_h, blocos = r
    for (y0, hl, tl) in blocos:
        d.line([m, y0 - sep, w - m, y0 - sep], fill=(38, 50, 74), width=2)
        for k, ln in enumerate(hl):
            d.text((m, y0 + k * int(fh.size * 1.2)), ln, font=fh, fill=OURO)
        for k, ln in enumerate(tl):
            d.text((m + col_h + 40, y0 + k * int(fx.size * 1.25)), ln, font=fx, fill=BRANCO)
    url = g["url"].replace("https://www.", "")
    d.text((m, h - 210), g["story"]["rodape"], font=fonte(600, 36), fill=CINZA)
    d.text((m, h - 150), url, font=fonte(700, 38 if len(url) < 44 else 32), fill=OURO)
    d.rectangle([0, h - 14, w, h], fill=OURO)
    im.save(saida, "JPEG", quality=92)
    return saida


def subir(caminho_local, dia, nome):
    u = edge("robo-motion", "upload_url", caminho=f"{dia}/programacao/{nome}.jpg")
    with open(caminho_local, "rb") as f:
        req = urllib.request.Request(u["upload"], data=f.read(), method="PUT", headers={"Content-Type": "image/jpeg", "x-upsert": "true"})
        urllib.request.urlopen(req, timeout=60).read()
    # 28/12: o arquivo e regravado com o mesmo nome (x-upsert) e o Telegram guarda a falha de busca por URL
    # ("failed to get HTTP URL content" repetiu no PT de 28/12). Um ?v= por envio faz cada rodada ser uma URL nova.
    return u["publico"] + f"?v={int(time.time())}"


# ---------- publicação (só com a trava ligada) ----------
def _norm(n):
    return unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower().strip()


def facebook_foto(lg, foto, texto):
    tok = os.environ["META_TOKEN"].strip()
    todas = _http(f"{GRAPH}/me/accounts?fields=id,name,access_token&limit=50&access_token={tok}").get("data", [])
    alvo = [_norm(n) for n in PAGINAS[lg]]
    paginas = [p for p in todas if _norm(p.get("name")) in alvo]  # nome EXATO: nunca cai em Página de outro idioma
    if not paginas:
        raise RuntimeError("token nao enxerga as Paginas de " + lg)
    feitos = []
    for p in paginas:
        r = _http(f"{GRAPH}/{p['id']}/photos", {"url": foto, "caption": texto[:2000], "access_token": p["access_token"]}, form=True)
        feitos.append({"pagina": p["name"], "id": r.get("post_id") or r.get("id")})
    return {"ok": True, "paginas": feitos}


def threads_foto(foto, texto):
    tok = (edge("robo-motion", "segredo_get", chave="robo_threads_token").get("valor") or "").strip()
    c = _http(f"{THREADS}/me/threads", {"media_type": "IMAGE", "image_url": foto, "text": texto[:500], "access_token": tok}, form=True)
    time.sleep(20)
    p = _http(f"{THREADS}/me/threads_publish", {"creation_id": c["id"], "access_token": tok}, form=True)
    return {"ok": True, "id": p.get("id")}


def instagram_story(foto):
    tok = os.environ["META_TOKEN"].strip()
    c = _http(f"{GRAPH}/{IG_ID}/media", {"media_type": "STORIES", "image_url": foto, "access_token": tok}, form=True)
    for _ in range(30):
        st = _http(f"{GRAPH}/{c['id']}?fields=status_code&access_token={tok}")
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError("story com erro: " + str(st))
        time.sleep(5)
    p = _http(f"{GRAPH}/{IG_ID}/media_publish", {"creation_id": c["id"], "access_token": tok}, form=True)
    return {"ok": True, "id": p.get("id")}


def main():
    idiomas = [x.strip() for x in os.environ.get("IDIOMAS", "pt").split(",") if x.strip()]
    pedir = os.environ.get("PUBLICAR", "nao").lower() == "sim"
    m = edge("programacao-dia", "montar", dia=os.environ.get("DIA") or None)
    if not m.get("ok"):
        raise SystemExit("montar falhou: " + str(m))
    dia, ligado = m["dia"], bool(m.get("publicar_ligado"))
    publicar = pedir and ligado
    _log("dia", dia, "idiomas", idiomas, "publicar" if publicar else f"PREVIA (pedido={pedir}, trava_banco={ligado})")
    pasta = Path("saida_programacao"); pasta.mkdir(exist_ok=True)
    falhas = []
    for lg in idiomas:
        g = m["grade"][lg]
        if not g["itens"]:
            _log(lg, "sem itens, pulado"); continue
        story = subir(desenhar(g, "9x16", pasta / f"story_{lg}.jpg"), dia, f"story_{lg}")
        cartao = subir(desenhar(g, "4x5", pasta / f"cartao_{lg}.jpg"), dia, f"cartao_{lg}")
        texto = g["cartao"] + "\n" + g["url"] + f"?utm_source=programacao&utm_medium=social&utm_campaign=programacao_{lg}"
        if not publicar:
            r = edge("programacao-dia", "telegram_foto", para="edson", foto_url=cartao, texto=f"PRÉVIA {lg.upper()} (nada publicado)\n\n" + g["cartao"])
            edge("programacao-dia", "telegram_foto", para="edson", foto_url=story, texto=f"Story {lg.upper()}")
            _log(lg, "previa ao Edson:", r)
            continue
        passos = [("facebook", lambda: facebook_foto(lg, cartao, texto))]
        if lg == "pt":
            passos += [("telegram", lambda: edge("programacao-dia", "telegram_foto", para="canal", foto_url=cartao, texto=texto)),
                       ("threads", lambda: threads_foto(cartao, texto)),
                       ("instagram_story", lambda: instagram_story(story))]
        else:  # 27/12: canais Telegram EN/ES também recebem a programação do idioma
            passos += [("telegram", lambda: edge("programacao-dia", "telegram_foto", para="canal_" + lg, foto_url=cartao, texto=texto))]
        ja = g.get("publicado") or {}
        ok_canais = []
        for canal, fn in passos:
            if (ja.get(canal) or {}).get("ok"):
                _log(lg, canal, "ja publicado hoje, pulado"); ok_canais.append(canal); continue
            try:
                res = fn()
                if res.get("ok") is False:
                    raise RuntimeError(res.get("erro"))
            except Exception as e:
                res = {"ok": False, "erro": str(e)[:300]}
                falhas.append(f"{lg}/{canal}: {res['erro']}")
            edge("programacao-dia", "registrar", dia=dia, idioma=lg, canal=canal, resultado=res)
            _log(lg, canal, res)
            if res.get("ok") is not False:
                ok_canais.append(canal)
        # 27/12 (Edson: "sempre que iniciar o dia informe para mim a programação do dia"): a programação do
        # idioma chega ao Telegram privado dele, com som, junto com onde ela foi publicada.
        nomes = {"facebook": "Facebook", "telegram": "Telegram", "threads": "Threads", "instagram_story": "Story do Instagram"}
        onde = ", ".join(nomes.get(c, c) for c in ok_canais) or "nenhum canal (ver falhas)"
        try:
            edge("programacao-dia", "telegram_foto", para="edson", foto_url=cartao,
                 texto=("Bom dia, Edson. " if lg == "pt" else "") + f"Programação de hoje em {lg.upper()}, publicada em: {onde}.\n\n" + g["cartao"])
        except Exception as e:
            _log(lg, "aviso ao Edson falhou", e)
    if falhas:
        edge("programacao-dia", "telegram_foto", para="edson", foto_url=story, texto="Programação: falhas\n" + "\n".join(falhas)[:900])
        sys.exit(1)


if __name__ == "__main__":
    main()
