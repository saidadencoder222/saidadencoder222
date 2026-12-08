import cv2, numpy as np, subprocess, json, sys, os
from PIL import Image, ImageDraw, ImageFont
SC = '/tmp/claude-0/s/835141181652/scratchpad'
CLIP = f'{SC}/in/bronn_clip.mp4'; GOT = f'{SC}/in/got_edit.mp4'; IM = f'{SC}/img'
OUT = f'{SC}/bronn_silent.mp4'
W, H, FPS, DUR = 1080, 1920, 30, 34.11
NF = int(DUR * FPS)
CW, CH, BD = 660, 371, 7                # card size and white edge
CX0, CY0 = (W - CW) // 2, 22            # card top-left (above the head)

# (start, end, kind, src, focal/extra)
EV = [
 (0.00, 2.64, 'got', (5.0, 7.64), None),
 (2.64, 6.16, 'img', 'Bronn_Scorpion_TSOW.jpg', (.43, .42)),
 (6.16, 8.50, 'img', 'Boat_dropping_Wildfire.png', (.5, .5)),
 (8.50, 10.20, 'got', (19.5, 21.2), None),
 (10.20, 11.80, 'img', 'Wildfire_explosion.jpg', (.5, .5)),
 (11.80, 14.00, 'img', 'Bronn_of_the_Blackwater_S5.jpg', (.5, .22)),
 (14.00, 16.00, 'got', (0.0, 2.0), None),
 (16.00, 17.98, 'got', (13.5, 15.5), None),
 (17.98, 19.58, 'img', 'Podrick_with_tyrion_and_bronn_waiting_for_doran_martell.png', (.5, .5)),
 (19.58, 22.00, 'got', (10.0, 12.42), None),
 (22.00, 24.26, 'img', 'Bronn_and_Jaime_Lannister_S6_E10.jpg', (.5, .5)),
 (24.26, 27.50, 'got', (17.0, 20.26), None),
 (27.50, 28.90, 'img', 'Lannister_army_reaches_Highgarden_s7.JPG', (.5, .5)),
 (28.90, 30.44, 'img', 'Highgarden.jpg', (.5, .5)),
 (30.44, 33.00, 'img', '707_Bronn_Jaime_Lannister.jpg', (.5, .47)),
 (33.00, 34.11, 'img', 'Bronn.jpg', (.5, .42)),
]

def cover(im, tw, th, fx, fy):
    h, w = im.shape[:2]; a = tw / th
    if w / h > a: cw, ch = int(h * a), h
    else: cw, ch = w, int(w / a)
    x = int(np.clip(fx * w - cw / 2, 0, w - cw)); y = int(np.clip(fy * h - ch / 2, 0, h - ch))
    return cv2.resize(im[y:y + ch, x:x + cw], (tw, th), interpolation=cv2.INTER_AREA)

def load_got(a, b):
    n = int(round((b - a) * FPS))
    cmd = ['ffmpeg', '-v', 'error', '-ss', str(a), '-t', str(b - a + .1), '-i', GOT, '-vf',
           f'transpose=2,scale={CW}:{CH}:force_original_aspect_ratio=increase:flags=lanczos,crop={CW}:{CH},fps={FPS}',
           '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-']
    raw = subprocess.run(cmd, capture_output=True).stdout
    fr = np.frombuffer(raw, np.uint8).reshape(-1, CH, CW, 3)
    if len(fr) < n: fr = np.concatenate([fr, np.repeat(fr[-1:], n - len(fr), 0)])
    return fr

CARDS = []
for (s, e, k, src, ex) in EV:
    if k == 'got': CARDS.append(('got', load_got(*src)))
    else:
        im = cv2.imread(f'{IM}/{src}'); CARDS.append(('img', cover(im, int(CW * 1.14), int(CH * 1.14), *ex)))

def card_frame(i, t):
    s, e = EV[i][0], EV[i][1]; kind, d = CARDS[i]; u = (t - s) / max(e - s, .01)
    if kind == 'got':
        return d[min(int((t - s) * FPS), len(d) - 1)]
    z = 1.0 + .07 * u; h, w = d.shape[:2]; cw, ch = int(w / z), int(h / z); x = (w - cw) // 2; y = (h - ch) // 2
    return cv2.resize(d[y:y + ch, x:x + cw], (CW, CH), interpolation=cv2.INTER_AREA)

# light grade: gentle S-curve, a touch of warmth in highlights and cool in shadows, +10% saturation
x = np.arange(256) / 255.0
curve = np.clip(x + .16 * (x - .5) * (1 - np.abs(2 * x - 1)) * 2 + 0.0, 0, 1)
LUT = (curve * 255).astype(np.uint8)
def grade(f):
    f = cv2.LUT(f, LUT)
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV).astype(np.float32); hsv[..., 1] = np.clip(hsv[..., 1] * 1.10, 0, 255)
    f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32)
    lum = (f[..., 0] * .114 + f[..., 1] * .587 + f[..., 2] * .299)[..., None] / 255
    tint = (1 - lum) * np.array([5, 0, -4], np.float32) + lum * np.array([-4, 1, 6], np.float32)   # BGR: cool shadows, warm highs
    return np.clip(f + tint, 0, 255).astype(np.uint8)

# captions (ASR fixes: wild flight -> wildfire, High Gardens -> Highgarden, spacing in 30-40 / mind-blowing)
words = json.load(open(f'{SC}/in/words.json'))
FIX = {'wild': 'wild', 'flight': 'fire', '30': '30', '-40': '-40', '-blowing.': '-blowing.', '-blowing': '-blowing', 'High': 'Highgarden.', 'Gardens.': None, 'Gardens': None}
toks = []
for w, s, e in words:
    if w == 'wild': toks.append(['wildfire', s, None]); continue
    if w == 'flight': toks[-1][2] = e; continue
    if w == 'High': toks.append(['Highgarden.', s, None]); continue
    if w in ('Gardens.', 'Gardens'): toks[-1][2] = e; continue
    toks.append([w, s, e])
merged = []
for t in toks:
    if t[0].startswith('-') and merged: merged[-1][0] += t[0]; merged[-1][2] = t[2]
    else: merged.append(t)
chunks = []; cur = []
for t in merged:
    cur.append(t)
    end = t[0].endswith(('.', ',', '?', '!')) or len(cur) >= 3
    if end: chunks.append(cur); cur = []
if cur: chunks.append(cur)
CAP = [(c[0][1], (c[-1][2] if c[-1][2] else c[-1][1] + .4) + .12, ' '.join(x[0] for x in c)) for c in chunks]
FONT = ImageFont.truetype('/usr/share/fonts/opentype/inter/Inter-SemiBold.otf', 50)
def cap_layer(txt):
    im = Image.new('L', (W, 140), 0); d = ImageDraw.Draw(im); w = d.textlength(txt, font=FONT)
    d.text(((W - w) / 2, 40), txt, font=FONT, fill=255); return np.array(im).astype(np.float32) / 255
CAPL = [cap_layer(c[2]) for c in CAP]
CAPY = 1470

# footage reader
rd = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', CLIP, '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-'], stdout=subprocess.PIPE)
wr = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgr24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                       '-c:v', 'libx264', '-crf', '14', '-preset', 'medium', '-pix_fmt', 'yuv420p', OUT], stdin=subprocess.PIPE)
EMPH = [(2.64, .5), (8.50, .5), (12.74, .5), (20.26, .5), (27.5, .5), (33.4, .5)]   # quick close-up punches
last = None
for k in range(NF):
    raw = rd.stdout.read(W * H * 3)
    if len(raw) < W * H * 3: raw = last
    f = np.frombuffer(raw, np.uint8).reshape(H, W, 3); last = raw
    t = k / FPS
    f = grade(f)
    # camera: ping-pong zoom (anchored near the top so the head moves DOWN, away from the card) + slow pan
    ph = (t / 5.0) % 2; ph = ph if ph <= 1 else 2 - ph
    z = 1.03 + .06 * ph
    for te, dur in EMPH:
        if te <= t < te + dur: z += .04 * np.sin(np.pi * (t - te) / dur)
    px = 14 * np.sin(t * .7)
    M = np.float32([[z, 0, 540 - z * 540 + px], [0, z, 300 - z * 300]])
    f = cv2.warpAffine(f, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    # card
    i = next(j for j, ev in enumerate(EV) if ev[0] <= t < ev[1]) if t < EV[-1][1] else len(EV) - 1
    u = t - EV[i][0]; a = min(u / .16, 1.0); sc = .93 + .07 * a
    cf = card_frame(i, t)
    card = cv2.copyMakeBorder(cf, BD, BD, BD, BD, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    ch, cw = card.shape[:2]
    nw, nh = int(cw * sc), int(ch * sc); card = cv2.resize(card, (nw, nh), interpolation=cv2.INTER_AREA)
    x0 = (W - nw) // 2; y0 = CY0 + (ch - nh) // 2 + 0
    # shadow
    sh = np.zeros((H, W), np.float32); sh[y0 + 8:y0 + nh + 8, x0 + 4:x0 + nw + 4] = 1; sh = cv2.GaussianBlur(sh, (0, 0), 12) * .55 * a
    f = (f.astype(np.float32) * (1 - sh[..., None])).astype(np.uint8)
    roi = f[y0:y0 + nh, x0:x0 + nw]; f[y0:y0 + nh, x0:x0 + nw] = (roi * (1 - a) + card * a).astype(np.uint8)
    # caption
    for (cs, ce, _), L in zip(CAP, CAPL):
        if cs <= t < ce:
            m = L[..., None]; reg = f[CAPY:CAPY + 140].astype(np.float32)
            blur = cv2.GaussianBlur(L, (0, 0), 7)[..., None]
            reg = reg * (1 - blur * .55); reg = reg * (1 - m) + 255 * m
            f[CAPY:CAPY + 140] = np.clip(reg, 0, 255).astype(np.uint8); break
    wr.stdin.write(np.ascontiguousarray(f).tobytes())
wr.stdin.close(); wr.wait(); rd.kill()
print('frames', NF)
