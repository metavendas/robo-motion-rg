# Prova: capa vazia/None/sem http nao derruba a rodada com "unknown url type".
import sys, tempfile, urllib.request
from pathlib import Path
sys.path.insert(0, "/home/user/robo-motion-rg")
import robo
chamadas = []
real = urllib.request.urlretrieve
def falso(url, *a, **k):
    chamadas.append(url); return real(url, *a, **k)   # url vazia aqui = o erro antigo
urllib.request.urlretrieve = falso
res = []
for thumb in ["", None, "   ", "capa.jpg"]:
    art = {"id": "x", "titulo": "t", "thumbnail_url": thumb, "capa_credito": "Pixabay"}
    guarda = not str(art.get("thumbnail_url") or "").startswith("http")   # mesma guarda do laco principal (robo.py ~linha 980)
    d = Path(tempfile.mkdtemp())
    try:
        foto = robo.foto_da_materia(art, d)      # nunca pode estourar
        robo.montar({"tema": "t", "config": {}, "artigo": art, "roteiro": {"gancho": {"tela": "a", "fala": "b"}}}, "2027-01-01", d)
        res.append((repr(thumb), guarda, "montou?!"))
    except RuntimeError as e:
        res.append((repr(thumb), guarda, "pulada: " + str(e)[:45]))
    except Exception as e:
        res.append((repr(thumb), guarda, "ERRO " + type(e).__name__ + ": " + str(e)[:60]))
for r in res: print(r)
print("urlretrieve chamado com url vazia:", [c for c in chamadas if not str(c).startswith("http")])
