"""Podcast diario da Rede Global (24/12/2026). PT todo dia; EN e ES uma vez por semana. Estreia 29/12/2026.

Pedido do Edson (24/12): "prepara a aba podcasts do site para alimentar estes canais automaticamente" e, depois de ouvir
as apresentacoes, "perfeito pode produzir". Publicacao direta (regra 4, excecao do ciclo diario): ninguem ouve um a um,
entao o proprio robo confere antes de publicar e NAO publica se algo reprovar (avisa o Edson e para).

Fluxo: Edge robo-motion (podcast_pauta -> podcast_roteiro, com as travas de vacina, numero, acusacao sem fonte e checagem
de fatos) -> voz Chirp 3 HD por bloco (acao voz) -> trilha por codigo abaixando sob a voz -> -16 LUFS -> MP3 ->
CONFERENCIA (volume, pico, silencio, duracao e pronuncia por Whisper contra o roteiro) -> capa 1400x1400 e video 16:9 ->
upload no bucket robo-motion (arquivos *_leve e capa_*, que a limpeza de 3 dias nao apaga) -> podcast_registrar
(linha em podcasts com audio_url, video_url, capa e guid; entra na aba Podcasts e nos feeds /pt /en /es, que Spotify,
Apple e Amazon leem sozinhos).

YouTube (25/12/2026, podcast_yt.py): depois do site e dos feeds, o episodio vai ao canal RG do idioma (PODCAST_CANAL_PT,
CANAL_EN, CANAL_ES) e entra na playlist "Podcast"; o motion do mesmo dia aponta para ele. Falha no YouTube nunca desfaz
o episodio do site/feeds: so avisa. Segredos opcionais: YT_CLIENT_SECRET e YT_TOKENS (os mesmos do robo de motions).

Uso: python podcast.py --idioma pt|en|es [--dia AAAA-MM-DD] [--sem-publicar] [--refazer] [--saida pasta]
Segredo: ROBO_MOTION_KEY (o mesmo do robo de motions).
"""
import argparse, base64, json, os, re, subprocess, sys, time, unicodedata, urllib.request
from pathlib import Path

EDGE = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion"
SITE = "https://www.redeglobaldecomunicacao.com.br"
AQUI = Path(__file__).resolve().parent
FONTES = AQUI / "render" / "fonts"

# Voz: a mesma familia das apresentacoes aprovadas pelo Edson em 24/12 (Chirp 3 HD Charon).
CFG = {
    "pt": {"voz": "pt-BR-Chirp3-HD-Charon", "whisper": "pt", "selo": "REDE GLOBAL  ·  PODCAST",
           "abre": "Você está ouvindo o pódcast da Rede Global, o jornal em áudio que mostra o que está por trás da notícia.",
           "fecha": "Este foi o pódcast da Rede Global. A matéria completa, com as fontes, está no link da descrição. Até amanhã.",
           "leia": "Leia a matéria completa, com as fontes:", "assine": "Assine a Rede Global:"},
    "en": {"voz": "en-US-Chirp3-HD-Charon", "whisper": "en", "selo": "REDE GLOBAL NEWS  ·  PODCAST",
           "abre": "You're listening to Rede Global News, the podcast that shows you what's behind the headlines.",
           "fecha": "That was Rede Global News. The full story, with sources, is linked in the description. See you next week.",
           "leia": "Read the full story, with sources:", "assine": "Subscribe to Rede Global:"},
    "es": {"voz": "es-US-Chirp3-HD-Charon", "whisper": "es", "selo": "REDE GLOBAL NOTICIAS  ·  PODCAST",
           "abre": "Estás escuchando Rede Global Noticias, el pódcast que muestra lo que hay detrás de la noticia.",
           "fecha": "Esto fue Rede Global Noticias. La nota completa, con las fuentes, está en el enlace de la descripción. Hasta la próxima semana.",
           "leia": "Lee la nota completa, con las fuentes:", "assine": "Suscríbete a Rede Global:"},
}
# Conferencia: limites medidos para fala de noticia (Chirp + Whisper small). Reprovou = nao publica.
WER_MAX_TOTAL = 0.15
WER_MAX_BLOCO = 0.30
LUFS_ALVO, LUFS_TOL, PICO_MAX = -16.0, 1.5, -1.0
SILENCIO_MAX_S = 2.5
DUR_MIN, DUR_MAX = 100, 480


def log(*a):
    print(time.strftime("%H:%M:%S"), "[podcast]", *a, flush=True)


def edge(acao, **corpo):
    req = urllib.request.Request(EDGE, data=json.dumps({"acao": acao, **corpo}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ.get("ROBO_MOTION_KEY", "").strip()})
    for tent in range(3):
        try:
            with urllib.request.urlopen(req, timeout=400) as r:
                j = json.load(r)
            if j.get("ok") is False and acao not in ("podcast_roteiro", "podcast_pauta"):
                raise RuntimeError(j.get("erro"))
            return j
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:300]
            if tent == 2:
                raise RuntimeError(f"edge {acao} HTTP {e.code}: {msg}")
        except Exception as e:
            if tent == 2:
                raise
            log("edge", acao, "falhou, tentando de novo:", e)
        time.sleep(10 * (tent + 1))


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} falhou: {r.stderr[-800:]}")
    return r.stdout + r.stderr


def dur(p):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip())


def dia_brt():
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() - 3 * 3600))


def para_voz(txt, lg):
    """Pronuncia da casa: "podcast" se fala "pódcást" (regra 13 do Edson). R$ por extenso evita leitura errada."""
    t = re.sub(r"\bpodcasts\b", "pódcásts" if lg == "pt" else ("pódcasts" if lg == "es" else "podcasts"), txt, flags=re.I)
    t = re.sub(r"\bpodcast\b", "pódcást" if lg == "pt" else ("pódcast" if lg == "es" else "podcast"), t, flags=re.I)
    return t


# ------------------------------------------------------------------ audio
def vozes(falas, lg, pasta):
    """Uma chamada da Edge por bloco (cada bloco <= 1.000 caracteres; a Edge aceita ate 3.000 por chamada)."""
    (pasta / "voz").mkdir(parents=True, exist_ok=True)
    arqs = []
    for i, f in enumerate(falas):
        j = edge("voz", voz=CFG[lg]["voz"], itens=[{"id": f"b{i}", "texto": para_voz(f, lg)}])
        p = pasta / "voz" / f"b{i:02d}.mp3"
        p.write_bytes(base64.b64decode(j["itens"][0]["audio"]))
        arqs.append(p)
    return arqs


def montar_audio(arqs, pasta, semente):
    """Voz em sequencia (pausa de 0,7 s entre blocos) + trilha por codigo so na abertura e no fecho, abaixando sob a voz."""
    INTRO, PAUSA = 3.0, 0.7
    tempos, t = [], INTRO
    for a in arqs:
        tempos.append(t)
        t += dur(a) + PAUSA
    total = round(t + 2.5, 3)
    ent, fil = [], []
    for i, (a, ini) in enumerate(zip(arqs, tempos)):
        ent += ["-i", str(a)]
        ms = int(ini * 1000)
        fil.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=mono,adelay={ms}[v{i}]")
    k = len(arqs)
    fil.append("".join(f"[v{i}]" for i in range(k)) + f"amix=inputs={k}:normalize=0,apad,atrim=0:{total}[voz]")
    run([sys.executable, str(AQUI / "render" / "trilha.py"), str(pasta / "trilha.wav"), "92", str(semente), str(total), ""])
    # trilha: cheia na abertura, quase some no miolo (fala longa cansa com musica), volta no fecho
    fim_voz = tempos[-1] + dur(arqs[-1])
    vol = (f"volume='if(lt(t,{INTRO}),0.55,if(gt(t,{fim_voz:.2f}),0.45,0.10))':eval=frame")
    fil.append(f"[{k}:a]aresample=44100,aformat=channel_layouts=mono,{vol},afade=t=out:st={total - 2:.2f}:d=2[mus]")
    fil.append("[voz]asplit=2[voz1][vozsc]")
    fil.append("[mus][vozsc]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=500[duck]")
    fil.append(f"[voz1][duck]amix=inputs=2:normalize=0,atrim=0:{total}[mix]")
    run(["ffmpeg", "-y", "-loglevel", "error", *ent, "-i", str(pasta / "trilha.wav"), "-filter_complex", ";".join(fil),
         "-map", "[mix]", str(pasta / "mix_bruto.wav")])
    med = run(["ffmpeg", "-i", str(pasta / "mix_bruto.wav"), "-af", f"loudnorm=I={LUFS_ALVO}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
    m = json.loads(med[med.rindex("{"):med.rindex("}") + 1])
    mp3 = pasta / "episodio.mp3"
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(pasta / "mix_bruto.wav"), "-af",
         f"loudnorm=I={LUFS_ALVO}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
         f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
         "-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "3", str(mp3)])
    return mp3, tempos


# ------------------------------------------------------------------ conferencia (prova por efeito, antes de publicar)
def conferir_som(mp3):
    prob = []
    d = dur(mp3)
    if not (DUR_MIN <= d <= DUR_MAX):
        prob.append(f"duracao {d:.0f}s fora de {DUR_MIN}-{DUR_MAX}s")
    e = run(["ffmpeg", "-nostats", "-i", str(mp3), "-af", "ebur128=peak=true", "-f", "null", "-"])
    lufs = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", e)[-1])
    pico = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", e)[-1])
    if abs(lufs - LUFS_ALVO) > LUFS_TOL:
        prob.append(f"volume {lufs} LUFS (alvo {LUFS_ALVO})")
    if pico > PICO_MAX:
        prob.append(f"pico {pico} dBFS (max {PICO_MAX})")
    s = run(["ffmpeg", "-nostats", "-i", str(mp3), "-af", f"silencedetect=n=-45dB:d={SILENCIO_MAX_S}", "-f", "null", "-"])
    buracos = [float(x) for x in re.findall(r"silence_duration: ([\d.]+)", s)]
    if buracos:
        prob.append(f"{len(buracos)} silencio(s) acima de {SILENCIO_MAX_S}s (maior {max(buracos):.1f}s)")
    return {"duracao": round(d, 1), "lufs": lufs, "pico": pico, "silencios": buracos}, prob


def _norm(t):
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"p[o]dcasts?", "podcast", t)
    t = re.sub(r"[^a-z0-9ñ\s]", " ", t)
    # numeros e moeda ficam de fora: o Whisper escreve "62,5 bilhoes de reais" de varios jeitos validos
    return [w for w in t.split() if not re.search(r"\d", w) and w not in ("r", "us")]


def _wer(ref, hip):
    r, h = _norm(ref), _norm(hip)
    if not r:
        return 0.0
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        ant, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, ant + (r[i - 1] != h[j - 1]))
            ant, d[j] = d[j], cur
    return d[len(h)] / len(r)


def _audio16k(arq):
    """Decodifica com o ffmpeg (16 kHz mono float32) e entrega o array ao Whisper. Motivo (24/12): o decodificador
    interno do faster-whisper usa PyAV, e o PyAV novo tirou o argumento metadata_errors (falha no GitHub)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(arq), "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def conferir_pronuncia(arqs, falas, lg):
    """Whisper (faster-whisper small, CPU) ouve CADA bloco e compara com o texto do roteiro. Bloco com taxa de erro
    alta = palavra pronunciada errado (ou a voz engoliu um trecho)."""
    from faster_whisper import WhisperModel
    modelo = WhisperModel(os.environ.get("WHISPER_MODELO", "small"), device="cpu", compute_type="int8")
    blocos, prob, erros, palavras = [], [], 0.0, 0
    for i, (a, f) in enumerate(zip(arqs, falas)):
        segs, _ = modelo.transcribe(_audio16k(a), language=CFG[lg]["whisper"], beam_size=5, vad_filter=False)
        ouvido = " ".join(s.text for s in segs).strip()
        w = _wer(f, ouvido)
        n = len(_norm(f))
        erros += w * n
        palavras += n
        blocos.append({"bloco": i, "wer": round(w, 3), "ouvido": ouvido[:300]})
        if w > WER_MAX_BLOCO:
            prob.append(f"bloco {i}: {w:.0%} das palavras nao bateram")
    total = erros / max(palavras, 1)
    if total > WER_MAX_TOTAL:
        prob.append(f"episodio: {total:.0%} das palavras nao bateram (max {WER_MAX_TOTAL:.0%})")
    return {"wer_total": round(total, 3), "blocos": blocos}, prob


# ------------------------------------------------------------------ capa e video
def _fonte(peso, tam):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONTES / f"InterDisplay-{peso}.otf"), tam)


def _quebra(draw, txt, fonte, larg):
    linhas, atual = [], ""
    for w in txt.split():
        prova = (atual + " " + w).strip()
        if draw.textlength(prova, font=fonte) <= larg:
            atual = prova
        else:
            linhas.append(atual)
            atual = w
    return linhas + ([atual] if atual else [])


def _foto(url, pasta):
    from PIL import Image, ImageOps
    destino = pasta / "foto_src"
    for u in ([url.replace("_640.", "_1280."), url] if url and "_640." in url else [url]):
        if not u:
            continue
        try:
            with urllib.request.urlopen(u, timeout=60) as r:
                destino.write_bytes(r.read())
            im = ImageOps.exif_transpose(Image.open(destino))
            return im.convert("RGB")
        except Exception as e:
            log("foto falhou:", u, e)
    return Image.new("RGB", (1400, 1400), (14, 18, 28))


def capa_e_quadro(titulo, foto_url, lg, numero, pasta):
    """Capa 1400x1400 (episodio nos diretorios) e quadro 1920x1080 (fundo do video). Foto da materia + titulo."""
    from PIL import Image, ImageDraw, ImageFilter, ImageOps
    foto = _foto(foto_url, pasta)
    selo = CFG[lg]["selo"]
    # capa de secao do Jornal traz o nome da secao escrito na arte: nunca aparece nitida (sairia cortada)
    if "/capas/secao/" in str(foto_url or ""):
        foto = ImageOps.fit(foto, (1400, 1400), Image.LANCZOS).filter(ImageFilter.GaussianBlur(40))
        foto = Image.blend(foto, Image.new("RGB", foto.size, (10, 12, 20)), 0.45)
    # capa quadrada
    c = ImageOps.fit(foto, (1400, 1400), Image.LANCZOS)
    grad = Image.linear_gradient("L").resize((1400, 1400)).point(lambda v: min(255, int(60 + v * 0.85)))
    c = Image.composite(Image.new("RGB", c.size, (8, 10, 16)), c, grad)
    d = ImageDraw.Draw(c)
    d.rectangle([90, 110, 90 + 14, 160], fill=(214, 40, 40))
    d.text((124, 108), selo, font=_fonte("Bold", 46), fill=(255, 255, 255))
    f = _fonte("Black", 92)
    linhas = _quebra(d, titulo, f, 1220)[:5]
    y = 1400 - 120 - len(linhas) * 108
    for ln in linhas:
        d.text((90, y), ln, font=f, fill=(255, 255, 255))
        y += 108
    d.text((90, 1400 - 100), f"EP. {numero}", font=_fonte("SemiBold", 40), fill=(214, 40, 40))
    capa = pasta / "capa.jpg"
    c.save(capa, quality=90)
    # quadro 16:9: fundo desfocado + capa a esquerda + area da onda a direita
    q = ImageOps.fit(foto, (1920, 1080), Image.LANCZOS).filter(ImageFilter.GaussianBlur(28))
    q = Image.blend(q, Image.new("RGB", q.size, (6, 8, 14)), 0.72)
    q.paste(c.resize((860, 860), Image.LANCZOS), (110, 110))
    d = ImageDraw.Draw(q)
    d.rectangle([1060, 150, 1060 + 10, 190], fill=(214, 40, 40))
    d.text((1086, 146), selo, font=_fonte("Bold", 36), fill=(255, 255, 255))
    f2 = _fonte("Black", 68)
    y = 240
    for ln in _quebra(d, titulo, f2, 760)[:5]:
        d.text((1060, y), ln, font=f2, fill=(255, 255, 255))
        y += 82
    d.text((1060, y + 24), f"EP. {numero}", font=_fonte("SemiBold", 34), fill=(214, 40, 40))
    quadro = pasta / "quadro.png"
    q.save(quadro)
    return capa, quadro


def video(mp3, quadro, pasta):
    """MP4 16:9 1080p: quadro fixo + onda sonora viva + barra de progresso. H.264 + AAC 192k (padrao do Spotify)."""
    d = dur(mp3)
    out = pasta / "episodio.mp4"
    fil = ("[1:a]aformat=channel_layouts=mono,showwaves=s=760x200:mode=cline:draw=full:rate=25:colors=0xFFFFFF:scale=sqrt,format=rgba,colorchannelmixer=aa=0.9[onda];"
           "[0:v][onda]overlay=1060:730[v1];"
           f"color=c=0x3a3d45:s=760x6:r=25:d={d:.2f}[trilho];color=c=0xD62828:s=760x6:r=25:d={d:.2f}[verm];"
           f"[trilho][verm]overlay=x='-760+760*t/{d:.2f}':y=0[barra];"
           "[v1][barra]overlay=1060:960:shortest=1[v]")
    run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "25", "-i", str(quadro), "-i", str(mp3),
         "-filter_complex", fil, "-map", "[v]", "-map", "1:a", "-t", f"{d:.2f}", "-c:v", "libx264", "-preset", "veryfast",
         "-tune", "stillimage", "-crf", "27", "-pix_fmt", "yuv420p", "-r", "25", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(out)])
    vd = dur(out)
    if abs(vd - d) > 1.0:
        raise RuntimeError(f"video com {vd:.1f}s e audio com {d:.1f}s")
    return out


# ------------------------------------------------------------------ publicar
def subir(arq, caminho, tipo):
    u = edge("upload_url", caminho=caminho)
    req = urllib.request.Request(u["upload"], data=Path(arq).read_bytes(), method="PUT",
                                 headers={"Content-Type": tipo, "x-upsert": "true"})
    with urllib.request.urlopen(req, timeout=600) as r:
        r.read()
    return u["publico"]


def avisar(titulo, texto):
    try:
        edge("avisar", titulo=titulo, texto=texto[:900])
    except Exception as e:
        log("aviso falhou:", e)


def youtube_episodio(lg, mp4, quadro, rot, desc, art, pasta, so_principal=False):
    """Episodio no canal RG do idioma + playlist Podcast (podcast_yt.py). Nunca levanta erro."""
    try:
        import podcast_yt
        thumb = pasta / "thumb_16x9.jpg"  # o YouTube aceita capa de ate 2 MB: o quadro PNG passa disso
        from PIL import Image
        Image.open(quadro).convert("RGB").resize((1280, 720), Image.LANCZOS).save(thumb, quality=88)
        tags = ["Rede Global", "podcast", "Brazil" if lg == "en" else "Brasil", art.get("categoria") or "notícias"]
        return podcast_yt.publicar_episodio(lg, mp4, thumb, rot["titulo"], desc, tags, log, so_principal)
    except Exception as e:
        log("youtube: FALHOU antes do envio:", e)
        return {"status": "falhou", "erro": str(e)[:400]}


ANON = os.environ.get("RG_ANON_KEY", "").strip() or "sb_publishable_QcHlRRukCScLdSmokCg1DQ_bmxV1zw6"


def pauta_escolhida(a, lg):
    """Materia escolhida (ex.: lancamento de episodio da serie Livro Aberto) no lugar da pauta automatica do dia.
    Le a materia publica pela chave publica do site e confere se o guid ja existe no feed (nao repete)."""
    if not re.fullmatch(r"[0-9a-f-]{36}", a.artigo) or not re.fullmatch(r"rg-podcast-[a-z0-9-]{6,80}", a.guid or ""):
        raise RuntimeError("--artigo precisa de uuid e --guid no formato rg-podcast-...")
    base = EDGE.split("/functions/")[0] + "/rest/v1/"
    hd = {"apikey": ANON, "Authorization": f"Bearer {ANON}"}
    def get(q):
        with urllib.request.urlopen(urllib.request.Request(base + q, headers=hd), timeout=30) as r:
            return json.load(r)
    arts = get(f"artigos?id=eq.{a.artigo}&ativo=eq.true&select=id,titulo,slug,thumbnail_url,categoria")
    if not arts:
        raise RuntimeError("materia nao encontrada ou inativa: " + a.artigo)
    ja = get(f"podcasts?guid=eq.{a.guid}&select=id")
    if ja and not a.refazer:
        return {"ja_feito": True, "guid": a.guid}
    return {"artigo": arts[0], "guid": a.guid, "episodio_numero": a.numero or None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--idioma", default="pt", choices=list(CFG))
    ap.add_argument("--dia", default="")
    ap.add_argument("--saida", default="saida_podcast")
    ap.add_argument("--sem-publicar", action="store_true")
    ap.add_argument("--refazer", action="store_true")
    ap.add_argument("--sem-whisper", action="store_true", help="so para teste local; o workflow sempre confere")
    # Episodio de podcast de uma materia escolhida (27/12, serie Livro Aberto): pula a pauta automatica.
    ap.add_argument("--artigo", default="", help="id (uuid) da materia; vazio = pauta automatica do dia")
    ap.add_argument("--guid", default="", help="guid do episodio quando --artigo (ex.: rg-podcast-pt-livro-aberto-t1e01)")
    ap.add_argument("--numero", type=int, default=0, help="numero do episodio no feed quando --artigo")
    ap.add_argument("--extra", default="", help="linha a mais na descricao (ex.: link do episodio completo da serie)")
    a = ap.parse_args()
    lg, dia = a.idioma, a.dia or dia_brt()
    pasta = Path(a.saida) / lg
    pasta.mkdir(parents=True, exist_ok=True)
    rel = {"idioma": lg, "dia": dia, "publicado": False}
    try:
        p = pauta_escolhida(a, lg) if a.artigo else edge("podcast_pauta", idioma=lg, dia=dia, refazer=a.refazer)
        rel["pauta"] = p
        if p.get("ja_feito"):
            log("episodio ja existe:", p["guid"])
            return 0
        if p.get("sem_pauta"):
            avisar(f"Podcast {lg.upper()} sem pauta", f"Nenhuma materia elegivel para {dia}. Nada foi publicado.")
            return 0
        art = p["artigo"]
        log("pauta:", art["titulo"])
        r = None
        for tent in range(3):
            r = edge("podcast_roteiro", idioma=lg, artigo_id=art["id"])
            if r.get("ok") or not r.get("transitorio"):
                break
            log("IA instavel, tentando de novo em 60 s:", r.get("problemas"))
            time.sleep(60)
        rel["roteiro"] = r
        if not r.get("ok"):
            raise RuntimeError("roteiro reprovado: " + "; ".join(map(str, r.get("problemas") or []))[:500])
        rot = r["roteiro"]
        falas = [CFG[lg]["abre"], *rot["blocos"], CFG[lg]["fecha"]]
        arqs = vozes(falas, lg, pasta)
        semente = int(dia.replace("-", "")) % 100000 + {"pt": 0, "en": 7, "es": 13}[lg]
        mp3, _ = montar_audio(arqs, pasta, semente)
        som, prob = conferir_som(mp3)
        rel["som"] = som
        if not a.sem_whisper:
            pron, prob2 = conferir_pronuncia(arqs, falas, lg)
            rel["pronuncia"] = pron
            if prob2:  # 2a chance: regrava so os blocos ruins (a voz varia um pouco a cada chamada) e confere de novo
                ruins = [b["bloco"] for b in pron["blocos"] if b["wer"] > WER_MAX_BLOCO] or list(range(len(falas)))
                log("pronuncia reprovou, regravando blocos", ruins)
                for i in ruins:
                    j = edge("voz", voz=CFG[lg]["voz"], itens=[{"id": f"b{i}", "texto": para_voz(falas[i], lg)}])
                    arqs[i].write_bytes(base64.b64decode(j["itens"][0]["audio"]))
                mp3, _ = montar_audio(arqs, pasta, semente)
                som, prob = conferir_som(mp3)
                pron, prob2 = conferir_pronuncia(arqs, falas, lg)
                rel["som"], rel["pronuncia"] = som, pron
            prob += prob2
        if prob:
            raise RuntimeError("conferencia de audio reprovou: " + "; ".join(prob))
        numero = p.get("episodio_numero") or 1
        capa, quadro = capa_e_quadro(rot["titulo"], art.get("thumbnail_url"), lg, numero, pasta)
        mp4 = video(mp3, quadro, pasta)
        log("pronto:", som, "| video", f"{mp4.stat().st_size / 1e6:.1f} MB")
        if a.sem_publicar:
            log("--sem-publicar: nada foi enviado")
            return 0
        base = re.sub(r"[^a-z0-9]+", "_", p["guid"].lower()).strip("_")
        audio_url = subir(mp3, f"{dia}/podcast/{base}_leve.mp3", "audio/mpeg")
        video_url = subir(mp4, f"{dia}/podcast/{base}_video_leve.mp4", "video/mp4")
        capa_url = subir(capa, f"{dia}/podcast/capa_{base}.jpg", "image/jpeg")
        link = f"{SITE}/jornal/{art['slug']}?utm_source=podcast&utm_medium=audio&utm_campaign=podcast_{lg}"
        planos = f"{SITE}/planos?utm_source=podcast&utm_medium=audio&utm_campaign=podcast_{lg}"
        desc = f"{rot['descricao']}\n\n{CFG[lg]['leia']} {link}\n{CFG[lg]['assine']} {planos}"
        if a.extra:
            desc += "\n" + a.extra
        reg = edge("podcast_registrar", guid=p["guid"], idioma=lg, titulo=rot["titulo"], descricao=desc, audio_url=audio_url,
                   video_url=video_url, capa_url=capa_url, audio_bytes=mp3.stat().st_size, duracao=som["duracao"],
                   episodio=numero, artigo_id=art["id"], tags=["rede global", "podcast", art.get("categoria") or "noticias"])
        rel.update(publicado=True, registro=reg, audio_url=audio_url, video_url=video_url)
        log("publicado:", reg)
        rel["youtube"] = youtube_episodio(lg, mp4, quadro, rot, desc, art, pasta)
        if rel["youtube"].get("status") == "falhou":
            avisar(f"Podcast {lg.upper()} de {dia}: YouTube nao recebeu",
                   f"O episodio ja esta no site e nos feeds. No YouTube ({rel['youtube'].get('canal')}) falhou: {rel['youtube'].get('erro', '')[:400]}")
        return 0
    except Exception as e:
        rel["erro"] = str(e)[:1500]
        log("FALHOU:", e)
        avisar(f"Podcast {lg.upper()} de {dia} NAO saiu", f"{str(e)[:600]}\nNada foi publicado. Relatorio nos artefatos do GitHub Actions (podcast-diario).")
        return 1
    finally:
        (Path(a.saida) / f"relatorio_{lg}.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
