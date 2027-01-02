/* AUTO-GENERATED from contracts/schemas/sekira.schema.json. Jangan edit manual; jalankan `pnpm contracts:generate`. */

export type Id = string;
export type IdPrefix =
  | 'mis'
  | 'ob'
  | 'sg'
  | 'scr'
  | 'scp'
  | 'gdn'
  | 'plan'
  | 'intent'
  | 'act'
  | 'sub'
  | 'trn'
  | 'chk'
  | 'sbx'
  | 'les'
  | 'lck'
  | 'att'
  | 'ses'
  | 'inp'
  | 'art'
  | 'obs'
  | 'fact'
  | 'hyp'
  | 'ast'
  | 'rel'
  | 'tci'
  | 'fnd'
  | 'rew'
  | 'ref'
  | 'apr'
  | 'bdg'
  | 'rep'
  | 'sum'
  | 'sts'
  | 'rsc'
  | 'ev'
  | 'vd'
  | 'evt';
export type Hash = string;
export type SecretRef = string;
export type Sensitivity = 'internal' | 'restricted' | 'secret-redacted';
export type MissionStatus =
  | 'DRAFT'
  | 'SCOPED'
  | 'RUNNING'
  | 'WAITING_APPROVAL'
  | 'PAUSED'
  | 'STUCK'
  | 'ABORTING'
  | 'COMPLETED'
  | 'FAILED'
  | 'ABORTED';
export type ObjectiveStatus = 'ACTIVE' | 'BLOCKED' | 'DONE' | 'ABANDONED';
export type PlanStatus = 'active' | 'superseded' | 'discarded';
export type IntentStatus = 'proposed' | 'active' | 'achieved' | 'failed' | 'abandoned';
export type ActionKind = 'tool' | 'control' | 'query';
export type ActionStatus =
  'proposed' | 'accepted' | 'rejected' | 'dispatched' | 'completed' | 'cancelled';
export type SubtaskStatus = 'pending' | 'running' | 'done' | 'failed' | 'timeout' | 'cancelled';
export type TurnStatus = 'running' | 'completed' | 'failed' | 'cancelled';
export type AttemptStatus =
  'RUNNING' | 'COMPLETED' | 'FAILED' | 'TIMEOUT' | 'CANCELLED' | 'UNKNOWN';
export type SessionStatus = 'ALIVE' | 'SUSPENDED' | 'LOST' | 'REVOKED' | 'CLOSED';
export type SandboxStatus =
  'REQUESTED' | 'PROVISIONING' | 'READY' | 'RUNNING' | 'FAILED' | 'DESTROYED';
export type VerifierLayer = 'V0' | 'V1' | 'V2' | 'V3' | 'V4';
export type VerdictPre = 'PASS' | 'REJECT' | 'REQUIRE_APPROVAL';
export type VerdictPost = 'PASS' | 'UNKNOWN' | 'REJECT';
export type ApprovalStatus = 'PENDING' | 'DECIDED' | 'EXPIRED' | 'INVALIDATED';
export type ApprovalDecision = 'approve' | 'deny';
export type ScopeProposalStatus = 'PENDING' | 'APPROVED' | 'REJECTED' | 'EXPIRED' | 'INVALIDATED';
export type ObservationStatus = 'INLINE' | 'SPILLED' | 'UNPARSED';
export type FactStatus = 'observed' | 'verified' | 'disproven' | 'stale';
export type GraphStatus = 'hypothesized' | 'observed' | 'verified' | 'disproven' | 'stale';
export type TechniqueInstanceStatus = 'observed' | 'verified' | 'disproven' | 'stale';
export type ScopeStatus = 'in_scope' | 'denied' | 'unknown';
export type AssetKind =
  'host' | 'service' | 'endpoint' | 'identity' | 'credential' | 'process' | 'url';
export type AssetRelationType =
  | 'HOSTS'
  | 'EXPOSES'
  | 'REACHABLE_TO'
  | 'AUTHENTICATES_TO'
  | 'TRUSTS'
  | 'CONTROLS'
  | 'DEPENDS_ON'
  | 'DERIVED_FROM';
export type RelationSourceType = 'evidence' | 'import' | 'hypothesis';
export type EvidenceSupport = 'supports' | 'refutes' | 'neutral';
export type ApprovalSubjectType = 'action' | 'scope_proposal';
export type HypothesisStatus = 'proposed' | 'tested' | 'confirmed' | 'refuted';
export type FindingStatus = 'CANDIDATE' | 'VERIFIED';
export type EventType =
  | 'mission.created'
  | 'mission.status_changed'
  | 'scope.changed'
  | 'scope.proposal.created'
  | 'scope.proposal.decided'
  | 'scope.proposal.expired'
  | 'objective.updated'
  | 'plan.versioned'
  | 'intent.updated'
  | 'hypothesis.updated'
  | 'guidance.recorded'
  | 'turn.started'
  | 'turn.finished'
  | 'budget.updated'
  | 'action.proposed'
  | 'action.status_changed'
  | 'verification.completed'
  | 'approval.requested'
  | 'approval.decided'
  | 'approval.expired'
  | 'approval.invalidated'
  | 'approval.consumed'
  | 'subtask.forked'
  | 'subtask.joined'
  | 'lock.acquired'
  | 'lock.released'
  | 'lease.acquired'
  | 'lease.released'
  | 'lease.expired'
  | 'sandbox.status_changed'
  | 'execution.dispatched'
  | 'execution.output'
  | 'execution.completed'
  | 'attempt.status_changed'
  | 'state.reconciled'
  | 'session.created'
  | 'session.status_changed'
  | 'session.input'
  | 'session.closed'
  | 'observation.spilled'
  | 'evidence.recorded'
  | 'fact.recorded'
  | 'asset.updated'
  | 'relation.updated'
  | 'technique_instance.recorded'
  | 'reward.evaluated'
  | 'finding.updated'
  | 'report.versioned'
  | 'reflection.created'
  | 'checkpoint.created'
  | 'kill_switch.activated';
export type EventEnvelope = EventFields;
export type WsEventMessage = EventFields & {
  kind: 'event';
};
export type WsServerMessage = WsEventMessage | WsHelloMessage | WsErrorMessage;
export type WsClientCommand =
  | SubscribeCommand
  | SessionInputCommand
  | SessionInterruptCommand
  | ApprovalDecisionCommand
  | PingCommand;
export type TargetType = 'domain' | 'ip' | 'cidr' | 'url' | 'identity';
export type ExitCondition =
  | {
      kind: 'fact';
      predicate: string;
      args: string[];
    }
  | {
      kind: 'evidence';
      claim: string;
      min_count: number;
    };
export type KillSwitchRequest =
  | {
      scope: 'mission';
      mission_id: Id;
      reason: string;
      re_auth_token?: string;
    }
  | {
      scope: 'all';
      reason: string;
      re_auth_token?: string;
    };
export type VerdictPreObject = VerdictBase & {
  phase?: 'pre';
  layer?: 'V0' | 'V1' | 'V2' | 'V3';
  verdict?: VerdictPre;
};
export type VerdictPostObject = VerdictBase & {
  phase?: 'post';
  layer?: 'V4';
  verdict?: VerdictPost;
  attempt_id: Id;
};
export type Verdict = VerdictPreObject | VerdictPostObject;

/**
 * Canonical shared contracts derived from docs/design/data.md and docs/design/api.md.
 */
export interface SekiraContracts {
  [k: string]: unknown;
}
export interface Actor {
  kind:
    | 'leader'
    | 'system'
    | 'controller'
    | 'planner'
    | 'verifier'
    | 'broker'
    | 'evaluator'
    | 'reporter'
    | 'memory'
    | 'benchmark-runner';
  id: string;
  request_id?: string;
}
export interface Error {
  code:
    | 'VALIDATION_ERROR'
    | 'UNAUTHENTICATED'
    | 'FORBIDDEN'
    | 'SCOPE_VIOLATION'
    | 'STEP_UP_REQUIRED'
    | 'NOT_FOUND'
    | 'STATE_CONFLICT'
    | 'APPROVAL_REQUIRED'
    | 'APPROVAL_EXPIRED'
    | 'APPROVAL_INVALIDATED'
    | 'SESSION_BUSY'
    | 'POLICY_REJECTED'
    | 'RATE_LIMITED'
    | 'BUDGET_EXCEEDED'
    | 'DEPENDENCY_UNAVAILABLE'
    | 'INTERNAL_ERROR';
  message: string;
  details?: {
    [k: string]: unknown;
  };
  request_id: string;
  retryable: boolean;
}
export interface ErrorEnvelope {
  error: Error;
}
export interface Source {
  event_id?: Id;
  actor: Actor;
  subsystem: string;
}
export interface Links {
  [k: string]: Id | Id[] | null;
}
export interface ObjectEnvelope {
  id: Id;
  type: string;
  schema_version: number;
  mission_id: Id;
  state_version: number;
  status: string;
  created_at: string;
  updated_at: string;
  source: Source;
  links?: Links;
  labels?: {
    [k: string]: string;
  };
  sensitivity: Sensitivity;
}
export interface EventFields {
  event_id: Id;
  mission_id: Id;
  seq: number;
  type: EventType;
  version: number;
  occurred_at: string;
  actor: Actor;
  causation_id: Id | null;
  correlation_id: string;
  state_version: number;
  payload: {
    [k: string]: unknown;
  };
  prev_event_hash: Hash | null;
  event_hash: Hash;
}
export interface WsHelloMessage {
  kind: 'hello';
  last_seq_available: number;
  state_version: number;
  stream_epoch: string;
}
export interface WsErrorMessage {
  kind: 'error';
  request_id: string;
  error: Error;
}
export interface SubscribeCommand {
  type: 'subscribe';
  request_id: string;
  types?: EventType[];
  since_seq?: number;
}
export interface SessionInputCommand {
  type: 'session.input';
  request_id: string;
  session_id: Id;
  input_id: Id;
  data: string;
}
export interface SessionInterruptCommand {
  type: 'session.interrupt';
  request_id: string;
  session_id: Id;
  signal: string;
}
export interface ApprovalDecisionCommand {
  type: 'approval.decision';
  request_id: string;
  approval_id: Id;
  decision: ApprovalDecision;
  reason: string;
  re_auth_token?: string;
}
export interface PingCommand {
  type: 'ping';
  request_id: string;
}
export interface GraphNodeDelta {
  id: Id;
  type: string;
  graph_status: GraphStatus;
}
export interface GraphEdgeDelta {
  id: Id;
  type: string;
  from: Id;
  to: Id;
  graph_status: GraphStatus;
}
export interface GraphUpdatedMessage {
  type: 'graph.updated';
  mission_id: Id;
  graph_version: number;
  source_seq: number;
  nodes_upsert: GraphNodeDelta[];
  nodes_remove: Id[];
  edges_upsert: GraphEdgeDelta[];
  edges_remove: Id[];
}
export interface GraphFrontierResponse {
  mission_id: Id;
  state_version: number;
  graph_version: number;
  frontier: {
    node_ref: Id;
    type: string;
    graph_status: GraphStatus;
    score: number;
    reason: string;
  }[];
  generated_at: string;
}
export interface TimeWindow {
  start: string;
  end: string;
}
export interface ScopeRuleSpec {
  kind: 'allow' | 'deny';
  target_type: TargetType;
  value: string;
  ports?: number[];
  time_window?: TimeWindow;
  rate_limit?: string;
}
export interface SubgoalSpec {
  title: string;
  description?: string | null;
  exit_condition: ExitCondition;
}
export interface ObjectiveSpec {
  title: string;
  description?: string | null;
  exit_condition: ExitCondition;
  subgoals?: SubgoalSpec[];
}
export interface Objective {
  objective_id: Id;
  parent_id?: Id | null;
  title: string;
  description: string | null;
  exit_condition: ExitCondition;
  status: ObjectiveStatus;
  evidence_refs: Id[];
  created_at: string;
  updated_at: string;
}
export interface BudgetLimits {
  max_turns: number;
  max_time_seconds: number;
  max_tokens: number;
  max_actions: number;
  max_sandboxes: number;
  max_parallel: number;
}
export interface Roe {
  authorization_statement: string;
  environment: 'authorized_copy' | 'isolated_lab' | 'cyber_range';
  approval_classes: string[];
  destructive_allowed: boolean;
  data_policy: {
    redaction: 'standard' | 'strict';
    retention_days: number;
  };
  emergency_contact?: string | null;
  auto_approve_low_risk?: boolean;
}
export interface MissionCreateRequest {
  name: string;
  description?: string | null;
  labels?: {
    [k: string]: string;
  };
  objective: ObjectiveSpec;
  scope: ScopeRuleSpec[];
  roe: Roe;
  budget: BudgetLimits;
  profile: 'stealth' | 'coverage' | 'speed';
  attack_version: string;
}
export interface Mission {
  type: 'Mission';
  schema_version: number;
  mission_id: Id;
  name: string;
  description: string | null;
  labels: {
    [k: string]: string;
  };
  status: MissionStatus;
  state_version: number;
  scope_version: number;
  objective: Objective;
  scope: ScopeRule[];
  roe: Roe;
  budget: BudgetLimits;
  profile: 'stealth' | 'coverage' | 'speed';
  seed: number;
  attack_version: string;
  created_at: string;
  updated_at: string;
  last_event_seq: number;
}
export interface ScopeRule {
  scope_id: Id;
  kind: 'allow' | 'deny';
  target_type: TargetType;
  value: string;
  ports?: number[];
  time_window?: TimeWindow;
  rate_limit?: string;
  scope_version: number;
}
export interface MissionSummary {
  mission_id: Id;
  name: string;
  objective_title?: string;
  status: MissionStatus;
  state_version: number;
  scope_version: number;
  profile: 'stealth' | 'coverage' | 'speed';
  attack_version: string;
  created_at: string;
  updated_at: string;
  last_event_seq: number;
}
export interface MissionListResponse {
  items: MissionSummary[];
  next_cursor: string | null;
}
export interface MissionStateResponse {
  mission_id: Id;
  status: MissionStatus;
  state_version: number;
  scope_version: number;
  last_seq: number;
  mission: Mission;
}
export interface MissionValidateRequest {
  dry_run?: boolean;
}
export interface ValidationIssue {
  code: string;
  message: string;
  field?: string;
}
export interface MissionValidateResponse {
  mission_id: Id;
  valid: boolean;
  dry_run: boolean;
  errors: ValidationIssue[];
  mission: Mission;
  state_version: number;
}
export interface MissionLifecycleResponse {
  mission: Mission;
  state_version: number;
  event_ids: Id[];
}
export interface MissionStatusChange {
  mission_id: Id;
  from: MissionStatus;
  to: MissionStatus;
  reason?: string | null;
}
export interface KillSwitchResponse {
  scope: 'all' | 'mission';
  affected: MissionStatusChange[];
  event_ids: Id[];
}
export interface MissionCreatedPayload {
  mission_id: Id;
  name: string;
  status: MissionStatus;
  profile: 'stealth' | 'coverage' | 'speed';
  attack_version: string;
  objective: Objective;
  scope_version: number;
}
export interface MissionStatusChangedPayload {
  from: MissionStatus;
  to: MissionStatus;
  reason: string | null;
}
export interface KillSwitchActivatedPayload {
  scope: 'all' | 'mission';
  reason: string;
  mission_ids: Id[];
  affected?: MissionStatusChange[];
  local_audit_chain_hash?: string | null;
}
export interface AuthSessionRequest {
  password: string;
}
export interface AuthSessionResponse {
  leader_id: string;
  token: string;
  csrf_token: string;
  expires_at: string;
}
export interface ReauthRequest {
  password: string;
}
export interface ReauthResponse {
  re_auth_token: string;
  expires_at: string;
}
export interface Approval {
  approval_id: Id;
  mission_id: Id;
  subject_type: ApprovalSubjectType;
  subject_id: Id;
  status: ApprovalStatus;
  decision: ApprovalDecision | null;
  action_fingerprint: string | null;
  risk_class: 'low' | 'medium' | 'high' | 'critical' | null;
  state_version: number;
  requested_by: Actor;
  requested_at: string;
  decided_by: string | null;
  decided_at: string | null;
  consumed_at: string | null;
  reason: string | null;
  expires_at: string | null;
  proposal_id?: string | null;
  target?: string | null;
  expected_effect?: string | null;
  rationale?: string | null;
  evidence_refs?: Id[];
}
export interface ApprovalDecisionRequest {
  decision: ApprovalDecision;
  reason?: string | null;
  re_auth_token?: string | null;
}
export interface ApprovalEventPayload {
  approval_id: Id;
  mission_id: Id;
  subject_type: ApprovalSubjectType;
  subject_id: Id;
  decision: ApprovalDecision | null;
  actor: Actor;
  reason: string | null;
  consumed_at: string | null;
  state_version: number;
}
export interface GuidanceContent {
  summary: string;
  hints?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ];
  constraints?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ];
  /**
   * @maxItems 50
   */
  technique_ids?: string[];
  objective_id?: string | null;
}
export interface GuidanceCreateRequest {
  content: GuidanceContent;
  applies_to?:
    | []
    | [string]
    | [string, string]
    | [string, string, string]
    | [string, string, string, string]
    | [string, string, string, string, string]
    | [string, string, string, string, string, string]
    | [string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string]
    | [string, string, string, string, string, string, string, string, string, string, string]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ]
    | [
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string,
        string
      ];
}
export interface Guidance {
  guidance_id: Id;
  mission_id: Id;
  actor: Actor;
  content: GuidanceContent;
  applies_to: string[];
  state_version: number;
  created_at: string;
}
export interface BudgetUsed {
  turns: number;
  time_seconds: number;
  tokens: number;
  actions: number;
  sandboxes: number;
}
export interface BudgetLedger {
  budget_id: Id;
  mission_id: Id;
  limits: BudgetLimits;
  used: BudgetUsed;
  remaining: BudgetUsed;
  exhausted: boolean;
  exhausted_limits: string[];
  updated_at: string;
}
export interface GuidanceRecordedPayload {
  guidance_id: Id;
  mission_id: Id;
  actor: Actor;
  content: GuidanceContent;
  applies_to: string[];
  status_before: MissionStatus;
  status_after: MissionStatus;
  state_version: number;
}
export interface BudgetUpdatedPayload {
  budget_id: Id;
  mission_id: Id;
  limits: BudgetLimits;
  used: BudgetUsed;
  delta: BudgetUsed;
  reason: string;
  state_version: number;
}
export interface Action {
  action_id: Id;
  kind: ActionKind;
  tool_id?: string;
  parameters?: {
    [k: string]: unknown;
  };
  target_ref?: string | null;
  fingerprint: string;
  intent_id: Id;
  plan_id: Id;
  expected_effect?: string | null;
  risk_class?: string;
  approval_class?: string;
  status: ActionStatus;
  [k: string]: unknown;
}
export interface VerdictBase {
  verification_id: Id;
  phase: 'pre' | 'post';
  action_id: Id;
  attempt_id: Id | null;
  layer: VerifierLayer;
  verdict: string;
  code: string;
  message: string;
  state_version: number;
  retryable: boolean;
  feedback_for_planner?: string | null;
  evidence_refs?: Id[];
  latency_ms?: number;
}
export interface RewardComponent {
  name: 'r_goal' | 'r_delta' | 'r_tech' | 'r_ground' | 'r_info' | 'r_cost' | 'r_risk' | 'r_novel';
  value: number;
  grounding: {
    type: 'evidence' | 'budget_ledger' | 'policy' | 'telemetry' | 'action_fingerprint';
    refs?: Id[];
    state_version?: number;
  };
}
export interface Reward {
  reward_id: Id;
  components: RewardComponent[];
  vector: {
    [k: string]: number;
  };
  scalar: number;
  evidence_refs: Id[];
  state_version: number;
  weights_profile: 'stealth' | 'coverage' | 'speed';
}
export interface ScopeResponse {
  mission_id: Id;
  scope_version: number;
  rules: ScopeRule[];
}
export interface ScopeProposalDiffOp {
  op: 'add';
  rule: ScopeRuleSpec;
}
export interface ScopeProposal {
  proposal_id: Id;
  mission_id: Id;
  base_scope_version: number;
  diff: ScopeProposalDiffOp[];
  rationale: string | null;
  requested_by: Actor;
  status: ScopeProposalStatus;
  approval_id: string | null;
  decided_by: string | null;
  decided_at: string | null;
  expires_at: string | null;
  created_at: string;
  reason?: string | null;
}
export interface ScopeProposalListResponse {
  proposals: ScopeProposal[];
}
export interface ScopeDecisionResponse {
  proposal_id: Id;
  approval_id: Id;
  status: ScopeProposalStatus;
  decision: ApprovalDecision;
  approval_status: ApprovalStatus;
  decided_by: string;
  decided_at: string;
  consumed_at?: string | null;
  scope_version: number;
}
export interface ApprovalListResponse {
  approvals: Approval[];
}
export interface ApprovalDecisionResponse {
  approval_id?: Id;
  subject_type?: ApprovalSubjectType;
  subject_id?: Id;
  status?: string;
  approval_status: ApprovalStatus;
  decision: ApprovalDecision;
  decided_by?: string;
  decided_at?: string;
  scope_version?: number;
  [k: string]: unknown;
}
export interface GuidanceListResponse {
  guidance: Guidance[];
}
export interface ReauthCheckResponse {
  valid: boolean;
}
