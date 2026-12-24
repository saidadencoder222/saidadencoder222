---
name: edit-batch
description: The user's MAIN talking-head style, done in bulk. White serif-caps text hook (Luxena-style, no shadow), small plain white captions (no shadow), a white-edged photo card above the head that changes every <=3 s on the topic words, ping-pong zooms + punch-ins, light grade, voice only (NO sfx, no pops). Handles several raws/topics in one go: cut retakes, fetch HD photos, render all in parallel, QC, send under 25 MB. Use when the user sends one or more talking-head videos ("edit these", "same style", "bulk", /edit-batch).
---

# /edit-batch: the user's main style, made in bulk

Confirmed taste (do not re-ask): white everywhere (hook, captions, card edge); **no shadows** (the hook only gets a soft top scrim so hairlines stay readable); no SFX at all; light grade only; text hook for every video; a photo card changing about every 3 s; zoom in / zoom out for focus.

## Font (LATEST: screenshot style = Crimson Pro Bold, cream RGB 252,255,226)
User's latest screenshot (a caption word in a heavy cream serif) replaced Poppins: hook AND captions = **Crimson Pro Bold, cream (252,255,226), static, no shadow**, sentence case. Fonts in `video-toolkit/workflow/fonts/CrimsonPro.ttf`. Everything below about Poppins/Luxena/Playfair is history.

## (older) Font (Poppins)
User rejected the serif hooks twice ("I don't like it at all. Poppins, simple, heavy, bold"). Hook = **Poppins Bold caps, white, STATIC** (no pop-in, no fade, no animation on ANY text, captions included); captions = Poppins SemiBold ~50 px, white, no shadow. Fonts in `video-toolkit/workflow/fonts/`. The notes below about Luxena/Bodoni/Playfair are history only.

### History
User's reference photo = **Luxena** (tall, high-contrast Didone caps, "best serif font"). Luxena is not installed; the closest free match is **Bodoni Moda 700 (opsz 96)**, caps, condensed 90 %. File: `video-toolkit/workflow/fonts/BodoniModa.ttf`. Captions: Inter SemiBold ~50 px, plain white.

## Pipeline (one command per batch)
1. Download raws (`curl -L "https://drive.usercontent.google.com/download?id=<ID>&export=download&confirm=t"`), `ffprobe`, transcribe the whole file once with faster-whisper (`small.en`, word timestamps; pass a float32 numpy array, not a path) and print words with indices. One Drive file can hold several videos: split by gaps/topic.
2. Decide per video: keep word ranges (drop retakes = keep the LAST clean take; drop slips), ASR fixes (disclose each to the user), hook text (3 short lines, from the user's own claim), emphasis words (`Number one`, punchline words), photo anchors (word index -> pool of images).
3. Photos: `video-toolkit/workflow/fetch_images.py OUTDIR WIKI "Page"...` (fandom MediaWiki API, stills >=1100 px, writes a numbered contact sheet). Look at the sheet, pick ids per anchor.
4. `mkconfigs.py` (copy and edit) writes one JSON per video; `run_all.sh DIR a.json b.json c.json` renders them in parallel (`render.py`: cut -> grade -> zoom -> hook -> cards -> captions -> voice audio -> size-capped encode).
5. QC: contact sheet of the final (hook frame, each card, captions off the mouth, nothing over the face). Fix, re-run only the changed config (delete its `*_cut.mp4` only if the keep ranges changed).
6. Send the MP4s (each <= 25 MB, ~-14 LUFS), say the ASR fixes, cuts made, image sources (credits in the reply and a CREDITS file, never on screen), anything not verified.

## Rules
- Never put the hook over the card: hook 0-3.2 s, cards after. Cards sit ABOVE the head (zoom is anchored at the top so the head moves down, away from the card).
- Preserve the user's words; flag every ASR guess (e.g. "Bo" -> "Po", "this exact track" -> "tactic", "drops around" unclear).
- Stills are copyrighted show/film images: tell the user, credit sources in the reply.
- Keep usage low: transcribe once, fetch images in parallel in the background, render all videos in parallel, only re-render what changed.

## Learned in session (keep)
- Voice loudness must be TWO-PASS loudnorm (measure, then `linear=true`); one-pass starts 12-20 dB too quiet so the first seconds are hard to hear.
- Add the Interstellar piano bed (`audio-library/music/interstellar_piano_user_clip.wav`, looped with 2 s crossfades, about -26 LUFS = 12 dB under the voice, mild sidechain duck) so the user can hear it. Still NO sfx.
- Zoom must be obviously visible: snap-in 1.05 -> 1.20 on sentence starts and emphasis words, alternating with pull-outs, never longer than ~2.6 s without a move.
- Hook = simple pop-in (scale .7 -> 1.03 -> 1, lines staggered 0.13 s), white, soft top scrim, 3.6 s.

- Breaths / room noise between words sound bad once the compressor lifts them: `render.py` ducks everything outside the word timings by -20 dB (smooth 70 ms ramps, gaps < 0.22 s left natural) BEFORE the compressor. Config `duck_db` to change.
- Hook lines must be short (<= ~17 chars) so the heavy font stays big; 3-4 lines, `hook_y` 70-130 so it never touches the head.

## Green-screen mode (AI-info videos)  [added]
Config adds `alpha` (RVM matte of the CUT clip), `gs_imgs` (pool), `gs_scale` .58, `gs_pattern` [GS s, normal s]. Steps: (1) `render.py CFG.json cutonly` -> `*_cut.mp4`; (2) `matte.py CUT.mp4 ALPHA.mkv` (RVM onnx from github release `rvm_mobilenetv3_fp32.onnx`, ~1.7 fps CPU: run it in the background while fetching images); (3) render. GS segments (REVISED, user: "1 image blanketing me") = whole room removed, person at FULL size with the normal zooms, over ONE big image that changes every ~2.8 s (blurred dark copy fills 9:16, sharp image large and high up); normal segments = real room + photo card. Hook = cream CAPS 78 px; captions white 58 px.
Info imagery: OWID charts `https://ourworldindata.org/grapher/<slug>.png?imWidth=1600&imHeight=900` (CC BY, credit "Our World in Data" in the reply) + Playwright (node) screenshots of public AI news pages (`shots.js`, `charts.js`). Check blank/cookie-wall shots on a contact sheet and drop them. Never invent stats; only show real charts/pages.

## Smooth cuts (user: "get rid of the cuts where I'm repeating my words")
- `render.py` now cuts dead air itself (adaptive silence detection, `cut_silence`, `sil_min` .45) on top of the word ranges.
- Whisper merges false starts into one stretched word (any word > 0.7 s is suspect: `to` 1.9 s, `people` 1.6 s). Always list words with duration > 0.7 s, re-transcribe that window with `condition_on_previous_text=False` + an `initial_prompt` of the suspected repeat, then fix with `drop_t` [[t0,t1],...] (exact cut) and `patch_words` [[i,j,[[w,s,e],...]]] (same-length re-timing so captions stay right).
- Cut a weak opener when asked ("Alright, listen up"): start `keep` at the first strong word. Hook text follows the user's own claim.
- Matte the CLIP once; when keep ranges change, remap the alpha with trim/concat (new segments are sub-ranges of the old ones) instead of re-matting (~10 min).

## Images must MATCH the words and NEVER repeat (user rule)
- Split the script into beats (anchor word idx). Each beat gets its own pool of REAL, on-topic images (data chart for the claim, the actual product/page being named, a reference article). `render.py` now builds one image timeline (new image every `img_per` 2.8 s for both the card and the full-frame blanket), takes the next UNUSED image from the current beat's pool, and falls back to another beat's unused image; it prints WARNING if it ever has to repeat. Source at least ~1 image per 2.8 s of video per beat.
- Bot-walled pages (Wikipedia via Playwright often shows an "Anubis" check, Product Hunt/TAAFT show a verification page) must be dropped after the contact sheet.
- "Go to the bit that matters": cut warm-up fluff (e.g. "and I'm talking mentally and physically", "and you're going to win this whole year") with a shorter `keep`; keep every claim and CTA.
