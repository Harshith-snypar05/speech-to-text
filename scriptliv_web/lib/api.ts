import { config } from "./config";
import { apiMessage } from "./friendly-errors";
import type {
  ActionProposal, ActionProposalCreateInput,
  AdminAnalytics, AdminSessionItem, AdminUserItem, ActionItemsArtifact, ActionItemsContent, ActionItemsContentInput, ActionItemsVersionItem,
  AskTurn,
  AuthResult, BillingDetails, RegisterResult, Delivery, DecisionsArtifact, DecisionRegisterContent, DecisionRegisterContentInput, DecisionsVersionItem,
  FeedbackEntry, FeedbackInput,
  MeetingPreparation,
  NotesArtifact, NotesContent, NotesContentInput, NotesVersionItem, OpenQuestionsArtifact, OpenQuestionsContent, OpenQuestionsContentInput, OpenQuestionsVersionItem,
  PaymentMethod, PaymentRow, Plans, RisksArtifact, RisksContent, RisksContentInput, RisksVersionItem,
  SessionItem, SettingsResponse, SharedView,
  SummaryArtifact, SummaryContent, SummaryContentInput, SummaryVersionItem,
  Subscription, TemplateArtifact, TemplateContent, TemplateContentInput, TemplateVersionItem,
  UsageSession, UsageSummary, User, VersionCompareResult,
} from "./types";

/**
 * ScriptLiv API client. Same-origin by default: Next rewrites /sl/* to the API (SL_BACKEND_HTTP), so the browser needs
 * no CORS. Errors come back as {error:{code,message}}; `code` is stable, `message` is safe to show.
 */
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

const base = () => (config.slApiBase || "/sl").replace(/\/$/, "");

async function request<T>(path: string, opts: { method?: string; token?: string | null; body?: unknown } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(base() + path, {
      method: opts.method ?? "GET",
      headers: { ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}), ...(opts.token ? { Authorization: `Bearer ${opts.token}` } : {}) },
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network", apiMessage(0, "network", undefined));
  }
  if (res.status === 204) return undefined as T;
  let data: unknown = null;
  try { data = await res.json(); } catch { /* non-JSON body */ }
  if (!res.ok) {
    const e = (data as { error?: { code?: string; message?: string } } | null)?.error;
    throw new ApiError(res.status, e?.code ?? "error", apiMessage(res.status, e?.code, e?.message));
  }
  return data as T;
}

const sid = (id: string) => encodeURIComponent(id);

export const api = {
  register: (name: string, email: string, password: string) => request<RegisterResult>("/v1/auth/register", { method: "POST", body: { name, email, password } }),
  login: (email: string, password: string) => request<AuthResult>("/v1/auth/login", { method: "POST", body: { email, password } }),
  resendVerificationPublic: (email: string) => request<{ status: string; message: string; dev_token?: string }>("/v1/auth/resend-verification", { method: "POST", body: { email } }),
  forgotPassword: (email: string) => request<{ status: string; message: string }>("/v1/auth/forgot-password", { method: "POST", body: { email } }),
  resetPassword: (token: string, new_password: string) => request<{ status: string; message: string }>("/v1/auth/reset-password", { method: "POST", body: { token, new_password } }),
  verifyEmail: (token: string) => request<{ user: User }>("/v1/auth/verify-email", { method: "POST", body: { token } }),
  me: (t: string) => request<{ user: User }>("/v1/me", { token: t }).then((r) => r.user),
  updateName: (t: string, name: string) => request<{ user: User }>("/v1/me", { method: "PATCH", token: t, body: { name } }).then((r) => r.user),
  changeEmail: (t: string, new_email: string, password: string) =>
    request<{ pending_email: string } & Delivery>("/v1/me/email", { method: "POST", token: t, body: { new_email, password } }),
  resendVerification: (t: string) => request<Delivery>("/v1/me/email/resend", { method: "POST", token: t }),
  changePassword: (t: string, current_password: string, new_password: string) =>
    request<{ token: string }>("/v1/me/password", { method: "POST", token: t, body: { current_password, new_password } }),

  deleteAccount: (t: string, password: string) => request<{ deleted: boolean }>("/v1/me", { method: "DELETE", token: t, body: { password } }),
  sendFeedback: (t: string, kind: "feature" | "bug" | "other", title: string, message: string) =>
    request<{ received: boolean }>("/v1/feedback", { method: "POST", token: t, body: { kind, title, message } }),
  settings: (t: string) => request<SettingsResponse>("/v1/settings", { token: t }),
  saveSettings: (t: string, patch: Partial<SettingsResponse["settings"]>) => request<SettingsResponse>("/v1/settings", { method: "PUT", token: t, body: patch }),

  usage: (t: string) => request<UsageSummary>("/v1/usage", { token: t }),
  usageSessions: (t: string) => request<{ sessions: UsageSession[] }>("/v1/usage/sessions", { token: t }).then((r) => r.sessions),

  plans: () => request<Plans>("/v1/plans"),
  subscription: (t: string) => request<{ subscription: Subscription; purchasing_available: boolean }>("/v1/subscription", { token: t }),
  checkout: (t: string, kind: "pro" | "addon") =>
    request<{ kind: "order" | "subscription"; session_id: string; live: boolean }>("/v1/billing/checkout", { method: "POST", token: t, body: { kind } }),
  retryPayment: (t: string) => request<{ result: string; subscription: Subscription }>("/v1/billing/retry-payment", { method: "POST", token: t }),
  portal: (t: string) => request<{ url: string }>("/v1/billing/portal", { method: "POST", token: t }),
  cancelPlan: (t: string) => request<{ subscription: Subscription }>("/v1/subscription/cancel", { method: "POST", token: t }).then((r) => r.subscription),
  resumePlan: (t: string) => request<{ subscription: Subscription }>("/v1/subscription/resume", { method: "POST", token: t }).then((r) => r.subscription),
  paymentMethod: (t: string) => request<{ available: boolean; payment_method: PaymentMethod | null }>("/v1/billing/payment-method", { token: t }),
  payments: (t: string) => request<{ available: boolean; payments: PaymentRow[] }>("/v1/billing/payments", { token: t }),
  billingDetails: (t: string) => request<{ details: BillingDetails }>("/v1/billing/details", { token: t }).then((r) => r.details),
  saveBillingDetails: (t: string, d: BillingDetails) => request<{ details: BillingDetails }>("/v1/billing/details", { method: "PUT", token: t, body: d }).then((r) => r.details),

  sessions: (t: string) => request<{ sessions: SessionItem[] }>("/v1/sessions", { token: t }).then((r) => r.sessions),
  session: (t: string, id: string) => request<SessionItem>(`/v1/sessions/${sid(id)}`, { token: t }),
  renameSession: (t: string, id: string, title: string) => request<SessionItem>(`/v1/sessions/${sid(id)}`, { method: "PATCH", token: t, body: { title } }),
  saveTranscript: (t: string, id: string, lines: string[]) => request<SessionItem>(`/v1/sessions/${sid(id)}/transcript`, { method: "PUT", token: t, body: { lines } }),
  deleteSession: (t: string, id: string) => request<void>(`/v1/sessions/${sid(id)}`, { method: "DELETE", token: t }),
  share: (t: string, id: string) => request<SessionItem>(`/v1/sessions/${sid(id)}/share`, { method: "POST", token: t }),
  unshare: (t: string, id: string) => request<SessionItem>(`/v1/sessions/${sid(id)}/share`, { method: "DELETE", token: t }),
  shared: (token: string) => request<SharedView>(`/v1/shared/${encodeURIComponent(token)}`),

  generateSummary: (t: string, id: string) => request<SummaryArtifact>(`/v1/sessions/${sid(id)}/summary`, { method: "POST", token: t }),
  getSummary: (t: string, id: string) => request<SummaryArtifact>(`/v1/sessions/${sid(id)}/summary`, { token: t }),
  // `version` names the exact version being corrected (never "whichever is current") -- the server targets it
  // by that identity, not by array position.
  correctSummary: (t: string, id: string, version: number, content: SummaryContentInput) =>
    request<SummaryArtifact>(`/v1/sessions/${sid(id)}/summary`, { method: "PUT", token: t, body: { version, content } }),
  regenerateSummary: (t: string, id: string) => request<SummaryArtifact>(`/v1/sessions/${sid(id)}/summary/regenerate`, { method: "POST", token: t }),
  summaryVersions: (t: string, id: string) =>
    request<{ versions: SummaryVersionItem[] }>(`/v1/sessions/${sid(id)}/summary/versions`, { token: t }).then((r) => r.versions),
  summaryVersionDetail: (t: string, id: string, version: number) =>
    request<SummaryArtifact>(`/v1/sessions/${sid(id)}/summary/versions/${version}`, { token: t }),
  compareSummaryVersions: (t: string, id: string, a: number, b: number) =>
    request<VersionCompareResult<SummaryContent>>(`/v1/sessions/${sid(id)}/summary/versions/compare?a=${a}&b=${b}`, { token: t }),

  generateNotes: (t: string, id: string) => request<NotesArtifact>(`/v1/sessions/${sid(id)}/notes`, { method: "POST", token: t }),
  getNotes: (t: string, id: string) => request<NotesArtifact>(`/v1/sessions/${sid(id)}/notes`, { token: t }),
  // `version` names the exact version being corrected (never "whichever is current") -- the server targets it
  // by that identity, not by array position.
  correctNotes: (t: string, id: string, version: number, content: NotesContentInput) =>
    request<NotesArtifact>(`/v1/sessions/${sid(id)}/notes`, { method: "PUT", token: t, body: { version, content } }),
  regenerateNotes: (t: string, id: string) => request<NotesArtifact>(`/v1/sessions/${sid(id)}/notes/regenerate`, { method: "POST", token: t }),
  notesVersions: (t: string, id: string) =>
    request<{ versions: NotesVersionItem[] }>(`/v1/sessions/${sid(id)}/notes/versions`, { token: t }).then((r) => r.versions),
  notesVersionDetail: (t: string, id: string, version: number) =>
    request<NotesArtifact>(`/v1/sessions/${sid(id)}/notes/versions/${version}`, { token: t }),
  compareNotesVersions: (t: string, id: string, a: number, b: number) =>
    request<VersionCompareResult<NotesContent>>(`/v1/sessions/${sid(id)}/notes/versions/compare?a=${a}&b=${b}`, { token: t }),

  generateDecisions: (t: string, id: string) => request<DecisionsArtifact>(`/v1/sessions/${sid(id)}/decisions`, { method: "POST", token: t }),
  getDecisions: (t: string, id: string) => request<DecisionsArtifact>(`/v1/sessions/${sid(id)}/decisions`, { token: t }),
  // `version` names the exact version being corrected (never "whichever is current") -- the server targets it
  // by that identity, not by array position.
  correctDecisions: (t: string, id: string, version: number, content: DecisionRegisterContentInput) =>
    request<DecisionsArtifact>(`/v1/sessions/${sid(id)}/decisions`, { method: "PUT", token: t, body: { version, content } }),
  regenerateDecisions: (t: string, id: string) => request<DecisionsArtifact>(`/v1/sessions/${sid(id)}/decisions/regenerate`, { method: "POST", token: t }),
  decisionsVersions: (t: string, id: string) =>
    request<{ versions: DecisionsVersionItem[] }>(`/v1/sessions/${sid(id)}/decisions/versions`, { token: t }).then((r) => r.versions),
  decisionsVersionDetail: (t: string, id: string, version: number) =>
    request<DecisionsArtifact>(`/v1/sessions/${sid(id)}/decisions/versions/${version}`, { token: t }),
  compareDecisionsVersions: (t: string, id: string, a: number, b: number) =>
    request<VersionCompareResult<DecisionRegisterContent>>(`/v1/sessions/${sid(id)}/decisions/versions/compare?a=${a}&b=${b}`, { token: t }),

  generateActionItems: (t: string, id: string) => request<ActionItemsArtifact>(`/v1/sessions/${sid(id)}/action-items`, { method: "POST", token: t }),
  getActionItems: (t: string, id: string) => request<ActionItemsArtifact>(`/v1/sessions/${sid(id)}/action-items`, { token: t }),
  // `version` names the exact version being corrected (never "whichever is current") -- the server targets it
  // by that identity, not by array position.
  correctActionItems: (t: string, id: string, version: number, content: ActionItemsContentInput) =>
    request<ActionItemsArtifact>(`/v1/sessions/${sid(id)}/action-items`, { method: "PUT", token: t, body: { version, content } }),
  regenerateActionItems: (t: string, id: string) => request<ActionItemsArtifact>(`/v1/sessions/${sid(id)}/action-items/regenerate`, { method: "POST", token: t }),
  actionItemsVersions: (t: string, id: string) =>
    request<{ versions: ActionItemsVersionItem[] }>(`/v1/sessions/${sid(id)}/action-items/versions`, { token: t }).then((r) => r.versions),
  actionItemsVersionDetail: (t: string, id: string, version: number) =>
    request<ActionItemsArtifact>(`/v1/sessions/${sid(id)}/action-items/versions/${version}`, { token: t }),
  compareActionItemsVersions: (t: string, id: string, a: number, b: number) =>
    request<VersionCompareResult<ActionItemsContent>>(`/v1/sessions/${sid(id)}/action-items/versions/compare?a=${a}&b=${b}`, { token: t }),

  generateRisks: (t: string, id: string) => request<RisksArtifact>(`/v1/sessions/${sid(id)}/risks`, { method: "POST", token: t }),
  getRisks: (t: string, id: string) => request<RisksArtifact>(`/v1/sessions/${sid(id)}/risks`, { token: t }),
  // `version` names the exact version being corrected (never "whichever is current") -- the server targets it
  // by that identity, not by array position.
  correctRisks: (t: string, id: string, version: number, content: RisksContentInput) =>
    request<RisksArtifact>(`/v1/sessions/${sid(id)}/risks`, { method: "PUT", token: t, body: { version, content } }),
  regenerateRisks: (t: string, id: string) => request<RisksArtifact>(`/v1/sessions/${sid(id)}/risks/regenerate`, { method: "POST", token: t }),
  risksVersions: (t: string, id: string) =>
    request<{ versions: RisksVersionItem[] }>(`/v1/sessions/${sid(id)}/risks/versions`, { token: t }).then((r) => r.versions),
  risksVersionDetail: (t: string, id: string, version: number) =>
    request<RisksArtifact>(`/v1/sessions/${sid(id)}/risks/versions/${version}`, { token: t }),
  compareRisksVersions: (t: string, id: string, a: number, b: number) =>
    request<VersionCompareResult<RisksContent>>(`/v1/sessions/${sid(id)}/risks/versions/compare?a=${a}&b=${b}`, { token: t }),

  generateOpenQuestions: (t: string, id: string) => request<OpenQuestionsArtifact>(`/v1/sessions/${sid(id)}/open-questions`, { method: "POST", token: t }),
  getOpenQuestions: (t: string, id: string) => request<OpenQuestionsArtifact>(`/v1/sessions/${sid(id)}/open-questions`, { token: t }),
  // `version` names the exact version being corrected (never "whichever is current") -- the server targets it
  // by that identity, not by array position.
  correctOpenQuestions: (t: string, id: string, version: number, content: OpenQuestionsContentInput) =>
    request<OpenQuestionsArtifact>(`/v1/sessions/${sid(id)}/open-questions`, { method: "PUT", token: t, body: { version, content } }),
  regenerateOpenQuestions: (t: string, id: string) => request<OpenQuestionsArtifact>(`/v1/sessions/${sid(id)}/open-questions/regenerate`, { method: "POST", token: t }),
  openQuestionsVersions: (t: string, id: string) =>
    request<{ versions: OpenQuestionsVersionItem[] }>(`/v1/sessions/${sid(id)}/open-questions/versions`, { token: t }).then((r) => r.versions),
  openQuestionsVersionDetail: (t: string, id: string, version: number) =>
    request<OpenQuestionsArtifact>(`/v1/sessions/${sid(id)}/open-questions/versions/${version}`, { token: t }),
  compareOpenQuestionsVersions: (t: string, id: string, a: number, b: number) =>
    request<VersionCompareResult<OpenQuestionsContent>>(`/v1/sessions/${sid(id)}/open-questions/versions/compare?a=${a}&b=${b}`, { token: t }),

  // Ask This Meeting (Phase 2, Milestone 7): not versioned -- just "ask" (appends a turn) and "history" (lists
  // every turn asked so far for this session), no correct/regenerate.
  askQuestion: (t: string, id: string, question: string) =>
    request<AskTurn>(`/v1/sessions/${sid(id)}/ask`, { method: "POST", token: t, body: { question } }),
  askHistory: (t: string, id: string) =>
    request<{ turns: AskTurn[] }>(`/v1/sessions/${sid(id)}/ask`, { token: t }).then((r) => r.turns),

  // Meeting Templates (Phase 2, Milestone 8): same generate/get/correct/regenerate/versions shape as every
  // other milestone, parameterized by `templateName` in the URL instead of a fixed path.
  listTemplates: (t: string, id: string) =>
    request<{ templates: string[] }>(`/v1/sessions/${sid(id)}/templates`, { token: t }).then((r) => r.templates),
  generateTemplate: (t: string, id: string, templateName: string) =>
    request<TemplateArtifact>(`/v1/sessions/${sid(id)}/templates/${templateName}`, { method: "POST", token: t }),
  getTemplate: (t: string, id: string, templateName: string) =>
    request<TemplateArtifact>(`/v1/sessions/${sid(id)}/templates/${templateName}`, { token: t }),
  // `version` names the exact version being corrected (never "whichever is current") -- the server targets it
  // by that identity, not by array position.
  correctTemplate: (t: string, id: string, templateName: string, version: number, content: TemplateContentInput) =>
    request<TemplateArtifact>(`/v1/sessions/${sid(id)}/templates/${templateName}`, { method: "PUT", token: t, body: { version, content } }),
  regenerateTemplate: (t: string, id: string, templateName: string) =>
    request<TemplateArtifact>(`/v1/sessions/${sid(id)}/templates/${templateName}/regenerate`, { method: "POST", token: t }),
  templateVersions: (t: string, id: string, templateName: string) =>
    request<{ versions: TemplateVersionItem[] }>(`/v1/sessions/${sid(id)}/templates/${templateName}/versions`, { token: t }).then((r) => r.versions),
  templateVersionDetail: (t: string, id: string, templateName: string, version: number) =>
    request<TemplateArtifact>(`/v1/sessions/${sid(id)}/templates/${templateName}/versions/${version}`, { token: t }),
  compareTemplateVersions: (t: string, id: string, templateName: string, a: number, b: number) =>
    request<VersionCompareResult<TemplateContent>>(`/v1/sessions/${sid(id)}/templates/${templateName}/versions/compare?a=${a}&b=${b}`, { token: t }),

  // Evaluation Feedback (Phase 2, Milestone 9): flag a specific generated item -- a versioned artifact (by
  // artifact_type+version) or an Ask This Meeting turn (by artifact_type:"ask"+turn_id) -- as
  // incorrect/incomplete/unsupported/useful. Append-only, scoped to one session, same auth as every other call.
  submitArtifactFeedback: (t: string, id: string, feedback: FeedbackInput) =>
    request<FeedbackEntry>(`/v1/sessions/${sid(id)}/feedback`, { method: "POST", token: t, body: feedback }),
  listArtifactFeedback: (t: string, id: string) =>
    request<{ feedback: FeedbackEntry[] }>(`/v1/sessions/${sid(id)}/feedback`, { token: t }).then((r) => r.feedback),
  deleteArtifactFeedback: (t: string, id: string, feedbackId: string) =>
    request<void>(`/v1/sessions/${sid(id)}/feedback/${feedbackId}`, { method: "DELETE", token: t }),

  // Meeting preparation (P3.3 Workstream C): read-only, existing artifacts + existing calendar association.
  getMeetingPreparation: (t: string, id: string) => request<MeetingPreparation>(`/v1/sessions/${sid(id)}/preparation`, { token: t }),

  // Action proposals (P3.3 Workstream D): drafts only. Generation is idempotent -- the server returns the
  // original proposal unchanged on a repeat call for the same source, regardless of the body sent here.
  // There is no approve/execute call anywhere in this client, by design.
  createActionProposal: (t: string, id: string, body: ActionProposalCreateInput) =>
    request<ActionProposal>(`/v1/sessions/${sid(id)}/action-proposals`, { method: "POST", token: t, body }),
  getActionProposal: (t: string, proposalId: string) => request<ActionProposal>(`/v1/action-proposals/${proposalId}`, { token: t }),

  // Admin endpoints
  adminAnalytics: (t: string) => request<AdminAnalytics>("/v1/admin/analytics", { token: t }),
  adminUsers: (t: string, q?: string) =>
    request<{ users: AdminUserItem[]; count: number }>(`/v1/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`, { token: t }),
  adminUpdateUser: (t: string, id: string, patch: { is_admin?: boolean; disabled?: boolean; email_verified?: boolean; plan?: string; grant_addon_minutes?: number }) =>
    request<AdminUserItem>(`/v1/admin/users/${id}`, { method: "PATCH", token: t, body: patch }),
  adminSessions: (t: string, limit = 50) =>
    request<{ sessions: AdminSessionItem[] }>(`/v1/admin/sessions?limit=${limit}`, { token: t }),
  adminDeleteSession: (t: string, id: string) =>
    request<void>(`/v1/admin/sessions/${sid(id)}`, { method: "DELETE", token: t }),
};
