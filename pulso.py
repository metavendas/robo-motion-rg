"""Movimento dos canais quase ao vivo (25/12/2026). Roda no GitHub Actions a cada 30 min (workflow pulso-canais).

Le as views ATUAIS das publicacoes dos ultimos 3 dias em cada rede (mesmas leituras do metricas.py:
YouTube videos.list, Instagram e Threads insights views, Facebook blue_reels_play_count) e manda para a
Edge canais-pulso. O banco guarda a leitura anterior de cada peca e grava o GANHO por canal
(ex.: "YouTube em ingles: mais 40 visualizacoes na ultima meia hora"). O admin mostra e a voz fala.
Nada simulado. Custo: YouTube 1 unidade por canal com publicacao recente; Meta ~1 chamada por peca.
Nunca publica nada. Uma rede que falha nao derruba as outras.
"""
import json, os, sys, urllib.request

import metricas

PULSO = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/canais-pulso"


def _canal(l):
    ex = l.get("extra") or {}
    if l["rede"] == "youtube":
        return (ex.get("canal") or "youtube").lower()
    if l["rede"] == "facebook":
        return ex.get("pagina") or "facebook"
    return "@metavendas"


def main():
    itens = metricas._post(metricas.RELATORIO, {"acao": "a_medir", "dias": 3})["itens"]
    linhas, erros = [], []
    for fn in (metricas.youtube, metricas.meta, metricas.threads):
        try:
            fn(itens, linhas, erros)
        except Exception as e:
            erros.append(f"{fn.__name__}: {str(e)[:200]}")
    envio = [{"rede": l["rede"], "ref": l["ref"], "canal": _canal(l), "views": l["views"]}
             for l in linhas if isinstance(l.get("views"), int)]
    req = urllib.request.Request(PULSO, data=json.dumps({"linhas": envio, "erros": erros}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=60) as r:
        print("canais-pulso:", r.read().decode()[:300])
    print(f"{len(itens)} publicacoes, {len(envio)} leituras")
    for e in erros:
        print("AVISO:", e)
    sys.exit(1 if itens and not envio else 0)


if __name__ == "__main__":
    main()