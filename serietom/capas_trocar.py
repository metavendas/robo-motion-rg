"""Troca a capa dos motions JA PUBLICADOS da serie "O que nao te contaram" (25/12/2026).

Por que: regra do Edson (25/12) "todo motion deve sair com capa correta e adequada e profissional". Os episodios
publicados em 24/12 sairam com capa sem foto (ou com o 1o quadro). Aqui a capa nova COM FOTO entra por API:
  - YouTube (canais de tema e EN/ES): thumbnails.set no video longo + credito da foto no fim da descricao.
  - Facebook (Reels das Paginas): POST /{video}/thumbnails (is_preferred) + credito no fim da descricao.
Instagram nao deixa trocar capa de Reel publicado por API (so pelo app); Shorts tambem ficam de fora.
NUNCA mexe no canal principal @redeglobaldecomunicacao (pausado de proposito ate a resposta da monetizacao).

Antes de qualquer troca guarda a capa atual (bucket robo-motion/2026-12-25/capasantigas/ + artefato da rodada) e a
descricao atual (artefato), para desfazer. Cada capa nova passa pela trava capa.exigir antes de subir.
Workflow capas-trocar (Run workflow): aplicar vazio = so guarda a antiga e confere a nova; aplicar = sim troca.
so = filtro opcional (ex.: "youtube", "facebook", "ep09", "ep01_en"); vazio = todos."""
import json, os, sys, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import capa  # noqa: E402
import redes  # noqa: E402
import robo  # noqa: E402

PRINCIPAL = "@redeglobaldecomunicacao"
BUCKET = "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/robo-motion/2026-12-25/capas/"
EDGE = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/robo-motion"
LIC = {"by2": "CC BY 2.0", "bysa4": "CC BY-SA 4.0"}
FOTO = {  # autor, licenca (todas via Wikimedia Commons; ver CREDITOS.md)
    "ep01": ("Thomas Quine", "by2"), "ep02": ("Senado Federal", "by2"), "ep03": ("Yuri Samoilov", "by2"),
    "ep07": ("Gresasc", "bysa4"), "ep09": ("Oniff", "bysa4"), "ep10": ("Solomon203", "bysa4"),
}
CRED = {"pt": "Foto da capa: {a} / Wikimedia Commons, {l}.", "en": "Cover photo: {a} / Wikimedia Commons, {l}.",
        "es": "Foto de portada: {a} / Wikimedia Commons, {l}."}

YT = [  # (ep, idioma, video_id)
    ("ep01", "pt", "xD41uMjQGhw"), ("ep02", "pt", "8Q2iBhSu1_4"), ("ep03", "pt", "yJIcwXk-93o"),
    ("ep07", "pt", "eN1zp-c7i74"), ("ep09", "pt", "rHk5dV8JWtI"), ("ep10", "pt", "xZ_12FuF3HE"),
    ("ep01", "en", "AQ4ZlXMO4ig"), ("ep03", "en", "jKI-tiQn3CI"), ("ep07", "en", "_U4Bvey5HoY"), ("ep10", "en", "LKKyVMZIeJ0"),
    ("ep01", "es", "qiiaiZ21Go8"), ("ep03", "es", "xy4Bth3AMWA"), ("ep07", "es", "t3UD_CElWdk"), ("ep10", "es", "Px9mUL5W1i8"),
]
FB = [  # (ep, idioma, video_id) - PT nas 2 Paginas, EN/ES na Pagina do idioma
    ("ep01", "pt", "4804377886507579"), ("ep01", "pt", "3126571854344729"),
    ("ep02", "pt", "1887797922365115"), ("ep02", "pt", "1531078649084627"),
    ("ep03", "pt", "1520538326669624"), ("ep03", "pt", "1188337416927555"),
    ("ep07", "pt", "29940184888931275"), ("ep07", "pt", "3025360184498778"),
    ("ep09", "pt", "1739608664187542"), ("ep09", "pt", "1769699844582615"),
    ("ep10", "pt", "1159644463358387"), ("ep10", "pt", "1491917703121569"),
    ("ep01", "en", "3831801863649632"), ("ep03", "en", "1524406659818667"),
    ("ep07", "en", "1433420408872369"), ("ep10", "en", "1208100698568893"),
    ("ep01", "es", "4427083974103227"), ("ep03", "es", "1055231517620997"),
    ("ep07", "es", "1178133211285705"), ("ep10", "es", "2140547279906853"),
]

aplicar = (os.environ.get("APLICAR") or "").strip().lower() == "sim"
so = [s.strip().lower() for s in (os.environ.get("SO") or "").split(",") if s.strip()]
OUT = Path("capas_antigas"); OUT.mkdir(exist_ok=True)
relato = []


def quer(plat, ep, lg):
    if not so:
        return True
    chaves = {plat, ep, f"{ep}_{lg}", lg}
    return any(s in chaves for s in so)


def nome_capa(ep, lg, fmt):
    return f"{ep}_capa_{fmt}_foto.jpg" if lg == "pt" else f"{ep}_{lg}_capa_{fmt}_foto.jpg"


def baixar(url, destino):
    req = urllib.request.Request(url, headers={"User-Agent": "robo-motion-rg"})
    destino.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    return destino


def guardar_no_bucket(arq, nome):
    """Copia a capa antiga para robo-motion/2026-12-25/capasantigas/ (fica alem dos 30 dias do artefato)."""
    try:
        req = urllib.request.Request(EDGE, data=json.dumps({"acao": "upload_url", "caminho": f"2026-12-25/capasantigas/{nome}"}).encode(),
                                     headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"]})
        up = json.loads(urllib.request.urlopen(req, timeout=60).read())["upload"]
        put = urllib.request.Request(up, data=arq.read_bytes(), method="PUT", headers={"Content-Type": "image/jpeg", "x-upsert": "true"})
        urllib.request.urlopen(put, timeout=60).read()
        return "bucket ok"
    except Exception as e:
        return "bucket falhou: " + str(e)[:120]


def credito(ep, lg):
    a, l = FOTO[ep]
    return CRED[lg].format(a=a, l=LIC[l])


def nova(ep, lg, fmt):
    arq = OUT / ("nova_" + nome_capa(ep, lg, fmt))
    if not arq.exists():
        baixar(BUCKET + nome_capa(ep, lg, fmt), arq)
    capa.exigir(str(arq), fmt)  # trava: para aqui se a capa nova nao passar
    return arq


def handle(ep, lg):
    if lg == "pt":
        h = json.loads(Path(f"serietom/{ep}.json").read_text(encoding="utf-8"))["canal_youtube"]
    else:
        h = os.environ.get(f"CANAL_{lg.upper()}") or ""
    h = h.strip()
    if not h:
        raise RuntimeError(f"canal vazio para {ep}_{lg}")
    if h.lower() == PRINCIPAL:
        raise RuntimeError("canal principal: NUNCA mexer")
    return h if lg == "pt" else h.lower()


# ------------------------------------------------------------------ YouTube
def youtube():
    from googleapiclient.http import MediaFileUpload
    servicos = {}
    for i, (ep, lg, vid) in enumerate(YT):
        if not quer("youtube", ep, lg):
            continue
        r = {"plat": "youtube", "ep": ep, "lg": lg, "id": vid}
        try:
            h = handle(ep, lg)
            r["canal"] = h
            yt = servicos.get(h) or servicos.setdefault(h, robo.youtube(h))
            it = yt.videos().list(part="snippet", id=vid).execute().get("items", [])
            if not it:
                raise RuntimeError("video nao encontrado neste canal")
            sn = it[0]["snippet"]
            th = sn.get("thumbnails", {})
            url = (th.get("maxres") or th.get("standard") or th.get("high") or {}).get("url")
            antiga = baixar(url, OUT / f"capa_antiga_yt_{ep}_{lg}.jpg")
            r["antiga"] = guardar_no_bucket(antiga, antiga.name)
            r["descricao_antes"] = sn.get("description", "")
            arq = nova(ep, lg, "16x9")
            cred = credito(ep, lg)
            if not aplicar:
                r["previa"] = f"troca capa por {arq.name}; descricao ganha: {cred}"
            else:
                yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(arq), mimetype="image/jpeg")).execute()
                r["capa"] = "ok"
                if cred not in sn.get("description", ""):
                    corpo = {k: v for k, v in sn.items() if k in ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")}
                    corpo["description"] = (sn.get("description", "").rstrip() + "\n\n" + cred)[:4900]
                    yt.videos().update(part="snippet", body={"id": vid, "snippet": corpo}).execute()
                    r["credito"] = "ok"
                else:
                    r["credito"] = "ja tinha"
        except Exception as e:
            r["erro"] = redes._sem_token(str(e))[:300]
        print(json.dumps({k: v for k, v in r.items() if k != "descricao_antes"}, ensure_ascii=False), flush=True)
        relato.append(r)


# ------------------------------------------------------------------ Facebook
def facebook():
    G, H = redes.GRAPH, redes._http
    tok = os.environ["META_TOKEN"].strip()
    paginas = H(f"{G}/me/accounts?fields=id,name,access_token&limit=100&access_token={tok}")[0].get("data", [])
    for i, (ep, lg, vid) in enumerate(FB):
        if not quer("facebook", ep, lg):
            continue
        r = {"plat": "facebook", "ep": ep, "lg": lg, "id": vid}
        try:
            dono = None
            for p in paginas:
                try:
                    v = H(f"{G}/{vid}?fields=from,description,permalink_url,thumbnails{{uri,is_preferred}}&access_token={p['access_token']}")[0]
                except Exception:
                    continue
                if (v.get("from") or {}).get("id") == p["id"]:
                    dono = p
                    break
            if not dono:
                raise RuntimeError("nenhuma Pagina do token e dona deste video")
            r["pagina"] = dono["name"]
            r["link"] = v.get("permalink_url")
            ths = (v.get("thumbnails") or {}).get("data", [])
            pref = next((t for t in ths if t.get("is_preferred")), ths[0] if ths else None)
            if pref and pref.get("uri"):
                antiga = baixar(pref["uri"], OUT / f"capa_antiga_fb_{ep}_{lg}_{i}.jpg")
                r["antiga"] = guardar_no_bucket(antiga, antiga.name)
            r["descricao_antes"] = v.get("description") or ""
            arq = nova(ep, lg, "9x16")
            cred = credito(ep, lg)
            if not aplicar:
                r["previa"] = f"troca capa por {arq.name}; descricao ganha: {cred}"
            else:
                r["capa"] = redes.fb_capa(vid, dono["access_token"], BUCKET + nome_capa(ep, lg, "9x16"))
                atual = v.get("description") or ""
                if cred not in atual:
                    H(f"{G}/{vid}", {"description": (atual.rstrip() + "\n\n" + cred), "access_token": dono["access_token"]}, form=True)
                    r["credito"] = "ok"
                else:
                    r["credito"] = "ja tinha"
                chk = H(f"{G}/{vid}?fields=thumbnails{{uri,is_preferred}}&access_token={dono['access_token']}")[0]
                r["preferida_agora"] = sum(1 for t in (chk.get("thumbnails") or {}).get("data", []) if t.get("is_preferred"))
        except Exception as e:
            r["erro"] = redes._sem_token(str(e))[:300]
        print(json.dumps({k: v for k, v in r.items() if k != "descricao_antes"}, ensure_ascii=False), flush=True)
        relato.append(r)


print("modo:", "APLICAR" if aplicar else "so guardar a antiga e conferir a nova", "| filtro:", so or "todos", flush=True)
youtube()
facebook()
Path("capas_trocar_relato.json").write_text(json.dumps(relato, ensure_ascii=False, indent=1), encoding="utf-8")
falhas = [r for r in relato if r.get("erro") or (aplicar and r["plat"] == "facebook" and r.get("capa") not in ("ok",))]
print(f"FIM: {len(relato)} itens, {len(falhas)} com problema", flush=True)
sys.exit(1 if falhas else 0)
