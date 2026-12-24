#!/usr/bin/env python3
"""Bulk talking-head edit: python3 render.py CONFIG.json   (run several configs in parallel: see run_all.sh)

One config = one video. It
  1. cuts the raw (keeps the listed word ranges, drops retakes) from a shared word-timed transcript,
  2. adds a written text hook (white serif caps, no shadow), small white captions (no shadow),
  3. a white-edged photo card above the head, changing every <= 3 s on the topic words,
  4. slow ping-pong zoom + quick punch-ins on emphasis words, a light grade, voice-only audio (NO sfx),
  5. encodes under the size cap.

Config keys: name, raw, words, out, imgs, keep [[first_word_idx,last_word_idx],...], hook [lines], hook_dur,
fix {"idx" or "a-b": "replacement"}, cards [{at: word_idx, imgs:[files]}], emph [word_idx], max_mb.
"""
import sys, os, json, math, subprocess
import numpy as np, cv2
from PIL import Image, ImageDraw, ImageFont

C = json.load(open(sys.argv[1])); HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1080, 1920, 30
CW, CH, BD = 660, 371, 7; CY0 = 22
OUTD = C['out']; os.makedirs(OUTD, exist_ok=True); NAME = C['name']
FONT_HOOK = C.get('hook_font', f'{HERE}/fonts/Poppins-Bold.ttf')
FONT_CAP = C.get('cap_font', f'{HERE}/fonts/Poppins-SemiBold.ttf')

# ---------- 1. cut ----------
words = json.load(open(C['words']))
for a_, b_, repl in C.get('patch_words', []): words[a_:b_ + 1] = repl      # same-length replacements: re-time words the transcriber merged
def silences(minlen):
    """dead air / breaths: 50 ms RMS windows below an adaptive threshold (noise floor + 8 dB), runs >= minlen seconds."""
    x = np.frombuffer(subprocess.run(['ffmpeg', '-v', 'error', '-i', C['raw'], '-vn', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True).stdout, np.float32)
    w = 800; r = np.array([20 * np.log10(np.sqrt(np.mean(x[i:i + w] ** 2)) + 1e-9) for i in range(0, len(x) - w, w)])
    thr = min(np.percentile(r, 10) + 8, np.percentile(r, 75) - 12); q = r < thr; out = []; i = 0
    while i < len(q):
        if q[i]:
            j = i
            while j < len(q) and q[j]: j += 1
            if (j - i) * .05 >= minlen: out.append((i * .05, j * .05))
            i = j
        else: i += 1
    return out
base = []
for a, b in C['keep']:
    s_ = max(words[a][1] - 0.10, 0); e_ = words[b][2] + 0.22
    if b + 1 < len(words): e_ = min(e_, words[b + 1][1] - 0.02)
    if a > 0: s_ = max(s_, words[a - 1][2] + 0.02)
    base.append((a, b, s_, e_))
SIL = silences(C.get('sil_min', .45)) if C.get('cut_silence', True) else []
segs = []; off = 0.0
for a, b, s_, e_ in base:
    cuts = []; cur = s_
    for t0, t1, kind in sorted([(x0, x1, 'sil') for x0, x1 in SIL] + [(x0, x1, 'drop') for x0, x1 in C.get('drop_t', [])]):
        if t0 > cur + .15 and t1 < e_ - .05:
            if kind == 'sil': cuts.append((cur, t0 + .10)); cur = t1 - .12      # dead air: keep a tiny natural pad each side
            else: cuts.append((cur, t0)); cur = t1                              # hand-marked false start / repeat: exact cut
    cuts.append((cur, e_))
    for ss, se in cuts:
        ids = [i for i in range(a, b + 1) if ss - .02 <= words[i][1] <= se + .02]
        if not ids or se - ss < .15: continue
        segs.append((ids[0], ids[-1], ss, se, off)); off += se - ss
DUR = off
json.dump([[s_, e_, o_] for _, _, s_, e_, o_ in segs], open(f'{OUTD}/{NAME}_segs.json', 'w'))
cut = f'{OUTD}/{NAME}_cut.mp4'
if not os.path.exists(cut):
    parts = []; cat = ''
    for i, (_, _, s, e, _) in enumerate(segs):
        parts.append(f'[0:v]trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={e - s - 0.02:.3f}:d=0.02[a{i}]')
        cat += f'[v{i}][a{i}]'
    fc = ';'.join(parts) + f';{cat}concat=n={len(segs)}:v=1:a=1[v][a]'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', C['raw'], '-filter_complex', fc, '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-crf', '12', '-preset', 'veryfast', '-r', str(FPS), '-c:a', 'aac', '-b:a', '256k', cut], check=True)
NF = int(DUR * FPS)
if len(sys.argv) > 2 and sys.argv[2] == 'cutonly': print('cut', f'{DUR:.1f}s'); sys.exit(0)

def tmap(idx):  # word index -> cut timeline start
    for a, b, s, e, o in segs:
        if a <= idx <= b: return o + words[idx][1] - s
    raise KeyError(idx)
def tmap_end(idx):
    for a, b, s, e, o in segs:
        if a <= idx <= b: return o + min(words[idx][2], e) - s

# ---------- captions ----------
fix = {}
for k, v in C.get('fix', {}).items():
    if '-' in k: a, b = map(int, k.split('-')); fix[a] = (b, v)
    else: fix[int(k)] = (int(k), v)
toks = []
for a, b, s, e, o in segs:
    i = a
    while i <= b:
        if i in fix:
            j, txt = fix[i]; j = min(j, b); toks.append([txt, tmap(i), tmap_end(j)]); i = j + 1; continue
        w = words[i][0]
        if w.startswith('-') and toks: toks[-1][0] += w; toks[-1][2] = tmap_end(i)
        else: toks.append([w, tmap(i), tmap_end(i)])
        i += 1
chunks = []; cur = []
for t in toks:
    cur.append(t)
    if t[0].endswith(('.', ',', '?', '!')) or len(cur) >= 3: chunks.append(cur); cur = []
if cur: chunks.append(cur)
CAP = []
for k, c in enumerate(chunks):
    s = c[0][1]; e = c[-1][2] + .3
    if k + 1 < len(chunks): e = min(e, chunks[k + 1][0][1])
    CAP.append((s, e, ' '.join(x[0] for x in c)))
FC = ImageFont.truetype(FONT_CAP, C.get('cap_size', 54))
try: FC.set_variation_by_axes(C.get('cap_axes', []))
except Exception: pass
CCOL = np.array(C.get('cap_color', [255, 255, 255]), np.float32)
def cap_layer(txt):
    im = Image.new('L', (W, 140), 0); d = ImageDraw.Draw(im); w = d.textlength(txt, font=FC); d.text(((W - w) / 2, 40), txt, font=FC, fill=255)
    return np.array(im).astype(np.float32)[..., None] / 255
CAPL = [cap_layer(c[2]) for c in CAP]; CAPY = 1470
def draw_cap(f, t):
    for (cs, ce, _), L in zip(CAP, CAPL):
        if cs <= t < ce:
            u = t - cs
            if C.get('cap_pop') and u < .10:   # off by default: no animation on text
                sc = .88 + .12 * u / .10; L = cv2.resize(L, (int(W * sc), int(140 * sc)))[..., None] if False else L
                M = cv2.getRotationMatrix2D((W / 2, 70), 0, sc); L = cv2.warpAffine(L[..., 0], M, (W, 140))[..., None]
            reg = f[CAPY:CAPY + 140].astype(np.float32); f[CAPY:CAPY + 140] = np.clip(reg * (1 - L) + CCOL * L, 0, 255).astype(np.uint8); break

# ---------- hook (white serif caps, no shadow) ----------
HK = C.get('hook_size', 104); SS = 2          # supersample 2x so thin strokes survive the downscale
def mkfont(sz):
    f = ImageFont.truetype(FONT_HOOK, sz * SS)
    try: f.set_variation_by_axes(C.get('hook_axes', [800]))      # Playfair Display ExtraBold: classic editorial serif, sturdy and easy to see
    except Exception: pass
    return f
SQ = C.get('hook_squeeze', 1.0)
def line_mask(ln, f, sz):
    im = Image.new('L', (int(len(ln) * sz * SS * .95) + 80, int(sz * SS * 1.5)), 0); d = ImageDraw.Draw(im); w = d.textlength(ln, font=f)
    d.text((40, int(sz * SS * .12)), ln, font=f, fill=255); a = np.array(im.crop((0, 0, int(w) + 80, im.height)))
    if SQ != 1.0: a = cv2.resize(a, (int(a.shape[1] * SQ), a.shape[0]), interpolation=cv2.INTER_AREA)
    if C.get('hook_dilate', 0): a = cv2.dilate(a, np.ones((3, 3), np.uint8))
    return cv2.resize(a, (a.shape[1] // SS, a.shape[0] // SS), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
def hook_lines(lines):
    sz = HK
    while True:                              # auto-fit: widest line <= 920 px
        f = mkfont(sz); ms = [line_mask(ln, f, sz) for ln in lines]
        if max(m.shape[1] for m in ms) <= 920 or sz <= 60: break
        sz -= 4
    out = []; y = C.get('hook_y', 110)
    for m in ms: out.append((m, y)); y += int(sz * 1.14)
    return out
HLINES = hook_lines(C['hook']); HD = C.get('hook_dur', 3.6)
def back(x): x = min(max(x, 0), 1); return 1 + 2.70158 * (x - 1) ** 3 + 1.70158 * (x - 1) ** 2
HCOL = np.array(C.get('hook_color', [255, 255, 255]), np.float32)
def draw_hook(f, t):                         # simple pop-in: each line scales up with a small overshoot, 0.13 s apart
    for i, (m, y) in enumerate(HLINES):
        u = t - (0.04 + 0.13 * i)
        if u < 0 and C.get('hook_anim'): continue
        a = min(u / .10, 1.0); s = .70 + .30 * back(u / .30)
        if not C.get('hook_anim'): a, s = 1.0, 1.0       # NO animation on the text (user's rule)
        nh, nw = max(int(m.shape[0] * s), 1), max(int(m.shape[1] * s), 1); mm = cv2.resize(m, (nw, nh), interpolation=cv2.INTER_AREA)[..., None] * a
        x0 = W // 2 - nw // 2; y0 = y + m.shape[0] // 2 - nh // 2
        reg = f[y0:y0 + nh, x0:x0 + nw].astype(np.float32); f[y0:y0 + nh, x0:x0 + nw] = np.clip(reg * (1 - mm) + HCOL * mm, 0, 255).astype(np.uint8)
yy = np.linspace(0, 1, 760); SCRIM = np.zeros((H, 1, 1), np.float32); SCRIM[:760, 0, 0] = (1 - yy) * .50   # soft darkening behind the hook so it is easy to see (not a drop shadow)

# ---------- cards: new photo every <= 3 s ----------
def cover(im, tw, th):
    h, w = im.shape[:2]; a = tw / th; fy = .28 if h > w * 1.1 else .45
    if w / h > a: cw, ch = int(h * a), h
    else: cw, ch = w, int(w / a)
    x = (w - cw) // 2; y = int(np.clip(fy * h - ch / 2, 0, h - ch))
    return cv2.resize(im[y:y + ch, x:x + cw], (tw, th), interpolation=cv2.INTER_AREA)
anch = sorted([(tmap(c['at']) if c['at'] else 0.0, c['imgs']) for c in C['cards']], key=lambda x: x[0])
# one unified image timeline for BOTH looks (card above the head / full-frame blanket): a new image every `img_per` s, picked from the pool of the
# topic being spoken at that moment, and NEVER repeated (falls back to the nearest unused image of another topic).
sched = []; used = set(); per = C.get('img_per', 2.8); tt = HD
while tt < DUR + per:
    ai = max([i for i, (t0, _) in enumerate(anch) if t0 <= tt] or [0])
    order = anch[ai][1] + [im for j in list(range(ai + 1, len(anch))) + list(range(ai)) for im in anch[j][1]]
    pick = next((im for im in order if im not in used), None)
    if pick is None: print('WARNING: out of unique images, repeating'); pick = order[len(sched) % len(order)]
    used.add(pick); sched.append((tt, tt + per, pick)); tt += per
CACHE = {}
def card_img(name):
    if name not in CACHE:
        im = cv2.imread(f'{C["imgs"]}/{name}'); CACHE[name] = cover(im, int(CW * 1.14), int(CH * 1.14))
    return CACHE[name]

# ---------- grade ----------
x = np.arange(256) / 255.0
LUT = (np.clip(x + .32 * (x - .5) * (1 - np.abs(2 * x - 1)), 0, 1) * 255).astype(np.uint8)
def grade(f):
    f = cv2.LUT(f, LUT)
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV).astype(np.float32); hsv[..., 1] = np.clip(hsv[..., 1] * 1.10, 0, 255)
    f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    lum = (f[..., 0] * .114 + f[..., 1] * .587 + f[..., 2] * .299)[..., None] / 255
    return np.clip(f + (1 - lum) * np.array([5, 0, -4], np.float32) + lum * np.array([-4, 1, 6], np.float32), 0, 255).astype(np.uint8)

yb = np.arange(H, dtype=np.float32); BAND = (np.exp(-((yb - 1520) / 120.0) ** 2) * .38).reshape(H, 1, 1).astype(np.float32)   # soft dark band under the captions
EMPH = [tmap(i) for i in C.get('emph', [])]
ev = set(EMPH)
for k in range(1, len(toks)):                # sentence starts
    if toks[k - 1][0].endswith(('.', '?', '!')): ev.add(toks[k][1])
ev = sorted(ev); sel = []
for t0 in ev:
    if not sel or t0 - sel[-1] >= 1.9: sel.append(t0)
fill = []
for a0, b0 in zip([0.0] + sel, sel + [DUR]):
    t0 = a0 + 2.6
    while t0 < b0 - 1.3: fill.append(t0); t0 += 2.6
ZEV = sorted(sel + fill); ZK = [('in' if i % 2 == 0 else 'out') for i in range(len(ZEV))]
ZB, ZA = C.get('zoom_base', 1.05), C.get('zoom_amp', .15)
def ease(x): x = min(max(x, 0), 1); return 1 - (1 - x) ** 3
def zoom_at(t):
    idx = -1
    for i, te in enumerate(ZEV):
        if te <= t: idx = i
    if idx < 0: return ZB
    dt = t - ZEV[idx]
    if ZK[idx] == 'in': return ZB + ZA * ease(dt / .20) * (1 - ease((dt - 1.1) / 1.0))      # snap in, hold, drift back
    return ZB + ZA * 1.15 * (1 - ease(dt / .9))                                               # start tight, pull out
silent = f'{OUTD}/{NAME}_silent.mp4'
rd = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', cut, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
wr = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', silent], stdin=subprocess.PIPE)
# ---------- green-screen mode: person cut out (RVM alpha) over a 2x2 wall of AI charts / articles; alternates with the real room ----------
ARD = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', C['alpha'], '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], stdout=subprocess.PIPE) if C.get('alpha') else None
GS_S = 1.0; GSP = C.get('gs_imgs', [])
def gs_intervals():
    pat = C.get('gs_pattern', [4.5, 3.5]); t0 = HD; out = []; on = True
    while t0 < DUR:
        d = pat[0] if on else pat[1]
        if on: out.append((t0, min(t0 + d, DUR)))
        t0 += d; on = not on
    return out
GSI = gs_intervals() if ARD is not None else []
def in_gs(t): return any(a <= t < b for a, b in GSI)
_gc = {}
def gs_img(name):          # ONE big image blankets the frame: blurred dark copy fills 9:16, the sharp image sits large, high up (behind/above the head)
    if name not in _gc:
        im = cv2.imread(f'{C["imgs"]}/{name}'); h, w = im.shape[:2]; k = min(1040 / w, 1150 / h)
        sharp = cv2.resize(im, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
        k2 = max(W / w, H / h); big = cv2.resize(im, (int(w * k2) + 1, int(h * k2) + 1), interpolation=cv2.INTER_AREA)
        y0 = (big.shape[0] - H) // 2; x0 = (big.shape[1] - W) // 2
        fill = (cv2.GaussianBlur(big[y0:y0 + H, x0:x0 + W], (0, 0), 30) * .34).astype(np.uint8); _gc[name] = (fill, sharp)
    return _gc[name]
def gs_bg(t):
    cur = next((x for x in sched if x[0] <= t < x[1]), sched[-1]); u = min((t - cur[0]) / (cur[1] - cur[0]), 1.0)
    fill, sharp = gs_img(cur[2]); out = fill.copy(); h, w = sharp.shape[:2]
    z = 1.0 + .07 * u; ch, cw = int(h / z), int(w / z); cr = cv2.resize(sharp[(h - ch) // 2:(h - ch) // 2 + ch, (w - cw) // 2:(w - cw) // 2 + cw], (w, h), interpolation=cv2.INTER_LINEAR)
    y0 = 150 if h < 900 else (H - h) // 2; x0 = (W - w) // 2; out[y0:y0 + h, x0:x0 + w] = cr; return out
def gs_frame(f, ab, t, z):   # whole room removed: you (full size, same zooms) over the single blanket image
    M = np.float32([[z, 0, 540 - z * 540 + 18 * math.sin(t * .8)], [0, z, 300 - z * 300]])
    am = cv2.resize(np.frombuffer(ab, np.uint8).reshape(960, 540), (W, H), interpolation=cv2.INTER_LINEAR)
    pf = cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    pa = cv2.GaussianBlur(cv2.warpAffine(am, M, (W, H), flags=cv2.INTER_LINEAR), (0, 0), 1.3).astype(np.float32)[..., None] / 255
    return np.clip(gs_bg(t) * (1 - pa) + pf * pa, 0, 255).astype(np.uint8)
last = None
for k in range(NF):
    raw = rd.stdout.read(W * H * 3)
    if len(raw) < W * H * 3: raw = last
    f = np.frombuffer(raw, np.uint8).reshape(H, W, 3); last = raw; t = k / FPS
    f = grade(f)
    z = zoom_at(t)
    gs = False
    if ARD is not None:
        ab = ARD.stdout.read(540 * 960); gs = in_gs(t) and len(ab) == 540 * 960
    if gs: f = gs_frame(f, ab, t, z)
    else:
        M = np.float32([[z, 0, 540 - z * 540 + 18 * math.sin(t * .8)], [0, z, 300 - z * 300]])
        f = cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    f = (f.astype(np.float32) * (1 - BAND)).astype(np.uint8)
    if gs: pass
    elif t < HD:
        f = (f.astype(np.float32) * (1 - SCRIM)).astype(np.uint8); draw_hook(f, t)
    else:
        cur = next((s for s in sched if s[0] <= t < s[1]), sched[-1]); u = t - cur[0]
        d = card_img(cur[2]); z2 = 1.0 + .07 * u / max(cur[1] - cur[0], .01); h2, w2 = d.shape[:2]; cw2, ch2 = int(w2 / z2), int(h2 / z2)
        cf = cv2.resize(d[(h2 - ch2) // 2:(h2 - ch2) // 2 + ch2, (w2 - cw2) // 2:(w2 - cw2) // 2 + cw2], (CW, CH), interpolation=cv2.INTER_AREA)
        a = min(u / .16, 1.0); sc = .93 + .07 * a
        card = cv2.copyMakeBorder(cf, BD, BD, BD, BD, cv2.BORDER_CONSTANT, value=(255, 255, 255)); ch, cw = card.shape[:2]
        nw, nh = int(cw * sc), int(ch * sc); card = cv2.resize(card, (nw, nh), interpolation=cv2.INTER_AREA)
        x0 = (W - nw) // 2; y0 = CY0 + (ch - nh) // 2
        roi = f[y0:y0 + nh, x0:x0 + nw]; f[y0:y0 + nh, x0:x0 + nw] = (roi * (1 - a) + card * a).astype(np.uint8)
        draw_cap(f, t)
    if t < HD or gs: draw_cap(f, t)
    wr.stdin.write(np.ascontiguousarray(f).tobytes())
wr.stdin.close(); wr.wait(); rd.kill()

# ---------- audio: voice two-pass loudnorm (a one-pass loudnorm starts 12-20 dB too quiet) + audible Interstellar bed ----
import re
# --- breath / room-noise ducking: pull the audio DOWN wherever the words say you are not speaking (done BEFORE the compressor lifts the noise) ---
SR = 44100
rawa = subprocess.run(['ffmpeg', '-v', 'error', '-i', cut, '-vn', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True).stdout
x = np.frombuffer(rawa, np.float32).copy(); n = len(x); iv = []
for a_, b_, s_, e_, o_ in segs:
    for i in range(a_, b_ + 1): iv.append([tmap(i) - .06, tmap_end(i) + .10])
iv.sort(); mg = [iv[0]]
for s0, e0 in iv[1:]:
    if s0 - mg[-1][1] < .22: mg[-1][1] = max(mg[-1][1], e0)        # normal gaps between words stay natural
    else: mg.append([s0, e0])
g = np.full(n, 10 ** (C.get('duck_db', -20) / 20), np.float32)
for s0, e0 in mg: g[max(int(s0 * SR), 0):min(int(e0 * SR), n)] = 1.0
win = np.hanning(int(.07 * SR)); win /= win.sum(); g = np.convolve(g, win, mode='same').astype(np.float32)   # smooth ramps, no clicks
x *= g
duckf = f'{OUTD}/{NAME}_duck.f32'; np.repeat(x[:, None], 2, axis=1).astype(np.float32).tofile(duckf)
VIN = ['-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', duckf]
aud = f'{OUTD}/{NAME}_voice.wav'; VF = 'highpass=f=70,acompressor=threshold=-30dB:ratio=3.5:attack=12:release=200:makeup=8'
m1 = subprocess.run(['ffmpeg', '-v', 'info'] + VIN + ['-af', VF + ',loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json', '-f', 'null', '-'], capture_output=True, text=True).stderr
J = json.loads(re.search(r'\{[^{}]*"input_i"[^{}]*\}', m1, re.S).group(0))
LN = f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={J['input_i']}:measured_LRA={J['input_lra']}:measured_TP={J['input_tp']}:measured_thresh={J['input_thresh']}:offset={J['target_offset']}:linear=true"
subprocess.run(['ffmpeg', '-y', '-v', 'error'] + VIN + ['-af', VF + ',' + LN, '-ar', '44100', aud], check=True)
MUS = C.get('music', f'{HERE}/../../audio-library/music/interstellar_piano_user_clip.wav'); mix = f'{OUTD}/{NAME}_mix.wav'
mm = subprocess.run(['ffmpeg', '-v', 'info', '-i', MUS, '-af', 'ebur128', '-f', 'null', '-'], capture_output=True, text=True).stderr
mI = float(re.findall(r'I:\s+(-?\d+\.\d)\s+LUFS', mm)[-1]); gain = C.get('music_lufs', -26.0) - mI            # music sits ~12 dB under the voice
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', aud, '-i', MUS, '-i', MUS, '-i', MUS, '-filter_complex',
    f'[1:a][2:a]acrossfade=d=2:c1=tri:c2=tri[x];[x][3:a]acrossfade=d=2:c1=tri:c2=tri,atrim=0:{DUR:.2f},asetpts=PTS-STARTPTS,volume={gain:.1f}dB,afade=t=in:d=1.2,afade=t=out:st={DUR - 2.8:.2f}:d=2.8[m0];'
    f'[0:a]asplit=2[v][vs];[m0][vs]sidechaincompress=threshold=0.04:ratio=3:attack=20:release=500[m];[v][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89[a]',
    '-map', '[a]', '-ar', '44100', mix], check=True)
aud = mix
mb = C.get('max_mb', 23.0); vkbps = int((mb * 8192) / DUR - 170)
final = f'{OUTD}/{NAME}.mp4'
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', silent, '-i', aud, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'slow', '-crf', '23', '-maxrate', f'{vkbps}k', '-bufsize', f'{vkbps * 2}k',
               '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', final], check=True)
print(NAME, f'{DUR:.1f}s', os.path.getsize(final) // 1024 // 1024, 'MB')
