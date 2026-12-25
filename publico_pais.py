"""Publico por pais do YouTube (25/12/2026): camada "Publico por pais" do mapa da Audiencia ao Vivo (admin do site).

Todo dia (workflow publico-pais-youtube) le no YouTube Analytics, canal por canal (todos os tokens de YT_TOKENS),
as views por pais dos ultimos 28 dias e manda para a Edge publico-pais-youtube, que grava em rg_publico_pais
(rede='youtube', canal=@handle, metrica='views', periodo='28 dias', data_dado = ultimo dia da janela).
So LE dados: nao publica nada, nao mexe em video nem no canal principal (que segue pausado).
Os dados do Analytics chegam com 2 a 3 dias de atraso: a janela termina anteontem, como no painel de horas.
Canal que falhar (token sem o escopo yt-analytics.readonly, cota) fica de fora e o resto segue.
Uso: python publico_pais.py [--sem-gravar]
"""
import argparse, json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone

from painel import credenciais
from robo import log

EDGE_PAIS = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/publico-pais-youtube"


def views_por_pais(handle, ini, fim):
    from googleapiclient.discovery import build
    cred, _ = credenciais(handle)
    ya = build("youtubeAnalytics", "v2", credentials=cred, cache_discovery=False)
    r = ya.reports().query(ids="channel==MINE", startDate=str(ini), endDate=str(fim), metrics="views",
                           dimensions="country", sort="-views", maxResults=250).execute()
    return [{"pais_cod": str(p).upper(), "valor": int(float(v))} for p, v in r.get("rows", []) if p and float(v) > 0]


def gravar(linhas):
    req = urllib.request.Request(EDGE_PAIS, data=json.dumps({"linhas": linhas}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-gravar", action="store_true")
    a = ap.parse_args()
    hoje = (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    fim = hoje - timedelta(days=2)
    ini = fim - timedelta(days=27)
    linhas, falhas = [], []
    for handle in sorted(json.loads(os.environ["YT_TOKENS"])):
        try:
            paises = views_por_pais(handle, ini, fim)
            linhas.append({"canal": handle.lower(), "periodo": "28 dias", "data_dado": str(fim), "paises": paises})
            topo = ", ".join(f"{p['pais_cod']} {p['valor']}" for p in paises[:5])
            log(handle, "ok:", len(paises), "paises,", sum(p["valor"] for p in paises), "views |", topo)
        except Exception as e:
            falhas.append(handle)
            log(handle, "FALHOU:", str(e)[:300])
    log(f"janela {ini} a {fim}: {len(linhas)} canais ok, {len(falhas)} falharam", falhas or "")
    os.makedirs("publico", exist_ok=True)
    with open("publico/publico_pais.json", "w", encoding="utf-8") as f:
        json.dump({"janela": [str(ini), str(fim)], "linhas": linhas, "falhas": falhas}, f, ensure_ascii=False, indent=1)
    if linhas and not a.sem_gravar:
        r = gravar(linhas)
        log("banco:", json.dumps(r, ensure_ascii=False)[:1500])
        if not r.get("ok"):
            sys.exit(1)
    if not linhas:
        sys.exit(1)


if __name__ == "__main__":
    main()