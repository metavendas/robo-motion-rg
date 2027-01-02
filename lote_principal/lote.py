"""Lote do canal principal (02/01/2027). Pedido do Edson (02/01 01h05 UTC, cartao "Canal principal"): postar no
@redeglobaldecomunicacao tudo o que produzimos nesta fase: motions (16:9 + Short), o recorte da live de 01/01 em 16:9 e
os podcasts em portugues (playlist "Podcast"). O que vem depois de 02/01 01h UTC fica com o robo diario (commit 61bda8d).

02/01 01h29 UTC o Edson mandou publicar o material da pasta Motion Canais RG como esta ("nao precisa refazer nada"):
sobe os arquivos do bucket (pecas.json, gerado de indice.json do branch pasta). Os motions m9, m12 e m13 ja tinham
subido re-renderizados na 1a rodada (cancelada) e nao se repetem. pecas.json traz tambem institucionais, a serie
O que nao te contaram e os 4 cortes do Livro Aberto.
Entram so os 31 roteiros que passaram em tom_conferir e sem vacina (fila.json); os 13 barrados e o 26 (sem acento) ficam de fora.

Cota (combinado com a conversa da programacao): no maximo 50 envios por dia no lote; cada shard tem --max. Quota ou
limite de envio do canal = para na hora e o resto sai na proxima rodada (estado por shard no branch lote-principal-estado).
Nada aqui mexe no robo diario nem na chave PRINCIPAL_PAUSADO.
"""
import argparse, json, os, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import robo  # noqa: E402
import podcast_yt  # noqa: E402

AQUI = Path(__file__).resolve().parent
CANAL = "@redeglobaldecomunicacao"
APP = ("📲 Siga pelo app Rede Global: https://www.redeglobaldecomunicacao.com.br/app\n"
       "Google Play: https://play.google.com/store/apps/details?id=br.com.redeglobal.app")
# conferencia de gramatica (regra de 01/01/2027): o log 26 (ultraprocessados) saiu sem acento no roteiro inteiro, inclusive
# na tela, e ficou fora da fila. Aqui so entra titulo corrigido quando o resto do roteiro estiver certo.
TITULO_FIX = {}


class Parar(Exception):
    pass


def log(*a):
    print(time.strftime("%H:%M:%S"), "[lote]", *a, flush=True)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def ja_no_canal(yt):
    """Titulos dos ultimos 200 envios do principal (nao duplicar)."""
    up = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    tit, pag = set(), None
    for _ in range(4):
        r = yt.playlistItems().list(part="snippet", playlistId=up, maxResults=50, pageToken=pag).execute()
        tit |= {i["snippet"]["title"].strip().lower() for i in r.get("items", [])}
        pag = r.get("nextPageToken")
        if not pag:
            break
    return tit


def enviar(yt, *a, **k):
    from googleapiclient.errors import HttpError
    try:
        return robo.subir(yt, *a, **k)
    except HttpError as e:
        txt = str(e)
        if any(x in txt for x in ("quotaExceeded", "uploadLimitExceeded", "rateLimitExceeded", "dailyLimitExceeded")):
            raise Parar(txt[:200])
        raise


def quando(slot, agora, k):
    return max(slot, agora + timedelta(minutes=15 + 3 * k))


def desc_motion(item, ex):
    tema, cfg, art, rot = item["tema"], item["config"], item["artigo"], item["roteiro"]
    dia = item["dia"]
    base = robo.tema_base(tema)
    credito = f"Imagem: {art.get('capa_credito')}." if art.get("capa_credito") else ""
    return (f"⭐ {robo.redes.assinar_txt('youtube', tema, dia, ex)}\n\n"
            f"{robo.limpa(rot['descricao'])}\n\nMatéria completa no jornal Rede Global:\n"
            f"{robo.redes.utm(art['link'], 'youtube', tema, dia, ex)}\n\n{APP}\n\n"
            f"{robo.AVISOS.get(base, '')}\n{credito}\nNarração com voz sintética. Roteiro conferido com a matéria publicada.\n\n"
            f"{robo.ASSINATURA_RG}\n\n#RedeGlobal #{''.join(ch for ch in cfg['nome'] if ch.isalpha())}")


def idiomas(item, loc, fmt, ex):
    if not loc:
        return None
    art, tema, dia = item["artigo"], item["tema"], item["dia"]
    out = {}
    for lg in ("en", "es"):
        f, v = robo.FIXO[lg], loc[lg]
        tit = v["titulo"] if fmt == "video" else (v["titulo"][:88] + " #shorts")
        d = (f"{v['descricao']}\n\n{f['audio_sem_cc']}\n\n{f['materia']}\n{robo.redes.utm(art['link'], 'youtube', tema, dia, ex + '_' + lg)}\n\n"
             f"{f['assine']} {robo.redes.utm('https://www.' + robo.SITE + '/', 'youtube', tema, dia, ex + '_' + lg + '_assine')}\n\n"
             f"App: https://play.google.com/store/apps/details?id=br.com.redeglobal.app\n\n"
             f"{f['aviso'].get(robo.tema_base(tema), '')}\n#RedeGlobal")
        out[robo.IDIOMA_YT[lg]] = {"title": tit, "description": d + (" #shorts" if fmt == "short" else "")}
    return out


def pecas(yt, lista, fila, est, gravar, a, ja, t0):
    """Sobe o material como esta na pasta Motion Canais RG (Edson 02/01 01h29 UTC: "nao precisa refazer nada"):
    os arquivos do bucket robo-motion, sem novo render. Uma vaga de publicacao a cada 20 min, na ordem de pecas.json."""
    por_log = {i["log_id"]: i for i in fila}
    enviados = 0
    vaga = 0
    for p in lista:
        chave = p["chave"]
        e = est.get(chave) or {}
        vaga += 1
        if e.get("status") == "ok" or int(e.get("tentativas") or 0) >= 2:
            continue
        itens = p["itens"]
        # 02/01/2027 (Edson: "postou duas vezes o mesmo video... nao pode fazer isto"; pediu o lote "sempre em video 16:9"):
        # o Short da mesma peca so sobe com --shorts. Sem ele, cada peca entra uma vez so, em 16:9.
        vale = [k for k in range(len(itens)) if a.shorts or itens[k].get("tipo") != "short"]
        falta = [k for k in vale if not e.get(f"v{k}")]
        if enviados + len(falta) > a.max:
            log("limite da rodada; o resto sai na proxima")
            break
        item = por_log.get(p.get("motion"))
        try:
            base_t = quando(t0 + timedelta(minutes=20 * (vaga - 1)), datetime.now(timezone.utc), 0)
            for k in falta:
                it = dict(itens[k])
                if item:  # motion do robo: titulo, descricao e tags do roteiro conferido
                    rot = item["roteiro"]
                    tit = TITULO_FIX.get(item["log_id"]) or robo.limpa(rot["titulo_youtube"])
                    ex = f"principal_lote_{item['log_id']}_{it['tipo']}"
                    it["titulo"] = tit if it["tipo"] == "video" else tit[:88] + " #shorts"
                    it["desc"] = desc_motion(item, ex) + (" #shorts" if it["tipo"] == "short" else "")
                    tags = [robo.limpa(x) for x in rot.get("tags", [])][:12] + ["Rede Global", item["config"]["nome"]]
                else:
                    tags = p.get("tags") or ["Rede Global"]
                if k == 0 and it["titulo"].strip().lower() in ja:
                    log(chave, "ja estava no canal, pulado")
                    e["status"] = "ok"; e["obs"] = "ja estava no canal"
                    break
                pasta = Path("saida_lote") / chave
                mp4 = baixar(it["url"], pasta / f"{k}.mp4")
                capa = baixar(it["capa"], pasta / f"{k}.jpg") if it.get("capa") else None
                t = base_t + timedelta(minutes=10 * k)
                vid = enviar(yt, mp4, it["titulo"], it["desc"], tags, iso(t), capa)
                enviados += 1
                e[f"v{k}"] = vid
                e[f"publica{k}"] = iso(t)
                est[chave] = e
                gravar()
                log(chave, it["tipo"], "enviado", vid, iso(t), it["titulo"][:60])
            if all(e.get(f"v{k}") for k in vale):
                e["status"] = "ok"
        except Parar:
            raise
        except Exception as ex_:
            e["status"] = "falhou"; e["erro"] = str(ex_)[:300]; e["tentativas"] = int(e.get("tentativas") or 0) + 1
            log(chave, "FALHOU", str(ex_)[:300])
        est[chave] = e
        gravar()
    return enviados


def baixar(url, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(url, destino)
    return destino


def extras(yt, dados, est, gravar, ja, t0):
    enviados = 0
    agora = datetime.now(timezone.utc)
    for i, r in enumerate(dados.get("recortes") or []):
        chave = r["chave"]
        if (est.get(chave) or {}).get("status") == "ok":
            continue
        if r["titulo"].strip().lower() in ja:
            est[chave] = {"status": "ok", "obs": "ja estava no canal"}
            continue
        p = Path("saida_lote") / chave
        mp4, capa = baixar(r["video"], p / "v.mp4"), baixar(r["capa"], p / "capa.jpg")
        t = agora + timedelta(minutes=10)
        vid = enviar(yt, mp4, r["titulo"], r["legenda"], ["Rede Global", "Rede Global Responde", "geopolítica"], iso(t), capa)
        enviados += 1
        est[chave] = {"status": "ok", "video": vid, "publica": iso(t)}
        log(chave, "recorte enviado", vid)
        gravar()
    pl = None
    for i, ep in enumerate(dados.get("podcasts") or []):
        chave = ep["chave"]
        if (est.get(chave) or {}).get("status") == "ok":
            continue
        titulo = podcast_yt.titulo_yt("pt", ep["titulo"])
        if titulo.strip().lower() in ja:
            est[chave] = {"status": "ok", "obs": "ja estava no canal"}
            continue
        p = Path("saida_lote") / chave
        mp4, capa = baixar(ep["video"], p / "v.mp4"), baixar(ep["capa"], p / "capa.jpg")
        desc = (f"{ep['resumo']}\n\nMatéria completa, com as fontes:\n{robo.redes.utm(ep['link'], 'youtube', 'podcast', '2027-01-02', 'principal_' + chave)}\n\n"
                f"⭐ Assine a Rede Global: {robo.redes.utm('https://www.' + robo.SITE + '/planos', 'youtube', 'podcast', '2027-01-02', 'principal_' + chave + '_assine')}\n\n"
                f"{APP}\n\n{podcast_yt.SINTETICA['pt']}\n\n{robo.ASSINATURA_RG}\n\n#RedeGlobal {podcast_yt.MARCA}")
        t = max(t0 + timedelta(minutes=30 * i + 20), agora + timedelta(minutes=12 + 2 * i))
        vid = enviar(yt, mp4, titulo, desc, ["Rede Global", "podcast", "Podcast Rede Global"] + ep.get("tags", []), iso(t), capa)
        enviados += 1
        e = {"status": "ok", "video": vid, "publica": iso(t)}
        try:
            pl = pl or podcast_yt._playlist(yt, log)
            yt.playlistItems().insert(part="snippet", body={"snippet": {"playlistId": pl, "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
            e["playlist"] = pl
        except Exception as ex_:
            e["playlist"] = "falhou: " + str(ex_)[:200]
        est[chave] = e
        log(chave, "podcast enviado", vid, e["playlist"])
        gravar()
    return enviados


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--max", type=int, default=35, help="envios por rodada neste shard")
    ap.add_argument("--inicio", default="2027-01-02T02:30:00Z", help="vaga da 1a peca; depois, uma a cada 20 min")
    ap.add_argument("--estado", default="estado.json")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--extras", action="store_true", help="recorte da live e podcasts (so no shard 0)")
    ap.add_argument("--shorts", action="store_true", help="tambem o Short 9:16 da mesma peca (so com OK do Edson; padrao: so 16:9)")
    a = ap.parse_args()
    try:
        est = json.loads(Path(a.estado).read_text(encoding="utf-8"))
    except Exception:
        est = {}
    def gravar():
        Path(a.estado).write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")
    fila = json.loads((AQUI / "fila.json").read_text(encoding="utf-8"))["fila"]
    t0 = datetime.fromisoformat(a.inicio.replace("Z", "+00:00"))
    yt = robo.youtube(CANAL)
    ja = ja_no_canal(yt)
    log("titulos ja no canal:", len(ja))
    n = 0
    try:
        if a.extras:
            n += extras(yt, json.loads((AQUI / "extras.json").read_text(encoding="utf-8")), est, gravar, ja, t0)
        lista = json.loads((AQUI / "pecas.json").read_text(encoding="utf-8"))["pecas"]
        n += pecas(yt, lista, fila, est, gravar, a, ja, t0)
    except Parar as e:
        log("PAROU por cota/limite do YouTube:", e)
    gravar()
    ok = sum(1 for k, v in est.items() if v.get("status") == "ok")
    falhou = [k for k, v in est.items() if v.get("status") == "falhou"]
    log(f"shard {a.shard}: {n} envios nesta rodada; {ok} itens prontos; falharam: {falhou}")


if __name__ == "__main__":
    main()
