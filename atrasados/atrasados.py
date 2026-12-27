"""Por em dia os canais EN, ES e Escola AI (27/12/2026, pedido do Edson: "publique tudo que esta atrasado la para
ficar igual aos demais canais").

Por que existe: o robo diario so faz 1 versao EN e 1 ES por dia (VERSOES_MAX_DIA=1), sempre do tema IA. Os motions de
saude, economia, trabalho e geopolitica de 21 a 26/12 sairam so em portugues, e o canal Escola AI ficou com 4 motions
sem titulo/descricao em ingles e espanhol (localizations). Este script fecha esse atraso SEM mexer no robo.py:

  1. versoes: para cada motion da fila (atrasados/fila.json), monta a versao EN e a ES com a MESMA funcao do robo
     (robo.versoes: traducao com trava de numero e de vacina, voz Chirp do idioma, capa 16:9 profissional, Short com capa
     nos primeiros quadros, Pagina do Facebook do idioma, aba Videos do site /en e /es). So muda o horario: cada motion
     tem a sua vaga na fila (campo "vagas"), espalhada em 4 por dia em cada idioma, longe da hora nobre do robo diario.
  2. escola: titulo e descricao EN/ES nos 4 motions antigos da Escola AI que sairam sem (videos.update, 50 unidades).

Estado: atrasados/feito.json no branch "atrasados-estado" (o main nao recebe commit do robo). Item feito nunca repete.
Cota (27/12/2026, developers.google.com/youtube/v3/determine_quota_cost): videos.insert tem cota propria de 100
envios/dia por projeto; a fila manda no maximo 16 por dia (4 motions x 2 formatos x 2 idiomas), somados aos ~12 do diario.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import robo  # noqa: E402

AQUI = Path(__file__).resolve().parent
TEMAS = "saude,economia,trabalho,geopolitica,ia"


def log(*a):
    print("[atrasados]", *a, flush=True)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def ler_estado(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except Exception:
        return {"versoes": {}, "escola": {}}


def gravar_estado(caminho, est):
    Path(caminho).write_text(json.dumps(est, ensure_ascii=False, indent=1), encoding="utf-8")


def fazer_versoes(fila, est, caminho_est, agora, limite_min, so_lg, max_itens):
    """Versoes cuja vaga cai ate o fim do dia UTC de hoje (ou ja passou) e ainda nao sairam."""
    fim_dia = agora.replace(hour=23, minute=59, second=0, microsecond=0)
    inicio = time.time()
    feitos = 0
    for item in fila:
        for lg, vaga in sorted(item["vagas"].items(), key=lambda kv: kv[1]):
            if so_lg and lg not in so_lg:
                continue
            chave = f"{item['log_id']}_{lg}"
            if (est["versoes"].get(chave) or {}).get("status") == "publicado":
                continue
            quando = datetime.fromisoformat(vaga.replace("Z", "+00:00"))
            if quando > fim_dia:
                continue
            if feitos >= max_itens or (time.time() - inicio) / 60 > limite_min:
                log("limite da rodada atingido; o resto sai na proxima")
                return feitos
            # vaga que ja passou (rodada atrasada): sai em 20 min, nunca no mesmo minuto de outra
            alvo = max(quando, agora + timedelta(minutes=20 + 10 * feitos))
            robo.hora_nobre = lambda _lg, _agora, _alvo=alvo: _alvo  # o robo usa hora_nobre para YT (16:9) e Facebook
            os.environ["VERSOES"] = lg
            os.environ["VERSOES_MAX_DIA"] = "99"
            os.environ["VERSOES_TEMAS"] = TEMAS
            it = {"tema": item["tema"], "config": item["config"], "artigo": item["artigo"], "roteiro": item["roteiro"]}
            pasta = Path("saida_atrasados") / f"{item['log_id']}"
            log(f"log {item['log_id']} {item['tema']} {lg}: vaga {iso(alvo)} | {item['artigo']['titulo'][:70]}")
            try:
                out = robo.versoes(it, item["dia"], pasta, 4, True, item.get("pt_videos") or [])
                r = next((o for o in out if o.get("idioma") == lg), {"status": "falhou", "erro": "versao nao devolveu nada"})
            except Exception as e:
                r = {"status": "falhou", "erro": str(e)[:400]}
            r = {k: v for k, v in r.items() if k not in ("descricao", "tags")}
            ant = est["versoes"].get(chave) or {}
            r["tentativas"] = int(ant.get("tentativas") or 0) + 1
            r["dia_original"], r["tema"], r["vaga"], r["em"] = item["dia"], item["tema"], iso(alvo), iso(datetime.now(timezone.utc))
            est["versoes"][chave] = r
            gravar_estado(caminho_est, est)
            log(chave, r.get("status"), r.get("erro", "") or "")
            feitos += 1
    return feitos


def fazer_escola(escola, est, caminho_est):
    """Titulo e descricao EN/ES (localizations) nos motions da Escola AI que sairam so em portugues."""
    handle = "@escolaredeglobalai"
    yt = None
    feitos = 0
    for e in escola:
        chave = str(e["log_id"])
        ant = est["escola"].get(chave) or {}
        if ant.get("status") == "ok" or int(ant.get("tentativas") or 0) >= 2:
            continue  # 2 reprovas da traducao = desiste (numero por extenso no roteiro nao passa na trava)
        try:
            if yt is None:
                yt = robo.youtube(handle)
            rot = e["roteiro"]
            falas = [{"id": "g", "fala": rot["gancho"]["fala"]}]
            falas += [{"id": f"p{i + 1}", "fala": p["fala"]} for i, p in enumerate(rot.get("pontos") or [])]
            falas.append({"id": "f", "fala": rot["fecho"]["fala"]})
            loc = robo.edge("localizar", titulo=robo.limpa(rot["titulo_youtube"]), descricao=robo.limpa(rot.get("descricao", "")), falas=falas)
            if not loc.get("ok"):
                raise RuntimeError("traducao reprovada: " + "; ".join(loc.get("problemas") or [])[:300])
            link = e["artigo_link"]
            ids = []
            for vid, fmt in e["videos"]:
                locs = {}
                for lg in ("en", "es"):
                    f, v = robo.FIXO[lg], loc[lg]
                    ex = f"escolaredeglobalai_{fmt}_{lg}"
                    tit = v["titulo"] if fmt == "video" else (v["titulo"][:88] + " #shorts")
                    desc = (f"{v['descricao']}\n\n{f['audio_sem_cc']}\n\n{f['materia']}\n{robo.redes.utm(link, 'youtube', 'ia', e['dia'], ex)}\n\n"
                            f"{f['assine']} {robo.redes.utm('https://www.' + robo.SITE + '/', 'youtube', 'ia', e['dia'], ex + '_assine')}\n\n"
                            f"{f['aviso'].get('ia', '')}\n#RedeGlobal")
                    locs[robo.IDIOMA_YT[lg]] = {"title": tit[:100], "description": (desc + (" #shorts" if fmt == "short" else ""))[:4900]}
                atual = yt.videos().list(part="snippet,localizations", id=vid).execute().get("items") or []
                if not atual:
                    raise RuntimeError(f"video {vid} nao encontrado no canal")
                sn = atual[0]["snippet"]
                corpo = {"id": vid, "snippet": {"title": sn["title"], "description": sn.get("description", ""), "tags": sn.get("tags", []),
                                                "categoryId": sn.get("categoryId", robo.CATEGORIA_YT),
                                                "defaultLanguage": sn.get("defaultLanguage") or "pt-BR"},
                         "localizations": {**(atual[0].get("localizations") or {}), **locs}}
                yt.videos().update(part="snippet,localizations", body=corpo).execute()
                ids.append(vid)
            est["escola"][chave] = {"status": "ok", "videos": ids, "en": loc["en"]["titulo"], "es": loc["es"]["titulo"],
                                    "em": iso(datetime.now(timezone.utc))}
            log("escola", chave, "ok", ids)
            feitos += 1
        except Exception as ex_:
            est["escola"][chave] = {"status": "falhou", "erro": str(ex_)[:300], "em": iso(datetime.now(timezone.utc)),
                                    "tentativas": int(ant.get("tentativas") or 0) + 1}
            log("escola", chave, "FALHOU", str(ex_)[:300])
        gravar_estado(caminho_est, est)
    return feitos


def resumo(est, fila):
    v = est["versoes"]
    pub = sum(1 for x in v.values() if x.get("status") == "publicado")
    falhou = [k for k, x in v.items() if x.get("status") == "falhou"]
    total = sum(len(i["vagas"]) for i in fila)
    esc = sum(1 for x in est["escola"].values() if x.get("status") == "ok")
    return pub, total, falhou, esc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--estado", default="feito.json")
    ap.add_argument("--fila", default=str(AQUI / "fila.json"))
    ap.add_argument("--limite-min", type=float, default=150, help="para de comecar versao nova depois disso")
    ap.add_argument("--max", type=int, default=12, help="versoes por rodada")
    ap.add_argument("--so", default="", help="en, es ou en,es (vazio = os dois)")
    ap.add_argument("--sem-escola", action="store_true")
    a = ap.parse_args()
    dados = json.loads(Path(a.fila).read_text(encoding="utf-8"))
    fila, escola = dados["fila"], dados.get("escola") or []
    est = ler_estado(a.estado)
    est.setdefault("versoes", {})
    est.setdefault("escola", {})
    agora = datetime.now(timezone.utc)
    so = [x for x in a.so.split(",") if x]
    n_esc = 0 if a.sem_escola else fazer_escola(escola, est, a.estado)
    n = fazer_versoes(fila, est, a.estado, agora, a.limite_min, so, a.max)
    pub, total, falhou, esc = resumo(est, fila)
    txt = (f"Rodada de hoje: {n} versões novas e {n_esc} ajustes na Escola AI. No total: {pub} de {total} versões EN/ES "
           f"já agendadas ou no ar; Escola AI {esc} de {len(escola)} motions com título em inglês e espanhol.")
    if falhou:
        txt += f" Falharam (tentam de novo na próxima rodada): {', '.join(falhou)}."
    log(txt)
    if n or n_esc or falhou:
        try:
            robo.edge("avisar", titulo="Canais EN, ES e Escola AI em dia", texto=txt)
        except Exception as e:
            log("aviso nao saiu:", str(e)[:200])


if __name__ == "__main__":
    main()
