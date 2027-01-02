"""Recorte diario de programa (Rede Global Responde e proximas edicoes), 01/01/2027.

Pedido do Edson: um recorte por dia em todos os canais, seguindo o rodizio (canal_rodizio), com a tela final de assinatura,
em PT e, quando houver, EN e ES. Regra 28: o programa completo ja esta no ar no site antes de qualquer corte (a pagina
de cada idioma vem no manifesto e e conferida aqui antes de publicar).

Como serve as proximas edicoes: cada edicao ganha um manifesto em recortes/<nome>.json (dia de cada recorte, titulo e
legenda por idioma, arquivos no bucket robo-motion com md5). O workflow roda todo dia as 17h de Brasilia, acha o recorte
do dia em todos os manifestos e publica. Dia sem recorte = sai sem fazer nada.

Canais:
  PT  app (todo dia) + TikTok (todo dia, fila do Buffer na janela das 21h BRT) + YouTube Short no 1o canal PT do dia (ordem yt_pt_preferencia) + Instagram, Facebook, Threads,
      LinkedIn e Telegram so nos dias deles no rodizio. Publica na hora.
  EN/ES  YouTube Short (CANAL_EN/ES) e Reel na Pagina do idioma, agendados para 20h (EN) e 22h (ES) de Brasilia, fora das
      19h e 21h dos motions, no 1o dia do rodizio daquele canal a partir de hoje.
"""
import argparse, hashlib, json, os, re, subprocess, sys, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import redes
import robo
import rodizio

PUB = "https://nojwziftqhlwewzaoieh.supabase.co/storage/v1/object/public/robo-motion/"
SITE_RE = re.compile(r"https://www\.redeglobaldecomunicacao\.com\.br[^\s<>\"')]*")
BRT = timezone(timedelta(hours=-3))
HORA_BRT = {"en": 20, "es": 22}
LINGUA = {"pt": "pt-BR", "en": "en-US", "es": "es-US"}


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def hoje_brt():
    return datetime.now(BRT).date()


def achar(dia, manifesto=None, tipo="recorte"):
    """tipo (02/01/2027): "recorte" (curto, 9:16 + 16:9, 17h) ou "destaque" (2 a 3 min, so 16:9, app + principal, 12h; destaque.py)."""
    pasta = Path(__file__).resolve().parent / "recortes"
    arqs = [pasta / f"{manifesto}.json"] if manifesto else sorted(pasta.glob("*.json"))
    for a in arqs:
        m = json.loads(a.read_text(encoding="utf-8"))
        for r in m["recortes"]:
            if r["dia"] == dia and r.get("tipo", "recorte") == tipo:
                return m, r
    return None, None


def baixar(m, r, lg, pasta):
    """Baixa do bucket e confere md5 (arquivo trocado no meio do caminho = nao publica)."""
    loc = {}
    for nome, md5 in r["idiomas"][lg]["arquivos"].items():
        p = pasta / nome
        urllib.request.urlretrieve(PUB + f"{m['bucket']}/{nome}", p)
        if hashlib.md5(p.read_bytes()).hexdigest() != md5:
            raise SystemExit(f"md5 diferente: {nome}")
        chave = ("capa_" if nome.startswith("capa") else "") + ("9x16" if "9x16" in nome else "16x9")
        loc[chave] = p
    return loc


def urls_de(m, r, lg, loc, pasta):
    pre = f"{m['prefixo']}_{r['id']}_{lg}"
    u = {"9x16": PUB + f"{m['bucket']}/{pre}_9x16_leve.mp4", "16x9": PUB + f"{m['bucket']}/{pre}_16x9_leve.mp4",
         "capa_9x16": PUB + f"{m['bucket']}/capa_{pre}_9x16.jpg", "capa_16x9": PUB + f"{m['bucket']}/capa_{pre}_16x9.jpg"}
    # versao 720p para Telegram e app (o bot nao aceita video grande por link); destaque (so 16:9) sai em 1280x720
    v = "9x16" if "9x16" in loc else "16x9"
    leve = pasta / f"{pre}_{v}_tg_leve.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(loc[v]), "-vf", "scale=720:1280" if v == "9x16" else "scale=1280:720", "-c:v", "libx264",
                    "-preset", "medium", "-crf", "27", "-c:a", "aac", "-b:a", "112k", "-movflags", "+faststart", str(leve)], check=True)
    x = robo.edge("upload_url", caminho=f"{m['bucket']}/{leve.name}")
    req = urllib.request.Request(x["upload"], data=leve.read_bytes(), method="PUT", headers={"Content-Type": "video/mp4", "x-upsert": "true"})
    with urllib.request.urlopen(req, timeout=600) as y:
        y.read()
    u["9x16_leve"] = u["16x9_leve"] = x["publico"]
    return u


def pagina_no_ar(url):
    """Regra 28: o completo precisa estar no ar antes do corte."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "robo-motion-rg"}), timeout=30) as x:
            return x.status == 200
    except Exception as e:
        log("pagina do completo nao abriu:", url, str(e)[:120])
        return False


def textos(m, r, lg):
    t = r["idiomas"][lg]
    tit, leg, dia, tema = t["titulo"], t["legenda"], r["dia"], f"recorte_{m['prefixo']}"
    com = lambda rede, ex="": SITE_RE.sub(lambda k: redes.utm(k.group(0), rede, tema, dia, ex), leg)
    prim = leg.split("\n\n")[0]
    tags = [h.lstrip("#") for h in re.findall(r"#\w+", leg)]
    return {
        "titulo": tit, "tags": tags or ["Rede Global"],
        "yt_desc": lambda h: com("youtube", h.lstrip("@")) + "\n\n#shorts",
        "facebook": lambda i: f"{tit}\n\n" + com("facebook", f"pagina{i + 1}" if lg == "pt" else f"pagina_{lg}"),
        "reel": f"{tit}\n\n" + com("instagram") + "\n\nLink no perfil.",
        "threads": f"{prim}\n\n{redes.utm(m['pagina'][lg], 'threads', tema, dia)}"[:500],
        "linkedin": f"{tit}\n\n" + com("linkedin"),
        "telegram": f"<b>{redes._esc(tit)}</b>\n\n{redes._esc(com('telegram'))}",
        "app": f"🎬 {tit}\n\n" + com("app"),
        "tiktok": tiktok_texto(tit, leg, lg),
    }


def tiktok_texto(tit, leg, lg):
    """Legenda do TikTok: link nao e clicavel la, entao o convite vira 'toque em Assinar (link no perfil)' e o app."""
    conv = {"pt": ("▶ O programa completo é exclusivo para assinantes: toque em Assinar no site da Rede Global (link no perfil).",
                   "📲 Siga também pelo app Rede Global, no site ou no Google Play.")}
    a, b = conv.get(lg, conv["pt"])
    linhas = []
    for ln in leg.split("\n"):
        if ln.startswith("▶"):
            ln = a
        elif ln.startswith("📲"):
            ln = b
        linhas.append(SITE_RE.sub("", ln).rstrip() if not ln.startswith(("▶", "📲")) else ln)
    return (f"{tit}\n\n" + "\n".join(linhas))[:2100]


def tiktok_fila(m, r, urls, tx):
    """Fila do TikTok PT (Edge recorte-tiktok -> tiktok_buffer_fila; quem posta e a Edge tiktok-buffer pelo Buffer).
    Sai na janela das 21h de Brasilia do dia do recorte; prioridade baixa para nunca tirar a vaga do motion diario
    (teto 2/dia desde 01/01/2027). Um por dia e sem repetir: log_id fixo por recorte, repetir nao duplica."""
    d = date.fromisoformat(r["dia"])
    quando = datetime(d.year, d.month, d.day, 21, 0, tzinfo=BRT).astimezone(timezone.utc)
    corpo = {"edicao": int(m["edicao"]), "n": int(re.sub(r"\D", "", r["id"]) or 0), "pagina_url": m["pagina"]["pt"],
             "video_url": urls["9x16"], "texto": tx["tiktok"], "publicar_apos": iso(quando)}
    req = urllib.request.Request(robo.EDGE.rsplit("/", 1)[0] + "/recorte-tiktok", data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    try:
        with urllib.request.urlopen(req, timeout=60) as x:
            j = json.load(x)
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode("utf-8", "ignore")[:300])
    if not j.get("ok"):
        raise RuntimeError(j.get("erro"))
    return {"fila": j.get("log_id"), "ja_estava": j.get("ja_estava"), "publica_apos": corpo["publicar_apos"]}


def yt_pt(m):
    hoje = set(rodizio.yt_pt_hoje())
    pref = [h.lower() for h in m.get("yt_pt_preferencia") or []]
    if not rodizio.hoje():  # banco mudo: falha aberta no 1o da lista
        return pref[:1]
    return [h for h in pref if h in hoje][:1]


def short_sem_repetir(canal, mp4, titulo, desc, tags, quando, lingua):
    """2a trava (02/01/2027): alem do livro, confere os ultimos 50 envios do proprio canal (inclui agendados e privados)."""
    yt = robo.youtube(canal)
    if robo.ja_no_principal(yt, titulo):
        return {"canal": canal, "pulado": "ja estava no canal (mesmo titulo)"}
    out = {"canal": canal, "short": "https://youtube.com/shorts/" + robo.subir(yt, mp4, titulo, desc, tags, quando, None, None, lingua)}
    if quando:
        out["publica_em"] = quando
    return out


def agenda(lg, canal):
    """1o dia (a partir de hoje) em que o canal do idioma publica no rodizio, no horario fixo do idioma."""
    agora = datetime.now(timezone.utc)
    for k in range(8):
        d = hoje_brt() + timedelta(days=k)
        q = datetime(d.year, d.month, d.day, HORA_BRT[lg], 0, tzinfo=BRT).astimezone(timezone.utc)
        if q - agora > timedelta(minutes=25) and rodizio.pode(lg, canal, dia=d.isoformat()):
            return q
    return None


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dia", default="", help="AAAA-MM-DD (padrao: hoje em Brasilia)")
    ap.add_argument("--manifesto", default="")
    ap.add_argument("--idiomas", default="", help="vazio = todos os do recorte")
    ap.add_argument("--so", default="", help="pt_app,pt_youtube,pt_principal,pt_tiktok,pt_instagram,pt_facebook,pt_threads,pt_linkedin,pt_telegram,"
                                             "en_youtube,en_facebook,es_youtube,es_facebook")
    ap.add_argument("--ignorar-rodizio", action="store_true", help="so para refazer um passo a mao")
    ap.add_argument("--tipo", default="recorte", choices=["recorte", "destaque"])
    ap.add_argument("--estado", default="recorte-estado.json",
                    help="livro do que ja saiu (peca|tipo|destino); o workflow guarda no branch recorte-estado")
    a = ap.parse_args()
    dia = a.dia or hoje_brt().isoformat()
    m, r = achar(dia, a.manifesto or None, a.tipo)
    if not r:
        log("nenhum", a.tipo, "para", dia)
        return
    destaque = a.tipo == "destaque"
    if destaque:  # 02/01/2027 (ideia do Apolo aprovada): destaque de 2 a 3 min vai so ao app e ao principal, em PT
        a.so = ",".join(x for x in (a.so or "pt_app,pt_principal").split(",") if x.strip() in ("pt_app", "pt_principal")) or "nenhum"
    so = {x.strip() for x in a.so.split(",") if x.strip()}
    quer = lambda n: not so or n in so
    livre = lambda lg, canal: a.ignorar_rodizio or rodizio.pode(lg, canal)
    idiomas = [x for x in (a.idiomas.split(",") if a.idiomas else r["idiomas"].keys()) if x in r["idiomas"]]
    pasta = Path("saida"); pasta.mkdir(exist_ok=True)
    res = {"recorte": f"{m['prefixo']}_{r['id']}", "tipo": a.tipo, "dia": dia}

    # 02/01/2027 (Edson: "postou duas vezes o mesmo video... nao pode fazer isto"): o recorte de Cuba saiu 2x porque a
    # rodada agendada das 17h atrasou (rodou 21h59 BRT, ainda 01/01) e repetiu o que os disparos manuais ja tinham feito.
    # Agora cada peca tem um livro por destino: o que ja saiu NUNCA sai de novo, venha do agendamento ou de disparo manual.
    est_p = Path(a.estado)
    try:
        est = json.loads(est_p.read_text(encoding="utf-8"))
    except Exception:
        est = {}
    peca = f"{m['prefixo']}_{r['id']}"

    def chave(nome):
        return f"{peca}|{a.tipo}|{nome}"

    def passo(nome, fn):
        if not quer(nome):
            return
        if chave(nome) in est:
            res[nome] = {"ok": True, "pulado": "ja saiu antes (" + str(est[chave(nome)].get("em", "")) + ")"}
            log(nome, "pulado: ja saiu antes, nao repete", est[chave(nome)])
            return
        try:
            res[nome] = {"ok": True, **(fn() or {})}
            log(nome, "ok", json.dumps(res[nome], ensure_ascii=False)[:300])
            if not res[nome].get("pulado"):
                est[chave(nome)] = {"em": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                    "res": json.dumps(res[nome], ensure_ascii=False)[:300]}
                est_p.write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:
            res[nome] = {"ok": False, "erro": redes._sem_token(str(e))[:400]}
            log(nome, "FALHOU", res[nome]["erro"])

    def pula(nome, motivo):
        if quer(nome):
            res[nome] = {"ok": True, "pulado": motivo}
            log(nome, "pulado:", motivo)

    if destaque:
        idiomas = [x for x in idiomas if x == "pt"]
    for lg in idiomas:
        if not pagina_no_ar(m["pagina"][lg]):
            res[f"{lg}_bloqueado"] = {"ok": False, "erro": "programa completo fora do ar (regra 28)"}
            continue
        loc = baixar(m, r, lg, pasta)
        urls = urls_de(m, r, lg, loc, pasta)
        tx = textos(m, r, lg)
        if lg == "pt":
            dest = {x["destino"]: x for x in robo.edge("destinos", dia=dia)["destinos"]}
            cfg = lambda n: (dest.get(n) or {}).get("config") or {}
            passo("pt_app", lambda: redes.app(cfg("app"), urls, tx, False))
            hs = [] if destaque else yt_pt(m)
            if destaque:
                pass
            elif hs:
                passo("pt_youtube", lambda: short_sem_repetir(hs[0], loc["9x16"], tx["titulo"][:88] + " #shorts", tx["yt_desc"](hs[0]),
                                                             tx["tags"], None, "pt-BR"))
            else:
                pula("pt_youtube", "nenhum canal PT da lista no rodizio de hoje")
            # 02/01/2027 (Edson: recorte de live no principal "sempre em video 16:9"): todo dia, fora do rodizio
            yp = robo.PRINCIPAL
            if robo.PRINCIPAL_PAUSADO:
                pula("pt_principal", "principal pausado (variavel PRINCIPAL_PAUSADO)")
            elif yp not in {k.lower() for k in json.loads(os.environ.get("YT_TOKENS") or "{}")}:
                pula("pt_principal", f"{yp} nao esta em YT_TOKENS")
            else:
                def _principal():
                    yt = robo.youtube(yp)
                    if robo.ja_no_principal(yt, tx["titulo"]):
                        return {"canal": yp, "pulado": "ja estava no principal"}
                    return {"canal": yp, "video": "https://youtu.be/" + robo.subir(
                        yt, loc["16x9"], tx["titulo"][:100], tx["yt_desc"](yp).replace("\n\n#shorts", ""), tx["tags"],
                        None, loc.get("capa_16x9"), None, "pt-BR")}
                passo("pt_principal", _principal)
            passo("pt_tiktok", lambda: tiktok_fila(m, r, urls, tx))
            for rede, fn in (("instagram", lambda: redes.instagram(cfg("instagram"), urls, tx)),
                             ("facebook", lambda: redes.facebook(cfg("facebook"), urls, tx)),
                             ("threads", lambda: redes.threads(robo.edge, urls, tx)),
                             ("linkedin", lambda: redes.linkedin(robo.edge, {"16x9": loc["16x9"]}, tx, m["pagina"]["pt"])),
                             ("telegram", lambda: robo.edge("telegram", para="canal", video_url=urls["9x16_leve"], capa_url=urls["capa_16x9"],
                                                            texto=tx["telegram"], silencioso=True))):
                if livre("pt", rede):
                    passo(f"pt_{rede}", fn)
                else:
                    pula(f"pt_{rede}", "fora do dia no rodizio")
        else:
            canal = (os.environ.get("CANAL_EN" if lg == "en" else "CANAL_ES") or "").strip()
            q = agenda(lg, "youtube")
            if q and canal:
                passo(f"{lg}_youtube", lambda: short_sem_repetir(canal, loc["9x16"], tx["titulo"][:88] + " #shorts", tx["yt_desc"](canal),
                                                                 tx["tags"], iso(q), LINGUA[lg]))
            else:
                pula(f"{lg}_youtube", "sem canal ou sem dia no rodizio em 7 dias")
            qf = agenda(lg, "facebook")
            if qf:
                passo(f"{lg}_facebook", lambda: robo.facebook_versao(lg, urls["9x16"], tx["facebook"](0), qf))
            else:
                pula(f"{lg}_facebook", "sem dia no rodizio em 7 dias")

    Path("destaque-diario.json" if destaque else "recorte-diario.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    linhas = [f"{k}: " + ("ok " if v.get("ok") else "FALHOU ") + json.dumps({kk: vv for kk, vv in v.items() if kk != "ok"}, ensure_ascii=False)[:220]
              for k, v in res.items() if isinstance(v, dict)]
    try:
        robo.edge("avisar", titulo=f"Recorte do dia ({m['programa']} ed. {m['edicao']}, {r['id']}): {dia}", texto="\n".join(linhas)[:3500])
    except Exception as e:
        log("aviso falhou:", e)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if any(isinstance(v, dict) and v.get("ok") is False for v in res.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
