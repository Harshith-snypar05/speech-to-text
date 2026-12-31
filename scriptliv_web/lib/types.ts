/** Shapes returned by the ScriptLiv API (/v1/*). Times are unix seconds. */
export interface User { id: string; name: string; email: string; email_verified: boolean; pending_email: string | null; created_at: number; is_admin?: boolean; plan?: string }
export interface Delivery { delivery: "email" | "dev" | "unavailable" | "failed"; dev_token?: string }
export interface AuthResult { token: string; user: User }
/** Sign-up never signs in: the account must verify its email first. */
export interface RegisterResult { verification_required: true; user: User; verification?: Delivery }

export interface Settings {
  theme: "light" | "dark" | "system";
  language: string;
  prevent_auto_lock: boolean;
  usage_warnings: boolean;
  warn_percents: number[];
  personal_limit_minutes: number | null;
}
export interface SettingsResponse { settings: Settings; supported_languages: string[] }

export interface Addon { id: string; minutes_total: number; remaining_seconds: number; expires_at: number }
export interface UsageSummary {
  plan: string; plan_name: string; period_start: number; reset_at: number;
  included_minutes: number; included_used_seconds: number; included_remaining_seconds: number; percent_used: number;
  addon_remaining_seconds: number; addon_used_seconds: number; addons: Addon[];
  total_remaining_seconds: number; warnings: { level: number; message: string }[]; cancel_at_period_end: boolean;
  /** Inaugural offer: free, `allowance_minutes` per account for the whole offer. `promo.until` is epoch seconds. While it is
   *  active, included_* and total_remaining_seconds describe that allowance, and plans and prices are not shown. */
  unlimited?: boolean;
  promo?: { active: boolean; until: number | null; label: string | null; allowance_minutes?: number | null; used_seconds?: number | null; remaining_seconds?: number | null };
}
export interface UsageSession {
  session_id: string; started_at: number; ended_at: number | null;
  metered_seconds: number; included_seconds: number; addon_seconds: number; unbilled_overshoot_seconds: number;
}

export interface PlanInfo {
  id: string;
  name: string;
  included_minutes: number;
  price_inr_month?: number;
  price_usd_month: number;
  tax_note?: string;
  price_display?: string;
  blurb: string;
  max_session_minutes?: number | null;
}
export interface AddonInfo {
  minutes: number;
  price_inr?: number;
  price_usd: number;
  tax_note?: string;
  max_session_minutes?: number;
  price_display?: string;
  note: string;
}
export interface Plans {
  currency?: string;
  currency_symbol?: string;
  plans: PlanInfo[];
  addon: AddonInfo;
  purchasing_available: boolean;
  promo_active?: boolean;
  promo_until?: number | null;
  promo_allowance_minutes?: number | null;
}
export interface Subscription {
  plan: string;
  plan_name: string;
  status: string;
  period_start: number;
  renews_or_resets_at: number;
  cancel_at_period_end: boolean;
  access_ends_at: number | null;
  price_inr_month?: number;
  price_usd_month: number;
  price_display?: string;
  currency?: string;
  tax_note?: string;
  payment?: PaymentIssue | null;
}
export interface PaymentIssue {
  state: string; access_restricted: boolean; message: string; failed_attempts: number; max_retries: number;
  next_attempt_at: number | null; can_retry: boolean; retry_in_seconds: number;
}
export interface PaymentMethod { brand?: string; last4?: string; exp_month?: number; exp_year?: number }
export interface PaymentRow { id: string; created_at: number; description: string; amount_cents: number; currency: string; status: string; receipt_url: string | null }
export interface BillingDetails { name?: string; company?: string; address?: string; country?: string; tax_id?: string }

export interface SessionItem {
  session_id: string; title: string; started_at: number | null; ended_at: number | null;
  sharing: boolean; share_url: string | null; transcript?: string[];
}

/** One transcript line this claim is grounded in -- always real transcript content, never invented. */
export interface Evidence { seq: number; text: string; created_at: number }
/** A single claim (purpose/outcome/each key point/each conclusion). `supported` is false when the model made
 *  the claim but no evidence survived validation against the real transcript -- the claim is kept, not dropped. */
export interface SummaryClaim { text: string; evidence: Evidence[]; supported: boolean }
export interface SummaryContent {
  purpose: SummaryClaim; outcome: SummaryClaim; key_points: SummaryClaim[]; conclusions: SummaryClaim[];
  uncertainties: string[];
}
/** The raw (pre-validation) shape the generator/correction endpoints accept for editing: evidence is a list of
 *  transcript line numbers, re-validated against the real transcript server-side on every save. */
export interface SummaryClaimInput { text: string; evidence_seqs: number[] }
export interface SummaryContentInput {
  purpose: SummaryClaimInput; outcome: SummaryClaimInput; key_points: SummaryClaimInput[]; conclusions: SummaryClaimInput[];
  uncertainties: string[];
}
export interface SummaryArtifact {
  artifact_id: string; session_id: string; type: "executive_summary";
  version: number; status: "completed" | "failed";
  content: SummaryContent | null; generated_content: SummaryContent | null;
  corrected: boolean; corrected_at: number | null;
  generation: { provider: string | null; model: string | null; prompt_version: number; started_at: number; completed_at: number | null; error: string | null } | null;
  error: string | null; created_at: number; updated_at: number;
}
export interface SummaryVersionItem {
  version: number; status: "completed" | "failed"; corrected: boolean;
  generation: SummaryArtifact["generation"]; created_at: number;
}

/** A single note item within a topic (Phase 2, Milestone 2). `kind` distinguishes something explicitly
 *  stated as fact from a raised-but-undecided proposal, an actually-settled decision, or an unresolved/
 *  disputed point -- never flattened into one undifferentiated list. */
export type NoteKind = "fact" | "proposal" | "decision" | "unresolved";
export interface NoteItem { kind: NoteKind; text: string; evidence: Evidence[]; supported: boolean }
export interface NoteTopic { topic: string; items: NoteItem[] }
export interface NotesContent { topics: NoteTopic[]; uncertainties: string[] }
export interface NoteItemInput { kind: NoteKind; text: string; evidence_seqs: number[] }
export interface NoteTopicInput { topic: string; items: NoteItemInput[] }
export interface NotesContentInput { topics: NoteTopicInput[]; uncertainties: string[] }
export interface NotesArtifact {
  artifact_id: string; session_id: string; type: "structured_notes";
  version: number; status: "completed" | "failed";
  content: NotesContent | null; generated_content: NotesContent | null;
  corrected: boolean; corrected_at: number | null;
  generation: { provider: string | null; model: string | null; prompt_version: number; started_at: number; completed_at: number | null; error: string | null } | null;
  error: string | null; created_at: number; updated_at: number;
}
export interface NotesVersionItem {
  version: number; status: "completed" | "failed"; corrected: boolean;
  generation: NotesArtifact["generation"]; created_at: number;
}

/** A single decision entry (Phase 2, Milestone 3). `owner`/`date` are null unless the transcript explicitly
 *  stated one -- never guessed from context; a server-side backstop nulls out an owner/date that isn't
 *  actually grounded in that decision's own cited evidence, even if the model claimed one. */
export interface DecisionItem {
  text: string; rationale: string; owner: string | null; date: string | null;
  evidence: Evidence[]; supported: boolean;
}
export interface DecisionRegisterContent { decisions: DecisionItem[]; uncertainties: string[] }
export interface DecisionItemInput { text: string; rationale: string; owner: string | null; date: string | null; evidence_seqs: number[] }
export interface DecisionRegisterContentInput { decisions: DecisionItemInput[]; uncertainties: string[] }
export interface DecisionsArtifact {
  artifact_id: string; session_id: string; type: "decision_register";
  version: number; status: "completed" | "failed";
  content: DecisionRegisterContent | null; generated_content: DecisionRegisterContent | null;
  corrected: boolean; corrected_at: number | null;
  generation: { provider: string | null; model: string | null; prompt_version: number; started_at: number; completed_at: number | null; error: string | null } | null;
  error: string | null; created_at: number; updated_at: number;
}
export interface DecisionsVersionItem {
  version: number; status: "completed" | "failed"; corrected: boolean;
  generation: DecisionsArtifact["generation"]; created_at: number;
}

/** A single action item entry (Phase 2, Milestone 4). `owner`/`due_date` are null unless the transcript
 *  explicitly stated one -- same never-guess discipline as DecisionItem. `status` defaults to "open" and is
 *  only "done"/"cancelled" when the transcript's own cited evidence explicitly says so. */
export interface ActionItem {
  task: string; owner: string | null; due_date: string | null; status: "open" | "done" | "cancelled";
  evidence: Evidence[]; supported: boolean;
}
export interface ActionItemsContent { action_items: ActionItem[]; uncertainties: string[] }
export interface ActionItemInput { task: string; owner: string | null; due_date: string | null; status: "open" | "done" | "cancelled"; evidence_seqs: number[] }
export interface ActionItemsContentInput { action_items: ActionItemInput[]; uncertainties: string[] }
export interface ActionItemsArtifact {
  artifact_id: string; session_id: string; type: "action_items";
  version: number; status: "completed" | "failed";
  content: ActionItemsContent | null; generated_content: ActionItemsContent | null;
  corrected: boolean; corrected_at: number | null;
  generation: { provider: string | null; model: string | null; prompt_version: number; started_at: number; completed_at: number | null; error: string | null } | null;
  error: string | null; created_at: number; updated_at: number;
}
export interface ActionItemsVersionItem {
  version: number; status: "completed" | "failed"; corrected: boolean;
  generation: ActionItemsArtifact["generation"]; created_at: number;
}

/** A single risk/blocker entry (Phase 2, Milestone 5). `owner` is null unless the transcript explicitly
 *  stated one -- same never-guess discipline as DecisionItem/ActionItem. `impact_supported`/
 *  `mitigation_supported` are false when that free-text field could not be confirmed against the item's own
 *  cited evidence (the text itself is still preserved, only the trust flag changes). `status` defaults to
 *  "open" and is only "resolved" when the transcript's own cited evidence explicitly says so. */
export interface RiskItem {
  issue: string; kind: "risk" | "blocker"; impact: string; impact_supported: boolean;
  mitigation: string; mitigation_supported: boolean; owner: string | null; status: "open" | "resolved";
  evidence: Evidence[]; supported: boolean;
}
export interface RisksContent { risks: RiskItem[]; uncertainties: string[] }
export interface RiskItemInput {
  issue: string; kind: "risk" | "blocker"; impact: string; mitigation: string; owner: string | null;
  status: "open" | "resolved"; evidence_seqs: number[];
}
export interface RisksContentInput { risks: RiskItemInput[]; uncertainties: string[] }
export interface RisksArtifact {
  artifact_id: string; session_id: string; type: "risks_blockers";
  version: number; status: "completed" | "failed";
  content: RisksContent | null; generated_content: RisksContent | null;
  corrected: boolean; corrected_at: number | null;
  generation: { provider: string | null; model: string | null; prompt_version: number; started_at: number; completed_at: number | null; error: string | null } | null;
  error: string | null; created_at: number; updated_at: number;
}
export interface RisksVersionItem {
  version: number; status: "completed" | "failed"; corrected: boolean;
  generation: RisksArtifact["generation"]; created_at: number;
}

/** A single open question/dependency entry (Phase 2, Milestone 6). `responsible` follows the same never-guess
 *  discipline as DecisionItem/ActionItem/RiskItem's owner. `context`/`related_to`/`follow_up` are free text
 *  kept regardless, but flagged unconfirmed when they could not be grounded in the item's own cited evidence.
 *  `answer` is only ever non-empty when `resolution_status` is "resolved" -- an invented answer to a question
 *  the transcript never actually answered is this milestone's central honesty backstop. */
export interface OpenQuestionItem {
  question: string; kind: "question" | "dependency"; context: string; context_supported: boolean;
  related_to: string; related_to_supported: boolean; responsible: string | null;
  follow_up: string; follow_up_supported: boolean;
  resolution_status: "open" | "resolved"; answer: string; answer_supported: boolean;
  evidence: Evidence[]; supported: boolean;
}
export interface OpenQuestionsContent { open_questions: OpenQuestionItem[]; uncertainties: string[] }
export interface OpenQuestionItemInput {
  question: string; kind: "question" | "dependency"; context: string; related_to: string;
  responsible: string | null; follow_up: string; resolution_status: "open" | "resolved"; answer: string;
  evidence_seqs: number[];
}
export interface OpenQuestionsContentInput { open_questions: OpenQuestionItemInput[]; uncertainties: string[] }
export interface OpenQuestionsArtifact {
  artifact_id: string; session_id: string; type: "open_questions";
  version: number; status: "completed" | "failed";
  content: OpenQuestionsContent | null; generated_content: OpenQuestionsContent | null;
  corrected: boolean; corrected_at: number | null;
  generation: { provider: string | null; model: string | null; prompt_version: number; started_at: number; completed_at: number | null; error: string | null } | null;
  error: string | null; created_at: number; updated_at: number;
}
export interface OpenQuestionsVersionItem {
  version: number; status: "completed" | "failed"; corrected: boolean;
  generation: OpenQuestionsArtifact["generation"]; created_at: number;
}

/** One Ask-This-Meeting exchange (Phase 2, Milestone 7). Not a versioned artifact like the types above -- an
 *  append-only log entry, one per question asked; there is no "current version" or correction for a Q&A turn
 *  (see intelligence.py's module docstring). `answered` is never a bare trust of the model's own claim: it is
 *  false whenever `evidence` ends up empty after grounding, so `answer` is only ever non-empty when it is
 *  genuinely backed by real transcript lines. */
export interface AskTurn {
  turn_id: string; session_id: string; question: string; answer: string; answered: boolean;
  evidence: Evidence[]; error: string | null; created_at: number;
}

/** One of the six Meeting Templates (Phase 2, Milestone 8). Each template organizes the SAME transcript into
 *  a different, template-specific set of named fields -- `field_kinds` tells the UI, per field, whether its
 *  items are plain evidence-grounded "claims" (no owner/date) or "commitments" (may carry an owner/date, same
 *  never-guess discipline as DecisionItem/ActionItem). Versioned/correctable exactly like every other
 *  milestone's artifact, just parameterized by `template_name` in the URL instead of a fixed path. */
export type TemplateName = "sales_call" | "interview" | "sprint_planning" | "stand_up" | "customer_discovery" | "project_review";
export type TemplateFieldKind = "claims" | "commitments";
export interface TemplateItem {
  text: string; evidence: Evidence[]; supported: boolean;
  owner?: string | null; date?: string | null;   // present only on "commitments"-kind fields
}
export interface TemplateContent {
  template_name: string; field_kinds: Record<string, TemplateFieldKind>;
  fields: Record<string, TemplateItem[]>; uncertainties: string[];
}
export interface TemplateItemInput { text: string; owner: string | null; date: string | null; evidence_seqs: number[] }
export interface TemplateContentInput { fields: Record<string, TemplateItemInput[]>; uncertainties: string[] }
export interface TemplateArtifact {
  artifact_id: string; session_id: string; type: string;
  version: number; status: "completed" | "failed";
  content: TemplateContent | null; generated_content: TemplateContent | null;
  corrected: boolean; corrected_at: number | null;
  generation: { provider: string | null; model: string | null; prompt_version: number; started_at: number; completed_at: number | null; error: string | null } | null;
  error: string | null; created_at: number; updated_at: number;
}
export interface TemplateVersionItem {
  version: number; status: "completed" | "failed"; corrected: boolean;
  generation: TemplateArtifact["generation"]; created_at: number;
}

/** Evaluation feedback on a specific generated item (Phase 2, Milestone 9): a versioned artifact identified
 *  by `artifact_type`+`version` (same identity `correct()` targets), or an Ask This Meeting turn identified by
 *  `artifact_type: "ask"`+`turn_id` instead, since Ask has no version concept. Append-only, same shape choice
 *  as AskTurn -- feedback on one item is never a "correction" of another. */
export type FeedbackCategory = "incorrect" | "incomplete" | "unsupported" | "useful";
export interface FeedbackEntry {
  feedback_id: string; session_id: string; artifact_type: string; version: number | null; turn_id: string | null;
  category: FeedbackCategory; quote: string; note: string; created_at: number;
}
export interface FeedbackInput {
  artifact_type: string; version?: number; turn_id?: string; category: FeedbackCategory; quote?: string; note?: string;
}

/** Two numbered versions of the same versioned artifact, side by side (Phase 2, Milestone 9, requirement 7).
 *  `T` is whichever artifact's own content type (e.g. DecisionRegisterContent); both `a.content` and
 *  `b.content` use it, so the caller never has to re-derive the shape. */
export interface VersionCompareSide<T> {
  artifact_id: string; session_id: string; type: string; version: number; status: "completed" | "failed";
  content: T | null; generated_content: T | null; corrected: boolean; corrected_at: number | null;
  generation: unknown; created_at: number;
}
export interface VersionCompareResult<T> {
  artifact_id: string; session_id: string; type: string; a: VersionCompareSide<T>; b: VersionCompareSide<T>;
}

export interface SharedView {
  session_id: string; title: string; live: boolean; started_at: number | null; ended_at: number | null; transcript: string[];
  app_links: { deep_link: string; android_store: string | null; ios_store: string | null };
}

export interface AdminAnalytics {
  users: { total: number; verified: number; disabled: number; admins: number };
  sessions: { total: number; live: number; total_seconds: number; total_hours: number };
  subscriptions: { pro: number; free: number };
  revenue_usd: number;
  revenue_inr?: number;
  currency?: string;
  currency_symbol?: string;
}

export interface AdminUserItem {
  id: string;
  name: string;
  email: string;
  email_verified: boolean;
  is_admin: boolean;
  /** Set by the API: administrators and the signed-in caller cannot be disabled or demoted. */
  protected: boolean;
  disabled: boolean;
  created_at: number;
  plan: string;
  total_sessions: number;
  total_minutes: number;
}

export interface AdminSessionItem {
  session_id: string;
  owner_id: string | null;
  owner_email: string;
  title: string;
  started_at: number | null;
  ended_at: number | null;
  duration_seconds: number;
  sharing: boolean;
  live: boolean;
}

/** P3.3 Workstream C -- GET /v1/sessions/{id}/preparation. Read-only: a session's own existing artifacts
 *  and calendar association, assembled for preview. Never a generated substitute for missing data -- an
 *  unavailable section says so explicitly instead of being omitted. */
export interface MeetingPreparationCalendarContext {
  status: "none" | "confirmed";
  external_event_id?: string;
  title?: string;
  start?: string;
  end?: string;
  all_day?: boolean;
  time_zone?: string;
  attendee_count?: number;
  last_known_as_of?: number;
  connector_status?: string;
}
export interface MeetingPreparationArtifactSection {
  type: string;
  available: boolean;
  artifact_id?: string;
  session_id?: string;
  version?: number;
  status?: string;
  content?: Record<string, unknown> | null;
  generated_content?: Record<string, unknown> | null;
  corrected?: boolean;
  corrected_at?: number | null;
  generation?: unknown;
  error?: string | null;
  created_at?: number;
  updated_at?: number;
}
export interface MeetingPreparation {
  session_id: string;
  title: string;
  started_at: number | null;
  ended_at: number | null;
  calendar_context: MeetingPreparationCalendarContext;
  previous_meeting_context: { available: boolean; reason?: string };
  artifacts: Record<string, MeetingPreparationArtifactSection>;
}

/** P3.3 Workstream D -- a draft Jira issue-creation payload derived from one action item. Always
 *  `status: "pending_approval"` -- this project's frontend has no code path that can change it; there is no
 *  approve/execute endpoint for it to call. `suggested_owner` is explicitly NOT a resolved Jira assignee. */
export interface ActionProposal {
  _id: string;
  session_id: string;
  artifact_id: string;
  artifact_version: number;
  action_item_index: number;
  evidence_seqs: number[];
  connector_id: string;
  destination: string;
  operation: string;
  payload: { fields: Record<string, unknown> };
  suggested_owner: string | null;
  requesting_user_id: string;
  approving_user_id: string | null;
  approved_at: number | null;
  status: "pending_approval";
  external_provider_reference: string | null;
  idempotency_key: string;
  result_detail: unknown;
  created_at: number;
  updated_at: number;
}
export interface ActionProposalCreateInput {
  connector_id: string;
  artifact_version: number;
  action_item_index: number;
  project_key: string;
  issue_type: string;
  priority?: string;
  labels?: string[];
}
