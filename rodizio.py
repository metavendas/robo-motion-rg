"""Rodízio de canais (aprovado pelo Edson em 01/01/2027, cartão "Aprovar rodízio de 2 a 3 dias").

Cada rede social e cada canal do YouTube publica só nos dias dele (tabela canal_rodizio no banco do site;
fonte da prévia: programacao-diaria/proposta-0101/rodizio.json). Site e app publicam todo dia.
O robô pergunta ao banco UMA vez por rodada (RPC rodizio_hoje, chave pública). Se o banco não responder,
segue publicando como antes (falha aberta) e registra no log: nunca derruba o motion por causa do rodízio.
Desligar sem código: app_segredos.rodizio_ligado = 'false'.
"""
import json
import os
import urllib.request

URL = "https://nojwziftqhlwewzaoieh.supabase.co/rest/v1/rpc/rodizio_hoje"
ANON = os.environ.get("RG_ANON_KEY", "").strip() or "sb_publishable_QcHlRRukCScLdSmokCg1DQ_bmxV1zw6"
_cache = {}


def hoje(dia=None):
    k = dia or "hoje"
    if k in _cache:
        return _cache[k]
    try:
        req = urllib.request.Request(URL, data=json.dumps({"p_dia": dia} if dia else {}).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "apikey": ANON, "Authorization": f"Bearer {ANON}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            _cache[k] = json.load(r)
    except Exception as e:
        print("rodizio: banco sem resposta, publicando em todos os canais:", str(e)[:200], flush=True)
        _cache[k] = None
    return _cache[k]


def _semana():
    if "semana" not in _cache:
        try:
            req = urllib.request.Request(URL.replace("rodizio_hoje", "rodizio_semana"), data=b"{}", method="POST",
                                         headers={"Content-Type": "application/json", "apikey": ANON, "Authorization": f"Bearer {ANON}"})
            with urllib.request.urlopen(req, timeout=30) as r:
                _cache["semana"] = json.load(r).get("canais") or []
        except Exception as e:
            print("rodizio: lista da semana indisponivel:", str(e)[:200], flush=True)
            _cache["semana"] = []
    return _cache["semana"]


def pode(idioma, canal, handle=None, dia=None):
    """True se o canal publica hoje. Canal fora da tabela (site, app, pasta) = True. Banco mudo = True."""
    h = hoje(dia)
    if not h or not h.get("ligado", True):
        return True
    canal = "youtube" if canal == "short" else canal
    nossos = [c for c in _semana() if c["idioma"] == idioma and c["canal"] == canal]
    if handle:
        nossos = [c for c in nossos if not c.get("yt_handle") or c["yt_handle"].lower() == handle.lower()]
    if not nossos:
        return True  # canal sem rodizio
    chaves = {c["chave"] for c in h.get("canais") or []}
    return any(c["chave"] in chaves for c in nossos)


def yt_pt_hoje(dia=None):
    """Handles dos canais PT do YouTube que publicam hoje (ordem da tabela)."""
    h = hoje(dia)
    if not h:
        return []
    return [c["yt_handle"].lower() for c in h.get("canais") or [] if c["idioma"] == "pt" and c["canal"] == "youtube" and c.get("yt_handle")]
