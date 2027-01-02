"""Podcast da Rede Global no YouTube (25/12/2026).

Pedido do Edson (24/12, 23h13-23h14 UTC): episodio no canal RG atual de cada idioma, playlist "Podcast", e "post os
podcasts no dia que postar o motion... faz um trabalho so". Como fica:
  1. podcast.py (7h BRT o PT; domingo 9h e 9h30 BRT o EN e o ES) publica o episodio (video 16:9) no canal do idioma
     logo depois de gravar no site e nos feeds, e poe na playlist "Podcast" do canal.
  2. robo.py (motions do mesmo dia, a partir das 8h BRT) procura o episodio do dia no canal do idioma e abre a descricao
     do Short com o link dele. A API do YouTube NAO tem campo de "video relacionado" do Short (so o Studio, a mao):
     o link na descricao e o substituto. Comentario fixado tambem nao tem API (fixar e so no Studio).

Canais (variaveis do repositorio): PODCAST_CANAL_PT, CANAL_EN, CANAL_ES (os mesmos do robo de motions). O PT, sem
variavel, vai para o Jornal Rede Global (escolha do Edson no cartao de 25/12/2026, 00h20 UTC, enquanto o principal esta
pausado); "nao" na variavel desliga. EN/ES vazios = aquele idioma nao vai ao YouTube (site e feeds continuam).
O handle tem que estar em YT_TOKENS.
Trava: o canal principal (@redeglobaldecomunicacao) esta pausado ate a resposta da monetizacao (reinscricao de 21/12);
este modulo recusa publicar nele enquanto PRINCIPAL_PAUSADO = True, mesmo que alguem ponha o handle na variavel.
Nada aqui derruba o podcast: qualquer falha volta como {"status": "falhou"} e quem chamou decide se avisa.
"""
import json, os
from datetime import datetime, timedelta, timezone

PRINCIPAL = "@redeglobaldecomunicacao"
# 02/01/2027: pausa encerrada (Edson pediu o principal na programacao diaria, com podcasts). Mesma variavel do robo.py.
PRINCIPAL_PAUSADO = (os.environ.get("PRINCIPAL_PAUSADO") or "nao").strip().lower() in ("sim", "true", "1")
CANAL_VAR = {"pt": "PODCAST_CANAL_PT", "en": "CANAL_EN", "es": "CANAL_ES"}
CANAL_PADRAO = {"pt": "@jornalredeglobaldecomunicacao"}
LINGUA = {"pt": "pt-BR", "en": "en", "es": "es-419"}
PLAYLIST = "Podcast"
MARCA = "#PodcastRedeGlobal"  # vai na descricao do episodio: e como o robo de motions reconhece o episodio no canal
SELO_TITULO = {"pt": "Podcast Rede Global", "en": "Rede Global News Podcast", "es": "Podcast Rede Global Noticias"}
SINTETICA = {"pt": "Narração com voz sintética. Roteiro conferido com a matéria publicada.",
             "en": "Narrated with a synthetic voice. Script checked against the published story.",
             "es": "Narración con voz sintética. Guion verificado con la nota publicada."}
CATEGORIA_YT = "25"  # Noticias e politica (a mesma dos motions)
# Janela em que o Short do motion ainda aponta para o episodio: PT e diario, EN/ES e semanal
JANELA_H = {"pt": 30, "en": 24 * 7, "es": 24 * 7}
LINHA_SHORT = {"pt": "🎧 Episódio completo no podcast:", "en": "🎧 Full episode on our podcast:",
               "es": "🎧 Episodio completo en el podcast:"}


def canal(lg):
    h = (os.environ.get(CANAL_VAR.get(lg, "")) or CANAL_PADRAO.get(lg, "")).strip().lower()
    if h in ("nao", "não", "off", "0"):
        return ""
    if h and not h.startswith("@"):
        h = "@" + h
    if lg == "pt":
        h = canal_pt_do_dia(h)
    return h


def canal_pt_do_dia(padrao):
    """01/01/2027 (programacao nova aprovada): o podcast PT vai ao canal do YouTube que publica hoje no rodizio.
    O canal padrao ganha se estiver no dia; senao, o primeiro canal do dia que tenha token. Sem rodizio: o padrao."""
    try:
        import rodizio
        dia = rodizio.yt_pt_hoje()
    except Exception:
        return padrao
    if not dia or padrao in dia:
        return padrao
    toks = {k.lower() for k in json.loads(os.environ.get("YT_TOKENS") or "{}")}
    return next((x for x in dia if x in toks), padrao)


def _cliente(handle):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    sec = json.loads(os.environ["YT_CLIENT_SECRET"])
    sec = sec.get("installed") or sec.get("web")
    toks = {k.lower(): v for k, v in json.loads(os.environ["YT_TOKENS"]).items()}
    tok = toks[handle]
    cred = Credentials(None, refresh_token=tok["refresh_token"], token_uri="https://oauth2.googleapis.com/token",
                       client_id=sec["client_id"], client_secret=sec["client_secret"])
    yt = build("youtube", "v3", credentials=cred, cache_discovery=False)
    meu = yt.channels().list(part="id", mine=True).execute()["items"][0]["id"]
    if meu != tok["canal_id"]:
        raise RuntimeError(f"token de {handle} aponta para outro canal")
    return yt


def motivo_para_nao_publicar(lg):
    """None = pode publicar. Senao, o motivo (vai para o relatorio)."""
    h = canal(lg)
    if not h:
        return f"sem canal definido ({CANAL_VAR[lg]} vazia)"
    if h == PRINCIPAL and PRINCIPAL_PAUSADO:
        return "canal principal pausado ate a resposta da monetizacao"
    if not os.environ.get("YT_TOKENS") or not os.environ.get("YT_CLIENT_SECRET"):
        return "segredos YT_TOKENS/YT_CLIENT_SECRET ausentes no workflow"
    if h not in {k.lower() for k in json.loads(os.environ["YT_TOKENS"])}:
        return f"{h} nao esta em YT_TOKENS"
    return None


def titulo_yt(lg, titulo):
    sufixo = f" | {SELO_TITULO[lg]}"
    t = titulo.strip()
    if len(t) + len(sufixo) > 100:
        t = t[:100 - len(sufixo) - 1].rstrip() + "…"
    return t + sufixo


def _playlist(yt, log):
    """Id da playlist "Podcast" do canal; cria se nao existir. Precisa do escopo youtube.force-ssl (o robo tem desde 21/12)."""
    pag = None
    while True:
        r = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=pag).execute()
        for p in r.get("items", []):
            if p["snippet"]["title"].strip().lower() == PLAYLIST.lower():
                return p["id"]
        pag = r.get("nextPageToken")
        if not pag:
            break
    novo = yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": PLAYLIST, "description": "Rede Global: o que está por trás da notícia. #PodcastRedeGlobal"},
        "status": {"privacyStatus": "public"}}).execute()
    log("playlist Podcast criada:", novo["id"])
    return novo["id"]


def principal_pode(lg, h_idioma=None):
    """02/01/2027: o episodio PT tambem vai ao principal (alem do canal do idioma), todo dia. None = pode."""
    if lg != "pt":
        return "principal so recebe o podcast PT"
    if PRINCIPAL_PAUSADO:
        return "principal pausado (variavel PRINCIPAL_PAUSADO)"
    if h_idioma == PRINCIPAL:
        return "o canal do idioma ja e o principal"
    if PRINCIPAL not in {k.lower() for k in json.loads(os.environ.get("YT_TOKENS") or "{}")}:
        return f"{PRINCIPAL} nao esta em YT_TOKENS"
    return None


def publicar_episodio(lg, mp4, thumb, titulo, descricao, tags, log=print, so_principal=False):
    """Sobe o episodio PUBLICO agora (vem antes do Short do motion) e poe na playlist. Devolve o resultado para o relatorio.
    PT: depois do canal do idioma, sobe tambem no principal (chave "principal" do resultado). so_principal=True = o canal
    do idioma esta fora do dia no rodizio, entao so o principal recebe."""
    h = canal(lg)
    if so_principal:
        out = {"status": "pulado", "motivo": "canal do idioma fora do dia no rodizio"}
    else:
        motivo = motivo_para_nao_publicar(lg)
        if motivo:
            log("youtube: episodio nao enviado:", motivo)
            out = {"status": "pulado", "motivo": motivo}
        else:
            out = _enviar(h, lg, mp4, thumb, titulo, descricao, tags, log)
    mp = principal_pode(lg, h)
    if mp:
        out["principal"] = {"status": "pulado", "motivo": mp}
    else:
        out["principal"] = _enviar(PRINCIPAL, lg, mp4, thumb, titulo, descricao, tags, log)
        if so_principal:
            out["status"] = out["principal"].get("status", "falhou")
            if out["status"] == "falhou":
                out["erro"] = out["principal"].get("erro", "")
    return out


def _app(h, lg):
    """02/01/2027 (Edson aprovou o convite do app nos videos novos; regra 26): linhas do app com rastreio no episodio.
    APP_CONVITE=nao desliga, como no robo.py."""
    if (os.environ.get("APP_CONVITE") or "sim").strip().lower() in ("nao", "não", "false", "0"):
        return ""
    from urllib.parse import quote
    c = f"youtube-podcast-{h.lstrip('@')}-{lg}".lower()
    ref = quote(f"utm_source=youtube&utm_medium=video&utm_campaign=podcast&utm_content={h.lstrip('@')}_{lg}", safe="")
    rot = {"pt": ("📲 Siga a Rede Global pelo app:", "Pelo site:"), "en": ("📲 Follow Rede Global on our app:", "On our website:"),
           "es": ("📲 Sigue a Rede Global en nuestra app:", "En el sitio:")}.get(lg, ("📲 Siga a Rede Global pelo app:", "Pelo site:"))
    return (f"{rot[0]}\nGoogle Play: https://play.google.com/store/apps/details?id=br.com.redeglobal.app&referrer={ref}\n"
            f"{rot[1]} https://www.redeglobaldecomunicacao.com.br/app/?instalar=1&c={c}\n\n")


def _enviar(h, lg, mp4, thumb, titulo, descricao, tags, log=print):
    try:
        from googleapiclient.http import MediaFileUpload
        yt = _cliente(h)
        desc = f"{descricao.strip()}\n\n{_app(h, lg)}{SINTETICA[lg]}\n\n#RedeGlobal {MARCA}"
        corpo = {"snippet": {"title": titulo_yt(lg, titulo), "description": desc[:4900], "tags": (tags or [])[:15],
                             "categoryId": CATEGORIA_YT, "defaultLanguage": LINGUA[lg], "defaultAudioLanguage": LINGUA[lg]},
                 "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False}}
        req = yt.videos().insert(part="snippet,status", body=corpo,
                                 media_body=MediaFileUpload(str(mp4), chunksize=8 << 20, resumable=True))
        resp = None
        while resp is None:
            _, resp = req.next_chunk()
        vid = resp["id"]
        out = {"status": "publicado", "canal": h, "video_id": vid, "link": f"https://youtu.be/{vid}"}
        if thumb:
            try:
                yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()
            except Exception as e:  # canal sem verificacao por telefone nao aceita capa propria
                out["capa"] = "nao aplicada: " + str(e)[:120]
        try:
            pl = _playlist(yt, log)
            yt.playlistItems().insert(part="snippet", body={"snippet": {
                "playlistId": pl, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
            out["playlist"] = pl
        except Exception as e:  # sem playlist o episodio continua no ar
            out["playlist"] = "falhou: " + str(e)[:200]
            log("youtube: playlist falhou:", str(e)[:200])
        log("youtube: episodio publicado", h, vid)
        return out
    except Exception as e:
        log("youtube: FALHOU:", str(e)[:300])
        return {"status": "falhou", "canal": h, "erro": str(e)[:400]}


def episodio_recente(yt, lg, log=print):
    """Episodio do podcast publicado nas ultimas JANELA_H[lg] horas no canal do idioma (so leitura, qualquer token
    serve: e dado publico). None se nao houver. Nunca levanta erro."""
    h = canal(lg)
    if not h or (h == PRINCIPAL and PRINCIPAL_PAUSADO):
        return None
    try:
        c = yt.channels().list(part="contentDetails", forHandle=h).execute().get("items", [])
        if not c:
            return None
        up = c[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in
               yt.playlistItems().list(part="contentDetails", playlistId=up, maxResults=15).execute().get("items", [])]
        if not ids:
            return None
        limite = datetime.now(timezone.utc) - timedelta(hours=JANELA_H[lg])
        bons = []
        for v in yt.videos().list(part="snippet,status", id=",".join(ids)).execute().get("items", []):
            pub = datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
            if (v["status"].get("privacyStatus") == "public" and MARCA.lower() in v["snippet"].get("description", "").lower()
                    and pub >= limite):
                bons.append((pub, v))
        if not bons:
            return None
        pub, v = max(bons, key=lambda x: x[0])
        return {"id": v["id"], "titulo": v["snippet"]["title"][:90], "canal": h}
    except Exception as e:
        log("podcast do dia nao encontrado:", str(e)[:150])
        return None


def linha_short(lg, ep):
    return f"{LINHA_SHORT[lg]} {ep['titulo']}\nhttps://youtu.be/{ep['id']}\n\n" if ep else ""
