"use client";
import { useEffect, useState } from "react";
import { Button, Card, Notice, Spinner } from "@/components/ui";
import { FeedbackControl } from "@/components/feedback-control";
import { VersionCompare } from "@/components/version-compare";
import { api, ApiError } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import type { TemplateArtifact, TemplateContent, TemplateContentInput, TemplateItem, TemplateItemInput, TemplateName, TemplateVersionItem } from "@/lib/types";

const taCls = "mt-1 w-full resize-y rounded-xl border border-line bg-bg/70 p-3 text-sm text-ink outline-none transition-colors focus:border-violet focus:ring-2 focus:ring-[var(--ring)]";

const TEMPLATE_LABELS: Record<TemplateName, string> = {
  sales_call: "Sales Call", interview: "Interview", sprint_planning: "Sprint Planning",
  stand_up: "Stand-up", customer_discovery: "Customer Discovery", project_review: "Project Review",
};
const TEMPLATE_NAMES = Object.keys(TEMPLATE_LABELS) as TemplateName[];

function humanize(field: string): string {
  return field.split("_").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
}

function toInput(c: TemplateContent): TemplateContentInput {
  const fields: Record<string, TemplateItemInput[]> = {};
  for (const [name, items] of Object.entries(c.fields)) {
    fields[name] = items.map((it) => ({ text: it.text, owner: it.owner ?? null, date: it.date ?? null, evidence_seqs: it.evidence.map((e) => e.seq) }));
  }
  return { fields, uncertainties: c.uncertainties };
}

function EvidenceChips({ evidence }: { evidence: TemplateItem["evidence"] }) {
  if (!evidence.length) return null;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {evidence.map((e) => (
        <span key={e.seq} title={fmtTime(e.created_at)} className="rounded-full bg-surface-alt px-2 py-0.5 text-[11px] text-ink-2">line {e.seq + 1}</span>
      ))}
    </div>
  );
}

function TemplateItemView({ item, kind }: { item: TemplateItem; kind: "claims" | "commitments" }) {
  return (
    <div>
      <p className="text-[15px] leading-relaxed">{item.text}</p>
      {kind === "commitments" && (
        <div className="mt-1 flex flex-wrap gap-1 text-[11px]">
          <span className={`rounded-full px-2 py-0.5 ${item.owner ? "bg-violet/10 text-violet" : "bg-surface-alt text-ink-3 italic"}`}>
            {item.owner ?? "No owner stated"}
          </span>
          <span className={`rounded-full px-2 py-0.5 ${item.date ? "bg-violet/10 text-violet" : "bg-surface-alt text-ink-3 italic"}`}>
            {item.date ?? "No date stated"}
          </span>
        </div>
      )}
      {!item.supported && item.text && <p className="mt-0.5 text-xs text-warning">Unsupported: no transcript line could be matched to this entry.</p>}
      <EvidenceChips evidence={item.evidence} />
    </div>
  );
}

/** Meeting Templates section of the transcript detail page (Phase 2, Milestone 8). Six templates (sales call,
 *  interview, sprint planning, stand-up, customer discovery, project review) each organize the SAME transcript
 *  into a different, template-specific set of fields -- `field_kinds` tells this component, per field, whether
 *  its items are plain evidence-grounded "claims" or "commitments" (may carry an owner/date, same never-guess
 *  discipline as DecisionsCard/ActionItemsCard). Each template is its own independent generate/get/correct/
 *  regenerate/versions artifact, selected via the dropdown; switching templates reloads that template's own
 *  artifact, it does not share state with any other template on this session. */
export function MeetingTemplateCard({ token, sessionId }: { token: string; sessionId: string }) {
  const [templateName, setTemplateName] = useState<TemplateName>("sales_call");
  const [artifact, setArtifact] = useState<TemplateArtifact | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<TemplateContentInput | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const [versions, setVersions] = useState<TemplateVersionItem[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoaded(false); setArtifact(null); setEditing(false); setShowHistory(false); setErr(null);
    api.getTemplate(token, sessionId, templateName)
      .then((r) => { if (!cancelled) setArtifact(r); })
      .catch((e) => { if (!cancelled && !(e instanceof ApiError && e.status === 404)) setErr(e instanceof ApiError ? e.message : "Could not load this template."); })
      .finally(() => { if (!cancelled) setLoaded(true); });
    return () => { cancelled = true; };
  }, [token, sessionId, templateName]);

  async function run(fn: () => Promise<TemplateArtifact>) {
    setBusy(true); setErr(null);
    try { setArtifact(await fn()); return true; } catch (e) { setErr(e instanceof ApiError ? e.message : "That did not work. Try again."); return false; }
    finally { setBusy(false); }
  }
  const generate = () => run(() => api.generateTemplate(token, sessionId, templateName));
  const regenerate = () => run(() => api.regenerateTemplate(token, sessionId, templateName));
  const startEdit = () => { if (artifact?.content) { setDraft(toInput(artifact.content)); setEditing(true); } };
  const save = async () => { if (draft && artifact && (await run(() => api.correctTemplate(token, sessionId, templateName, artifact.version, draft)))) setEditing(false); };
  const loadHistory = () => { setShowHistory(true); setVersions(null); api.templateVersions(token, sessionId, templateName).then(setVersions).catch(() => setVersions([])); };

  function setItem(fieldName: string, i: number, patch: Partial<TemplateItemInput>) {
    if (!draft) return;
    setDraft({ ...draft, fields: { ...draft.fields, [fieldName]: draft.fields[fieldName].map((it, j) => (j === i ? { ...it, ...patch } : it)) } });
  }

  if (!loaded) return null;   // nothing to show while the first load is in flight; no placeholder flash

  const fieldKinds = artifact?.content?.field_kinds ?? {};
  const content = artifact?.status === "completed" ? artifact.content : null;

  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Meeting Template</h2>
        <div className="flex items-center gap-2 text-xs text-ink-2">
          <select aria-label="Template" value={templateName} className={taCls + " mt-0"} disabled={busy}
            onChange={(e) => setTemplateName(e.target.value as TemplateName)}>
            {TEMPLATE_NAMES.map((n) => <option key={n} value={n}>{TEMPLATE_LABELS[n]}</option>)}
          </select>
          {artifact && (
            <>
              <span>Version {artifact.version}{artifact.corrected ? " · edited" : ""}</span>
              <button className="underline" onClick={loadHistory}>History</button>
            </>
          )}
        </div>
      </div>

      {err && <Notice tone="error" title={err} />}

      {!artifact && (
        <>
          <p className="text-sm text-ink-2">Organize this transcript into a {TEMPLATE_LABELS[templateName]} template, with owner/date only when explicitly stated.</p>
          <Button onClick={generate} disabled={busy}>{busy ? <Spinner /> : `Generate ${TEMPLATE_LABELS[templateName]} template`}</Button>
        </>
      )}

      {artifact?.status === "failed" && (
        <>
          <Notice tone="warning" title="Generation failed">{artifact.error || "Something went wrong. Try again."}</Notice>
          <Button onClick={regenerate} disabled={busy}>{busy ? <Spinner /> : "Try again"}</Button>
        </>
      )}

      {content && !editing && (
        <div className="space-y-3">
          {Object.keys(content.fields).map((name) => {
            const items = content.fields[name];
            return (
              <div key={name}>
                <h3 className="text-sm font-semibold">{humanize(name)}</h3>
                {items.length === 0
                  ? <p className="text-sm italic text-ink-3">Nothing identified for this field.</p>
                  : <ul className="mt-1 space-y-2">{items.map((it, i) => <li key={i}><TemplateItemView item={it} kind={content.field_kinds[name]} /></li>)}</ul>}
              </div>
            );
          })}
          {content.uncertainties.length > 0 && (
            <div>
              <h3 className="text-sm font-semibold">Uncertain / unresolved</h3>
              <ul className="mt-1 list-disc pl-5 text-sm text-ink-2">{content.uncertainties.map((u, i) => <li key={i}>{u}</li>)}</ul>
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" onClick={startEdit}>Edit</Button>
              <Button variant="outline" size="sm" onClick={regenerate} disabled={busy}>{busy ? "Regenerating..." : "Regenerate"}</Button>
            </div>
            {artifact && <FeedbackControl token={token} sessionId={sessionId} artifactType={`meeting_template:${templateName}`} version={artifact.version} />}
          </div>
        </div>
      )}

      {editing && draft && (
        <div className="space-y-3">
          {Object.keys(draft.fields).map((name) => (
            <div key={name} className="space-y-2 border-b border-line pb-2">
              <h3 className="text-sm font-semibold">{humanize(name)}</h3>
              {draft.fields[name].map((it, i) => (
                <div key={i} className="space-y-1">
                  <textarea value={it.text} rows={1} className={taCls} onChange={(e) => setItem(name, i, { text: e.target.value })} />
                  {fieldKinds[name] === "commitments" && (
                    <div className="flex gap-2">
                      <input value={it.owner ?? ""} className={taCls} placeholder="No owner stated" onChange={(e) => setItem(name, i, { owner: e.target.value || null })} />
                      <input value={it.date ?? ""} className={taCls} placeholder="No date stated" onChange={(e) => setItem(name, i, { date: e.target.value || null })} />
                    </div>
                  )}
                </div>
              ))}
            </div>
          ))}
          <label className="block text-sm font-medium">Uncertain / unresolved (one per line)
            <textarea value={draft.uncertainties.join("\n")} onChange={(e) => setDraft({ ...draft, uncertainties: e.target.value.split("\n") })} rows={3} className={taCls} />
          </label>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={save} disabled={busy}>{busy ? "Saving..." : "Save changes"}</Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)} disabled={busy}>Cancel</Button>
          </div>
        </div>
      )}

      {showHistory && (
        <div className="border-t border-line pt-3 text-sm">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold">Version history</h3>
            <button className="text-xs text-ink-2 underline" onClick={() => setShowHistory(false)}>Close</button>
          </div>
          {!versions ? <Spinner /> : (
            <>
              <ul className="mt-2 space-y-1 text-ink-2">
                {versions.map((v) => <li key={v.version}>v{v.version} · {v.status}{v.corrected ? " · edited" : ""} · {fmtTime(v.created_at)}</li>)}
              </ul>
              <VersionCompare versions={versions} onCompare={(a, b) => api.compareTemplateVersions(token, sessionId, templateName, a, b)} />
            </>
          )}
        </div>
      )}
    </Card>
  );
}
