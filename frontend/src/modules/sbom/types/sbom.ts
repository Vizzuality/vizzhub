export type SbomFormat = 'cyclonedx' | 'spdx';
export type CoverageStatus = 'ok' | 'missing' | 'never';
export type EnvironmentKind = 'production' | 'staging';
export type HitSource = 'image' | 'platform';
export type Fidelity = 'exact' | 'rebuilt' | 'approximated';
export type EnvironmentTarget = 'production' | 'staging' | 'ignored';
export type EnvironmentMode = 'action' | 'collector';

export interface SearchHit {
  project_id: string;
  project_name: string;
  component: string;
  environment: string;
  package: string;
  version: string | null;
  type: string;
  purl: string | null;
  commit_sha: string;
  image: string;
  digest: string;
  received_at: string;
  is_current: boolean;
  environment_kind: EnvironmentKind;
  source: HitSource;
  version_known: boolean;
  fidelity: Fidelity;
}

export interface SearchResult {
  items: SearchHit[];
  total: number;
  truncated: boolean;
}

export interface DocumentSummary {
  id: string;
  component: string;
  environment: string;
  environment_kind: EnvironmentKind;
  image: string;
  digest: string;
  commit_sha: string;
  ref: string;
  workflow_run_url: string;
  generator: string | null;
  received_at: string;
  component_count: number;
  counts_by_type: Record<string, number>;
  licenses: Record<string, unknown>[];
  is_current: boolean;
  fidelity: Fidelity;
}

export interface SbomComponent {
  name: string;
  version: string | null;
  type: string;
  purl: string | null;
  licenses: string[];
}

export interface SbomPageResult<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ComponentFilters {
  search?: string;
  type?: string;
  license?: string;
  page?: number;
  page_size?: number;
}

export interface CoverageRow {
  project_id: string;
  project_name: string;
  github_repo: string;
  repo_renamed_to: string | null;
  last_deploy_at: string | null;
  last_sbom_at: string | null;
  status: CoverageStatus;
  staging_status: CoverageStatus | null;
  staging_last_deploy_at: string | null;
  staging_last_sbom_at: string | null;
  fidelity: Fidelity | null;
  open_findings: number;
  policy_checked: boolean;
  policy_scope: 'deployed' | 'repository' | null;
}

export interface PlatformService {
  id: string;
  project_id: string;
  name: string;
  version: string | null;
  provider: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface PlatformServiceInput {
  name: string;
  version: string | null;
  provider: string | null;
  notes: string | null;
}

export interface EnvironmentName {
  id: string;
  name: string;
  target: EnvironmentTarget | null;
  mode: EnvironmentMode;
  deploy_count: number;
  first_seen_at: string;
  last_seen_at: string;
}

export interface EnvironmentMappingInput {
  target: EnvironmentTarget | null;
  mode: EnvironmentMode;
}

/** rebuild: build the Dockerfile; lockfiles: no build, scan the context's lockfiles. */
export type CollectorSource = 'rebuild' | 'lockfiles';

export interface CollectorComponent {
  id: string;
  name: string;
  context: string;
  dockerfile: string;
  target: string | null;
  source: CollectorSource;
}

export interface CollectorComponentInput {
  name: string;
  context: string;
  dockerfile: string;
  target: string | null;
  source: CollectorSource;
}

export type PolicyStatus = 'upcoming' | 'open' | 'overdue' | 'excepted' | 'resolved';
export type PolicyRule =
  | 'prohibited_library'
  | 'openssl_1'
  | 'unsupported_runtime'
  | 'unsupported_base_system';
export type PolicySource = 'deployed' | 'repository';
export type PolicyExceptionStatus = 'pending' | 'approved' | 'rejected';

export interface PolicyFinding {
  id: string;
  project_id: string;
  project_name: string;
  rule: PolicyRule;
  subject: string;
  detected_version: string | null;
  locations: unknown[];
  source: PolicySource;
  status: PolicyStatus;
  first_detected_at: string;
  deadline_at: string;
  days_left: number | null;
  exception_id: string | null;
}

export interface PolicyException {
  id: string;
  project_id: string;
  project_name: string;
  rule: PolicyRule;
  subject: string;
  reason: string;
  compensating_measures: string;
  requested_by_id: string | null;
  requested_by_name: string | null;
  requested_at: string;
  status: PolicyExceptionStatus;
  decided_by_id: string | null;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
  expires_at: string | null;
  active: boolean;
}

export interface PolicyUndetermined {
  subject: string;
  looked_at: string[];
}

export interface PolicyProjectStatus {
  project_id: string;
  project_name: string;
  last_run_at: string | null;
  ok: boolean;
  error: string | null;
  undetermined: PolicyUndetermined[];
}

export interface PolicyUncheckedProject {
  project_id: string;
  project_name: string;
  reason: 'no_repository' | 'not_run';
}

export interface PolicyRunStatus {
  last_run_at: string | null;
  failed: PolicyProjectStatus[];
  not_checked: PolicyUncheckedProject[];
}

export interface ProjectPolicy {
  findings: PolicyFinding[];
  exceptions: PolicyException[];
  status: PolicyProjectStatus | null;
}

export interface PolicyFindingFilters {
  status?: PolicyStatus;
  rule?: PolicyRule;
  source?: PolicySource;
  project_id?: string;
}

export interface ExceptionRequestInput {
  rule: PolicyRule;
  subject: string;
  reason: string;
  compensating_measures: string;
}

export interface ExceptionDecisionInput {
  note: string | null;
  expires_at: string | null;
}

export interface ProhibitedLibrary {
  id: string;
  ecosystem: string;
  name: string;
  replacement: string;
  reason: string;
  origin: string;
  added_at: string;
  added_by_name: string | null;
}

export interface SupportWindow {
  component: string;
  line: string;
  end_of_support: string | null;
  source: string;
  in_use: boolean;
}

export interface WindowComponentFreshness {
  component: string;
  refreshed_at: string | null;
  stale: boolean;
}

export interface PolicyCatalog {
  prohibited: ProhibitedLibrary[];
  windows: SupportWindow[];
  window_components: WindowComponentFreshness[];
  windows_refreshed_at: string | null;
  windows_stale: boolean;
}

export interface CandidateSignal {
  kind: string;
  detail?: string;
  url?: string | null;
}

export interface CandidateProject {
  project_id: string;
  project_name: string;
}

export type CandidateStatus = 'pending' | 'approved' | 'dismissed' | 'all';

export interface PolicyCandidate {
  id: string;
  ecosystem: string;
  name: string;
  signals: CandidateSignal[];
  evidence: string[];
  projects: CandidateProject[];
  status: string;
  first_seen_at: string;
  decided_at: string | null;
  decided_by_name: string | null;
  note: string | null;
}

export interface CatalogChange {
  at: string;
  actor_name: string | null;
  origin: HistoryOrigin;
  action: string;
  subject: string;
  detail: string;
}

export type HistoryKind = 'libraries' | 'candidates' | 'windows';
export type HistoryOrigin = 'people' | 'refresh';

export interface CatalogHistoryQuery {
  page: number;
  kind?: HistoryKind;
  origin?: HistoryOrigin;
  q?: string;
}

export interface CatalogHistoryPage {
  items: CatalogChange[];
  total: number;
}

export interface CandidateApprovalInput {
  replacement: string;
  note: string | null;
}

export interface CandidateDismissalInput {
  note: string;
}

export interface ProhibitedLibraryInput {
  ecosystem: 'npm' | 'pypi';
  name: string;
  replacement: string;
  reason: string;
}
