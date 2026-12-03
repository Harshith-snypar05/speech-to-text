# Two-process Parakeet benchmark harness

Benchmark-only. Does not modify any production file. Results: `docs/performance/BENCHMARK_RESULTS_TWO_PROCESS.md`.

- `bench_relay.py`: launches `relays_phase7c/parakeet_relay.py` unchanged after monkeypatching `ParakeetNativeEngine._transcribe_sync` in-process to set `n_threads` from `BENCH_N_THREADS`.
- `orchestrate.py`: starts relay layouts (A 1x4, B 2x2, A-rep, C 2x4), replays audio through the real `UtteranceBuffer` for ground-truth flush times, sends paced 0.1 s chunks, matches finals to a solo reference, samples cgroup/proc per second, prints `ROUND`/`SUMMARY`/`RELAYLOG`/`DONE` lines. Stops itself at an internal 2880 s cap.
- `build_real_audio.py`: builds 4 multi-utterance WAVs from a local Svarah manifest (the corpus is not in the repo).

Run as a Fargate task (4 vCPU / 8 GB) with the relay image, the model at `/srv/whisper.cpp/models`, the scripts and WAVs at `/vol/bench2/`, `jfk.wav` alongside. Known gap: the scheduler JSONL (`STT_SCHED_LOG_FILE`) came back empty in the run; see section 7 of the results doc.
