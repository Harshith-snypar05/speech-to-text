#!/usr/bin/env python3
"""Two-process vs one-process Parakeet relay benchmark (benchmark-only; relay source untouched).

Runs inside ONE Fargate task. Launches relay process(es) via bench_relay.py, drives real-time speaker
streams over the real WebSocket protocol, and reports corrected latency metrics as JSON log lines.

Corrected metrics (see docs/performance/LATENCY_GAP_ANALYSIS.md):
  * Utterance boundaries come from replaying each stream through the relay's OWN UtteranceBuffer (same
    constants), not from RMS guesses. Flush time = send time of the chunk that triggers the flush.
  * final_latency  = final arrival - flush-trigger chunk send time   (cannot be negative by construction)
  * first_word     = first non-empty message of the utterance - first audible chunk start (capture model)
  * wall           = last final arrival - stream t0, compared with the sent duration (audio + tail)
  * missing final  = expected (reference from a solo run) not matched by order-preserving fuzzy text match
Every line starts with a tag (INFO/ROUND/LAYOUT/SUMMARY/...) followed by compact JSON.
"""
import argparse
import asyncio
import difflib
import json
import os
import re
import signal
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import websockets

SR = 16000
CH_S = 0.1
CH = int(SR * CH_S)
TAIL_S = 1.5
DRAIN_S = 12.0          # > FINAL_FLUSH_TIMEOUT_SECONDS (10 s) so a dropped final is declared only after relay gave up
T0 = time.time()
TMP = os.environ.get("BENCH_TMP", "/tmp")
os.makedirs(TMP, exist_ok=True)
CLK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def log(tag, **kw):
    print(tag + " " + json.dumps(kw, separators=(",", ":"), default=float), flush=True)


def pct(v, q):
    return float(np.percentile(v, q)) if len(v) else None


def dist(v):
    return {"n": len(v), "p50": pct(v, 50), "p95": pct(v, 95), "max": (float(max(v)) if len(v) else None),
            "mean": (float(np.mean(v)) if len(v) else None)}


# ------------------------------------------------------------------ audio + VAD replay
def load_wav(path):
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == SR and w.getnchannels() == 1 and w.getsampwidth() == 2, (path, w.getparams())
        pcm = w.readframes(w.getnframes())
    pad = (-len(pcm) // 2) % CH
    pcm += bytes(pad * 2)
    return pcm + bytes(int(TAIL_S * SR) * 2)


def simulate(pcm, relay_dir):
    """Replay the stream through the relay's real UtteranceBuffer, one 0.1 s chunk at a time."""
    if relay_dir not in sys.path:
        sys.path.insert(0, relay_dir)
    from core.audio_processor import UtteranceBuffer
    from core import config as C
    buf = UtteranceBuffer(C.SAMPLE_RATE, C.BYTES_PER_SAMPLE, C.SILENCE_RMS_THRESHOLD, C.SILENCE_HANG_SECONDS,
                          C.MIN_UTTERANCE_SECONDS, C.MAX_UTTERANCE_SECONDS,
                          adaptive_noise_floor=C.ADAPTIVE_NOISE_FLOOR, noise_floor_multiplier=C.NOISE_FLOOR_MULTIPLIER)
    thr = C.SILENCE_RMS_THRESHOLD
    utts, seq = [], 0
    first_sp = last_sp = None
    n_chunks = len(pcm) // (CH * 2)
    for j in range(n_chunks):
        chunk = pcm[j * CH * 2:(j + 1) * CH * 2]
        x = np.frombuffer(chunk, dtype=np.int16).astype(np.float32) / 32768.0
        if float(np.sqrt(np.mean(x * x))) >= thr:
            if first_sp is None:
                first_sp = j
            last_sp = j
        if buf.add_chunk(chunk):
            seq += 1
            pending = buf.has_pending_utterance()
            reason = "silence_hang" if (buf.silence_s >= buf.silence_hang_seconds and buf.speech_s >= buf.min_utterance_seconds) else "forced_cap"
            utts.append({"seq": seq, "flush_idx": j, "pending": bool(pending), "reason": reason,
                         "s_t": (first_sp * CH_S if first_sp is not None else None),
                         "e_t": ((last_sp + 1) * CH_S if last_sp is not None else None),
                         "buf_s": round(len(buf.buffer) / (SR * 2), 2)})
            buf.take()
            first_sp = last_sp = None
    return utts, n_chunks * CH_S


# ------------------------------------------------------------------ system sampler
def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except Exception:
        return None


def cg_stat():
    d = {}
    t = _read("/sys/fs/cgroup/cpu.stat")
    if t:
        for ln in t.splitlines():
            k, _, v = ln.partition(" ")
            d[k] = int(v)
        return {"usage_us": d.get("usage_usec"), "nr_throttled": d.get("nr_throttled", 0),
                "throttled_us": d.get("throttled_usec", 0), "nr_periods": d.get("nr_periods", 0)}
    u = _read("/sys/fs/cgroup/cpuacct/cpuacct.usage")
    t = _read("/sys/fs/cgroup/cpu/cpu.stat")
    if u:
        r = {"usage_us": int(u) // 1000, "nr_throttled": 0, "throttled_us": 0, "nr_periods": 0}
        if t:
            for ln in t.splitlines():
                k, _, v = ln.partition(" ")
                if k == "nr_throttled":
                    r["nr_throttled"] = int(v)
                if k == "throttled_time":
                    r["throttled_us"] = int(v) // 1000
                if k == "nr_periods":
                    r["nr_periods"] = int(v)
        return r
    return None


def proc_cpu_ticks(pid):
    t = _read(f"/proc/{pid}/stat")
    if not t:
        return None
    f = t[t.rindex(")") + 2:].split()
    return int(f[11]) + int(f[12])       # utime + stime


def proc_mem(pid):
    out = {}
    t = _read(f"/proc/{pid}/status") or ""
    m = re.search(r"VmRSS:\s+(\d+) kB", t)
    out["rss_mb"] = int(m.group(1)) / 1024 if m else None
    m = re.search(r"Threads:\s+(\d+)", t)
    out["threads"] = int(m.group(1)) if m else None
    s = _read(f"/proc/{pid}/smaps_rollup") or ""
    m = re.search(r"Pss:\s+(\d+) kB", s)
    out["pss_mb"] = int(m.group(1)) / 1024 if m else None
    return out


class Sampler:
    def __init__(self):
        self.samples = []
        self.pids = {}            # label -> pid
        self._task = None
        self._prev = None

    def start(self):
        self._task = asyncio.create_task(self._run())

    async def stop(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _run(self):
        loop = asyncio.get_running_loop()
        prev_t = loop.time()
        prev_cg = cg_stat()
        prev_ticks = {}
        prev_self = proc_cpu_ticks(os.getpid())
        while True:
            await asyncio.sleep(1.0)
            try:
                prev_t, prev_cg, prev_self = await self._tick(loop, prev_t, prev_cg, prev_ticks, prev_self)
            except Exception as e:  # noqa
                if not getattr(self, "_warned", False):
                    self._warned = True
                    log("WARN", msg="sampler error", err=repr(e))

    async def _tick(self, loop, prev_t, prev_cg, prev_ticks, prev_self):
        if True:
            now = loop.time()
            dt = now - prev_t
            s = {"t": time.time(), "dt": dt}
            cg = cg_stat()
            if cg and prev_cg and cg["usage_us"] is not None and prev_cg["usage_us"] is not None:
                s["cg_cpus"] = (cg["usage_us"] - prev_cg["usage_us"]) / 1e6 / dt
                s["thr_n"] = cg["nr_throttled"] - prev_cg["nr_throttled"]
                s["thr_us"] = cg["throttled_us"] - prev_cg["throttled_us"]
            prev_cg = cg
            la = (_read("/proc/loadavg") or "").split()
            if len(la) >= 4:
                s["runq"] = int(la[3].split("/")[0])
            tk = proc_cpu_ticks(os.getpid())
            if tk is not None and prev_self is not None:
                s["gen_cpus"] = (tk - prev_self) / CLK / dt
            prev_self = tk
            per = {}
            for label, pid in list(self.pids.items()):
                tk = proc_cpu_ticks(pid)
                if tk is None:
                    continue
                p = prev_ticks.get(pid)
                rec = proc_mem(pid)
                if p is not None:
                    rec["cpus"] = (tk - p) / CLK / dt
                prev_ticks[pid] = tk
                per[label] = rec
            s["procs"] = per
            self.samples.append(s)
            prev_t = now
            return prev_t, prev_cg, prev_self

    def window(self, t_start, t_end):
        w = [s for s in self.samples if t_start <= s["t"] <= t_end]
        if not w:
            return {}

        def col(name):
            return [s[name] for s in w if s.get(name) is not None]
        pc = {}
        for s in w:
            for label, r in s["procs"].items():
                d = pc.setdefault(label, {"cpus": [], "rss_mb": [], "pss_mb": [], "threads": []})
                for k in d:
                    if r.get(k) is not None:
                        d[k].append(r[k])
        out = {"n": len(w), "cg_cpus_mean": float(np.mean(col("cg_cpus"))) if col("cg_cpus") else None,
               "cg_cpus_max": float(np.max(col("cg_cpus"))) if col("cg_cpus") else None,
               "gen_cpus_mean": float(np.mean(col("gen_cpus"))) if col("gen_cpus") else None,
               "runq_max": max(col("runq")) if col("runq") else None,
               "throttled_periods": int(sum(col("thr_n"))) if col("thr_n") else None,
               "throttled_ms": round(sum(col("thr_us")) / 1000) if col("thr_us") else None,
               "procs": {l: {"cpus_mean": (float(np.mean(d["cpus"])) if d["cpus"] else None),
                             "rss_mb_max": (round(max(d["rss_mb"])) if d["rss_mb"] else None),
                             "pss_mb_max": (round(max(d["pss_mb"])) if d["pss_mb"] else None),
                             "threads_max": (max(d["threads"]) if d["threads"] else None)} for l, d in pc.items()}}
        return out


# ------------------------------------------------------------------ streaming client
async def run_stream(url, chunks, t0):
    loop = asyncio.get_running_loop()
    res = {"events": [], "send_t": [None] * len(chunks), "late": [], "close_code": None, "error": None}
    try:
        ws = await websockets.connect(url, max_size=None, ping_interval=None, open_timeout=15)
    except Exception as e:  # noqa
        res["error"] = "connect:" + repr(e)
        return res
    res["ws"] = ws
    return res


async def pump(res, chunks, t0, expected_finals):
    loop = asyncio.get_running_loop()
    ws = res.pop("ws", None)
    if ws is None:
        return res

    async def rx():
        try:
            async for m in ws:
                if isinstance(m, bytes):
                    continue
                try:
                    d = json.loads(m)
                except ValueError:
                    continue
                if "text" in d:
                    res["events"].append((loop.time(), bool(d.get("partial")), d["text"]))
        except websockets.exceptions.ConnectionClosed as e:
            res["close_code"] = e.rcvd.code if e.rcvd else None
        except Exception as e:  # noqa
            res["error"] = "rx:" + repr(e)

    rx_task = asyncio.create_task(rx())
    try:
        for j, c in enumerate(chunks):
            sched = t0 + (j + 1) * CH_S
            w = sched - loop.time()
            if w > 0:
                await asyncio.sleep(w)
            await ws.send(c)
            now = loop.time()
            res["send_t"][j] = now
            res["late"].append(now - sched)
        res["send_done"] = loop.time()
        deadline = loop.time() + DRAIN_S
        while loop.time() < deadline:
            if sum(1 for e in res["events"] if not e[1] and e[2]) >= expected_finals or rx_task.done():
                break
            await asyncio.sleep(0.05)
    except Exception as e:  # noqa
        res["error"] = "tx:" + repr(e)
    finally:
        try:
            await ws.close()
        except Exception:
            pass
        rx_task.cancel()
    return res


def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower()).split()


def sim_ratio(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def analyse(res, utts, ref, t0):
    """utts: all sim boundaries for this stream; ref: {seq: text} for flushes that produced a final in the solo run."""
    expected = [u for u in utts if u["pending"] and u["seq"] in ref]
    finals = [(i, e) for i, e in enumerate(res["events"]) if not e[1] and e[2]]
    partials = [(i, e) for i, e in enumerate(res["events"]) if e[1] and e[2]]
    matched = {}      # expected index -> (event index, event)
    extra = 0
    p = 0
    for i, e in finals:
        best = None
        for q in range(p, min(p + 4, len(expected))):
            r = sim_ratio(expected[q]["seq"] in ref and ref[expected[q]["seq"]] or "", e[2])
            if r >= 0.5 and (best is None or r > best[1]):
                best = (q, r)
                if r >= 0.99:
                    break
        if best is None:
            extra += 1
        else:
            matched[best[0]] = (i, e, best[1])
            p = best[0] + 1
    missing = [expected[q]["seq"] for q in range(len(expected)) if q not in matched]
    fw, fl, fse, neg, ident = [], [], [], 0, 0
    prev_final_idx = -1
    for q in range(len(expected)):
        if q not in matched:
            continue
        u = expected[q]
        fidx, fe, r = matched[q]
        ident += int(r >= 0.999)
        s_abs = t0 + u["s_t"]
        flush_send = res["send_t"][u["flush_idx"]]
        lat_final = fe[0] - flush_send
        fl.append(lat_final)
        fse.append(fe[0] - (t0 + u["e_t"]))
        first = fe[0]
        for pi, pe in partials:
            if prev_final_idx < pi < fidx and pe[0] >= s_abs:
                first = min(first, pe[0])
                break
        w = first - s_abs
        fw.append(w)
        if w < 0 or lat_final < 0:
            neg += 1
        prev_final_idx = fidx
    last_final = max([e[0] for _, e in finals], default=None)
    return {"expected": len(expected), "matched": len(matched), "missing": len(missing), "missing_seq": missing,
            "extra": extra, "identical": ident, "first_word": fw, "final_lat": fl, "final_from_speech_end": fse,
            "negative": neg, "last_final_rel": (last_final - t0 if last_final else None),
            "late_p99": pct(res["late"], 99) if res["late"] else None, "late_max": max(res["late"]) if res["late"] else None,
            "close_code": res.get("close_code"), "error": res.get("error"), "n_partials": len(partials), "n_finals": len(finals)}


# ------------------------------------------------------------------ relay process management
class Relays:
    def __init__(self, args, layout, sampler):
        self.args, self.layout, self.sampler = args, layout, sampler
        self.procs, self.ports, self.diag, self.sched = [], [], [], []

    async def start(self):
        name, n_proc, n_thr = self.layout
        for i in range(n_proc):
            port = 8772 + i
            self.ports.append(port)
            d = f"{TMP}/diag_{name}_{i}.jsonl"
            s = f"{TMP}/sched_{name}_{i}.jsonl"
            self.diag.append(d)
            self.sched.append(s)
            env = dict(os.environ, STT_LISTEN_PORT=str(port), RELAY_HOST="127.0.0.1", STT_FLUSH_DIAG_FILE=d,
                       STT_SCHED_LOG_FILE=s, BENCH_N_THREADS=str(n_thr), BENCH_RELAY_DIR=self.args.relay_dir,
                       PYTHONUNBUFFERED="1")
            for k in ("SCRIPTLIV_API_URL", "SCRIPTLIV_RELAY_SECRET"):
                env.pop(k, None)
            logf = open(f"{TMP}/relay_{name}_{i}.log", "wb")
            p = subprocess.Popen(self.args.relay_cmd.split() + [], env=env, stdout=logf, stderr=subprocess.STDOUT)
            self.procs.append((p, logf))
            self.sampler.pids[f"{name}.p{i}"] = p.pid
        t_start = time.time()
        for i, port in enumerate(self.ports):
            ok = False
            for _ in range(240):
                if self.procs[i][0].poll() is not None:
                    break
                try:
                    ws = await websockets.connect(f"ws://127.0.0.1:{port}/", open_timeout=2, ping_interval=None)
                    await ws.close()
                    ok = True
                    break
                except Exception:
                    await asyncio.sleep(0.5)
            if not ok:
                self.dump_logs()
                raise RuntimeError(f"relay {i} did not come up")
        log("LAYOUT", event="up", layout=self.layout[0], procs=len(self.ports), threads=self.layout[2],
            startup_s=round(time.time() - t_start, 1))

    def dump_logs(self, tail=25):
        for i, (p, lf) in enumerate(self.procs):
            try:
                lf.flush()
                txt = Path(lf.name).read_text(errors="replace").splitlines()
            except Exception:
                txt = []
            bench = [ln for ln in txt if "BENCH" in ln][:4]
            keep = [ln for ln in txt if "BENCH" not in ln and ("rror" in ln or "WARN" in ln or "xpired" in ln)]
            log("RELAYLOG", layout=self.layout[0], proc=i, rc=p.poll(), lines=len(txt), n_err=len(keep), bench=bench, kept=keep[-tail:])

    def alive(self):
        return all(p.poll() is None for p, _ in self.procs)

    def sched_summary(self):
        for i, path in enumerate(self.sched):
            recs = []
            try:
                for ln in Path(path).read_text().splitlines():
                    try:
                        recs.append(json.loads(ln))
                    except ValueError:
                        pass
            except FileNotFoundError:
                pass
            out = {}
            for kind in ("final", "partial"):
                rr = [r for r in recs if r.get("kind") == kind]
                done = [r for r in rr if r.get("infer_s") is not None]
                qw = [r["queue_wait_s"] for r in done if r.get("queue_wait_s") is not None]
                inf = [r["infer_s"] for r in done]
                rtf = [r["infer_s"] / (r["n_samples"] / SR) for r in done if r.get("n_samples")]
                states = {}
                for r in rr:
                    states[r.get("state")] = states.get(r.get("state"), 0) + 1
                out[kind] = {"jobs": len(rr), "states": states, "queue_wait": dist(qw), "infer_s": dist(inf), "rtf": dist(rtf),
                             "busy_s": round(sum(inf), 1)}
            log("SCHED", layout=self.layout[0], proc=i, **out)

    async def stop(self):
        self.sched_summary()
        self.dump_logs()
        for label in [k for k in self.sampler.pids if k.startswith(self.layout[0] + ".")]:
            self.sampler.pids.pop(label, None)
        for p, lf in self.procs:
            if p.poll() is None:
                p.send_signal(signal.SIGTERM)
        t = time.time()
        while time.time() - t < 8 and any(p.poll() is None for p, _ in self.procs):
            await asyncio.sleep(0.2)
        for p, lf in self.procs:
            if p.poll() is None:
                p.kill()
            lf.close()


def read_diag(path, since):
    out = []
    try:
        for ln in Path(path).read_text().splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("kind") == "flush" and r.get("ts_wall", 0) >= since:
                out.append(r)
    except FileNotFoundError:
        pass
    return out


# ------------------------------------------------------------------ rounds
async def run_round(ports, streams, assigns, refs, sampler, diag_paths, ref_mode=False, ref_seqs=None):
    """assigns: list of stream names (one per concurrent speaker). Returns per-stream analyses + round stats."""
    loop = asyncio.get_running_loop()
    sess = []
    for j, name in enumerate(assigns):
        port = ports[j % len(ports)]
        sess.append(await run_stream(f"ws://127.0.0.1:{port}/", streams[name]["chunks"], 0))
    t0 = loop.time() + 0.5
    wall0 = time.time() + 0.5
    exp_counts = []
    for j, name in enumerate(assigns):
        if ref_mode:
            exp_counts.append(10 ** 6)     # unknown in ref mode; rely on drain
        else:
            exp_counts.append(sum(1 for u in streams[name]["utts"] if u["pending"] and u["seq"] in refs[name]))
    tasks = [asyncio.create_task(pump(s, streams[name]["chunks"], t0, exp_counts[j] if not ref_mode else 10 ** 6))
             for j, (s, name) in enumerate(zip(sess, assigns))]
    if ref_mode:
        # solo reference: stop waiting early once the stream has been sent and no message for 2.5 s
        pass
    await asyncio.gather(*tasks)
    wall1 = time.time()
    return sess, t0, wall0, wall1


async def run_ref(ports, name, st, sampler, diag_paths):
    """Solo reference run of one stream on process 0. Returns {seq: text} for flushes that produced a final."""
    loop = asyncio.get_running_loop()
    since = time.time()
    res = await run_stream(f"ws://127.0.0.1:{ports[0]}/", st["chunks"], 0)
    t0 = loop.time() + 0.3
    # in ref mode wait until sent + 4 s of silence from the relay
    exp = sum(1 for u in st["utts"] if u["pending"])
    await pump(res, st["chunks"], t0, exp)       # exits early when `exp` finals have arrived, else after DRAIN_S
    await asyncio.sleep(0.3)
    recs = sorted(read_diag(diag_paths[0], since), key=lambda r: r["seq"])
    sent = [r for r in recs if r.get("outcome") == "final_sent"]
    finals = [e for e in res["events"] if not e[1] and e[2]]
    ref = {}
    if len(sent) == len(finals):
        for r, e in zip(sent, finals):
            ref[r["seq"]] = e[2]
    outcomes = {}
    for r in recs:
        outcomes[r.get("outcome")] = outcomes.get(r.get("outcome"), 0) + 1
    ok = (len(recs) == len(st["utts"])) and len(sent) == len(finals)
    log("REF", stream=name, sim_boundaries=len(st["utts"]), sim_pending=exp, relay_flushes=len(recs), relay_outcomes=outcomes,
        finals_received=len(finals), consistent=ok, texts={str(k): v for k, v in ref.items()})
    return ref, ok


def build_streams(args):
    streams = {}
    names = ["jfk", "real_s0", "real_s1", "real_s2", "real_s3"]
    for n in names:
        path = Path(args.data_dir) / (n + ".wav")
        pcm = load_wav(path)
        utts, dur = simulate(pcm, args.relay_dir)
        chunks = [pcm[j * CH * 2:(j + 1) * CH * 2] for j in range(len(pcm) // (CH * 2))]
        streams[n] = {"chunks": chunks, "utts": utts, "dur": dur}
        log("STREAM", name=n, sent_s=round(dur, 2), boundaries=len(utts), pending=sum(1 for u in utts if u["pending"]),
            reasons={r: sum(1 for u in utts if u["reason"] == r) for r in ("silence_hang", "forced_cap")})
    return streams


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="/vol/bench2")
    ap.add_argument("--relay-dir", default="/srv/relays_phase7c")
    ap.add_argument("--relay-cmd", default="python /vol/bench2/bench_relay.py")
    ap.add_argument("--layouts", default="A1x4:1:4,B2x2:2:2,A1x4rep:1:4,C2x4:2:4")
    ap.add_argument("--levels", default="1,2,3,4")
    ap.add_argument("--rounds-jfk", type=int, default=3)
    ap.add_argument("--rounds-real", type=int, default=2)
    ap.add_argument("--max-s", type=float, default=2880)     # 48 min: stop launching new work
    args = ap.parse_args()

    log("INFO", python=sys.version.split()[0], cpu_count=os.cpu_count(),
        affinity=len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
        cpu_max=(_read("/sys/fs/cgroup/cpu.max") or "").strip(),
        mem_total_mb=round(int(re.search(r"MemTotal:\s+(\d+)", _read("/proc/meminfo") or "MemTotal: 0").group(1)) / 1024),
        cpu_model=(re.search(r"model name\s*:\s*(.*)", _read("/proc/cpuinfo") or "") or [None, None])[1],
        layouts=args.layouts, levels=args.levels, rounds_jfk=args.rounds_jfk, rounds_real=args.rounds_real,
        max_s=args.max_s)
    streams = build_streams(args)
    layouts = [(n, int(p), int(t)) for n, p, t in (x.split(":") for x in args.layouts.split(","))]
    levels = [int(x) for x in args.levels.split(",")]
    sampler = Sampler()
    sampler.start()
    refs = {}
    all_rounds = []
    stopped_reason = None
    for layout in layouts:
        if time.time() - T0 > args.max_s:
            stopped_reason = f"time limit before layout {layout[0]}"
            break
        name, n_proc, n_thr = layout
        rl = Relays(args, layout, sampler)
        try:
            await rl.start()
        except Exception as e:
            log("ERROR", where="relay start", layout=name, err=repr(e))
            stopped_reason = "relay start failure"
            break
        # reference runs (once, on the first layout) double as warm-up for process 0
        if not refs:
            for n in streams:
                ref, ok = await run_ref(rl.ports, n, streams[n], sampler, rl.diag)
                refs[n] = ref
                if not ok:
                    log("WARN", msg="reference run inconsistent", stream=n)
        else:
            for i, port in enumerate(rl.ports):       # warm each process (not counted)
                res = await run_stream(f"ws://127.0.0.1:{port}/", streams["jfk"]["chunks"], 0)
                await pump(res, streams["jfk"]["chunks"], asyncio.get_running_loop().time() + 0.3,
                           sum(1 for u in streams["jfk"]["utts"] if u["pending"] and u["seq"] in refs["jfk"]))
            await asyncio.sleep(1.0)
        for audio, n_rounds in (("jfk", args.rounds_jfk), ("real", args.rounds_real)):
            for N in levels:
                if time.time() - T0 > args.max_s:
                    stopped_reason = f"time limit at {name} {audio} N={N}"
                    break
                if not rl.alive():
                    log("ERROR", where="relay died", layout=name)
                    stopped_reason = "relay died"
                    break
                for r in range(n_rounds):
                    assigns = ["jfk"] * N if audio == "jfk" else [f"real_s{(j + r) % 4}" for j in range(N)]
                    since = time.time()
                    sess, t0, w0, w1 = await run_round(rl.ports, streams, assigns, refs, sampler, rl.diag)
                    per = []
                    for s, nm in zip(sess, assigns):
                        if s.get("error", "") and s["error"].startswith("connect"):
                            per.append({"error": s["error"], "expected": sum(1 for u in streams[nm]["utts"] if u["pending"] and u["seq"] in refs[nm]),
                                        "matched": 0, "missing": 99, "first_word": [], "final_lat": [], "final_from_speech_end": []})
                            continue
                        per.append(analyse(s, streams[nm]["utts"], refs[nm], t0))
                    d_send = max(streams[nm]["dur"] for nm in assigns)
                    last = [p["last_final_rel"] for p in per if p.get("last_final_rel") is not None]
                    wall = max(last) if last else None
                    diag_out = {}
                    for dpath in rl.diag:
                        for rec in read_diag(dpath, w0 - 1):
                            diag_out[rec.get("outcome")] = diag_out.get(rec.get("outcome"), 0) + 1
                    rec = {"layout": name, "procs": n_proc, "threads": n_thr, "audio": audio, "N": N, "round": r,
                           "assigns": assigns, "sent_s": round(d_send, 2), "wall_s": (round(wall, 2) if wall else None),
                           "wall_ratio": (round(wall / d_send, 4) if wall else None),
                           "expected": sum(p["expected"] for p in per), "matched": sum(p["matched"] for p in per),
                           "missing": sum(p["missing"] for p in per), "extra": sum(p.get("extra", 0) for p in per),
                           "identical": sum(p.get("identical", 0) for p in per), "negative": sum(p.get("negative", 0) for p in per),
                           "first_word": [x for p in per for x in p["first_word"]],
                           "final_lat": [x for p in per for x in p["final_lat"]],
                           "final_from_speech_end": [x for p in per for x in p["final_from_speech_end"]],
                           "late_max": max([p.get("late_max") or 0 for p in per]),
                           "errors": [p.get("error") for p in per if p.get("error")],
                           "close_codes": [p.get("close_code") for p in per if p.get("close_code") not in (None, 1000)],
                           "relay_outcomes": diag_out,
                           "res": sampler.window(w0, w1)}
                    rec["first_word"] = [round(x, 3) for x in rec["first_word"]]
                    rec["final_lat"] = [round(x, 3) for x in rec["final_lat"]]
                    rec["final_from_speech_end"] = [round(x, 3) for x in rec["final_from_speech_end"]]
                    log("ROUND", **rec)
                    all_rounds.append(rec)
                    await asyncio.sleep(1.5)
                if stopped_reason:
                    break
            if stopped_reason:
                break
        await rl.stop()
        log("LAYOUT", event="done", layout=name, elapsed_s=round(time.time() - T0))
        if stopped_reason:
            break
    await sampler.stop()
    summarize(all_rounds, stopped_reason)


def summarize(rounds, stopped_reason):
    groups = {}
    for r in rounds:
        groups.setdefault((r["layout"], r["audio"], r["N"]), []).append(r)
    for (layout, audio, N), rs in groups.items():
        fw = [x for r in rs for x in r["first_word"]]
        fl = [x for r in rs for x in r["final_lat"]]
        fse = [x for r in rs for x in r["final_from_speech_end"]]
        miss = sum(r["missing"] for r in rs)
        exp = sum(r["expected"] for r in rs)
        wr = [r["wall_ratio"] for r in rs if r["wall_ratio"] is not None]
        crit = {"zero_missing": miss == 0, "wall_le_1.05": bool(wr) and len(wr) == len(rs) and max(wr) <= 1.05,
                "fw_p95_le_2.5": (pct(fw, 95) is not None and pct(fw, 95) <= 2.5),
                "final_p95_le_3.0": (pct(fl, 95) is not None and pct(fl, 95) <= 3.0)}
        cpus = [r["res"].get("cg_cpus_mean") for r in rs if r["res"].get("cg_cpus_mean") is not None]
        log("SUMMARY", layout=layout, audio=audio, N=N, rounds=len(rs), expected=exp, missing=miss,
            extra=sum(r["extra"] for r in rs), identical=sum(r["identical"] for r in rs),
            wall_ratio_max=(max(wr) if wr else None), first_word=dist(fw), final_lat=dist(fl),
            final_from_speech_end=dist(fse), cpu_cores_mean=(float(np.mean(cpus)) if cpus else None),
            thr_periods=sum((r["res"].get("throttled_periods") or 0) for r in rs),
            negative=sum(r["negative"] for r in rs), all_pass=all(crit.values()), criteria=crit)
    log("DONE", elapsed_s=round(time.time() - T0), stopped_reason=stopped_reason, rounds=len(rounds))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:  # noqa
        log("ERROR", where="main", err=repr(e))
        raise
