# Autoriza os canais do YouTube para o robo do motion diario da Rede Global.
# Roda no PC do Edson. Para cada canal: abre o navegador, voce escolhe o canal e clica em Permitir.
# Guarda um token por canal em Documents\robo-youtube\tokens\ (fora de qualquer pasta do GitHub).
# 21/12/2026 (painel de horas): os tokens ganharam a leitura do YouTube Analytics (yt-analytics.readonly).
# 21/12/2026 (idiomas): e o youtube.force-ssl, que o YouTube exige para enviar a legenda em ingles.
# Rodar de novo refaz so os canais cujo token ainda nao tem essa leitura.
import json, sys, pathlib
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

PASTA = pathlib.Path.home() / "Documents" / "robo-youtube"
SEGREDO = PASTA / "client_secret.json"
TOKENS = PASTA / "tokens"
ESCOPOS = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",  # 21/12/2026: legenda em ingles (captions.insert)
]
CANAIS = [
    "@redeglobaldecomunicacao", "@escolaredeglobalai", "@redeglobaltrabalho",
    "@especialistasai", "@jornalredeglobaldecomunicacao", "@redeglobaleconomia",
    "@sauderedeglobal",
]

# 21/12/2026 (versoes EN e ES): canais novos entram pela linha de comando, ex.:
#   python pc\autorizar_canais.py @redeglobalnewsbrazil @redeglobalnoticiasbrasil
CANAIS = CANAIS + [c if c.startswith("@") else "@" + c for c in sys.argv[1:] if c.strip()]

def ja_feitos():
    feitos = {}
    for f in TOKENS.glob("*.json"):
        try:
            t = json.loads(f.read_text(encoding="utf-8"))
            if set(ESCOPOS) <= set(t.get("escopos") or []):  # token antigo sem os escopos novos conta como "falta"
                feitos[t.get("handle", "").lower()] = f.name
        except Exception:
            pass
    return feitos

def main():
    if not SEGREDO.exists():
        sys.exit(f"Nao achei {SEGREDO}. Salve ali o JSON baixado do Google Cloud.")
    TOKENS.mkdir(parents=True, exist_ok=True)
    while True:
        feitos = ja_feitos()
        faltam = [c for c in CANAIS if c.lower() not in feitos]
        print("\nJa autorizados:", ", ".join(sorted(feitos)) or "nenhum")
        if not faltam:
            print(f"\nPRONTO: os {len(CANAIS)} canais estao autorizados (Analytics + legenda).")
            return
        print("Faltam:", ", ".join(faltam))
        input(f"\nAperte Enter para autorizar o proximo (sugestao: {faltam[0]}). "
              "No navegador, escolha ESSE canal e clique em Permitir...")
        flow = InstalledAppFlow.from_client_secrets_file(str(SEGREDO), ESCOPOS)
        cred = flow.run_local_server(port=0, prompt="consent select_account",
                                     access_type="offline", open_browser=True)
        yt = build("youtube", "v3", credentials=cred, cache_discovery=False)
        itens = yt.channels().list(part="snippet", mine=True).execute().get("items", [])
        if not itens:
            print("Essa conta nao tem canal. Tente de novo escolhendo o canal certo.")
            continue
        canal = itens[0]
        handle = (canal["snippet"].get("customUrl") or "").lower()
        if handle and not handle.startswith("@"):
            handle = "@" + handle
        dados = {
            "handle": handle,
            "canal_id": canal["id"],
            "titulo": canal["snippet"]["title"],
            "refresh_token": cred.refresh_token,
            "escopos": ESCOPOS,
        }
        (TOKENS / f"{canal['id']}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        aviso = "" if handle in [c.lower() for c in CANAIS] else "  (ATENCAO: nao e um dos canais da lista)"
        print(f"OK: {canal['snippet']['title']} {handle}{aviso}")

if __name__ == "__main__":
    main()
