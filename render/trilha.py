"""Trilha de noticia sintetizada por codigo (custo zero, sem direito de terceiros).
Uso: python trilha.py saida.wav <bpm> <semente> <duracao_s> <cortes "t1,t2,..."> [cta_t]
Cada dia muda a semente: muda a tonalidade, a progressao e o desenho do arpejo, para os videos
nao soarem iguais (politica de conteudo repetitivo do YouTube). Cortes caem na grade de batidas.
"""
import sys
import numpy as np
from scipy.signal import butter, sosfilt
from scipy.io import wavfile

SR = 44100
out, BPM, SEED, DUR = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4])
CORTES = [float(x) for x in sys.argv[5].split(",") if x] if len(sys.argv) > 5 else []
CTA = float(sys.argv[6]) if len(sys.argv) > 6 else None
rng = np.random.default_rng(SEED)
BEAT = 60 / BPM
BAR = 4 * BEAT
N = int((DUR + 1.0) * SR)
bus = {k: np.zeros(N, np.float32) for k in ("pad", "bass", "perc", "arp", "fx")}


def filt(x, f, kind):
    return sosfilt(butter(2, f, kind, fs=SR, output="sos"), x)


def put(b, t, s, g=1.0):
    i = int(t * SR)
    if i >= N or i + len(s) <= 0:
        return
    j = min(N, i + len(s))
    bus[b][i:j] += (s[: j - i] * g).astype(np.float32)


def hz(m):
    return 440 * 2 ** ((m - 69) / 12)


def saw(f, n, det=(0,)):
    t = np.arange(n) / SR
    return sum(2 * ((t * f * 2 ** (d / 1200) + rng.random()) % 1) - 1 for d in det) / len(det)


# tonalidade e progressao do dia (menor, clima de noticia)
raiz = 50 + int(rng.integers(0, 7))            # Re a Lab
progs = [[0, -4, 3, -2], [0, 3, -4, -5], [0, -2, -4, -5], [0, 5, 3, -2]]
prog = progs[int(rng.integers(0, len(progs)))]
menor = [0, 3, 7, 10]
padrao_arp = rng.permutation([0, 1, 2, 3, 2, 1, 3, 0])

nbars = int(np.ceil(DUR / BAR)) + 1
for b in range(nbars):
    t0 = b * BAR
    grau = prog[b % len(prog)]
    acorde = [raiz + grau + i for i in menor]
    # pad
    n = int(BAR * SR)
    s = sum(saw(hz(m), n, (-8, 0, 8)) for m in acorde[:3]) / 3
    s = filt(s, 1300 + 500 * np.sin(b), "low")
    tt = np.arange(n) / SR
    put("pad", t0, s * np.minimum(1, tt / .4) * np.minimum(1, (BAR - tt) / .3).clip(0, 1), .35)
    # baixo
    nb = int(BEAT * 2 * SR)
    tb = np.arange(nb) / SR
    for k in (0, 2):
        f = hz(acorde[0] - 24)
        sb = np.sin(2 * np.pi * f * tb) + .3 * filt(saw(f, nb), 600, "low")
        put("bass", t0 + k * BEAT, np.tanh(sb * 1.2) * np.exp(-tb * 1.6), .55)
    # arpejo em colcheias
    for k in range(8):
        m = acorde[padrao_arp[k] % 4] + 12
        npk = int(.25 * SR)
        tp = np.arange(npk) / SR
        sp = filt(saw(hz(m), npk, (-5, 5)), 3000, "low") * np.exp(-tp * 11)
        put("arp", t0 + k * BEAT / 2, sp, .22 if k % 2 == 0 else .14)
    # percussao leve: pulso no 1 e 3, chimbal no contratempo
    for k in range(4):
        tk = t0 + k * BEAT
        if k in (0, 2):
            nk = int(.35 * SR)
            tq = np.arange(nk) / SR
            fk = 48 + 90 * np.exp(-tq * 30)
            put("perc", tk, np.tanh(np.sin(2 * np.pi * np.cumsum(fk) / SR) * np.exp(-tq * 8) * 1.4), .5)
        nh = int(.05 * SR)
        th = np.arange(nh) / SR
        put("perc", tk + BEAT / 2, filt(rng.standard_normal(nh), 7000, "high") * np.exp(-th * 80), .12)

# entrada suave nos 2 primeiros compassos (so pad e arpejo)
fade_in = np.minimum(1, np.arange(N) / SR / (2 * BAR))
bus["perc"] *= fade_in.astype(np.float32)
bus["bass"] *= fade_in.astype(np.float32)

# whoosh antes de cada corte + impacto no CTA
for c in CORTES:
    nw = int(.45 * SR)
    tw = np.arange(nw) / SR
    nz = rng.standard_normal(nw)
    w = filt(nz, 1800, "high") * (tw / .45) ** 2
    put("fx", c - .42, w, .25)
if CTA is not None:
    ni = int(2.2 * SR)
    ti = np.arange(ni) / SR
    boom = np.tanh(np.sin(2 * np.pi * np.cumsum(32 + 55 * np.exp(-ti * 6)) / SR) * np.exp(-ti * 1.8) * 1.6)
    put("fx", CTA, boom, .55)

mix = bus["pad"] + bus["bass"] + bus["perc"] + bus["arp"] + bus["fx"]
tt = np.arange(N) / SR
mix *= np.clip((DUR + .6 - tt) / 1.6, 0, 1)        # cauda
mix = np.tanh(mix * .9) * .8
wavfile.write(out, SR, np.stack([mix, mix], 1).astype(np.float32))
print("trilha", out, f"{DUR:.1f}s bpm {BPM} raiz {raiz} prog {prog}")
