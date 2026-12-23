"""Painel semanal de horas dos 7 canais (mudanca 4 da estrategia, 21/12/2026).

Toda segunda, 9h de Brasilia (workflow painel-horas): le no YouTube Analytics, canal por canal,
  - horas de video longo + live nos ultimos 365 dias (o que conta para a regua de 8.000 h do YPP),
  - horas dos ultimos 28 dias (para comparar com a meta mensal do plano),
  - views de Shorts em 90 dias e inscritos,
grava a semana na tabela robo_youtube_horas (Edge robo-motion, acao "horas") e manda o painel ao Edson
(Telegram + sininho, acao "avisar").

Importante: o numero oficial e o do Studio (Ganhar dinheiro). O Analytics ainda soma horas de videos que hoje
estao privados ou apagados, que o YPP NAO conta; por isso o painel chama de "estimativa" e o Edson confere no Studio
antes de pedir a monetizacao. Os dados do Analytics chegam com 2 a 3 dias de atraso: a janela termina anteontem.

Precisa do escopo yt-analytics.readonly nos tokens (pc/reautorizar_analytics.ps1). Canal sem o escopo aparece como
"falta reautorizar" e o resto do painel sai normalmente.
Uso: python painel.py [--sem-enviar]
"""
import argparse, json, os, re, sys
from datetime import date, datetime, timedelta, timezone

from robo import edge, log

YPP_HORAS = 8000
ORDEM = ["@escolaredeglobalai", "@redeglobaldecomunicacao", "@sauderedeglobal", "@redeglobaleconomia",
         "@redeglobaltrabalho", "@jornalredeglobaldecomunicacao", "@especialistasai"]
NOME = {"@escolaredeglobalai": "Escola AI", "@redeglobaldecomunicacao": "Principal", "@sauderedeglobal": "Saúde",
        "@redeglobaleconomia": "Economia", "@redeglobaltrabalho": "Trabalho", "@jornalredeglobaldecomunicacao": "Jornal",
        "@especialistasai": "Especialistas AI"}
# metas de horas por MES (h nos ultimos 28 dias) do plano aprovado em 21/12/2026, por trimestre
METAS = {"@sauderedeglobal": {"2027-1": 150, "2027-2": 400, "2027-3": 750, "2027-4": 1000, "2028-1": 1100},
         "@redeglobaldecomunicacao": {"2027-1": 300, "2027-2": 500, "2027-3": 700, "2027-4": 800, "2028-1": 850}}
LONGO = {"VIDEO_ON_DEMAND", "LIVE_STREAM"}


def num(x, casas=1):
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def credenciais(handle):
    from google.oauth2.credentials import Credentials
    sec = json.loads(os.environ["YT_CLIENT_SECRET"])
    sec = sec.get("installed") or sec.get("web")
    tok = json.loads(os.environ["YT_TOKENS"])[handle]
    return Credentials(None, refresh_token=tok["refresh_token"], token_uri="https://oauth2.googleapis.com/token",
                       client_id=sec["client_id"], client_secret=sec["client_secret"]), tok["canal_id"]


def por_tipo(ya, ini, fim, metricas):
    r = ya.reports().query(ids="channel==MINE", startDate=str(ini), endDate=str(fim), metrics=metricas,
                           dimensions="creatorContentType").execute()
    cols = [c["name"] for c in r.get("columnHeaders", [])]
    # A API devolve o tipo em camelCase ("videoOnDemand", "liveStream", "shorts"); o LONGO e o SHORTS daqui sao
    # MAIUSCULOS. Sem normalizar, h365_longo/h28_longo/shorts_views90 saiam ZERO (defeito achado 22/12/2026).
    norm = lambda k: str(k) if str(k).isupper() else re.sub(r"(?<!^)(?=[A-Z])", "_", str(k)).upper()
    return {norm(row[0]): dict(zip(cols[1:], row[1:])) for row in r.get("rows", [])}


def medir(handle, fim):
    from googleapiclient.discovery import build
    cred, canal_id = credenciais(handle)
    yt = build("youtube", "v3", credentials=cred, cache_discovery=False)
    st = yt.channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
    ya = build("youtubeAnalytics", "v2", credentials=cred, cache_discovery=False)
    a365 = por_tipo(ya, fim - timedelta(days=364), fim, "estimatedMinutesWatched,views")
    a28 = por_tipo(ya, fim - timedelta(days=27), fim, "estimatedMinutesWatched,views")
    a90 = por_tipo(ya, fim - timedelta(days=89), fim, "views")
    h = lambda dados, tipos: sum(float(v.get("estimatedMinutesWatched", 0)) for k, v in dados.items() if k in tipos) / 60
    return {"handle": handle, "canal_id": canal_id, "dia": str(date.today()),
            "h365_longo": round(h(a365, LONGO), 1), "h365_total": round(h(a365, set(a365)), 1),
            "h28_longo": round(h(a28, LONGO), 1), "views28": int(sum(float(v.get("views", 0)) for v in a28.values())),
            "shorts_views90": int(float(a90.get("SHORTS", {}).get("views", 0))), "inscritos": int(st.get("subscriberCount", 0)),
            "detalhe": {"janela_fim": str(fim), "365": a365, "28": a28}}


def meta_do_trimestre(handle, hoje):
    m = METAS.get(handle)
    return m.get(f"{hoje.year}-{(hoje.month - 1) // 3 + 1}") if m else None


def texto(linhas, falhas, anteriores, hoje, fim):
    out = [f"Horas de vídeo longo e live, 365 dias até {fim.strftime('%d/%m')} (estimativa do Analytics; o oficial é o Studio).", ""]
    for l in linhas:
        ant = anteriores.get(l["handle"]) or {}
        dif = l["h365_longo"] - float(ant.get("h365_longo") or 0) if ant else None
        dins = l["inscritos"] - int(ant.get("inscritos") or 0) if ant else None
        meta = meta_do_trimestre(l["handle"], hoje)
        pct = 100 * l["h365_longo"] / YPP_HORAS
        partes = [f"• {NOME.get(l['handle'], l['handle'])}: {num(l['h365_longo'])} h de 8.000 ({num(pct)}%)"]
        if dif is not None:
            partes.append(f"{'+' if dif >= 0 else ''}{num(dif)} h na semana")
        partes.append(f"28 dias: {num(l['h28_longo'])} h" + (f" (meta {meta} h/mês)" if meta else ""))
        partes.append(f"inscritos {num(l['inscritos'], 0)}" + (f" ({'+' if dins >= 0 else ''}{dins})" if dins is not None else ""))
        out.append(" · ".join(partes))
    for h, e in falhas:
        out.append(f"• {NOME.get(h, h)}: {e}")
    if hoje < date(2027, 1, 1):
        out += ["", "As metas mensais do plano começam em janeiro de 2027 (Saúde 150 h, principal 300 h)."]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-enviar", action="store_true")
    a = ap.parse_args()
    hoje = (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    fim = hoje - timedelta(days=2)
    tokens = json.loads(os.environ["YT_TOKENS"])
    linhas, falhas = [], []
    for handle in sorted(tokens, key=lambda h: ORDEM.index(h) if h in ORDEM else 99):
        try:
            linhas.append(medir(handle, fim))
            log(handle, "ok", linhas[-1]["h365_longo"], "h")
        except Exception as e:
            msg = str(e)
            falhas.append((handle, "falta reautorizar com o Analytics" if ("insufficient" in msg.lower() or "403" in msg) else f"erro: {msg[:120]}"))
            log(handle, "FALHOU:", msg[:300])
    anteriores = {}
    if not a.sem_enviar and linhas:
        anteriores = edge("horas", linhas=linhas).get("anteriores") or {}
    msg = texto(linhas, falhas, anteriores, hoje, fim)
    print(msg)
    os.makedirs("painel", exist_ok=True)
    with open("painel/painel.json", "w", encoding="utf-8") as f:
        json.dump({"linhas": linhas, "falhas": falhas}, f, ensure_ascii=False, indent=1)
    if not a.sem_enviar:
        edge("avisar", titulo=f"Painel semanal de horas ({hoje.strftime('%d/%m')})", texto=msg)
    if not linhas:
        sys.exit(1)


if __name__ == "__main__":
    main()
