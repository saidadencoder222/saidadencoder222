#!/usr/bin/env python3
"""Write the 3 batch configs for the Endgame / Game of Thrones / Kung Fu Panda trio (image ids are the numbered contact-sheet ids)."""
import json, os, sys
D = sys.argv[1]            # working dir with raw.mp4, words.json, imgs_v1/ imgs_v2/ imgs_v3/ imgs_v1b/ idxmap.json
M = json.load(open(f'{D}/idxmap.json'))
def n(d, *ids): return [(f'../{d}/{i}' if isinstance(i, str) else M[d][i]) for i in ids]
V1B = ['Spider_Man_Homecom__Spider_Man_Homecoming_still_3.jpg', 'Spider_Man_Homecom__Spider_Man_Homecoming_still_4.jpg', 'Spider_Man_No_Way___Peter_One_Two_Three.jpg']
base = dict(raw=f'{D}/raw.mp4', words=f'{D}/words.json', max_mb=23.0, hook_dur=3.6, hook_size=100, hook_y=110, hook_font=f'{os.path.dirname(os.path.abspath(__file__))}/fonts/CrimsonPro.ttf', cap_font=f'{os.path.dirname(os.path.abspath(__file__))}/fonts/CrimsonPro.ttf', cap_axes=[700], cap_size=66, cap_color=[226, 255, 252], hook_axes=[700], hook_color=[226, 255, 252])
cfgs = {
 'v1_endgame': dict(imgs=f'{D}/imgs_v1', hook=['3 secrets you need', 'to know for Doomsday'], hook_y=150, keep=[[0, 24], [38, 129]], fix={'85': 'look'}, emph=[3, 89, 125],
   cards=[dict(at=0, imgs=n('imgs_v1', 2, 4, 9, 0)), dict(at=51, imgs=n('imgs_v1', 9, 16, 7, 6)), dict(at=85, imgs=[f'../imgs_v1b/{x}' for x in V1B] + n('imgs_v1', 6)),
          dict(at=99, imgs=n('imgs_v1', 14, 13, 11, 3)), dict(at=123, imgs=n('imgs_v1', 4, 16, 9))]),
 'v2_got': dict(imgs=f'{D}/imgs_v2', hook=['3 most surprising', 'Game of Thrones moments', 'that changed my content'], hook_y=110, keep=[[136, 154], [169, 271]], fix={'199-200': 'Arya', '229': 'Finally,'}, emph=[149, 154, 197, 239],
   cards=[dict(at=0, imgs=n('imgs_v2', 23, 11, 14)), dict(at=149, imgs=n('imgs_v2', 16, 13, 17, 39)), dict(at=185, imgs=n('imgs_v2', 24, 25, 26, 27)),
          dict(at=197, imgs=n('imgs_v2', 32, 33, 34, 1, 35, 31)), dict(at=229, imgs=n('imgs_v2', 8, 10, 11, 7)), dict(at=239, imgs=n('imgs_v2', 9, 8, 10)), dict(at=261, imgs=n('imgs_v2', 19, 23, 18))]),
 'v3_kungfupanda': dict(imgs=f'{D}/imgs_v3', hook=['Three lessons from', 'Kung Fu Panda that', 'changed my content'], hook_y=110, keep=[[282, 431]], fix={'364': 'Po', '311': 'tactic.'}, emph=[298, 321, 354, 388, 392],
   cards=[dict(at=0, imgs=n('imgs_v3', 19, 20, 15)), dict(at=321, imgs=n('imgs_v3', 0, 1, 2, 4, 6)), dict(at=354, imgs=n('imgs_v3', 15, 20, 10, 19, 8)), dict(at=388, imgs=n('imgs_v3', 11, 12, 13, 16, 21, 23))]),
}
os.makedirs(f'{D}/out', exist_ok=True)
for k, v in cfgs.items():
    c = dict(base); c.update(v); c['name'] = k; c['out'] = f'{D}/out'
    json.dump(c, open(f'{D}/{k}.json', 'w'), indent=1); print('wrote', k)
