"""Build 4 multi-utterance real-speech stream wavs from the local Svarah corpus (Indian-accented English).
Each stream = 0.3 s lead silence + clipA + 1.0 s pause + clipB. Clips of 8-12 s, distinct L1 per clip, deterministic."""
import json, sys, wave
from pathlib import Path
import numpy as np
root = Path(sys.argv[1]); out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
clips = json.load(open(root/'manifest.json'))['clips']
cand = [c for c in clips if 8.0 <= c['meta']['duration_s'] <= 12.0 and c['meta']['est_snr_db'] >= 25]
cand.sort(key=lambda c: c['id'])
seen = set(); pick = []
for c in cand:
    l1 = c['tags']['l1']
    if l1 in seen: continue
    seen.add(l1); pick.append(c)
    if len(pick) == 8: break
assert len(pick) == 8, len(pick)
def load(c):
    w = wave.open(str(root/c['wav'])); assert w.getframerate()==16000 and w.getnchannels()==1 and w.getsampwidth()==2
    return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
sil = lambda s: np.zeros(int(16000*s), dtype=np.int16)
meta = []
for i in range(4):
    a, b = pick[2*i], pick[2*i+1]
    pcm = np.concatenate([sil(0.3), load(a), sil(1.0), load(b)])
    with wave.open(str(out/f'real_s{i}.wav'), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(pcm.tobytes())
    meta.append({'stream': f'real_s{i}', 'dur_s': round(len(pcm)/16000, 2), 'clips': [a['id'][:32], b['id'][:32]], 'l1': [a['tags']['l1'], b['tags']['l1']], 'gender': [a['tags']['gender'], b['tags']['gender']]})
print(json.dumps(meta, indent=1))
