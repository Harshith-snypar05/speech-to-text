"""Benchmark-only launcher for the production relay.

Runs relays_phase7c/parakeet_relay.py UNCHANGED, but first replaces
ParakeetNativeEngine._transcribe_sync (in this process only) with a copy that
sets n_threads explicitly. The production source files are not modified.

Env:
  BENCH_RELAY_DIR   directory holding parakeet_relay.py   (default /srv/relays_phase7c)
  BENCH_N_THREADS   inference threads per parakeet_full() call (required, int)
"""
import ctypes
import os
import runpy
import sys

RELAY_DIR = os.environ.get("BENCH_RELAY_DIR", "/srv/relays_phase7c")
N_THREADS = int(os.environ["BENCH_N_THREADS"])
sys.path.insert(0, RELAY_DIR)
os.chdir(RELAY_DIR)

import engines.parakeet_native_engine as pne  # noqa: E402

_reported = [False]


def _transcribe_sync(self, samples):
    samples_ptr = samples.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
    full_params = self._lib.parakeet_full_default_params(pne._SAMPLING_GREEDY)
    if not _reported[0]:
        _reported[0] = True
        try:
            aff = len(os.sched_getaffinity(0))
        except Exception:
            aff = None
        print(f"BENCH_THREADS library_default_n_threads={full_params.n_threads} override={N_THREADS} "
              f"os_cpu_count={os.cpu_count()} affinity={aff} pid={os.getpid()}", file=sys.stderr, flush=True)
    full_params.n_threads = N_THREADS
    ret = self._lib.parakeet_full(self._ctx, full_params, samples_ptr, len(samples))
    if ret != 0:
        raise RuntimeError(f"parakeet_full returned {ret}")
    n = self._lib.parakeet_full_n_segments(self._ctx)
    parts = []
    for i in range(n):
        text = self._lib.parakeet_full_get_segment_text(self._ctx, i)
        if text:
            parts.append(text.decode("utf-8", errors="replace"))
    return pne.collapse_repetition(" ".join(parts).strip())


pne.ParakeetNativeEngine._transcribe_sync = _transcribe_sync
print(f"BENCH_RELAY patched _transcribe_sync n_threads={N_THREADS}", file=sys.stderr, flush=True)
runpy.run_path(os.path.join(RELAY_DIR, "parakeet_relay.py"), run_name="__main__")
