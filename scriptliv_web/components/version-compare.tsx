"use client";
import { useState } from "react";
import { Button, Spinner } from "@/components/ui";
import type { VersionCompareResult } from "@/lib/types";

interface VersionSummary { version: number; status: string; corrected: boolean; created_at: number }

/** Version comparison (Phase 2, Milestone 9, requirement 7): two numbered versions of the same artifact side
 *  by side. One shared component, reused by every versioned artifact card -- `onCompare` is the only
 *  per-card-specific piece (which API method to call), the UI itself is generic across every artifact type. */
export function VersionCompare<T>({ versions, onCompare }: {
  versions: VersionSummary[];
  onCompare: (a: number, b: number) => Promise<VersionCompareResult<T>>;
}) {
  const [a, setA] = useState<number | "">("");
  const [b, setB] = useState<number | "">("");
  const [result, setResult] = useState<VersionCompareResult<T> | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  if (versions.length < 2) return null;

  async function run() {
    if (a === "" || b === "") return;
    setBusy(true); setErr(null); setResult(null);
    try { setResult(await onCompare(Number(a), Number(b))); }
    catch { setErr("Could not compare those versions."); }
    setBusy(false);
  }

  return (
    <div className="mt-2 space-y-2 border-t border-line pt-2">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-ink-2">Compare</span>
        <select aria-label="First version" value={a} onChange={(e) => setA(e.target.value ? Number(e.target.value) : "")}
          className="rounded border border-line bg-bg/70 px-1 py-0.5">
          <option value="">v?</option>
          {versions.map((v) => <option key={v.version} value={v.version}>v{v.version}</option>)}
        </select>
        <span className="text-ink-2">vs</span>
        <select aria-label="Second version" value={b} onChange={(e) => setB(e.target.value ? Number(e.target.value) : "")}
          className="rounded border border-line bg-bg/70 px-1 py-0.5">
          <option value="">v?</option>
          {versions.map((v) => <option key={v.version} value={v.version}>v{v.version}</option>)}
        </select>
        <Button size="sm" variant="outline" onClick={run} disabled={a === "" || b === "" || busy}>
          {busy ? <Spinner /> : "Compare"}
        </Button>
      </div>
      {err && <p className="text-xs text-error">{err}</p>}
      {result && (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {([["a", result.a], ["b", result.b]] as const).map(([key, side]) => (
            <div key={key}>
              <p className="text-xs font-semibold">v{side.version}{side.corrected ? " · edited" : ""}</p>
              <pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap rounded bg-surface-alt p-2 text-[11px]">
                {JSON.stringify(side.content, null, 2)}
              </pre>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
