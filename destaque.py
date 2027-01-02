"""Destaques de 2 a 3 minutos das lives (Rede Global Responde e proximas), 02/01/2027.

Ideia do Apolo (Ao Vivo), aprovada pelo Edson em 02/01 para as lives NOVAS ("nos novos videos pode colocar as ideias").
O recorte curto (ate ~75 s, 9:16 + 16:9) continua no recorte_diario.py; o DESTAQUE e um trecho maior, so 16:9, que vai
para o app e para o canal principal do YouTube, um por dia (regra do Edson de 01/01: "poste um por dia").

Fluxo de cada edicao nova:
  1. A conversa da edicao le a transcricao e escolhe 1 a 3 trechos de 110 a 190 s no nosso tom (o que esta por tras),
     escrevendo recortes/destaques/<prefixo>.json (modelo em recortes/destaques/MODELO.json; fica fora de recortes/*.json, que sao so manifestos).
  2. python destaque.py montar recortes/destaques/<prefixo>.json
     -> corta da gravacao (arquivo ou URL), poe a faixa do titulo nos 6 s iniciais e a tela final de assinatura + app
        (recortes/molde/fim_h.png, 5 s), confere a duracao, sobe ao bucket e acrescenta ao manifesto recortes/<prefixo>.json
        cada destaque com "tipo": "destaque" e o dia dele.
  3. O workflow destaque-diario (12h de Brasilia, antes da live das 13h) publica o destaque do dia:
     recorte_diario.py --tipo destaque -> so app + principal 16:9, depois de conferir a pagina do completo (regra 28).
Nada aqui publica; montar so gera arquivos e manifesto. Sem o OK do trecho pela conversa da edicao, nao se monta.
"""
import argparse, hashlib, json, subprocess, sys, tempfile, urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
FONTE_TIT = AQUI / "render" / "fonts" / "InterDisplay-ExtraBold.otf"
FIM = AQUI / "recortes" / "molde" / "fim_h.png"
MIN_S, MAX_S, FIM_S = 110, 190, 5  # 2 a 3 min de conteudo (com folga) + tela final


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(" ".join(map(str, cmd[:4])) + " ... " + r.stderr[-600:])
    return r.stdout


def dur(p):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip())


def esc_dt(s):  # texto para drawtext
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019").replace("%", "\\%")


def montar_um(fonte, d, pasta, pre):
    cortes = d["cortes"]
    conteudo = sum(b - a for a, b in cortes)
    if not MIN_S <= conteudo <= MAX_S:
        raise SystemExit(f"{d['id']}: {conteudo:.0f} s de conteudo; o destaque tem de ficar entre {MIN_S} e {MAX_S} s")
    partes = []
    for i, (a, b) in enumerate(cortes):
        p = pasta / f"{d['id']}_p{i}.mp4"
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{a:.2f}", "-to", f"{b:.2f}", "-i", str(fonte),
             "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p",
             "-af", "aresample=48000", "-ac", "2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "aac", "-b:a", "192k", str(p)])
        partes.append(p)
    fim = pasta / f"{d['id']}_fim.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", str(FIM_S), "-i", str(FIM), "-f", "lavfi", "-t", str(FIM_S),
         "-i", "anullsrc=r=48000:cl=stereo", "-vf", "fps=30,format=yuv420p,fade=in:0:12", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "18", "-c:a", "aac", "-b:a", "192k", "-shortest", str(fim)])
    lista = pasta / f"{d['id']}_lista.txt"
    lista.write_text("".join(f"file '{p.resolve()}'\n" for p in partes + [fim]))
    tit = esc_dt(d["titulo"])
    selo = esc_dt(d.get("selo") or "REDE GLOBAL RESPONDE")
    faixa = (f"drawbox=x=0:y=ih-230:w=iw:h=150:color=black@0.62:t=fill:enable='lt(t,6)',"
             f"drawtext=fontfile='{FONTE_TIT}':text='{selo}':fontcolor=0xF5C542:fontsize=30:x=90:y=h-215:enable='lt(t,6)',"
             f"drawtext=fontfile='{FONTE_TIT}':text='{tit}':fontcolor=white:fontsize=52:x=90:y=h-170:enable='lt(t,6)'")
    mp4 = pasta / f"{pre}_{d['id']}_pt_16x9_leve.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista), "-vf", faixa,
         "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", str(mp4)])
    capa = pasta / f"capa_{pre}_{d['id']}_pt_16x9.jpg"
    t_capa = d.get("capa_em", min(20.0, conteudo / 3))
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t_capa:.2f}", "-i", str(mp4), "-frames:v", "1", "-q:v", "3", str(capa)])
    total = dur(mp4)
    return mp4, capa, total


def subir(bucket, p):
    import robo
    x = robo.edge("upload_url", caminho=f"{bucket}/{p.name}")
    tipo = "video/mp4" if p.suffix == ".mp4" else "image/jpeg"
    req = urllib.request.Request(x["upload"], data=p.read_bytes(), method="PUT", headers={"Content-Type": tipo, "x-upsert": "true"})
    with urllib.request.urlopen(req, timeout=900) as y:
        y.read()


def montar(cfg_path, sem_upload=False):
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    man_p = AQUI / "recortes" / f"{cfg['prefixo']}.json"
    man = json.loads(man_p.read_text(encoding="utf-8")) if man_p.exists() else {
        "programa": cfg.get("programa", "Rede Global Responde"), "edicao": cfg["edicao"], "bucket": cfg["bucket"],
        "prefixo": cfg["prefixo"], "pagina": cfg["pagina"], "yt_pt_preferencia": [], "recortes": []}
    dias = {r["dia"] for r in man["recortes"] if r.get("tipo") == "destaque"}
    fonte = cfg["fonte"]
    pasta = Path(tempfile.mkdtemp(prefix="destaque_"))
    if fonte.startswith("http"):
        loc = pasta / "fonte.mp4"
        urllib.request.urlretrieve(fonte, loc)
        fonte = loc
    for d in cfg["destaques"]:
        if d["dia"] in dias or any(r["id"] == d["id"] for r in man["recortes"]):
            print("ja no manifesto, pulo:", d["id"], d["dia"]); continue
        mp4, capa, total = montar_um(fonte, d, pasta, cfg["prefixo"])
        arqs = {p.name: hashlib.md5(p.read_bytes()).hexdigest() for p in (mp4, capa)}
        if not sem_upload:
            for p in (mp4, capa):
                subir(man["bucket"], p)
        man["recortes"].append({"id": d["id"], "tipo": "destaque", "dia": d["dia"], "tema": d.get("tema", "geopolitica"),
                                "duracao": round(total, 1),
                                "idiomas": {"pt": {"titulo": d["titulo"], "legenda": d["legenda"], "arquivos": arqs}}})
        dias.add(d["dia"])
        print(json.dumps({"id": d["id"], "dia": d["dia"], "duracao": round(total, 1), "arquivo": str(mp4)}, ensure_ascii=False))
    man["recortes"].sort(key=lambda r: (r["dia"], r.get("tipo", "recorte")))
    if not sem_upload:
        man_p.write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return pasta


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("montar"); m.add_argument("config"); m.add_argument("--sem-upload", action="store_true", help="so gera os arquivos (teste)")
    a = ap.parse_args()
    print("pasta:", montar(a.config, a.sem_upload))
