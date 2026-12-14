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
FONT_HOOK = C.get('hook_font', f'{HERE}/fonts/BodoniModa.ttf')
FONT_CAP = '/usr/share/fonts/opentype/inter/Inter-SemiBold.otf'

# ---------- 1. cut ----------
words = json.load(open(C['words']))
segs = []; off = 0.0
for a, b in C['keep']:
    s = max(words[a][1] - 0.10, 0); e = words[b][2] + 0.22
    if b + 1 < len(words): e = min(e, words[b + 1][1] - 0.02)
    if a > 0: s = max(s, words[a - 1][2] + 0.02)
    segs.append((a, b, s, e, off)); off += e - s
DUR = off
cut = f'{OUTD}/{NAME}_cut.mp4'
if not os.path.exists(cut):
    parts = []; cat = ''
    for i, (_, _, s, e, _) in enumerate(segs):
        parts.append(f'[0:v]trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={e - s - 0.02:.3f}:d=0.02[a{i}]')
        cat += f'[v{i}][a{i}]'
    fc = ';'.join(parts) + f';{cat}concat=n={len(segs)}:v=1:a=1[v][a]'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', C['raw'], '-filter_complex', fc, '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-crf', '12', '-preset', 'veryfast', '-r', str(FPS), '-c:a', 'aac', '-b:a', '256k', cut], check=True)
NF = int(DUR * FPS)

def tmap(idx):  # word index -> cut timeline start
    for a, b, s, e, o in segs:
        if a <= idx <= b: return o + words[idx][1] - s
    raise KeyError(idx)
def tmap_end(idx):
    for a, b, s, e, o in segs:
        if a <= idx <= b: return o + words[idx][2] - s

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
FC = ImageFont.truetype(FONT_CAP, 54)
def cap_layer(txt):
    im = Image.new('L', (W, 140), 0); d = ImageDraw.Draw(im); w = d.textlength(txt, font=FC); d.text(((W - w) / 2, 40), txt, font=FC, fill=255)
    return np.array(im).astype(np.float32)[..., None] / 255
CAPL = [cap_layer(c[2]) for c in CAP]; CAPY = 1470

# ---------- hook (white serif caps, no shadow) ----------
HK = C.get('hook_size', 96); SS = 2          # supersample 2x so the hairlines survive the downscale
def mkfont(sz):
    f = ImageFont.truetype(FONT_HOOK, sz * SS)
    try: f.set_variation_by_axes([C.get('hook_opsz', 30), 700])      # lower optical size = sturdier hairlines (Luxena-style, still high contrast)
    except Exception: pass
    return f
SQ = .9                                      # tall/condensed like the reference
def line_mask(ln, f, sz):
    im = Image.new('L', (int(len(ln) * sz * SS * .9) + 80, int(sz * SS * 1.5)), 0); d = ImageDraw.Draw(im); w = d.textlength(ln, font=f)
    d.text((40, int(sz * SS * .12)), ln, font=f, fill=255); a = np.array(im.crop((0, 0, int(w) + 80, im.height)))
    a = cv2.resize(a, (int(a.shape[1] * SQ), a.shape[0]), interpolation=cv2.INTER_AREA); a = cv2.dilate(a, np.ones((3, 3), np.uint8))   # +1px on the thin strokes
    return cv2.resize(a, (a.shape[1] // SS, a.shape[0] // SS), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
def hook_layer(lines):
    sz = HK
    while True:                              # auto-fit: widest line <= 900 px
        f = mkfont(sz); ms = [line_mask(ln, f, sz) for ln in lines]
        if max(m.shape[1] for m in ms) <= 900 or sz <= 60: break
        sz -= 4
    L = np.zeros((H, W), np.float32); y = C.get('hook_y', 120)
    for m in ms:
        x = (W - m.shape[1]) // 2; hh = min(m.shape[0], H - y); L[y:y + hh, x:x + m.shape[1]] = np.maximum(L[y:y + hh, x:x + m.shape[1]], m[:hh]); y += int(sz * 1.12)
    return L[..., None]
HL = hook_layer(C['hook']); HD = C.get('hook_dur', 3.2)
yy = np.linspace(0, 1, 700); SCRIM = np.zeros((H, 1, 1), np.float32); SCRIM[:700, 0, 0] = (1 - yy) * .42   # soft darkening behind the hook so hairlines stay readable (not a drop shadow)

# ---------- cards: new photo every <= 3 s ----------
def cover(im, tw, th):
    h, w = im.shape[:2]; a = tw / th; fy = .28 if h > w * 1.1 else .45
    if w / h > a: cw, ch = int(h * a), h
    else: cw, ch = w, int(w / a)
    x = (w - cw) // 2; y = int(np.clip(fy * h - ch / 2, 0, h - ch))
    return cv2.resize(im[y:y + ch, x:x + cw], (tw, th), interpolation=cv2.INTER_AREA)
anch = sorted([(tmap(c['at']) if c['at'] else 0.0, c['imgs']) for c in C['cards']], key=lambda x: x[0])
sched = []
for i, (t0, imgs) in enumerate(anch):
    t1 = anch[i + 1][0] if i + 1 < len(anch) else DUR + 1
    s = max(t0, HD);
    if s >= t1: continue
    n = max(1, math.ceil((t1 - s) / 3.0)); pl = (t1 - s) / n
    for k in range(n): sched.append((s + k * pl, s + (k + 1) * pl, imgs[k % len(imgs)]))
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
silent = f'{OUTD}/{NAME}_silent.mp4'
rd = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', cut, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
wr = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', silent], stdin=subprocess.PIPE)
last = None
for k in range(NF):
    raw = rd.stdout.read(W * H * 3)
    if len(raw) < W * H * 3: raw = last
    f = np.frombuffer(raw, np.uint8).reshape(H, W, 3); last = raw; t = k / FPS
    f = grade(f)
    ph = (t / 5.0) % 2; ph = ph if ph <= 1 else 2 - ph; z = 1.03 + .06 * ph
    for te in EMPH:
        if te <= t < te + .5: z += .045 * math.sin(math.pi * (t - te) / .5)
    M = np.float32([[z, 0, 540 - z * 540 + 14 * math.sin(t * .7)], [0, z, 300 - z * 300]])
    f = cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    f = (f.astype(np.float32) * (1 - BAND)).astype(np.uint8)
    if t < HD:
        f = (f.astype(np.float32) * (1 - SCRIM)); f = f * (1 - HL) + 255 * HL; f = np.clip(f, 0, 255).astype(np.uint8)
    else:
        cur = next((s for s in sched if s[0] <= t < s[1]), sched[-1]); u = t - cur[0]
        d = card_img(cur[2]); z2 = 1.0 + .07 * u / max(cur[1] - cur[0], .01); h2, w2 = d.shape[:2]; cw2, ch2 = int(w2 / z2), int(h2 / z2)
        cf = cv2.resize(d[(h2 - ch2) // 2:(h2 - ch2) // 2 + ch2, (w2 - cw2) // 2:(w2 - cw2) // 2 + cw2], (CW, CH), interpolation=cv2.INTER_AREA)
        a = min(u / .16, 1.0); sc = .93 + .07 * a
        card = cv2.copyMakeBorder(cf, BD, BD, BD, BD, cv2.BORDER_CONSTANT, value=(255, 255, 255)); ch, cw = card.shape[:2]
        nw, nh = int(cw * sc), int(ch * sc); card = cv2.resize(card, (nw, nh), interpolation=cv2.INTER_AREA)
        x0 = (W - nw) // 2; y0 = CY0 + (ch - nh) // 2
        roi = f[y0:y0 + nh, x0:x0 + nw]; f[y0:y0 + nh, x0:x0 + nw] = (roi * (1 - a) + card * a).astype(np.uint8)
        for (cs, ce, _), L in zip(CAP, CAPL):
            if cs <= t < ce:
                reg = f[CAPY:CAPY + 140].astype(np.float32); f[CAPY:CAPY + 140] = np.clip(reg * (1 - L) + 255 * L, 0, 255).astype(np.uint8); break
    if t < HD:    # captions also run under the hook
        for (cs, ce, _), L in zip(CAP, CAPL):
            if cs <= t < ce:
                reg = f[CAPY:CAPY + 140].astype(np.float32); f[CAPY:CAPY + 140] = np.clip(reg * (1 - L) + 255 * L, 0, 255).astype(np.uint8); break
    wr.stdin.write(np.ascontiguousarray(f).tobytes())
wr.stdin.close(); wr.wait(); rd.kill()

# ---------- audio (voice only) + size-capped encode ----------
aud = f'{OUTD}/{NAME}_voice.wav'
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', cut, '-vn', '-af', 'highpass=f=70,acompressor=threshold=-30dB:ratio=3.5:attack=12:release=200:makeup=8,loudnorm=I=-14:TP=-1.5:LRA=7', '-ar', '44100', aud], check=True)
mb = C.get('max_mb', 23.0); vkbps = int((mb * 8192) / DUR - 170)
final = f'{OUTD}/{NAME}.mp4'
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', silent, '-i', aud, '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'slow', '-crf', '23', '-maxrate', f'{vkbps}k', '-bufsize', f'{vkbps * 2}k',
               '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-shortest', '-movflags', '+faststart', final], check=True)
print(NAME, f'{DUR:.1f}s', os.path.getsize(final) // 1024 // 1024, 'MB')
