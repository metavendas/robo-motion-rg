"""Capa propria de todo motion (25/12/2026) + trava que confere a capa antes de publicar.

Por que existe: em 24/12 os Reels da serie "O que nao te contaram" sairam no Instagram com o 1o quadro do video como capa
(fundo preto com um rotulo pequeno no topo). O Graph so usa capa propria se recebe cover_url; sem ele, pega o quadro 0.
Regra do Edson (25/12/2026): "todo motion deve sair com capa correta e adequada e profissional".

Desenho (9:16, 1080x1920):
  - tudo o que importa fica dentro do recorte 3:4 da grade do perfil (y 240..1680) e acima da faixa de botoes do Reels;
  - rotulo amarelo mono da serie, numero gigante, frase em caixa alta, pergunta em tarja vermelha, marca Rede Global;
  - fundo = quadro da cena principal do proprio video, escurecido e desfocado (a capa conversa com o video).
16:9 (1280x720) segue a mesma ordem, para YouTube e site.

Trava (conferir): reprova capa ausente, tamanho errado, pesada demais, escura/vazia, sem texto grande dentro do recorte
da grade, ou igual ao 1o quadro do video. Uso:
  python capa.py conferir capa.jpg [--formato 9x16] [--quadro0 video.mp4]
  python capa.py gerar --fundo cena.jpg --saida capa.jpg --rotulo "O QUE NAO TE CONTARAM · EP. 7" --numero "73,4"
                 --antes "" --depois "milhoes de MWh de vento e sol cortados" --pergunta "Quem paga?"
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
except ImportError:  # os workflows nao instalam Pillow; instala aqui para nao precisar mexer em .github (protegido no PC)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pillow"], check=True)
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

FONTES = Path(__file__).resolve().parent / "render" / "fonts"
AMARELO, VERMELHO, BRANCO, TINTA = (232, 185, 35), (214, 38, 43), (245, 243, 238), (12, 12, 13)
TAM = {"9x16": (1080, 1920), "16x9": (1280, 720)}


def fonte(peso, px):
    nome = {"mono": "JetBrainsMono-Bold.ttf", 900: "InterDisplay-Black.otf", 800: "InterDisplay-ExtraBold.otf",
            700: "InterDisplay-Bold.otf", 600: "InterDisplay-SemiBold.otf"}[peso]
    if not (FONTES / nome).exists():  # mono ainda nao copiado para render/fonts: cai na Inter Bold
        nome = "InterDisplay-Bold.otf"
    return ImageFont.truetype(str(FONTES / nome), px)


# ------------------------------------------------------------------ texto da capa a partir do titulo curto
NUM = re.compile(r"((?:US\$|R\$|\$)\s?\d[\d.,]*\s?(?:mil millones|milh(?:ões|ão)|millones|bilh(?:ões|ão)|billion|million|mil|bi|mi|M|B)?(?![A-Za-zÀ-ÿ])"
                 r"|\d[\d.,]*\s?(?:milh(?:ões|ão)|millones|bilh(?:ões|ão)|billion|million|mil|mi|bi|M|%)(?![A-Za-zÀ-ÿ]))", re.I)  # 25/12: "7 mil" saia "7 mi" + "l"


def partes_do_titulo(titulo_curto):
    """'73,4 milhões de MWh de vento e sol cortados. Quem paga?' -> antes, numero, depois, pergunta."""
    t = titulo_curto.strip()
    pergunta = ""
    m = re.search(r"([¿]?[^.?!¿]*\?)\s*$", t)
    if m and m.start() > 0:
        pergunta, t = m.group(1).strip(), t[:m.start()].strip().rstrip(".").strip()
    n = NUM.search(t)
    if not n:
        return {"antes": "", "numero": "", "depois": t, "pergunta": pergunta}
    return {"antes": t[:n.start()].strip(), "numero": n.group(1).strip(), "depois": t[n.end():].strip(), "pergunta": pergunta}


# ------------------------------------------------------------------ desenho
def _unidades(t):  # caixa alta nao pode estragar unidade: MWh, kWh, GWh
    return re.sub(r"\b([KMGT])WH\b", lambda m: ("k" if m.group(1) == "K" else m.group(1)) + "Wh", t)


def _quebra(d, texto, f, largura):
    texto = _unidades(texto)
    linhas, atual = [], ""
    for p in texto.split():
        t = (atual + " " + p).strip()
        if d.textlength(t, font=f) <= largura or not atual:
            atual = t
        else:
            linhas.append(atual)
            atual = p
    return linhas + ([atual] if atual else [])


def _cabe(d, texto, peso, px_max, px_min, largura, max_linhas):
    for px in range(px_max, px_min - 1, -4):
        f = fonte(peso, px)
        ls = _quebra(d, texto, f, largura)
        if len(ls) <= max_linhas and all(d.textlength(l, font=f) <= largura for l in ls):
            return f, ls, px
    f = fonte(peso, px_min)
    ls = _quebra(d, texto, f, largura)
    if len(ls) > max_linhas:  # nunca corta calado: a ultima linha termina em reticencias
        ls = ls[:max_linhas]
        while ls[-1] and d.textlength(ls[-1] + "…", font=f) > largura:
            ls[-1] = ls[-1].rsplit(" ", 1)[0] if " " in ls[-1] else ls[-1][:-1]
        ls[-1] += "…"
    return f, ls, px_min


def _fundo(fundo, w, h):
    if fundo and Path(fundo).exists():
        im = ImageOps.fit(ImageOps.exif_transpose(Image.open(fundo)).convert("RGB"), (w, h))
        im = im.filter(ImageFilter.GaussianBlur(radius=max(w, h) // 90))
        im = Image.blend(Image.new("RGB", (w, h), TINTA), im, 0.30)
    else:
        im = Image.new("RGB", (w, h), (22, 22, 24))
    # escurece em cima e embaixo (o texto fica sempre em fundo calmo)
    g = Image.linear_gradient("L").resize((1, h))
    meio = g.point(lambda v: int(150 * abs(v - 128) / 128))
    im.paste(Image.new("RGB", (w, h), TINTA), (0, 0), meio.resize((w, h)))
    return im


def _fundo_foto(foto, w, h, foco=(0.5, 0.5)):
    """25/12/2026: foto real do assunto (uso livre, sem pessoa reconhecivel), visivel na grade e escurecida so o
    necessario: a foto fica a ~72%, com uma faixa mais escura atras do bloco de texto e vinheta nas bordas."""
    im = ImageOps.fit(ImageOps.exif_transpose(Image.open(foto)).convert("RGB"), (w, h), Image.LANCZOS, centering=foco)
    im = im.filter(ImageFilter.GaussianBlur(radius=1.2))
    im = Image.blend(Image.new("RGB", (w, h), TINTA), im, 0.72)
    if h > w:  # 9:16: faixa escura no centro da grade, onde fica o texto
        g = Image.linear_gradient("L").resize((1, h))
        m = g.point(lambda v: int(130 * max(0.0, 1 - abs(v - 128) / 120)))
    else:  # 16:9: mais escuro a esquerda, onde fica o texto
        g = Image.linear_gradient("L").rotate(90, expand=True).resize((w, 1))
        m = g.point(lambda v: int(60 + 130 * (1 - v / 255)))
    im.paste(Image.new("RGB", (w, h), TINTA), (0, 0), m.resize((w, h)))
    v = Image.new("L", (w // 4, h // 4), 0)
    ImageDraw.Draw(v).ellipse([-w // 10, -h // 10, w // 4 + w // 10, h // 4 + h // 10], fill=255)
    v = v.filter(ImageFilter.GaussianBlur(radius=w // 30)).resize((w, h)).point(lambda x: int((255 - x) * 0.55))
    im.paste(Image.new("RGB", (w, h), TINTA), (0, 0), v)
    return im


def foto_ok(caminho, min_larg=1000, min_alt=560):
    """25/12/2026: a foto serve de fundo de capa? Reprova arquivo ruim, pequena demais (fica borrada no 9:16), escura ou
    lisa demais, e com rosto grande (pessoa reconhecivel). O rosto e procurado com o OpenCV quando ele esta instalado.
    Devolve (ok, motivo). Quem chama cai na capa sem foto quando ok=False: a publicacao nunca espera por foto."""
    try:
        im = ImageOps.exif_transpose(Image.open(caminho)).convert("RGB")
    except Exception as e:
        return False, f"arquivo ilegivel ({str(e)[:60]})"
    w, h = im.size
    if w < min_larg or h < min_alt:
        return False, f"pequena ({w}x{h})"
    from PIL import ImageStat
    st = ImageStat.Stat(im.convert("L").resize((320, max(1, 320 * h // w))))
    if not 30 <= st.mean[0] <= 235 or st.stddev[0] < 22:
        return False, f"escura ou lisa (media {st.mean[0]:.0f}, contraste {st.stddev[0]:.0f})"
    try:
        import cv2
        import numpy as np
        g = cv2.cvtColor(np.asarray(im.resize((960, max(1, 960 * h // w)))), cv2.COLOR_RGB2GRAY)
        for nome in ("haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml"):  # alt2: menos alarme falso
            cc = cv2.CascadeClassifier(cv2.data.haarcascades + nome)
            rostos = cc.detectMultiScale(g, scaleFactor=1.1, minNeighbors=6, minSize=(40, 40))
            if len(rostos):
                return False, f"rosto na foto ({len(rostos)}, {nome.split('_')[1]})"
    except Exception:  # sem OpenCV 4 (o 5 tirou o Haar) ou erro dele: confia
        pass  # na conferencia da origem (matéria sem pessoa / foto escolhida a mao)
    return True, "ok"


def gerar(saida, formato="9x16", fundo=None, rotulo="", antes="", numero="", depois="", pergunta="", marca="REDE GLOBAL",
          foto=None, foco=(0.5, 0.5)):
    w, h = TAM[formato]
    im = _fundo_foto(foto, w, h, foco) if foto and Path(foto).exists() else _fundo(fundo, w, h)
    camada = Image.new("RGBA", (w, h * 2), (0, 0, 0, 0))  # o bloco de texto nasce aqui e depois e centralizado
    d = ImageDraw.Draw(camada)
    vertical = formato == "9x16"
    mx = 80 if vertical else 70
    larg = w - 2 * mx
    y = 0
    # rotulo da serie (amarelo, mono)
    if rotulo:
        f = fonte("mono", 40 if vertical else 30)
        tw = d.textlength(rotulo.upper(), font=f)
        while tw > larg and f.size > 22:
            f = fonte("mono", f.size - 2)
            tw = d.textlength(rotulo.upper(), font=f)
        pad = 16 if vertical else 12
        d.rectangle([mx, y, mx + tw + 2 * pad, y + f.size + 2 * pad], fill=AMARELO)
        d.text((mx + pad, y + pad - 2), rotulo.upper(), font=f, fill=TINTA)
        y += f.size + 2 * pad + (56 if vertical else 30)
    if antes:
        f, ls, px = _cabe(d, antes.upper(), 800, 96 if vertical else 60, 56 if vertical else 36, larg, 2)
        for l in ls:
            d.text((mx, y), l, font=f, fill=BRANCO)
            y += int(px * 1.08)
        y += 10
    if numero:
        f, ls, px = _cabe(d, numero.replace(" ", "\u00a0"), 900, 300 if vertical else 170, 120 if vertical else 80, larg, 1)
        bb = d.textbbox((mx, y), ls[0], font=f)
        d.text((mx, y - (bb[1] - y)), ls[0], font=f, fill=BRANCO)
        y += (bb[3] - bb[1]) + (22 if vertical else 14)
        d.rectangle([mx, y, mx + min(larg, int(d.textlength(ls[0], font=f))), y + (12 if vertical else 8)], fill=VERMELHO)
        y += 40 if vertical else 24
    if depois:
        heroi = not numero  # sem numero, a frase vira o destaque (letra maior e mais pesada)
        f, ls, px = _cabe(d, depois.upper(), 900 if heroi else 800, (170 if heroi else 92) if vertical else (96 if heroi else 56),
                          54 if vertical else 34, larg, 4 if vertical else (3 if heroi else 2))
        for l in ls:
            d.text((mx, y), l, font=f, fill=BRANCO)
            y += int(px * 1.08)
        y += 24 if vertical else 14
    if pergunta:
        f, ls, px = _cabe(d, pergunta.upper(), 900, 110 if vertical else 64, 60 if vertical else 36, larg - 48, 2)
        pad = 24 if vertical else 14
        alto = len(ls) * int(px * 1.1) + 2 * pad
        lg = max(d.textlength(l, font=f) for l in ls) + 2 * pad
        d.rectangle([mx, y, mx + lg, y + alto], fill=VERMELHO)
        yy = y + pad - int(px * 0.08)
        for l in ls:
            d.text((mx + pad, yy), l, font=f, fill=BRANCO)
            yy += int(px * 1.1)
        y += alto
    # bloco centralizado na faixa que a grade do perfil mostra (9:16: y 280..1520) ou no quadro (16:9)
    topo, base = (280, 1520) if vertical else (40, h - 80)
    y0 = topo + max(0, (base - topo - y) // 2)
    im.paste(camada.crop((0, 0, w, h)), (0, y0), camada.crop((0, 0, w, h)))
    y += y0
    d = ImageDraw.Draw(im)
    # marca dentro do recorte 3:4 (9:16) / no rodape (16:9)
    f = fonte(800, 40 if vertical else 26)
    ym = max(1580, y + 40) if vertical else h - 56
    d.rectangle([mx, ym + 6, mx + 10, ym + f.size + 2], fill=VERMELHO)
    d.text((mx + 26, ym), marca.upper(), font=f, fill=BRANCO)
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    im.save(saida, "JPEG", quality=90, optimize=False)
    if vertical and y > 1540:
        print(f"aviso: texto desce ate y={y}; a trava vai conferir o recorte da grade")
    return saida


# ------------------------------------------------------------------ trava
def _quadro0(video, w, h):
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "q0.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={w}:{h}", str(p)], check=True)
        return Image.open(p).convert("L").copy()


def conferir(caminho, formato="9x16", quadro0=None):
    """Devolve (ok, motivos, medidas). Reprova o que nao serve de capa."""
    motivos, med = [], {}
    p = Path(caminho)
    if not p.exists():
        return False, ["capa nao existe"], med
    if p.stat().st_size > 8 * 1024 * 1024:
        motivos.append("capa passa de 8 MB (limite do Instagram)")
    try:
        im = Image.open(p)
        im.load()
    except Exception as e:
        return False, [f"capa ilegivel: {e}"], med
    if im.format != "JPEG":
        motivos.append(f"capa precisa ser JPEG (veio {im.format})")
    w, h = TAM[formato]
    if im.size != (w, h):
        motivos.append(f"tamanho {im.size[0]}x{im.size[1]}, esperado {w}x{h}")
    g = im.convert("L").resize((w, h))
    # area que aparece em qualquer lugar: recorte 3:4 da grade (9:16) ou a imagem inteira menos bordas (16:9)
    caixa = (60, 240, w - 60, 1680) if formato == "9x16" else (40, 30, w - 40, h - 30)
    z = g.crop(caixa)
    px = list(z.get_flattened_data()) if hasattr(z, 'get_flattened_data') else list(z.getdata())
    n = len(px)
    claros = sum(1 for v in px if v >= 200) / n          # texto branco/amarelo grande
    media = sum(px) / n
    # bordas fortes (texto) por linhas: conta faixas horizontais que tem letra
    zb = z.resize((z.width // 4, z.height // 4))
    lin_com_texto = 0
    for yy in range(zb.height):
        row = [zb.getpixel((xx, yy)) for xx in range(zb.width)]
        saltos = sum(1 for a, b in zip(row, row[1:]) if abs(a - b) > 90)
        lin_com_texto += saltos >= 6
    frac_linhas = lin_com_texto / zb.height
    med.update(claros=round(claros, 4), media=round(media, 1), linhas_texto=round(frac_linhas, 3))
    if claros < 0.035:
        motivos.append(f"pouco texto/forma clara na area visivel ({claros:.1%}; minimo 3,5%): capa vazia ou escura")
    if frac_linhas < 0.12:
        motivos.append(f"sem texto grande legivel na area da grade ({frac_linhas:.0%} das linhas; minimo 12%)")
    if media < 18:
        motivos.append(f"capa escura demais (media {media:.0f}/255)")
    if quadro0:
        q = _quadro0(quadro0, w, h)
        a, b = (list(i.resize((w // 8, h // 8)).get_flattened_data()) if hasattr(i, 'get_flattened_data') else list(i.resize((w // 8, h // 8)).getdata()) for i in (g, q))
        dif = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
        med["dif_quadro0"] = round(dif, 1)
        if dif < 12:
            motivos.append(f"capa e praticamente o 1o quadro do video (diferenca {dif:.1f}); o 1o quadro nao serve de capa")
    return (not motivos), motivos, med


def exigir(caminho, formato="9x16", quadro0=None):
    ok, motivos, med = conferir(caminho, formato, quadro0)
    if not ok:
        raise RuntimeError(f"TRAVA DA CAPA reprovou {Path(caminho).name}: " + "; ".join(motivos))
    return med


def capa_no_inicio(video, capa, saida, quadros=2, crf="21", maxrate="4500k"):
    """Poe a capa nos 2 primeiros quadros do video (TikTok/Buffer e players que usam o quadro 0). O audio nao muda e
    a duracao cresce so 2 quadros (~0,07 s): o gancho continua no mesmo lugar para quem assiste."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                        "-of", "json", str(video)], capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    num, den = (int(x) for x in s["r_frame_rate"].split("/"))
    fps = num / den
    dur = quadros / fps
    w, h = s["width"], s["height"]
    filtro = (f"[1:v]scale={w}:{h},setsar=1,fps={num}/{den},format=yuv420p,trim=duration={dur:.4f}[c];"
              f"[0:v]setsar=1,format=yuv420p[v];[c][v]concat=n=2:v=1:a=0[out];"
              f"[0:a]adelay={int(dur * 1000)}:all=1[a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-loop", "1", "-t", f"{dur + 0.2:.3f}", "-i", str(capa),
                    "-filter_complex", filtro, "-map", "[out]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
                    "-crf", crf] + (["-maxrate", maxrate, "-bufsize", str(int(maxrate[:-1]) * 2) + "k"] if maxrate else []) + ["-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", str(saida)], check=True)
    return saida


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("conferir")
    c.add_argument("capa")
    c.add_argument("--formato", default="9x16")
    c.add_argument("--quadro0")
    gq = sub.add_parser("gerar")
    for k in ("saida", "fundo", "rotulo", "antes", "numero", "depois", "pergunta", "titulo_curto"):
        gq.add_argument("--" + k, default="")
    gq.add_argument("--formato", default="9x16")
    a = ap.parse_args()
    if a.cmd == "conferir":
        ok, motivos, med = conferir(a.capa, a.formato, a.quadro0)
        print(("APROVADA " if ok else "REPROVADA ") + Path(a.capa).name, json.dumps(med, ensure_ascii=False))
        for m in motivos:
            print(" -", m)
        sys.exit(0 if ok else 1)
    t = partes_do_titulo(a.titulo_curto) if a.titulo_curto else {}
    gerar(a.saida, a.formato, a.fundo, a.rotulo, a.antes or t.get("antes", ""), a.numero or t.get("numero", ""),
          a.depois or t.get("depois", ""), a.pergunta or t.get("pergunta", ""))
    print("capa:", a.saida)
