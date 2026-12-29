"""One-off end-to-end probe for the 2026-12-07 authorized validation run. Not part of the permanent script set --
lives under run/ (git-ignored) and is deleted with the rest of this run's artifacts.

Registers a throwaway user against the ISOLATED local API (in-memory mongomock, gone when that process exits),
logs in, streams the repo's existing whisper.cpp/samples/jfk.wav (11s, 16kHz mono PCM16, already tracked test
audio -- nothing new captured or retained) through the isolated relay as a real speaker connection, and prints
every message the relay sends back (partial / final / refine) with timing. No raw audio is written anywhere.
"""
import json
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

API = "http://127.0.0.1:18790"
WS_URL_BASE = "ws://127.0.0.1:18772"
WAV = Path(__file__).resolve().parents[3] / "whisper.cpp" / "samples" / "jfk.wav"


def api_call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                  headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit(f"ABORT: {method} {path} -> HTTP {e.code}: {e.read().decode()}")


def main():
    email = f"validation{int(time.time())}@example.com"
    pw = "ValidationOnly123!"
    t0 = time.time()
    reg = api_call("POST", "/v1/auth/register", {"name": "Validation", "email": email, "password": pw})
    dev_token = reg.get("verification", {}).get("dev_token")
    if not dev_token:
        sys.exit(f"ABORT: no dev_token in register response (delivery={reg.get('verification', {}).get('delivery')}) -- "
                  f"cannot verify without real email, which this isolated run must never send")
    api_call("POST", "/v1/auth/verify-email", {"token": dev_token})
    login = api_call("POST", "/v1/auth/login", {"email": email, "password": pw})
    jwt = login["token"]
    print(f"[auth] throwaway local-validation user registered+verified+logged in in {time.time()-t0:.2f}s (in-memory DB only)")

    session_id = "val-" + "".join(__import__("secrets").choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(12))
    url = f"{WS_URL_BASE}/?role=speaker&session={session_id}&token={jwt}"

    w = wave.open(str(WAV), "rb")
    assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2, "expected 16kHz mono PCM16"
    pcm = w.readframes(w.getnframes())
    w.close()
    duration_s = len(pcm) / 2 / 16000
    print(f"[audio] {WAV.name}: {duration_s:.1f}s, {len(pcm)} bytes PCM16 (existing repo test asset, not newly captured)")

    import asyncio
    import websockets

    async def run():
        events = []
        t_start = time.monotonic()
        async with websockets.connect(url, max_size=None, ping_interval=None) as ws:
            async def rx():
                async for m in ws:
                    if isinstance(m, bytes):
                        continue
                    try:
                        d = json.loads(m)
                    except ValueError:
                        continue
                    events.append((time.monotonic() - t_start, d))
            rx_task = asyncio.ensure_future(rx())

            chunk_bytes = int(0.1 * 16000) * 2  # 100ms chunks, real-time pace
            for i in range(0, len(pcm), chunk_bytes):
                await ws.send(pcm[i:i + chunk_bytes])
                await asyncio.sleep(0.1)
            # trailing silence so VAD finalizes the last utterance (silence-hang default 0.6s)
            await ws.send(bytes(int(1.2 * 16000) * 2))
            await asyncio.sleep(3.0)  # drain time for finals + refine
            rx_task.cancel()
        return events, time.monotonic() - t_start

    try:
        events, wall_s = asyncio.run(run())
    except Exception as e:
        print(f"[ERROR] websocket session failed: {type(e).__name__}: {e}")
        raise

    print(f"\n[result] wall time for the session: {wall_s:.2f}s")
    partials = [e for e in events if isinstance(e[1], dict) and e[1].get("partial")]
    finals = [e for e in events if isinstance(e[1], dict) and "text" in e[1] and not e[1].get("partial")]
    refines = [e for e in events if isinstance(e[1], dict) and e[1].get("type") == "refine"]
    first_word_t = events[0][0] if events else None
    print(f"[result] first message at t={first_word_t:.2f}s (if None: no text was ever produced)" if first_word_t is not None else "[result] NO MESSAGES RECEIVED AT ALL")
    print(f"[result] partial count={len(partials)}  final count={len(finals)}  refine count={len(refines)}")
    for t, d in events:
        kind = "REFINE" if d.get("type") == "refine" else ("partial" if d.get("partial") else "final" if "text" in d else d.get("type", "other"))
        text = d.get("refined") or d.get("text") or str(d)
        print(f"  t={t:6.2f}s [{kind:7s}] {text}")

    if finals:
        print(f"\n[FINAL TRANSCRIPT] {' '.join(e[1]['text'] for e in finals)}")
    if refines:
        print(f"[REFINED, at least one] yes -- Canary refinement occurred")
    else:
        print(f"[REFINED] no refine message received -- refinement did not visibly occur in this run")


if __name__ == "__main__":
    main()
