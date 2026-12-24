#!/usr/bin/env python3
"""Person matte for a clip with RobustVideoMatting (ONNX, CPU). usage: matte.py CLIP.mp4 ALPHA.mkv [rvm.onnx]  -> 540x960 gray alpha (FFV1)."""
import sys, subprocess, numpy as np, cv2, onnxruntime as ort
W, H = 1080, 1920; clip, out = sys.argv[1], sys.argv[2]; model = sys.argv[3] if len(sys.argv) > 3 else '/tmp/claude-0/s/835141181652/scratchpad/gs/rvm.onnx'
so = ort.SessionOptions(); so.intra_op_num_threads = 4
sess = ort.InferenceSession(model, so, providers=['CPUExecutionProvider'])
dec = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', clip, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE, bufsize=W * H * 6)
enc = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', '540x960', '-r', '30', '-i', '-', '-c:v', 'ffv1', out], stdin=subprocess.PIPE)
st = [np.zeros((1, 1, 1, 1), np.float32) for _ in range(4)]; ratio = np.array([0.45], np.float32); n = 0
while True:
    b = dec.stdout.read(W * H * 3)
    if len(b) < W * H * 3: break
    x = cv2.resize(np.frombuffer(b, np.uint8).reshape(H, W, 3), (540, 960), interpolation=cv2.INTER_AREA).astype(np.float32).transpose(2, 0, 1)[None] / 255
    o = sess.run(None, {'src': x, 'r1i': st[0], 'r2i': st[1], 'r3i': st[2], 'r4i': st[3], 'downsample_ratio': ratio})
    st = list(o[2:6]); enc.stdin.write((np.clip(o[1][0, 0], 0, 1) * 255).astype(np.uint8).tobytes()); n += 1
    if n % 200 == 0: print(n, flush=True)
enc.stdin.close(); enc.wait(); print('done', n)
