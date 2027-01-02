"""Podcast diario feito com o AUDIO DOS MOTIONS (01/01/2027, item N14 do checklist do Edson).

Pedido do Edson (documento de 31/12, construcoes de 01/01): "Os podcasts devem ser publicados diariamente e os canais
controlados pelo Claude na distribuicao. Devem ser audios aproveitados dos motions para nao precisar ser refeitos ou
criados do zero. Isto economiza tokens e gera volume de publicacoes... A ordem de publicacao por canais deve ser listada
junto com a programacao diaria".

Como funciona (nenhuma IA, nenhuma voz nova, zero cota de voz):
  1. Le no banco (chave publica) os motions do dia anterior (Brasilia) que estao NO AR: PT em videos (16x9_leve.mp4 do
     robo), EN/ES em videos_i18n (<lg>_16x9_leve.mp4). So entra o que esta ativo, ou seja, o que ja passou pela trava
     de tom, pela checagem de fatos e pelas travas de vacina/numero do robo.
  2. Baixa os MP4 leves, tira o audio (voz + trilha, ja mixados e aprovados), junta na ordem em que sairam com uma
     vinheta curta de trilha por codigo (render/trilha.py) na abertura e no fecho, -16 LUFS, MP3.
  3. Confere volume, pico, silencio e duracao (podcast.conferir_som). Reprovou = nao publica e avisa.
  4. Capa e video 16:9 (mesmo visual do podcast diario), bucket robo-motion, podcast_registrar (aba Podcast do site e
     feeds /pt /en /es, que Spotify, Apple, Amazon e Deezer leem sozinhos).
  5. YouTube: PT no canal do dia do rodizio (podcast_yt); EN/ES so nos dias do YouTube do idioma no rodizio.

guid: rg-podcast-<lg>-motions-AAAA-MM-DD (um por idioma por dia; rodar de novo nao duplica).
Roda dentro do motion-diario (passo proprio, nunca derruba o motion) e tem workflow proprio para disparo manual.

Uso: python podcast_motions.py --idioma pt|en|es|todos [--dia AAAA-MM-DD (dia dos motions; padrao = ontem em Brasilia)]
     [--sem-publicar] [--refazer] [--saida pasta]
"""
import argparse, calendar, json, os, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

import podcast as P

SUPA = P.EDGE.split("/functions/")[0] + "/rest/v1/"
ANON = P.ANON
SITE = P.SITE
MAX_SEG = 8          # no maximo 8 motions por episodio
MAX_TOTAL = 470      # segundos (o limite do feed/conferencia e 480)
MIN_TOTAL = 90       # menos que isso nao vira episodio (dia sem motion suficiente)

TXT = {
    "pt": {"selo": "REDE GLOBAL  ·  PODCAST", "titulo": "{manchete} (e mais {n} {hist} do dia {data})", "hist": ("história", "histórias"),
           "titulo1": "{manchete} (pódcast do dia {data})",
           "abre": "Os motions de {data} em áudio: o que está por trás de cada notícia, do jeito da Rede Global de Comunicação Conhecimento é Poder.",
           "bloco": "Neste episódio", "leia": "Veja todos os vídeos:", "assine": "Assine a Rede Global:",
           "app": "Siga pelo app: https://www.redeglobaldecomunicacao.com.br/app · Google Play: https://play.google.com/store/apps/details?id=br.com.redeglobal.app",
           "videos": "/videos", "tag": "motions do dia"},
    "en": {"selo": "REDE GLOBAL NEWS  ·  PODCAST", "titulo": "{manchete} (and {n} more {hist} from {data})", "hist": ("story", "stories"),
           "titulo1": "{manchete} (daily podcast, {data})",
           "abre": "The stories of {data} in audio: what lies behind each headline, from Rede Global de Comunicação Conhecimento é Poder.",
           "bloco": "In this episode", "leia": "Watch all videos:", "assine": "Subscribe to Rede Global:",
           "app": "Follow us on the app: https://www.redeglobaldecomunicacao.com.br/app · Google Play: https://play.google.com/store/apps/details?id=br.com.redeglobal.app",
           "videos": "/en/videos", "tag": "daily stories"},
    "es": {"selo": "REDE GLOBAL NOTICIAS  ·  PODCAST", "titulo": "{manchete} (y {n} {hist} más del {data})", "hist": ("historia", "historias"),
           "titulo1": "{manchete} (pódcast del día, {data})",
           "abre": "Las historias del {data} en audio: lo que hay detrás de cada noticia, de Rede Global de Comunicação Conhecimento é Poder.",
           "bloco": "En este episodio", "leia": "Mira todos los videos:", "assine": "Suscríbete a Rede Global:",
           "app": "Síguenos en la app: https://www.redeglobaldecomunicacao.com.br/app · Google Play: https://play.google.com/store/apps/details?id=br.com.redeglobal.app",
           "videos": "/es/videos", "tag": "historias del día"},
}
MESES = {"en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]}
log = lambda *a: print(time.strftime("%H:%M:%S"), "[podcast-motions]", *a, flush=True)


def get(q):
    req = urllib.request.Request(SUPA + q, headers={"apikey": ANON, "Authorization": f"Bearer {ANON}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def data_txt(dia, lg):
    a, m, d = dia.split("-")
    if lg == "en":
        return f"{MESES['en'][int(m) - 1]} {int(d)}"
    return f"{d}/{m}"


def ontem_brt():
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() - 27 * 3600))


def janela(dia):
    """Dia de Brasilia em UTC: [dia 03:00Z, dia+1 03:00Z)."""
    t0 = calendar.timegm(time.strptime(dia, "%Y-%m-%d")) + 3 * 3600
    f = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    return f(t0), f(t0 + 86400)


def motions_do_dia(lg, dia):
    ini, fim = janela(dia)
    if lg == "pt":
        q = ("videos?select=id,titulo,descricao,slug,thumbnail_url,video_mp4_url,duracao_segundos,created_at"
             f"&ativo=eq.true&short=eq.false&created_at=gte.{ini}&created_at=lt.{fim}&order=created_at.asc&limit=40")
        padrao = re.compile(r"/robo-motion/\d{4}-\d\d-\d\d/[a-z0-9-]+/16x9_leve\.mp4$")
    else:
        q = ("videos_i18n?select=id,titulo,descricao,slug,thumbnail_url,video_mp4_url,duracao_segundos,created_at,artigo_id"
             f"&idioma=eq.{lg}&ativo=eq.true&short=eq.false&created_at=gte.{ini}&created_at=lt.{fim}&order=created_at.asc&limit=40")
        padrao = re.compile(rf"/robo-motion/\d{{4}}-\d\d-\d\d/[a-z0-9-]+/{lg}_16x9_leve\.mp4$")
    vistos, out = set(), []
    for v in get(q):
        u = v.get("video_mp4_url") or ""
        if not padrao.search(u) or u in vistos:
            continue
        vistos.add(u)
        out.append(v)
    return out


def artigo_de(v):
    """Materia de origem (a trava de tom herda o veredito dela). EN/ES trazem artigo_id; PT acha pelo link /jornal/."""
    if v.get("artigo_id"):
        return v["artigo_id"]
    m = re.search(r"/jornal/([a-z0-9-]{6,200})", v.get("descricao") or "")
    if not m:
        return None
    try:
        a = get(f"artigos?slug=eq.{urllib.parse.quote(m.group(1))}&select=id&limit=1")
        return a[0]["id"] if a else None
    except Exception:
        return None


def foto_capa(art, v):
    """Foto da materia de origem (limpa, sem texto). Sem ela, a capa do motion vai desfocada (a arte do motion tem
    texto escrito e sairia cortada por baixo do titulo): o marcador /capas/secao/ liga o desfoque do capa_e_quadro."""
    if art:
        try:
            a = get(f"artigos?id=eq.{art}&select=thumbnail_url")
            if a and a[0].get("thumbnail_url"):
                return a[0]["thumbnail_url"]
        except Exception:
            pass
    u = v.get("thumbnail_url") or ""
    return (u + "#/capas/secao/") if u else u


def baixar(url, destino):
    for t in range(3):
        try:
            with urllib.request.urlopen(url, timeout=180) as r:
                destino.write_bytes(r.read())
            return destino
        except Exception as e:
            if t == 2:
                raise
            log("download falhou, tentando de novo:", str(e)[:120])
            time.sleep(5)


def montar(arqs, pasta, semente):
    """Audio de cada motion em sequencia (0,8 s entre eles) + vinheta de trilha por codigo na abertura e no fecho."""
    INTRO, PAUSA, FECHO = 3.0, 0.8, 3.0
    wavs = []
    for i, mp4 in enumerate(arqs):
        w = pasta / f"s{i:02d}.wav"
        P.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vn", "-ac", "1", "-ar", "44100", str(w)])
        wavs.append(w)
    tempos, t = [], INTRO
    for w in wavs:
        tempos.append(t)
        t += P.dur(w) + PAUSA
    fim_voz = t - PAUSA
    total = round(fim_voz + FECHO, 3)
    ent, fil = [], []
    for i, (w, ini) in enumerate(zip(wavs, tempos)):
        ent += ["-i", str(w)]
        # cada motion entra e sai suave (o motion acaba em trilha; o fade evita corte seco)
        d = P.dur(w)
        fil.append(f"[{i}:a]afade=t=in:d=0.25,afade=t=out:st={max(0, d - 0.6):.2f}:d=0.6,adelay={int(ini * 1000)}[v{i}]")
    k = len(wavs)
    fil.append("".join(f"[v{i}]" for i in range(k)) + f"amix=inputs={k}:normalize=0,apad,atrim=0:{total}[voz]")
    P.run([sys.executable, str(P.AQUI / "render" / "trilha.py"), str(pasta / "trilha.wav"), "92", str(semente), str(total), ""])
    vol = f"volume='if(lt(t,{INTRO}),0.55,if(gt(t,{fim_voz:.2f}),0.50,0))':eval=frame"
    fil.append(f"[{k}:a]aresample=44100,aformat=channel_layouts=mono,{vol},afade=t=out:st={total - 1.8:.2f}:d=1.8[mus]")
    fil.append(f"[voz][mus]amix=inputs=2:normalize=0,atrim=0:{total}[mix]")
    P.run(["ffmpeg", "-y", "-loglevel", "error", *ent, "-i", str(pasta / "trilha.wav"), "-filter_complex", ";".join(fil),
           "-map", "[mix]", str(pasta / "mix_bruto.wav")])
    med = P.run(["ffmpeg", "-i", str(pasta / "mix_bruto.wav"), "-af", f"loudnorm=I={P.LUFS_ALVO}:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
    m = json.loads(med[med.rindex("{"):med.rindex("}") + 1])
    mp3 = pasta / "episodio.mp3"
    P.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(pasta / "mix_bruto.wav"), "-af",
           f"loudnorm=I={P.LUFS_ALVO}:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
           f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
           "-ar", "44100", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "3", str(mp3)])
    return mp3, tempos


def proximo_numero(lg):
    try:
        r = get(f"podcasts?select=episodio&idioma=eq.{lg}&guid=like.rg-podcast-*&episodio=not.is.null&order=episodio.desc&limit=1")
        return int(r[0]["episodio"]) + 1 if r else 1
    except Exception:
        return 1


def ja_existe(guid):
    try:
        return bool(get(f"podcasts?guid=eq.{guid}&select=id"))
    except Exception:
        return False


def youtube_pode(lg):
    """PT: o podcast_yt ja escolhe o canal do dia. EN/ES: so nos dias do YouTube do idioma no rodizio."""
    if lg == "pt":
        return True
    try:
        import rodizio, podcast_yt
        return rodizio.pode(lg, "youtube", podcast_yt.canal(lg) or None)
    except Exception:
        return True


def mmss(s):
    s = int(round(s))
    return f"{s // 60}:{s % 60:02d}"


def um_idioma(lg, dia, a, saida):
    guid = f"rg-podcast-{lg}-motions-{dia}"
    rel = {"idioma": lg, "dia_motions": dia, "guid": guid, "publicado": False}
    pasta = Path(saida) / lg
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        if ja_existe(guid) and not a.refazer:
            log(lg, "episodio ja existe:", guid)
            rel["ja_feito"] = True
            return rel
        lista = motions_do_dia(lg, dia)
        escolhidos, soma = [], 0.0
        for v in lista:
            d = float(v.get("duracao_segundos") or 70)
            if len(escolhidos) >= MAX_SEG or soma + d > MAX_TOTAL - 8:
                continue
            escolhidos.append(v)
            soma += d
        rel["motions"] = [{"id": v["id"], "titulo": v["titulo"]} for v in escolhidos]
        rel["motions_no_dia"] = len(lista)
        if not escolhidos or soma < MIN_TOTAL:
            log(lg, f"dia {dia}: {len(lista)} motion(s), {soma:.0f} s; sem episodio")
            rel["sem_material"] = True
            return rel
        log(lg, f"{len(escolhidos)} de {len(lista)} motions ({soma:.0f} s)")
        arqs = [baixar(v["video_mp4_url"], pasta / f"m{i:02d}.mp4") for i, v in enumerate(escolhidos)]
        semente = int(dia.replace("-", "")) % 100000 + {"pt": 3, "en": 11, "es": 17}[lg]
        mp3, tempos = montar(arqs, pasta, semente)
        som, prob = P.conferir_som(mp3)
        # a conferencia do podcast aceita a partir de 100 s; aqui o minimo e MIN_TOTAL
        prob = [p for p in prob if not (p.startswith("duracao") and MIN_TOTAL <= som["duracao"] <= P.DUR_MAX)]
        rel["som"] = som
        if prob:
            raise RuntimeError("conferencia de audio reprovou: " + "; ".join(prob))
        T = TXT[lg]
        data = data_txt(dia, lg)
        manchete = re.sub(r"\s+", " ", escolhidos[0]["titulo"]).strip().rstrip(".")
        n = len(escolhidos) - 1
        titulo = (T["titulo"] if n else T["titulo1"]).format(manchete=manchete, n=n, data=data, hist=T["hist"][n > 1])
        numero = proximo_numero(lg)
        art = next((x for x in (artigo_de(v) for v in escolhidos) if x), None)
        capa, quadro = P.capa_e_quadro(manchete, foto_capa(art, escolhidos[0]), lg, numero, pasta)
        mp4 = P.video(mp3, quadro, pasta)
        utm = f"utm_source=podcast&utm_medium=audio&utm_campaign=podcast_motions_{lg}"
        capitulos = "\n".join(f"{mmss(t)} {re.sub(chr(10), ' ', v['titulo']).strip()}" for t, v in zip(tempos, escolhidos))
        # sem o resumo do video: a descricao do YouTube do motion nao passa pela formula do tom (regra 15 imutavel)
        desc = (f"{T['abre'].format(data=data)}\n\n{T['bloco']}:\n0:00 Rede Global\n{capitulos}\n\n"
                f"{T['leia']} {SITE}{T['videos']}?{utm}\n{T['assine']} {SITE}/planos?{utm}\n{T['app']}")
        log(lg, "pronto:", titulo, "|", som, "| video", f"{mp4.stat().st_size / 1e6:.1f} MB")
        rel.update(titulo=titulo, descricao=desc)
        if a.sem_publicar:
            log(lg, "--sem-publicar: nada foi enviado")
            return rel
        base = re.sub(r"[^a-z0-9]+", "_", guid).strip("_")
        audio_url = P.subir(mp3, f"{dia}/podcast/{base}_leve.mp3", "audio/mpeg")
        video_url = P.subir(mp4, f"{dia}/podcast/{base}_video_leve.mp4", "video/mp4")
        capa_url = P.subir(capa, f"{dia}/podcast/capa_{base}.jpg", "image/jpeg")
        reg = P.edge("podcast_registrar", guid=guid, idioma=lg, titulo=titulo, descricao=desc, audio_url=audio_url,
                     video_url=video_url, capa_url=capa_url, audio_bytes=mp3.stat().st_size, duracao=som["duracao"],
                     episodio=numero, artigo_id=art, tags=["rede global", "podcast", T["tag"]])
        rel.update(publicado=True, registro=reg, audio_url=audio_url, video_url=video_url, artigo_id=art)
        log(lg, "publicado:", reg)
        # a trava de tom (gatilho em podcasts) pode segurar o episodio: confere antes de levar ao YouTube
        try:
            st = get(f"podcasts?guid=eq.{guid}&select=ativo")
            if st and st[0].get("ativo") is False:
                rel["youtube"] = {"status": "pulado", "motivo": "episodio segurado pela trava de tom"}
                P.avisar(f"Podcast dos motions {lg.upper()} segurado pela trava de tom",
                         f"{titulo}\nO episodio ficou fora do ar ate alguem conferir o tom. Nada foi ao YouTube.")
                return rel
        except Exception:
            pass
        if youtube_pode(lg):
            rel["youtube"] = P.youtube_episodio(lg, mp4, quadro, {"titulo": titulo}, desc, {"categoria": T["tag"]}, pasta)
            if rel["youtube"].get("status") == "falhou":
                P.avisar(f"Podcast dos motions {lg.upper()}: YouTube nao recebeu",
                         f"O episodio ja esta no site e nos feeds. YouTube falhou: {rel['youtube'].get('erro', '')[:400]}")
        elif lg == "pt":  # 02/01/2027: o principal recebe o podcast todo dia, mesmo com o canal do idioma de folga
            rel["youtube"] = P.youtube_episodio(lg, mp4, quadro, {"titulo": titulo}, desc, {"categoria": T["tag"]}, pasta, so_principal=True)
        else:
            rel["youtube"] = {"status": "pulado", "motivo": "fora do dia do YouTube no rodizio"}
        log(lg, "youtube:", rel["youtube"])
        return rel
    except Exception as e:
        rel["erro"] = str(e)[:1500]
        log(lg, "FALHOU:", e)
        P.avisar(f"Podcast dos motions {lg.upper()} ({dia}) NAO saiu", f"{str(e)[:600]}\nNada foi publicado. Relatorio no GitHub Actions.")
        return rel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--idioma", default="todos", choices=["pt", "en", "es", "todos"])
    ap.add_argument("--dia", default="", help="dia dos motions (BRT); padrao = ontem")
    ap.add_argument("--saida", default="saida_podcast_motions")
    ap.add_argument("--sem-publicar", action="store_true")
    ap.add_argument("--refazer", action="store_true")
    a = ap.parse_args()
    dia = a.dia or ontem_brt()
    lgs = ["pt", "en", "es"] if a.idioma == "todos" else [a.idioma]
    rels = [um_idioma(lg, dia, a, a.saida) for lg in lgs]
    Path(a.saida).mkdir(parents=True, exist_ok=True)
    (Path(a.saida) / "relatorio.json").write_text(json.dumps(rels, ensure_ascii=False, indent=1))
    return 1 if any(r.get("erro") for r in rels) else 0


if __name__ == "__main__":
    sys.exit(main())
