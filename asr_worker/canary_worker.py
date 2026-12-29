"""Canary-Qwen-2.5B second-pass worker (runs in asr_venv, torch cu128 + NeMo). Staging.

It is NOT a live engine: Canary is an offline speech-augmented LLM. The relay keeps Parakeet TDT as the live engine and
replays each finalized utterance here (core/refiner.py); an accepted result replaces the line in place.

Same wire protocol as stream_worker.py, so StreamingWorkerEngine("canary") and the Refiner work unchanged, plus one
additive field:
  in : text {"type":"start","model":"canary"[,"original_text":<str>]} | binary PCM16 mono 16 kHz | text {"type":"flush"}
  out: {"type":"ready"} | {"type":"final","text":...} | {"type":"error","detail":...}
Audio is collected until `flush`, transcribed once, and answered with one `final`.

2026-12-09 (docs/validation/CANARY_REFINEMENT_DESIGN.md): "original_text" is Parakeet's live final for this same
utterance, sent by core/refiner.py. Previously the prompt was a bare "Transcribe the following" with no original
text at all -- Canary was independently re-transcribing from scratch, never asked to preserve words, entities or
punctuation, which a pilot measured as a real punctuation-quality regression. When original_text is present the
prompt below turns this into an actual correction task instead. If it's ever absent (defensively handled, not
expected on the current call path) the worker falls back to the old blind-transcription prompt.

2026-12-09 prompt redesign (second pass, after a same-day pilot rerun found the first correction-task prompt --
a long natural-language instruction -- got echoed back as "transcribed" text in 52/72 completions, e.g.
"...Listen and produce a corrected version, fix only misrecognitions, keep every word that is correct..."
appearing verbatim-ish in the output). That prompt is now `_REFINE_PROMPT_V1_LEAKY` (kept, unused, for reference
and for leakage-detector test fixtures -- see core/refine_leakage.py). `_REFINE_PROMPT` is the replacement: much
shorter, fewer natural-language instruction words for the model to pattern-complete back into its answer, and an
explicit "nothing else" output-only directive at the end rather than buried mid-sentence.

Interface constraint (confirmed by reading nemo.collections.common.prompts.qwen.QwenPromptFormatter and by a
direct runtime check, 2026-12-09 -- QwenPromptFormatter.get_roles() == ['user', 'assistant']; calling
get_template('system') raises KeyError): this model's configured prompt_format is "qwen", not "qwen3" -- only
Qwen3PromptFormatter defines a "system" role. A system/user instruction split is not available for this model;
any redesign has to work within "user" (and "assistant") turns only. `generate()`'s underlying encode_dialog
loop does not restrict repeated roles, so multiple "user" turns are structurally valid (see
_build_prompt_two_turn below) -- built for comparison, not wired into _build_prompt/_transcribe_array by default,
since whether splitting the instruction across two user turns actually reduces echoing versus one concise turn
is unproven without running the model, which this investigation was not authorized to do.

Run:  asr_venv\\Scripts\\python.exe asr_worker\\canary_worker.py --port 8781
"""
import argparse
import asyncio
import json
import logging
import os
import re
import tempfile
import threading
import time

import numpy as np
import soundfile as sf
import torch
import websockets

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("canary_worker")

MODEL_NAME = "nvidia/canary-qwen-2.5b"
KEY = "canary"
SR = 16000
MAX_CLIP_S = 35.0          # the model was trained on clips up to 40 s; longer audio is cut into pieces
# 2026-12-09: measured against the pilot's own transcripts (scripts/validation/, 95 utterances, ref + Parakeet
# hyp) before touching this -- longest observed utterance was 48 words; cross-checked against the dataset's
# documented max clip duration (29.87s) at a generous ~150 words/minute speech rate puts a reasonable ceiling
# around 190-240 tokens. 256 was already comfortably inside that range, not the wasteful guess it looked like --
# left unchanged rather than lowered for its own sake (see docs/validation/CANARY_REFINEMENT_DESIGN.md section 5).
MAX_NEW_TOKENS = 256
GPU_LOCK = threading.Lock()

# Kept only as the leakage-prone reference case for tests (relays_phase7c/tests/test_refine_leakage.py) and for
# this file's own docstring -- not used by _build_prompt. See the 2026-12-09 prompt redesign note above.
_REFINE_PROMPT_V1_LEAKY = (
    "Here is a rough transcript of the following audio: '{original}'. Listen and produce a corrected version: "
    "fix only clear misrecognitions, keep every word that is already correct, preserve names, acronyms and "
    "technical terms exactly as spoken, and add standard punctuation and sentence boundaries. Do not add "
    "information that isn't in the audio. {tag}"
)

# Single user turn, current default. Short and front-loads the output-only directive rather than burying it
# mid-sentence, on the hypothesis (unverified without running the model) that fewer instruction-shaped words
# gives the model less to pattern-complete back into its answer.
_REFINE_PROMPT = 'Fix errors in: "{original}". Keep correct words, names, numbers. Add punctuation. {tag}'

# Two-turn variant, built for comparison per the 2026-12-09 investigation but NOT wired into _build_prompt by
# default -- structurally valid (both turns use the "user" role, confirmed supported), but whether splitting
# the instruction this way reduces echoing is unproven without a real generation run. Available for a future
# authorized A/B test against _REFINE_PROMPT.
def build_prompt_two_turn(original_text: str, tag: str) -> list[dict]:
    return [
        {"role": "user", "content": f'Rough transcript: "{original_text}". Correct recognition errors only; '
                                     f"keep already-correct words, names and numbers; add punctuation."},
        {"role": "user", "content": f"Audio: {tag}. Output only the corrected transcript, nothing else."},
    ]


_BLIND_PROMPT = "Transcribe the following: {tag}"
# Canary writes disfluencies the live engine leaves out; they only add noise to a transcript.
_FILLER = re.compile(r"\b(?:uh+|um+|uhm+|erm+|hmm+|mm+)\b[,.]?\s*", re.IGNORECASE)

_model = None

# CUDA by default; Apple Silicon (no NVIDIA GPU) uses Metal via MPS instead. bf16 is what the CUDA path already
# used; MPS's bf16 op coverage is still incomplete in places NeMo's SALM touches, so MPS gets float16 instead
# (CPU gets float32 since it has no fp16 speed benefit and worse numerical behavior for this model).
if torch.cuda.is_available():
    DEVICE, DTYPE = "cuda", torch.bfloat16
elif torch.backends.mps.is_available():
    DEVICE, DTYPE = "mps", torch.float16
else:
    DEVICE, DTYPE = "cpu", torch.float32


def _memory_gb() -> float:
    if DEVICE == "cuda":
        return torch.cuda.memory_allocated() / 1e9
    if DEVICE == "mps":
        return torch.mps.current_allocated_memory() / 1e9
    return 0.0


def load():
    global _model
    if _model is None:
        from nemo.collections.speechlm2.models import SALM
        t = time.time()
        _model = SALM.from_pretrained(MODEL_NAME).eval().to(DTYPE).to(DEVICE)
        log.info("loaded %s in %.0fs on %s, mem %.1f GB", MODEL_NAME, time.time() - t, DEVICE, _memory_gb())
        _transcribe_array(np.zeros(SR, dtype=np.float32))  # warm-up
    return _model


def clean(text: str) -> str:
    text = _FILLER.sub("", text or "")
    return re.sub(r"\s+", " ", text).strip()


def _build_prompt(m, original_text: str) -> str:
    tag = m.audio_locator_tag
    if original_text:
        return _REFINE_PROMPT.format(original=original_text, tag=tag)
    return _BLIND_PROMPT.format(tag=tag)  # defensive fallback; not expected on the current call path


def _transcribe_array(audio: np.ndarray, original_text: str = "") -> str:
    fd, path = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        sf.write(path, audio, SR, subtype="PCM_16")
        m = _model
        with GPU_LOCK, torch.inference_mode():
            ids = m.generate(
                prompts=[[{"role": "user", "content": _build_prompt(m, original_text), "audio": [path]}]],
                max_new_tokens=MAX_NEW_TOKENS)
        return m.tokenizer.ids_to_text(ids[0].cpu())
    finally:
        os.remove(path)


def transcribe(pcm: bytes, original_text: str = "") -> str:
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if len(audio) < SR * 0.3:
        return ""
    step = int(MAX_CLIP_S * SR)
    # original_text is only meaningful for the first piece of a multi-piece clip -- a >35s utterance split into
    # several model calls would otherwise repeat the same "rough transcript" prompt against unrelated audio for
    # every later piece. Pieces beyond the first fall back to the blind-transcription prompt rather than guess.
    parts = [clean(_transcribe_array(audio[i:i + step], original_text if i == 0 else ""))
             for i in range(0, len(audio), step)]
    return " ".join(p for p in parts if p)


async def handle(ws):
    loop = asyncio.get_running_loop()
    buf = bytearray()
    started = False
    original_text = ""
    try:
        async for msg in ws:
            if isinstance(msg, str):
                m = json.loads(msg)
                if m.get("type") == "start":
                    if m.get("model") != KEY:
                        await ws.send(json.dumps({"type": "error", "detail": f"this worker serves only '{KEY}'"}))
                        await ws.close()
                        return
                    original_text = (m.get("original_text") or "").strip()
                    await loop.run_in_executor(None, load)
                    started = True
                    await ws.send(json.dumps({"type": "ready"}))
                elif m.get("type") == "flush" and started:
                    pcm, buf = bytes(buf), bytearray()
                    t = time.time()
                    text = await loop.run_in_executor(None, transcribe, pcm, original_text)
                    log.info("%.1fs audio -> %.2fs: %s", len(pcm) / (SR * 2), time.time() - t, text)
                    await ws.send(json.dumps({"type": "final", "text": text}))
            elif started:
                buf.extend(msg)
    except websockets.exceptions.ConnectionClosed:
        pass
    except Exception as e:
        log.exception("canary stream error")
        try:
            await ws.send(json.dumps({"type": "error", "detail": str(e)}))
        except Exception:
            pass


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8781)
    ap.add_argument("--no-preload", action="store_true", help="load the model on the first stream instead of at start")
    a = ap.parse_args()
    if not a.no_preload:
        load()
    # loopback only, no keepalive pings (a decode can keep this loop busy past the ping timeout)
    async with websockets.serve(handle, "127.0.0.1", a.port, max_size=None, ping_interval=None):
        log.info("Canary worker listening on ws://127.0.0.1:%d", a.port)
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
