#!/usr/bin/env python3
"""Bulk HD still fetcher from a fandom wiki (MediaWiki API). Usage:
   fetch_images.py OUTDIR WIKI "Page A" "Page B" ...   (WIKI = e.g. gameofthrones, marvelcinematicuniverse, kungfupanda)
Keeps stills >=1100 px wide, skips logos/icons, max 6 per page, then writes a numbered contact sheet OUTDIR/_sheet.jpg."""
import sys, os, json, time, subprocess, re
out, wiki, pages = sys.argv[1], sys.argv[2], sys.argv[3:]
os.makedirs(out, exist_ok=True)
BAD = re.compile(r'logo|icon|banner|infobox|signature|site-|wiki|map|sigil|stub|button|navbox|cast|gallery|poster ?textless', re.I)
seen = set(); got = []
for pg in pages:
    r = subprocess.run(['curl', '-sS', '-m', '40', '-G', f'https://{wiki}.fandom.com/api.php', '--data-urlencode', 'action=query', '--data-urlencode', 'generator=images',
        '--data-urlencode', f'titles={pg}', '--data-urlencode', 'gimlimit=60', '--data-urlencode', 'prop=imageinfo', '--data-urlencode', 'iiprop=url|size|mime', '--data-urlencode', 'format=json'], capture_output=True, text=True)
    try: P = json.loads(r.stdout).get('query', {}).get('pages', {})
    except Exception: print('fail', pg); continue
    rows = []
    for p in P.values():
        ii = (p.get('imageinfo') or [{}])[0]; t = p['title']
        if ii.get('width', 0) >= 1100 and ii.get('mime') in ('image/jpeg', 'image/png') and not BAD.search(t) and ii['url'] not in seen:
            rows.append((ii['width'] * ii['height'], t, ii['url']))
    rows.sort(reverse=True)
    for _, t, u in rows[:6]:
        seen.add(u); fn = re.sub(r'[^A-Za-z0-9]+', '_', pg)[:18] + '__' + re.sub(r'[^A-Za-z0-9.]+', '_', t.replace('File:', ''))[:50]
        if not fn.lower().endswith(('.jpg', '.jpeg', '.png')): fn += '.jpg'
        subprocess.run(['curl', '-sS', '-L', '-m', '90', '-o', f'{out}/{fn}', u]); got.append(fn); time.sleep(1.0)
    print(pg, len(rows), 'candidates'); time.sleep(0.6)
import cv2, numpy as np
tiles = []
for i, f in enumerate(sorted(os.listdir(out))):
    if f.startswith('_'): continue
    im = cv2.imread(f'{out}/{f}')
    if im is None: continue
    h, w = im.shape[:2]; s = 240 / max(h, w); t = cv2.resize(im, (int(w * s), int(h * s))); c = np.zeros((240, 240, 3), np.uint8)
    c[(240 - t.shape[0]) // 2:(240 - t.shape[0]) // 2 + t.shape[0], (240 - t.shape[1]) // 2:(240 - t.shape[1]) // 2 + t.shape[1]] = t
    cv2.putText(c, str(i), (6, 24), cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 255, 255), 2); tiles.append(c); print(i, f, w, h)
while len(tiles) % 8: tiles.append(np.zeros((240, 240, 3), np.uint8))
cv2.imwrite(f'{out}/_sheet.jpg', np.vstack([np.hstack(tiles[i:i + 8]) for i in range(0, len(tiles), 8)]))
