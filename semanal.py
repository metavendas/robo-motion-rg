"""Compilacao semanal dos motions (pedido do Edson 21/12/2026): "A semana em Saude", "A semana em Economia"...

Todo domingo de manha junta os motions publicados na semana (domingo a sabado), por tema, num video 16:9
com abertura nova (lista das noticias da semana), as noticias uma depois da outra SEM o fecho de cada uma,
e um fecho unico "Assine nosso conteudo...". Objetivo: horas assistidas (video longo conta para o YPP; Short nao).

De onde vem cada motion: dos artefatos do GitHub Actions das rodadas diarias (video 16:9 em HD + dados.json com
o tempo do fecho), guardados 10 dias. Nao usa o bucket do Supabase (1 GB gratis nao comporta uma semana em HD).

Regras: tema com menos de SEMANAL_MIN_TEMA motions na semana nao sai (video curto demais nao ajuda).
O canal principal so recebe a compilacao geral (todos os temas) quando robo.PRINCIPAL_PAUSADO for False.
Capitulos na descricao (YouTube exige o 1o em 00:00 e cada um com 10 s ou mais).

Uso:
  python semanal.py                              # semana que terminou ontem (domingo -> sabado), publica
  python semanal.py --ate 2026-12-26 --sem-publicar --saida semanal/
  python semanal.py --local pasta_com_motions --sem-publicar --sem-voz   # teste sem GitHub nem Supabase
Segredos: GITHUB_TOKEN (o do proprio Actions basta), ROBO_MOTION_KEY, YT_CLIENT_SECRET, YT_TOKENS.
"""
import argparse, io, json, os, re, shutil, sys, urllib.error, urllib.request, zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import redes
import robo
from robo import RENDER, dur_audio, edge, limpa, log, run

REPO = os.environ.get("GITHUB_REPOSITORY", "metavendas/robo-motion-rg")
MIN_TEMA = int(os.environ.get("SEMANAL_MIN_TEMA") or 3)
MAX_MIN = float(os.environ.get("SEMANAL_MAX_MIN") or 15)   # teto (mudanca 2: 10 a 15 min)
ALVO_MIN = float(os.environ.get("SEMANAL_ALVO_MIN") or 10)  # as pontes crescem para chegar perto disto
CPS = 14.5  # caracteres falados por segundo na voz Chirp (medido nos motions)
MESES = ["", "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


# ------------------------------------------------------------------ coleta (artefatos do GitHub)
class _SemRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _gh(caminho, bruto=False):
    url = caminho if caminho.startswith("http") else f"https://api.github.com/repos/{REPO}/{caminho}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    if not bruto:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    # o zip do artefato responde 302 para um endereco assinado: segue SEM o token (o armazenamento recusa cabecalho extra)
    try:
        urllib.request.build_opener(_SemRedirect).open(req, timeout=60)
        raise RuntimeError("artefato sem redirecionamento")
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303, 307):
            raise
        destino = e.headers["Location"]
    with urllib.request.urlopen(destino, timeout=600) as r:
        return r.read()


def coletar_github(ini: date, fim: date, pasta: Path):
    """Devolve [{tema, dia, mp4, dados, roteiro}] dos motions PUBLICADOS entre ini e fim (dias de Brasilia)."""
    pasta.mkdir(parents=True, exist_ok=True)
    achados = {}
    pagina = 1
    while True:
        j = _gh(f"actions/workflows/motion-diario.yml/runs?created={ini - timedelta(days=1)}..{fim + timedelta(days=2)}"
                f"&per_page=100&page={pagina}")
        runs = j.get("workflow_runs", [])
        for rn in runs:
            for art in _gh(f"actions/runs/{rn['id']}/artifacts").get("artifacts", []):
                if art.get("expired") or not art["name"].startswith("motion-"):
                    continue
                try:
                    z = zipfile.ZipFile(io.BytesIO(_gh(f"actions/artifacts/{art['id']}/zip", bruto=True)))
                except Exception as e:
                    log("artefato", art["id"], "nao baixou:", e)
                    continue
                nomes = z.namelist()
                rel = next((n for n in nomes if n.endswith("relatorio.json")), None)
                if not rel:
                    continue
                relatorio = json.loads(z.read(rel))
                dia = relatorio.get("dia", "")
                if not (str(ini) <= dia <= str(fim)):
                    continue
                for it in relatorio.get("itens", []):
                    if it.get("status") != "publicado":
                        continue
                    tema = it["tema"]
                    mp4 = next((n for n in nomes if n.endswith(f"{tema}/{tema}_{dia}_16x9.mp4")), None)
                    dj = next((n for n in nomes if n.endswith(f"{tema}/dados.json")), None)
                    if not mp4 or not dj:
                        log(tema, dia, "sem 16:9 ou dados.json no artefato (rodada antiga): fica de fora")
                        continue
                    destino = pasta / f"{tema}_{dia}.mp4"
                    destino.write_bytes(z.read(mp4))
                    rj = next((n for n in nomes if n.endswith(f"{tema}/roteiro.json")), None)
                    achados[(tema, dia)] = {"tema": tema, "dia": dia, "mp4": destino, "dados": json.loads(z.read(dj)),
                                            "roteiro": json.loads(z.read(rj)) if rj else {}}
        if len(runs) < 100:
            break
        pagina += 1
    return sorted(achados.values(), key=lambda x: x["dia"])


def coletar_local(pasta: Path):
    """Teste: pasta com <tema>_<dia>.mp4 + <tema>_<dia>.json (dados.json da rodada)."""
    out = []
    for mp4 in sorted(pasta.glob("*_*.mp4")):
        tema, dia = mp4.stem.split("_", 1)
        out.append({"tema": tema, "dia": dia, "mp4": mp4, "dados": json.loads(mp4.with_suffix(".json").read_text(encoding="utf-8")), "roteiro": {}})
    return out


# ------------------------------------------------------------------ vinhetas (abertura e fecho novos)
def periodo(ini: date, fim: date):
    if ini.month == fim.month:
        return f"{ini.day} a {fim.day} de {MESES[fim.month]}"
    return f"{ini.day} de {MESES[ini.month]} a {fim.day} de {MESES[fim.month]}"


def vinheta(cena, cfg, pasta: Path, capa: Path, semente, sem_voz=False, minimo=0.0):
    """Um motion de 1 cena (abertura 'semana' ou fecho 'cta') no mesmo motor dos diarios, so 16:9."""
    pasta.mkdir(parents=True, exist_ok=True)
    shutil.copy(capa, pasta / "capa.jpg")
    (pasta / "voz").mkdir(exist_ok=True)
    if sem_voz:  # teste sem Supabase: silencio no lugar da voz
        vd = max(3.0, len(cena["fala"]) / 14)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{vd:.2f}", str(pasta / "voz" / f"{cena['id']}.mp3")])
    else:
        import base64
        vz = edge("voz", voz=cfg["voz"], itens=[{"id": cena["id"], "texto": cena["fala"]}])
        (pasta / "voz" / f"{cena['id']}.mp3").write_bytes(base64.b64decode(vz["itens"][0]["audio"]))
    vd = dur_audio(pasta / "voz" / f"{cena['id']}.mp3")
    bpm = robo.BPM.get(cfg.get("tema"), 96)
    beat = 60 / bpm
    d = max(2, round(max(vd + 1.2, minimo) / beat + 0.49)) * beat
    cenas = [{**cena, "ini": 0.0, "dur": round(d, 3), "vini": 0.3, "vdur": round(vd, 3)}]
    dados = {"dia": cfg["dia"], "tema": {"nome": cfg["nome"], "cor": cfg["cor"]}, "handle": cfg["canal_handle"], "aviso": "",
             "cenas": cenas, "duracao": round(d, 3), "semente": semente, "assinar": {"moedas": redes.moedas(), "preco": redes.preco(), "acervo": redes.acervo(), "url": robo.SITE},
             "estreia": redes.estreia()}
    (pasta / "dados.json").write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    robo.mixar(pasta, cenas, round(d, 3), bpm, semente)
    erros = json.loads(run(["node", str(RENDER / "checar.mjs"), str(pasta), "16x9"]).strip().splitlines()[-1])
    if erros:
        raise RuntimeError("layout da vinheta: " + "; ".join(erros[:6]))
    q = pasta / "q"
    run(["node", str(RENDER / "shot.mjs"), str(pasta), "16x9", str(q), "4"])
    mp4 = pasta / "vinheta.mp4"
    run(["ffmpeg", "-y", "-framerate", "30", "-i", str(q / "f_%05d.jpg"), "-i", str(pasta / "mix.wav"), "-c:v", "libx264",
         "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "192k", "-shortest", str(mp4)])
    shutil.rmtree(q)
    return mp4, d


# ------------------------------------------------------------------ montagem da compilacao
def mmss(t):
    t = int(t)
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def pontes_ia(escolhidos, cfg, per, sem_voz):
    """Narracao nova que liga as noticias (mudanca 2): abertura, 1 ponte antes de cada noticia (da 2a em diante) e sintese.
    O tamanho das pontes e calculado para o video chegar perto de ALVO_MIN (sem passar de MAX_MIN)."""
    n = len(escolhidos)
    soma = sum(x["corte"] for x in escolhidos)
    fixo = 16 + 38 + 13  # abertura + sintese + fecho (medias)
    sobra = max(0.0, ALVO_MIN * 60 - soma - fixo)
    por_ponte = sobra / max(1, n - 1)
    alvo = [0] + [int(max(150, min(650, por_ponte * CPS)))] * (n - 1)
    if sem_voz:  # teste local: texto de mentira do tamanho pedido
        return {"abertura": {"fala": f"A semana em {cfg['nome']}: o que mudou e por que importa."},
                "pontes": [{"fala": ("Contexto da próxima notícia e o elo com a anterior. " * 20)[:a]} for a in alvo[1:]],
                "sintese": {"tela": "O fio que ligou a semana", "fala": ("O que as notícias têm em comum e o que observar. " * 12)[:420]}}
    r = edge("ponte", tema=cfg["tema"], nome=f"A semana {'na Rede Global' if cfg['tema'] == 'geral' else 'em ' + cfg['nome']}",
             periodo=per, itens=[{"dia": x["dia"], "tema": x["tema"], "titulo": t} for x, t in zip(escolhidos, [x["titulo"] for x in escolhidos])],
             alvo_chars=alvo)
    if not r.get("ok"):
        raise RuntimeError("narracao de ligacao reprovada: " + "; ".join(r.get("problemas") or [str(r.get("erro"))]))
    return r


def quadro(mp4, destino, t=2.0):
    run(["ffmpeg", "-y", "-ss", str(t), "-i", str(mp4), "-frames:v", "1", "-q:v", "3", str(destino)])
    return destino


def compilar(itens, cfg, ini, fim, pasta: Path, sem_voz=False):
    pasta.mkdir(parents=True, exist_ok=True)
    geral = cfg["tema"] == "geral"
    # corta pelo teto de duracao (os mais recentes ficam); reserva ~25 s por ponte + abertura/sintese/fecho
    soma, escolhidos = 0.0, []
    for it in sorted(itens, key=lambda x: x["dia"], reverse=True):
        cta = [c for c in it["dados"]["cenas"] if c["tipo"] in ("cta", "estreia")]  # corta fecho e anuncio de cada motion
        corte = float(cta[0]["ini"]) if cta else float(it["dados"]["duracao"])
        if soma + corte + 25 * len(escolhidos) > MAX_MIN * 60 - 70 and escolhidos:
            break
        escolhidos.append({**it, "corte": corte})
        soma += corte
    escolhidos.sort(key=lambda x: (x["tema"], x["dia"]) if geral else x["dia"])
    for x in escolhidos:
        x["titulo"] = limpa(x["dados"].get("titulo") or x["roteiro"].get("titulo_youtube") or x["dados"]["cenas"][0]["tela"])
    titulos = [x["titulo"] for x in escolhidos]
    per = periodo(ini, fim)
    capa = quadro(escolhidos[0]["mp4"], pasta / "fundo.jpg")
    semente = int(str(fim).replace("-", "")) + (0 if geral else 7)
    nome = "na Rede Global" if geral else f"em {cfg['nome']}"
    lig = pontes_ia(escolhidos, cfg, per, sem_voz)
    n = len(escolhidos)
    ab = {"id": "abertura", "tipo": "semana", "tela": "Rede Global" if geral else cfg["nome"], "sobre": "A SEMANA NA" if geral else "A SEMANA EM",
          "periodo": per, "itens": titulos,
          "fala": f"A semana {nome}. {limpa(lig['abertura']['fala'])} São {n} notícias de {per}. Fique até o fim."}
    v_ab, d_ab = vinheta(ab, cfg, pasta / "abertura", capa, semente, sem_voz, minimo=10.5)
    # pontes: antes de cada noticia da 2a em diante, com a capa e os pontos da noticia que vem
    pontes = [None]
    for i in range(1, n):
        x = escolhidos[i]
        topicos = [limpa(c.get("tela")) for c in x["dados"]["cenas"] if c.get("tipo") == "ponto"]
        cena = {"id": "ponte", "tipo": "ponte", "tela": x["titulo"], "itens": topicos,
                "sobre": f"A SEGUIR · {i + 1:02d} / {n:02d}" + (f" · {x['dados']['tema']['nome'].upper()}" if geral else ""),
                "fala": limpa(lig["pontes"][i - 1]["fala"])}
        fr = quadro(x["mp4"], pasta / f"ponte{i + 1}.jpg")
        pontes.append(vinheta(cena, cfg, pasta / f"ponte{i + 1}", fr, semente + 10 + i, sem_voz))
    si = {"id": "sintese", "tipo": "sintese", "tela": limpa(lig["sintese"]["tela"]), "itens": titulos, "fala": limpa(lig["sintese"]["fala"])}
    v_si, d_si = vinheta(si, cfg, pasta / "sintese", capa, semente + 2, sem_voz)
    fe = {"id": "cta", "tipo": "cta", "tela": "", "fala": robo.fala_cta()}
    v_fe, d_fe = vinheta(fe, cfg, pasta / "fecho", capa, semente + 1, sem_voz)
    est = redes.estreia()  # 21/12/2026 (Edson): anuncio da estreia do Rede Global Responde depois do fecho, ate 01/01 13h
    if est:
        v_es, d_es = vinheta({"id": "estreia", "tipo": "estreia", "tela": "", "fala": est["fala"]}, cfg, pasta / "estreia", capa, semente + 3, sem_voz)

    # junta: abertura + cada motion ate o inicio do fecho dele + fecho unico (fade curto em cada emenda)
    partes = [(v_ab, d_ab)]
    for i, x in enumerate(escolhidos):
        if pontes[i]:
            partes.append(pontes[i])
        partes.append((x["mp4"], x["corte"]))
    partes += [(v_si, d_si), (v_fe, d_fe)]
    if est:
        partes.append((v_es, d_es))
        d_fe += d_es  # entra na conta da duracao final (fica dentro do ultimo capitulo)
    ent, fil = [], []
    for i, (arq, d) in enumerate(partes):
        ent += ["-t", f"{d:.3f}", "-i", str(arq)]
        fo = max(0.0, d - 0.18)
        fil.append(f"[{i}:v]scale=1920:1080,fps=30,format=yuv420p,setsar=1,fade=t=in:st=0:d=0.12,fade=t=out:st={fo:.3f}:d=0.18[v{i}]")
        fil.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.08,afade=t=out:st={fo:.3f}:d=0.18[a{i}]")
    fil.append("".join(f"[v{i}][a{i}]" for i in range(len(partes))) + f"concat=n={len(partes)}:v=1:a=1[v][a]")
    mp4 = pasta / f"semana_{cfg['tema']}_{fim}.mp4"
    log(cfg["tema"], "compilando", len(escolhidos), "motions")
    run(["ffmpeg", "-y", *ent, "-filter_complex", ";".join(fil), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
         "-crf", "20", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(mp4)])

    # capitulos (1o em 00:00; cada um >= 10 s; o fecho fica dentro do ultimo)
    caps, t = [("00:00", "Abertura: as notícias da semana")], d_ab
    for i, (x, tit) in enumerate(zip(escolhidos, titulos)):
        rot = tit if not geral else f"{x['dados']['tema']['nome']}: {tit}"
        caps.append((mmss(t), rot[:90]))  # o capitulo comeca na ponte que apresenta a noticia
        t += (pontes[i][1] if pontes[i] else 0) + x["corte"]
    caps.append((mmss(t), "O que ligou a semana"))
    total = t + d_si + d_fe
    # conferencia por efeito: duracao e audio do arquivo final
    j = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(mp4)]))
    dur = float(j["format"]["duration"])
    if abs(dur - total) > 1.5 or not any(s["codec_type"] == "audio" for s in j["streams"]):
        raise RuntimeError(f"compilacao {cfg['tema']}: duracao {dur:.1f}s (esperado {total:.1f}s) ou sem audio")
    run(["node", str(RENDER / "shot.mjs"), str(pasta / "abertura"), "16x9", str(pasta), "1", str(round(min(d_ab - .5, 4.5), 2))])
    thumb = next(pasta.glob("s_16x9_*.jpg"))
    thumb.rename(pasta / "thumb.jpg")
    return {"mp4": mp4, "thumb": pasta / "thumb.jpg", "capitulos": caps, "itens": escolhidos, "titulos": titulos,
            "periodo": per, "duracao": dur}


def descricao(comp, cfg, fim):
    tema = "semanal_" + cfg["tema"]
    ex = f"{cfg['canal_handle'].lstrip('@')}_semana"
    linhas = [f"⭐ {redes.assinar_txt('youtube', tema, str(fim), ex)}", "",
              f"As notícias da semana {comp['periodo']} {'na Rede Global' if cfg['tema'] == 'geral' else 'em ' + cfg['nome']}, em um só vídeo.", "",
              "Capítulos:"] + [f"{a} {b}" for a, b in comp["capitulos"]] + ["", "Matérias completas no jornal Rede Global:"]
    for x, tit in zip(comp["itens"], comp["titulos"]):
        if x["dados"].get("link"):
            linhas.append(f"• {tit}: {redes.utm(x['dados']['link'], 'youtube', tema, str(fim), ex)}")
    aviso = robo.AVISOS.get(cfg["tema"], "")
    linhas += ["", aviso, "Narração com voz sintética. Roteiros conferidos com as matérias publicadas.", "",
               f"#RedeGlobal #{re.sub(r'[^A-Za-zÀ-ú]', '', cfg['nome'])} #ResumoDaSemana"]
    return "\n".join(l for l in linhas if l is not None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ate", help="ultimo dia da semana (AAAA-MM-DD). Padrao: ontem (sabado, se rodar no domingo)")
    ap.add_argument("--sem-publicar", action="store_true")
    ap.add_argument("--sem-voz", action="store_true", help="teste: silencio no lugar da voz (nao chama o Supabase)")
    ap.add_argument("--local", help="teste: pasta com <tema>_<dia>.mp4 + .json no lugar dos artefatos do GitHub")
    ap.add_argument("--so", help="so um tema (saude, economia, trabalho, geopolitica, ia, geral)")
    ap.add_argument("--saida", default="semanal")
    a = ap.parse_args()
    hoje = datetime.now(timezone.utc) - timedelta(hours=3)
    fim = date.fromisoformat(a.ate) if a.ate else (hoje.date() - timedelta(days=1))
    ini = fim - timedelta(days=6)
    saida = Path(a.saida)
    itens = coletar_local(Path(a.local)) if a.local else coletar_github(ini, fim, saida / "motions")
    log("motions da semana", ini, "a", fim, ":", len(itens))
    if a.local or a.sem_voz:
        temas = {t: {"tema": t, "nome": n, "cor": c, "voz": v, "canal_handle": h} for t, n, c, v, h in [
            ("saude", "Saúde", "#16B39A", "Kore", "@sauderedeglobal"), ("economia", "Economia", "#F2B705", "Charon", "@redeglobaleconomia"),
            ("trabalho", "Trabalho", "#3D8BFF", "Puck", "@redeglobaltrabalho"), ("geopolitica", "Geopolítica", "#E3202B", "Fenrir", "@jornalredeglobaldecomunicacao"),
            ("ia", "IA, Tecnologia e Educação", "#8B5CF6", "Aoede", "@escolaredeglobalai")]}
    else:
        temas = {t["tema"]: t for t in edge("estado")["temas"]}
    grupos = {}
    for it in itens:
        grupos.setdefault(it["tema"], []).append(it)
    planos = [(t, lst, {**temas[t], "dia": str(fim)}) for t, lst in grupos.items() if t in temas]
    if not robo.PRINCIPAL_PAUSADO and itens:
        planos.append(("geral", itens, {"tema": "geral", "nome": "Rede Global", "cor": "#E3202B", "voz": "Charon",
                                         "canal_handle": robo.PRINCIPAL, "dia": str(fim)}))
    relatorio = {"semana": [str(ini), str(fim)], "itens": []}
    for tema, lst, cfg in planos:
        if a.so and tema != a.so:
            continue
        if tema != "geral" and len(lst) < MIN_TEMA:
            relatorio["itens"].append({"tema": tema, "status": "pulado", "motivo": f"so {len(lst)} motion(s) na semana (minimo {MIN_TEMA})"})
            continue
        try:
            comp = compilar(lst, cfg, ini, fim, saida / tema, a.sem_voz)
            desc = descricao(comp, cfg, fim)
            (saida / tema / "descricao.txt").write_text(desc, encoding="utf-8")
            titulo = (f"A semana {'na Rede Global' if tema == 'geral' else 'em ' + cfg['nome']}: {comp['titulos'][0]}"
                      f"{' e mais ' + str(len(comp['titulos']) - 1) + ' notícias' if len(comp['titulos']) > 1 else ''}")
            if len(titulo) > 100:
                titulo = f"A semana {'na Rede Global' if tema == 'geral' else 'em ' + cfg['nome']} | {comp['periodo']} | {len(comp['titulos'])} notícias"
            info = {"tema": tema, "status": "montado", "titulo": titulo, "duracao_s": round(comp["duracao"]), "motions": len(comp["itens"]),
                    "arquivo": str(comp["mp4"])}
            if not a.sem_publicar:
                yt = robo.youtube(cfg["canal_handle"])
                quando = (datetime.now(timezone.utc) + timedelta(minutes=40)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
                tags = ["resumo da semana", cfg["nome"], "Rede Global", "notícias da semana"]
                info["video_id"] = robo.subir(yt, comp["mp4"], titulo, desc, tags, quando, comp["thumb"])
                info["status"], info["publica_em"] = "publicado", quando
            relatorio["itens"].append(info)
        except Exception as e:
            log(tema, "FALHOU:", e)
            relatorio["itens"].append({"tema": tema, "status": "falhou", "erro": str(e)[:500]})
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "relatorio.json").write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(relatorio, ensure_ascii=False, indent=2))
    if not a.sem_publicar and not a.local:
        linhas = [f"{'✅' if i['status'] == 'publicado' else ('⏭️' if i['status'] == 'pulado' else '❌')} {i['tema']}: "
                  f"{i.get('titulo') or i.get('motivo') or i.get('erro', '')}" + (f" https://youtu.be/{i['video_id']}" if i.get("video_id") else "")
                  for i in relatorio["itens"]] or ["nenhum motion publicado na semana"]
        try:
            edge("avisar", titulo=f"Compilação semanal {periodo(ini, fim)}", texto="\n".join(linhas))
        except Exception:
            pass
    if any(i["status"] == "falhou" for i in relatorio["itens"]):
        sys.exit(1)


if __name__ == "__main__":
    main()
