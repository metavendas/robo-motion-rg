"""Historico dos canais do YouTube para o Painel de Audiencia (22/12/2026). Roda UMA vez (workflow historico-canais).

POR QUE: a foto diaria dos canais (rg_canal_snapshot, metricas.py 22h35) so comecou em 22/12; sem historico o painel
nao consegue projetar quando cada canal chega a 1.000 inscritos. O YouTube Analytics guarda o ganho diario de
inscritos e de views, entao da para reconstruir as fotos dos ultimos 120 dias de tras para frente:
  foto(d) = numero de hoje - soma do que entrou DEPOIS do dia d.
Os 2 a 3 dias mais recentes ainda nao chegaram no Analytics: nesses o ganho conta zero (erro pequeno, e a foto real
de cada noite substitui). As fotos reconstruidas levam extra.reconstruido=true e nunca sobrescrevem uma foto real.
Precisa do escopo yt-analytics.readonly (o mesmo do painel.py). Nao publica nada.
Uso: python historico.py [--dias 120] [--sem-enviar]
"""
import argparse, json, os, urllib.request
from datetime import date, timedelta

PAINEL = "https://nojwziftqhlwewzaoieh.supabase.co/functions/v1/painel-audiencia"


def enviar(fotos):
    req = urllib.request.Request(PAINEL, data=json.dumps({"acao": "historico", "fotos": fotos}).encode(),
                                 headers={"Content-Type": "application/json", "x-robo-key": os.environ["ROBO_MOTION_KEY"].strip()})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def canal(handle, tok, sec, dias):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    cred = Credentials(None, refresh_token=tok["refresh_token"], token_uri="https://oauth2.googleapis.com/token",
                       client_id=sec["client_id"], client_secret=sec["client_secret"])
    st = build("youtube", "v3", credentials=cred, cache_discovery=False).channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
    insc, views = int(st.get("subscriberCount", 0)), int(st.get("viewCount", 0))
    hoje = date.today()
    r = build("youtubeAnalytics", "v2", credentials=cred, cache_discovery=False).reports().query(
        ids="channel==MINE", startDate=str(hoje - timedelta(days=dias)), endDate=str(hoje - timedelta(days=1)),
        metrics="views,subscribersGained,subscribersLost", dimensions="day", sort="day").execute()
    cols = [c["name"] for c in r.get("columnHeaders", [])]
    por_dia = {row[0]: dict(zip(cols[1:], row[1:])) for row in r.get("rows", [])}
    fotos, d, depois_insc, depois_views = [], hoje - timedelta(days=1), 0, 0
    while d >= hoje - timedelta(days=dias):
        fotos.append({"dia": str(d), "rede": "youtube", "canal": handle.lower(),
                      "seguidores": max(insc - depois_insc, 0), "views_total": max(views - depois_views, 0)})
        g = por_dia.get(str(d), {})  # o que entrou NO dia d sai da foto do dia anterior
        depois_insc += int(g.get("subscribersGained", 0)) - int(g.get("subscribersLost", 0))
        depois_views += int(g.get("views", 0))
        d -= timedelta(days=1)
    return fotos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=120)
    ap.add_argument("--sem-enviar", action="store_true")
    a = ap.parse_args()
    sec = json.loads(os.environ["YT_CLIENT_SECRET"]); sec = sec.get("installed") or sec.get("web")
    todas, erros = [], []
    for handle, tok in json.loads(os.environ["YT_TOKENS"]).items():
        try:
            f = canal(handle, tok, sec, a.dias); todas += f
            print(f"{handle}: {len(f)} dias, de {f[-1]['seguidores']} a {f[0]['seguidores']} inscritos")
        except Exception as e:
            erros.append(f"{handle}: {str(e)[:200]}")
    for e in erros:
        print("AVISO:", e)
    if a.sem_enviar:
        print(json.dumps(todas[:3], ensure_ascii=False)); return
    for i in range(0, len(todas), 1000):
        print("gravadas:", enviar(todas[i:i + 1000]).get("gravadas"))


if __name__ == "__main__":
    main()
