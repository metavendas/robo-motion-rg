"""Motion vertical da receita-destaque da Gastronomia (23/12/2026, pedido do Edson: "promova as receitas - um motion +
artigo juntos"). A receita do dia nasce no banco as 10h30 BRT (cron gastro-destaque-dia: artigo + item na fila
artigos_redes_fila para a vaga das 11h). Quando o artigos.py pega esse item, este modulo:

  1. busca a receita pela fila (RPC publica gastro_motion_dados: so devolve se passou no portao gastro_pode_promover:
     publicada, com foto, alergenos conferidos, sem "vacina");
  2. monta o motion 9:16 de ~22 s (render/gastro.html: foto, ingredientes, 3 passos, chamada; aviso de alergenos fixo),
     sem narracao e sem IA (texto da propria receita; custo zero, nada de cota);
  3. sobe ao bucket do robo e devolve as URLs. O artigos.py entao publica O MESMO POST com video: Reel nas 2 Paginas do
     Facebook e video no Threads, com o texto e o link do artigo (motion + artigo juntos, sem post duplicado),
     e acrescenta Reel no Instagram e video no canal do Telegram e no app.

Se qualquer passo falhar, o artigo sai do jeito de sempre (cartao com link): o motion nunca segura o artigo.
Desligar sem mexer no codigo: variavel do repositorio GASTRO_MOTION = nao.
Previa local (sem publicar): python gastro.py --previa receita.json --saida pasta
"""
import argparse, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RENDER = AQUI / "render"
SITE = "redeglobaldecomunicacao.com.br"
REST = "https://nojwziftqhlwewzaoieh.supabase.co/rest/v1/rpc/gastro_motion_dados"
# chave publicavel (anon) do site: e publica por natureza (vai no HTML do site); so alcanca a RPC de dados publicos
ANON = os.environ.get("RG_ANON_KEY", "").strip() or "sb_publishable_QcHlRRukCScLdSmokCg1DQ_bmxV1zw6"
BPM, BEAT = 100, 0.6
UTM = "utm_source={rede}&utm_medium=social&utm_campaign=gastro_destaque&utm_content={dia}"
HASHTAGS = ["#receita", "#receitadodia", "#gastronomia", "#cozinha", "#redeglobal"]


def log(*a):
    print(time.strftime("%H:%M:%S"), "[gastro]", *a, flush=True)


def ligado():
    return os.environ.get("GASTRO_MOTION", "").strip().lower() not in ("nao", "não", "0", "off")


# ------------------------------------------------------------------ dados da receita -> roteiro de tela
PLURAL = {"colher": "colheres", "xicara": "xícaras", "xícara": "xícaras", "pitada": "pitadas", "unidade": "unidades",
          "dente": "dentes", "lata": "latas", "copo": "copos", "fatia": "fatias", "folha": "folhas", "maço": "maços",
          "ramo": "ramos", "pacote": "pacotes", "caixa": "caixas", "pote": "potes"}


def _num(q):
    if q is None:
        return ""
    q = float(q)
    fr = {0.25: "¼", 0.5: "½", 0.75: "¾", 0.33: "⅓"}
    inteiro, resto = int(q), round(q - int(q), 2)
    if resto in fr:
        return (f"{inteiro} " if inteiro else "") + fr[resto]
    return f"{q:g}".replace(".", ",")


def quantidade(q, u):
    u = (u or "").strip()
    if not q and (not u or "gosto" in u):
        return "a gosto"
    n = _num(q)
    if u and q and float(q) > 1:
        primeira = u.split(" ")[0]
        if primeira.lower() in PLURAL:
            u = PLURAL[primeira.lower()] + u[len(primeira):]
    return f"{n} {u}".strip()


def tres_passos(passos):
    """1o passo, o passo do ponto (o que tem tempo ou numero, no miolo) e o ultimo: o essencial em 3 telas."""
    p = [s.strip() for s in passos if s and s.strip()]
    if len(p) <= 3:
        return p
    miolo = list(range(1, len(p) - 1))
    chave = next((i for i in miolo if re.search(r"minut|ponto|até", p[i], re.I)), None)
    if chave is None:
        chave = next((i for i in miolo if re.search(r"\d", p[i])), len(p) // 2)
    return [p[0], p[chave], p[-1]]


def alergenos_txt(r):
    al = [a for a in (r.get("alergenos") or []) if a]
    base = (f"<b>Contém:</b> {', '.join(al)}. " if al else "") + "Confira os alérgenos antes de preparar."
    av = (r.get("aviso_seguranca") or "").strip()
    return base + (f" {av}" if av and len(av) < 120 else "")


def roteiro(r, dia):
    ingr = [{"q": quantidade(i.get("q"), i.get("u")), "n": i["n"]} for i in (r.get("ingredientes") or []) if i.get("n")]
    mostra = ingr[:5]  # 5 linhas: letra grande no celular (regra de acessibilidade)
    dif = {"facil": "Fácil", "fácil": "Fácil", "media": "Média", "média": "Média", "dificil": "Difícil", "difícil": "Difícil"}
    meta = []
    if r.get("tempo_min"):
        meta.append(f"<b>{r['tempo_min']}</b> min")
    if r.get("porcoes"):
        meta.append(f"<b>{r['porcoes']}</b> porções")
    if r.get("dificuldade"):
        meta.append(dif.get(str(r["dificuldade"]).lower(), str(r["dificuldade"]).capitalize()))
    passos = [{"n": k + 1, "texto": t} for k, t in enumerate(tres_passos(r.get("passos") or []))]
    # tempos na grade de batidas (cortes no compasso da trilha)
    cenas, t = [], 0.0
    for cid, batidas in (("gancho", 6), ("ing", 7 + len(mostra) // 2), ("passos", 5 * max(1, len(passos))), ("cta", 7)):
        cenas.append({"id": cid, "ini": round(t, 3), "dur": round(batidas * BEAT, 3)})
        t += batidas * BEAT
    return {"dia": dia, "titulo": r["titulo"].strip(), "meta": meta, "ingredientes": mostra,
            "ingredientes_mais": (f"{len(ingr) - len(mostra)} {'item' if len(ingr) - len(mostra) == 1 else 'itens'}" if len(ingr) > len(mostra) else ""),
            "passos": passos, "alergenos": alergenos_txt(r), "url": SITE, "cenas": cenas, "duracao": round(t, 3),
            "semente": int(dia.replace("-", "")) + 7}


# ------------------------------------------------------------------ montagem
def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode:
        raise RuntimeError(f"{Path(cmd[1] if cmd[0] in ('node', 'python', sys.executable) else cmd[0]).name}: {(r.stderr or r.stdout)[-600:]}")
    return r.stdout


def montar(r, dia, pasta: Path, nw=3):
    """Receita -> MP4 9:16 conferido. Devolve (mp4, capa_jpg, dados)."""
    pasta.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(r["foto_url"], headers={"User-Agent": "rg-gastro"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        (pasta / "capa.jpg").write_bytes(resp.read())
    dados = roteiro(r, dia)
    (pasta / "dados.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    dur = dados["duracao"]
    cortes = ",".join(str(c["ini"]) for c in dados["cenas"][1:])
    run([sys.executable, str(RENDER / "trilha.py"), str(pasta / "trilha.wav"), str(BPM), str(dados["semente"]), str(dur), cortes,
         str(dados["cenas"][-1]["ini"])])
    env = {**os.environ, "MOTION_PAGINA": "gastro.html"}
    q = pasta / "q"
    log("render", f"{dur:.1f}s", dados["titulo"])
    run(["node", str(RENDER / "shot.mjs"), str(pasta), "9x16", str(q), str(nw)], env=env)
    mp4 = pasta / f"gastro_{dia}_9x16.mp4"
    # sem narracao: trilha por codigo normalizada em -14 LUFS, saida suave no fim
    run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", "30", "-i", str(q / "f_%05d.jpg"), "-i", str(pasta / "trilha.wav"),
         "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", "30",
         "-af", f"loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st={dur - 1.2:.2f}:d=1.2", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", "-t", f"{dur:.3f}", str(mp4)])
    for f in q.glob("*.jpg"):
        f.unlink()
    q.rmdir()
    # capa: quadro do gancho com o titulo inteiro
    run(["node", str(RENDER / "shot.mjs"), str(pasta), "9x16", str(pasta), "1", str(round(dados["cenas"][0]["dur"] - 0.6, 2))], env=env)
    s = next(pasta.glob("s_9x16_*.jpg"))
    capa = pasta / "capa_9x16.jpg"
    s.replace(capa)
    conferir(mp4, dur)
    return mp4, capa, dados


def conferir(mp4, dur):
    """Prova por efeito: duracao, resolucao, audio presente e nao mudo."""
    pr = json.loads(run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", str(mp4)]))
    d = float(pr["format"]["duration"])
    v = next(s for s in pr["streams"] if s["codec_type"] == "video")
    if abs(d - dur) > 0.5 or (v["width"], v["height"]) != (1080, 1920) or not any(s["codec_type"] == "audio" for s in pr["streams"]):
        raise RuntimeError(f"conferencia do video falhou: {d:.1f}s {v['width']}x{v['height']}")
    vol = subprocess.run(["ffmpeg", "-i", str(mp4), "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.search(r"mean_volume: (-?[\d.]+)", vol)
    if not m or float(m.group(1)) < -40:
        raise RuntimeError("audio mudo")


# ------------------------------------------------------------------ integracao com o artigos.py
def buscar(fila_id):
    if not ANON:
        return None
    req = urllib.request.Request(REST, data=json.dumps({"p_fila": fila_id}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "apikey": ANON, "Authorization": f"Bearer {ANON}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def preparar(it, edge_motion, pasta=Path("gastro_saida")):
    """Chamado pelo artigos.py para cada item. None = nao e receita-destaque (ou motion desligado/falhou): segue o artigo normal."""
    if not ligado():
        return None
    try:
        r = buscar(it["id"])
    except Exception as e:
        log("consulta da receita falhou (segue so o artigo):", str(e)[:200])
        return None
    if not r:
        return None
    dia = r.get("dia") or time.strftime("%Y-%m-%d")
    try:
        mp4, capa, dados = montar(r, dia, pasta)
        leve = pasta / "leve.mp4"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-vf", "scale=720:1280", "-c:v", "libx264", "-crf", "27",
             "-c:a", "aac", "-b:a", "112k", "-movflags", "+faststart", str(leve)])
        urls = {}
        for nome, arq, tipo in (("9x16", mp4, "video/mp4"), ("9x16_leve", leve, "video/mp4"), ("capa", capa, "image/jpeg")):
            ext = "jpg" if tipo.startswith("image") else "mp4"
            u = edge_motion("upload_url", caminho=f"{dia}/gastronomia/{nome}.{ext}")
            req = urllib.request.Request(u["upload"], data=arq.read_bytes(), method="PUT", headers={"Content-Type": tipo, "x-upsert": "true"})
            with urllib.request.urlopen(req, timeout=600) as resp:
                resp.read()
            urls[nome] = u["publico"]
        log("motion pronto:", dados["titulo"], f"{dados['duracao']:.1f}s")
        return {"urls": urls, "receita": r, "dia": dia, "duracao": dados["duracao"]}
    except Exception as e:
        log("motion falhou (segue so o artigo):", str(e)[:300])
        try:
            edge_motion("avisar", titulo="Motion da receita do dia não saiu", texto=f"{r.get('titulo')}: {str(e)[:300]}. O artigo saiu normal.")
        except Exception:
            pass
        return None


def link_receita(it, rede, dia):
    base = it["links"].get(rede) or it["link"]
    return base if "utm_" in base else base + ("&" if "?" in base else "?") + UTM.format(rede=rede, dia=dia)


def textos_extra(it, g):
    """Instagram (sem link clicavel), Telegram e app: o texto do artigo do dia + o link da receita."""
    r, dia = g["receita"], g["dia"]
    resumo = (r.get("resumo") or "").strip()
    return {
        "reel": f"{r['titulo']}\nReceita do dia · Gastronomia Rede Global\n\n{resumo}\n\n"
                f"Receita completa grátis, com ingredientes e passo a passo: {SITE} (link na bio), aba Gastronomia.\n\n" + " ".join(HASHTAGS),
        "telegram": f"<b>🍳 Receita do dia: {r['titulo']}</b>\n\n{resumo}\n\n▶️ <a href=\"{link_receita(it, 'telegram', dia)}\">Receita completa grátis</a>",
        "app": f"🍳 Receita do dia: {r['titulo']}\n\n{resumo}\n\nReceita completa: {link_receita(it, 'app', dia)}",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--previa", required=True, help="JSON da receita (mesmo formato da RPC gastro_motion_dados)")
    ap.add_argument("--saida", default="gastro_previa")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    r = json.loads(Path(a.previa).read_text(encoding="utf-8"))
    mp4, capa, dados = montar(r, r.get("dia") or time.strftime("%Y-%m-%d"), Path(a.saida), a.workers)
    print(json.dumps({"mp4": str(mp4), "capa": str(capa), "duracao": dados["duracao"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()


# ------------------------------------------------------------------ publicacao com video (usada pelo artigos.py)
def facebook_video(it, g):
    """Reel nas 2 Paginas com o MESMO texto e link do artigo (em vez do cartao com link)."""
    import redes
    txt = {"facebook": lambda i: (it["textos"]["facebook"] if i == 0 else f"{redes.ABERTURAS[i % len(redes.ABERTURAS)]} {it['textos']['facebook']}")
           + ("" if it["links"]["facebook"] in it["textos"]["facebook"] else f"\n\n{it['links']['facebook']}")}
    return {**redes.facebook({"paginas": it.get("paginas_fb")} if it.get("paginas_fb") else {}, {"9x16": g["urls"]["9x16"]}, txt), "motion": True}


def threads_video(it, g, edge_motion):
    import redes
    link = it["links"]["threads"]
    texto = it["textos"]["threads"]
    texto = (texto if link in texto else texto[:500 - len(link) - 2] + "\n\n" + link)[:500]
    return {**redes.threads(edge_motion, {"9x16": g["urls"]["9x16"]}, {"threads": texto}), "motion": True}


def app_video(it, g):
    import redes
    return {**redes.app({}, {"9x16_leve": g["urls"]["9x16_leve"]}, {"app": textos_extra(it, g)["app"]}, False), "motion": True}


def extras(it, g, edge_motion):
    """Redes que o artigo das 11h nao usa: Reel no Instagram e video no canal do Telegram. Nunca levanta excecao."""
    import redes
    tx, res = textos_extra(it, g), {}
    if os.environ.get("META_TOKEN", "").strip():
        try:
            res["instagram"] = {"ok": True, **redes.instagram({}, {"9x16": g["urls"]["9x16"]}, {"reel": tx["reel"]})}
        except Exception as e:
            res["instagram"] = {"ok": False, "erro": str(e)[:300]}
    try:
        res["telegram"] = {"ok": True, **(edge_motion("telegram", para="canal", video_url=g["urls"]["9x16_leve"], texto=tx["telegram"], silencioso=True) or {})}
    except Exception as e:
        res["telegram"] = {"ok": False, "erro": str(e)[:300]}
    for k, v in res.items():
        log(k, "ok" if v.get("ok") else "falhou: " + v.get("erro", ""))
    return res
