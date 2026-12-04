export type Channel = "telegram" | "instagram_reels" | "blog" | "youtube";
export type CategorySlug = string;
export type ContentProfile = "ai" | "academic";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface Category {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  content_profile: ContentProfile;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface Keyword {
  id: string;
  category_id: string;
  keyword: string;
  language: string;
  target_source: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface Course {
  id: string;
  department: string;
  title: string;
  description: string | null;
  url: string | null;
  course_type: string;
  category_id: string | null;
  related_keywords: string[];
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface Workflow {
  id: string;
  workflow_type: string;
  discovery_cycle_id: string | null;
  status: string;
  progress: number;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
  extra_metadata: Record<string, unknown>;
  created_at: string;
}

export interface Cycle {
  id: string;
  name: string | null;
  description: string | null;
  status: string;
  workspace_category_id: string | null;
  workspace_category_slug: string | null;
  workspace_category_name: string | null;
  created_by: string | null;
  target_ai_count: number;
  target_academic_count: number;
  category_targets: Record<string, number>;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
  extra_metadata: Record<string, unknown>;
  created_at: string;
}

export interface CycleStats {
  sources_total: number;
  sources_processed: number;
  opportunities_total: number;
  topics_total: number;
  topics_approved: number;
  topics_pending: number;
  selections_total: number;
  content_total: number;
  content_approved: number;
  content_pending_review: number;
  pending_actions: number;
  progress_percent: number;
  current_stage: string;
  last_activity: string | null;
}

export interface CycleOverview extends Cycle {
  stats: CycleStats;
}

export interface TopicSource {
  id: string;
  url: string;
  title: string | null;
  snippet: string | null;
  provider: string;
  source_metadata: Record<string, unknown>;
  created_at: string;
}

export interface Topic {
  id: string;
  discovery_cycle_id: string;
  category_id: string;
  category_slug: string;
  category_name: string;
  title: string;
  normalized_title: string;
  description: string | null;
  original_keyword: string | null;
  scores: Record<string, number>;
  overall_score: number;
  selected_channels: string[] | null;
  recommendation_reason: string | null;
  content_angle: string | null;
  long_form_suitability: string;
  long_form_score: number;
  status: string;
  source_metadata: Record<string, unknown>;
  sources: TopicSource[];
  created_at: string;
  updated_at: string;
}

export interface CategoryProgress {
  slug: string;
  name: string;
  category_id: string | null;
  target: number;
  discovered: number;
  shortage: number;
}

export interface DiscoveryProgress {
  cycle_id: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
  categories: CategoryProgress[];
  total_discovered: number;
  total_target: number;
  workflow: Workflow | null;
}

export interface ApprovalRead {
  topic_id: string;
  topic_title: string;
  category_slug: string;
  decision: string;
  reviewer_id: string;
  review_note: string | null;
  reviewed_at: string;
}

export interface TopicChannelsResponse {
  topic_id: string;
  selected_channels: string[];
}

export interface TopicDecisionResponse {
  topic_id: string;
  status: string;
  decision: string;
  selected_channels: string[];
  research_workflow_id: string | null;
  generation_workflow_id: string | null;
  generation_started: boolean;
  research_started: boolean;
  note: string | null;
}

export interface ApprovalStatus {
  cycle_id: string;
  required: Record<string, number>;
  approved: Record<string, number>;
  rejected: Record<string, number>;
  needs_review: Record<string, number>;
  pending: Record<string, number>;
  total_approved: number;
  is_complete: boolean;
  approvals: ApprovalRead[];
}

export interface ApprovalValidation {
  valid: boolean;
  required: Record<string, number>;
  approved: Record<string, number>;
  total_approved: number;
  errors: string[];
  warnings: string[];
}

export interface ApprovalSubmitResponse extends ApprovalStatus {
  research_workflow_id: string | null;
  advanced: boolean;
}

export interface SelectedTopic {
  id: string;
  title: string;
  category_id: string;
  category_slug: string;
  overall_score: number;
  long_form_suitability: string;
  status: string;
}

export interface Selection {
  cycle_id: string;
  selection_type: "reels" | "long_form";
  submitted: boolean;
  required: Record<string, number>;
  selected: Record<string, number>;
  total_selected: number;
  topics: SelectedTopic[];
  selected_at: string | null;
}

export interface SelectionValidation {
  selection_type: string;
  valid: boolean;
  submitted: boolean;
  required: Record<string, number>;
  selected: Record<string, number>;
  total_selected: number;
  errors: string[];
  warnings: string[];
}

export interface CitedStatement {
  statement: string;
  source_indexes: number[];
  value?: string | null;
}

export interface ResearchBrief {
  id: string;
  topic_id: string;
  topic_title: string;
  category_slug: string;
  research_run_id: string;
  version: number;
  summary: string;
  why_matters: string | null;
  key_facts: CitedStatement[];
  claims: CitedStatement[];
  evidence: CitedStatement[];
  examples: string[];
  statistics: CitedStatement[];
  audience_questions: string[];
  content_angle: string | null;
  course_reference: Record<string, unknown> | null;
  sources: Array<Record<string, unknown>>;
  structured_data: Record<string, unknown>;
  validation_status: string;
  limitations: string[];
  created_at: string;
  updated_at: string;
}

export interface ResearchTopicStatus {
  topic_id: string;
  topic_title: string;
  category_slug: string;
  status: string;
  brief_version: number | null;
  source_count: number;
  error_message: string | null;
}

export interface ResearchProgress {
  cycle_id: string;
  total_approved: number;
  completed: number;
  partial: number;
  failed: number;
  pending: number;
  topics: ResearchTopicStatus[];
  workflow: Workflow | null;
}

export interface ResearchPlanCaps {
  sources_per_topic: number;
  rss_sources_per_topic: number;
  youtube_sources_per_topic: number;
  search_max_credits_per_run: number;
  max_supplementary_queries: number;
  min_extracted_sources: number;
  min_independent_sources: number;
}

export interface ResearchTopicPlan {
  topic_id: string;
  title: string;
  category_slug: string;
  brief_version: number;
  primary_sources: number;
  rss_feeds_enabled: number;
  youtube_enabled: boolean;
  web_search_queries: string[];
  cache: { enabled: boolean; available_hits: number; ttl_days: number };
  caps: ResearchPlanCaps;
}

export interface ResearchCyclePlan {
  cycle_id: string;
  approved_topics: number;
  total_topics: number;
  caps: ResearchPlanCaps;
  stages: Array<{ key: string; label: string; detail: string }>;
  topics: ResearchTopicPlan[];
}

export interface ResearchGapItem {
  kind: string;
  reason: string;
  detail: string;
}

export interface ResearchTopicGaps {
  topic_id: string;
  title: string;
  brief_version: number | null;
  has_run: boolean;
  evidence?: { total_sources: number; extracted: number; snippet_only: number; distinct_domains: number };
  gaps: ResearchGapItem[];
  supplementary_cap: number;
}

export interface ResearchCycleGaps {
  cycle_id: string;
  approved_topics: number;
  topics: ResearchTopicGaps[];
}

export interface QualityCheck {
  id: string;
  content_item_id: string;
  status: string;
  checks: Array<{ id: string; label: string; status: string; details: string | null }>;
  explanation: string | null;
  suggested_corrections: string[];
  created_at: string;
}

export interface ContentItem {
  id: string;
  content_package_id: string;
  discovery_cycle_id: string;
  topic_id: string;
  topic_title: string;
  category_slug: string;
  category_name: string;
  channel: Channel;
  status: string;
  title: string | null;
  body: string;
  structured_output: Record<string, unknown>;
  prompt_name: string;
  prompt_version: number;
  generation_model: string | null;
  generation_provider: string | null;
  token_usage: Record<string, number>;
  content_hash: string;
  research_brief_id: string | null;
  research_brief_version: number | null;
  reviewed_by: string | null;
  review_note: string | null;
  reviewed_at: string | null;
  error_message: string | null;
  revision_count: number;
  publication_status: string;
  published_at: string | null;
  publication_reference: string | null;
  latest_quality: QualityCheck | null;
  created_at: string;
  updated_at: string;
}

export interface ContentPackage {
  id: string;
  topic_id: string;
  topic_title: string;
  category_slug: string;
  category_name: string;
  research_brief_id: string | null;
  research_brief_version: number | null;
  status: string;
  channels: Channel[];
  item_statuses: Record<string, string>;
  created_at: string;
  updated_at: string;
}

export interface ChannelProgress {
  expected: number;
  total: number;
  ready: number;
  by_status: Record<string, number>;
}

export interface ContentProgress {
  cycle_id: string;
  expected_total: number;
  generated_total: number;
  ready_total: number;
  failed_total: number;
  expected_by_channel: Record<string, number>;
  totals: Record<string, number>;
  by_channel: Record<string, ChannelProgress>;
  is_complete: boolean;
  workflow: Workflow | null;
}

export interface QualitySummary {
  cycle_id: string;
  items: number;
  checks: number;
  passed: number;
  failed: number;
  not_checked: number;
  dimension_failures: Record<string, number>;
}

export interface DashboardPipeline {
  discovery_total: number;
  discovery_expected: number;
  approved: Record<string, number>;
  approval_expected: Record<string, number>;
  reels: Record<string, number>;
  reels_expected: Record<string, number>;
  long_form: Record<string, number>;
  long_form_expected: Record<string, number>;
  research_completed: number;
  research_expected: number;
}

export interface Dashboard {
  cycle_id: string;
  cycle_status: string;
  pipeline: DashboardPipeline;
  content_totals: Record<string, number>;
  content_by_channel: Record<string, ChannelProgress>;
  quality: QualitySummary;
  workflows: Workflow[];
}

export interface PromptFile {
  path: string;
  checksum: string;
  characters: number;
}

export interface WriterConfig {
  prompt_name: string;
  channel: Channel;
  category: CategorySlug | null;
  prompt_version: number;
  provider: string;
  model: string;
  temperature: number;
  max_output_tokens: number;
  prompt_files: PromptFile[];
}

export interface SearchConfig {
  primary_provider: string;
  fallback_provider: string | null;
  strategy: string;
  max_credits_per_run: number;
  tavily_configured: boolean;
  tavily_base_url: string;
  tavily_search_depth: string;
  duckduckgo_region: string;
  effective_primary_provider: string;
  effective_fallback_provider: string | null;
}

export interface WriterConfigPage {
  provider: string;
  model: string;
  shared_prompt_files: PromptFile[];
  writers: WriterConfig[];
  limits: Record<string, number>;
  search: SearchConfig;
}

export interface RuntimeLimits {
  values: Record<string, number>;
  bounds: Record<string, number[]>;
}

export interface AutomationPolicyRead {
  transition: string;
  label: string;
  description: string;
  enabled: boolean;
  updated_by: string | null;
  updated_at: string | null;
}

export interface AutomationPolicies {
  policies: AutomationPolicyRead[];
  human_gates_note: string;
}


export interface CycleSourceList {
  items: InputContract[];
  total: number;
}

export interface CycleToolResultItem {
  title?: string | null;
  url?: string | null;
  snippet?: string | null;
  summary?: string | null;
  video_id?: string | null;
  channel?: string | null;
  published_at?: string | null;
}

export interface CycleToolResult {
  tool: "web" | "youtube" | "rss";
  results: CycleToolResultItem[];
  created: number;
  error: string | null;
}

export interface MonitoringStage {
  key: string;
  label: string;
  status: string;
  progress: number;
  detail: Record<string, unknown>;
  error: string | null;
}

export interface MonitoringError {
  stage: string;
  message: string;
  created_at: string | null;
  content_item_id?: string;
  channel?: string;
}

export interface MonitoringWorkflow {
  id: string;
  type: string;
  status: string;
  progress: number;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
}

export interface CycleMonitoring {
  cycle_id: string;
  cycle_status: string;
  overall_status: string;
  started_at: string | null;
  completed_at: string | null;
  stages: MonitoringStage[];
  active_agent: ActiveAgent | null;
  trace: PipelineTrace;
  workflow_counts: Record<string, number>;
  errors: MonitoringError[];
  sources: { total: number; failed: number; attached: number };
  workflows: MonitoringWorkflow[];
  tools: ToolLogSummary;
  metrics?: CycleMetrics;
  generated_at: string;
}

export interface ToolExecutionRow {
  id: string;
  tool: string;
  provider: string | null;
  agent: string | null;
  status: string;
  duration_ms: number | null;
  workflow_run_id: string | null;
  topic_id: string | null;
  input_summary: Record<string, unknown>;
  output_summary: Record<string, unknown>;
  error: string | null;
  created_at: string;
}

export interface ToolLogSummary {
  total: number;
  summary: Array<{
    tool: string;
    calls: number;
    failed: number;
    max_duration_ms: number | null;
  }>;
  recent: ToolExecutionRow[];
}

export interface ToolDescriptor {
  key: string;
  title: string;
  description: string;
  area: string;
  provider: string | null;
  requires_config: string | null;
  capabilities: string[];
  configured: boolean;
}

export interface ToolExecutionsPage {
  items: ToolExecutionRow[];
  total: number;
  limit: number;
  offset: number;
}

export interface TraceLink {
  label: string;
  value: string;
}

export interface TraceToolCall {
  name: string;
  label: string;
  detail: string;
  status: string;
  count?: number;
}

export interface TraceEntry {
  stage: string;
  agent: string;
  agent_label: string;
  description: string;
  workflow_id: string;
  status: string;
  progress: number;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  inputs: TraceLink[];
  outputs: TraceLink[];
  tool_calls: TraceToolCall[];
  // Phase 9: real per-tool records from the structured tool log.
  tool_executions: TraceToolExecution[];
  error: string | null;
}

export interface TraceToolExecution {
  name: string;
  label: string;
  provider: string | null;
  detail: string;
  status: "ok" | "degraded" | "error";
  count: number;
  errors: number;
  avg_duration_ms: number;
  max_duration_ms: number;
  retries: number;
  providers?: number;
}

export interface TraceToolSummary {
  total_calls: number;
  total_errors: number;
  error_rate: number | null;
  tools: TraceToolExecution[];
}

export interface CycleMetrics {
  tools: { total: number; errors: number; error_rate: number | null };
  cache: { hits: number; total: number; hit_rate: number | null };
  search: {
    fallbacks: number;
    calls: number;
    fallback_rate: number | null;
    credits_used: number;
    max_credits: number;
  };
  llm: {
    calls: number;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    by_model: Array<{
      provider: string;
      model: string;
      calls: number;
      input_tokens: number;
      output_tokens: number;
    }>;
  };
}

export interface ActiveAgent {
  stage: string;
  agent: string;
  agent_label: string;
  workflow_id: string;
  status: string;
  progress: number;
  started_at: string | null;
  current_step: string | null;
}

export interface PipelineTrace {
  cycle_id: string;
  active_agent: ActiveAgent | null;
  entries: TraceEntry[];
  tool_summary?: TraceToolSummary;
  generated_at: string;
}

export type ToolHealthStatus = "ok" | "degraded" | "unavailable" | "not_configured";

export interface ToolHealthItem {
  key: string;
  name: string;
  status: ToolHealthStatus;
  detail: string;
  latency_ms: number | null;
  metadata: Record<string, unknown>;
}

export interface ToolHealthSummary {
  ok: number;
  degraded: number;
  unavailable: number;
  not_configured: number;
  total: number;
}

export interface ToolHealthResponse {
  live: boolean;
  generated_at: string;
  tools: ToolHealthItem[];
  summary: ToolHealthSummary;
}

export interface WorkflowStartResponse {
  workflow_id: string | null;
  status: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: unknown;
  };
}

export type SourceTypeValue = "web" | "youtube" | "text" | "pdf" | "rss";
export type InputMethodValue = "manual" | "automated";

export interface InputSourceTimestamps {
  submitted_at: string | null;
  discovered_at: string | null;
}

export interface InputContract {
  source_id: string;
  source_type: string;
  input_method: string;
  priority: number;
  category_id: string;
  original_url: string | null;
  canonical_url: string | null;
  title: string | null;
  description: string | null;
  author: string | null;
  publisher: string | null;
  language: string | null;
  thumbnail_url: string | null;
  published_at: string | null;
  content_updated_at: string | null;
  raw_metadata: Record<string, unknown>;
  raw_content: { text?: string | null; content_available?: boolean; extraction_method?: string | null } & Record<string, unknown>;
  discovery: { discovery_method?: string | null; discovery_run_id?: string | null; matched_keywords?: string[] } & Record<string, unknown>;
  user_metadata: { note?: string | null; tags?: string[] } & Record<string, unknown>;
  timestamps: InputSourceTimestamps;
  processing_status: string;
  error: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface InputSourceIngestResponse {
  source: InputContract;
  deduplicated: boolean;
  upgraded: boolean;
}

export interface InputSourceStats {
  total: number;
  manual: number;
  automated: number;
  by_type: Record<string, number>;
  by_status: Record<string, number>;
  failed: number;
}

export interface InputSubmissionCounts {
  total: number;
  succeeded: number;
  failed: number;
  pending: number;
}

export interface InputSubmissionSummary {
  id: string;
  category_id: string;
  cycle_id: string | null;
  category_slug: string;
  category_name: string;
  label: string | null;
  note: string | null;
  created_by: string | null;
  status: "empty" | "processing" | "partial" | "failed" | "completed" | string;
  counts: InputSubmissionCounts;
  created_at: string;
  updated_at: string;
}

export interface InputSubmissionRead extends InputSubmissionSummary {
  items: InputContract[];
}

export interface KeywordProjection {
  id: string;
  keyword: string;
  language: string;
  target_source: string;
  is_active: boolean;
}

export interface DiscoveryScheduleRead {
  frequency: string;
  interval_hours: number;
  last_run_at: string | null;
  next_run_at: string | null;
  due: boolean;
}

export interface DiscoverySettings {
  category_id: string;
  category_slug: string;
  category_name: string;
  enabled: boolean;
  languages: string[];
  keywords: KeywordProjection[];
  sources: Record<string, { enabled: boolean }>;
  domains: string[];
  schedule: DiscoveryScheduleRead;
  max_results: number;
  lookback_days: number;
}

export interface DiscoverySettingsUpdate {
  enabled?: boolean;
  languages?: string[];
  sources?: Record<string, { enabled: boolean }>;
  domains?: string[];
  schedule_frequency?: "daily" | "weekly" | "monthly";
  schedule_interval_hours?: number;
  max_results?: number;
  lookback_days?: number;
}

export interface DiscoveryRun {
  id: string;
  label: string;
  status: string;
  trigger: string;
  category_ids: string[];
  sources_requested: string[];
  stats: Record<string, unknown>;
  errors: Array<Record<string, unknown>>;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ScheduleCategory {
  category_id: string;
  category_slug: string;
  category_name: string;
  enabled: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  due: boolean;
  active_run_id: string | null;
}

export interface ScheduleOverview {
  categories: ScheduleCategory[];
}

export interface RunDueResponse {
  runs: DiscoveryRun[];
  skipped: Array<Record<string, unknown>>;
}

export interface RssFeed {
  id: string;
  category_id: string;
  feed_url: string;
  source_name: string;
  enabled: boolean;
  check_interval_minutes: number;
  max_items: number;
  last_checked_at: string | null;
  etag: string | null;
  last_modified: string | null;
  last_status: string | null;
  last_error: string | null;
  consecutive_failures: number;
  created_at: string;
  updated_at: string;
}

export interface RssFeedCreate {
  category_id: string;
  feed_url: string;
  source_name: string;
  enabled?: boolean;
  check_interval_minutes?: number;
  max_items?: number;
}

export interface RssFeedUpdate {
  source_name?: string;
  enabled?: boolean;
  check_interval_minutes?: number;
  max_items?: number;
}

export interface VisualBrief {
  id: string;
  content_item_id: string;
  topic_id: string;
  channel: Channel;
  placement: string;
  aspect_ratio: string;
  style_notes: Record<string, unknown>;
  prompt_text: string;
  prompt_version: number;
  status: string;
  approved_prompt: string | null;
  approved_by: string | null;
  approved_at: string | null;
  guideline_id: string | null;
  generation_status: "idle" | "queued" | "running" | "completed" | "failed" | string;
  generation_error: string | null;
  generation_started_at: string | null;
  generation_completed_at: string | null;
  created_at: string;
}

export interface ImageAsset {
  id: string;
  visual_brief_id: string;
  content_item_id: string;
  source: string;
  content_type: string;
  size_bytes: number;
  checksum: string;
  provider: string | null;
  model: string | null;
  prompt_used: string | null;
  status: string;
  is_selected: boolean;
  original_filename: string | null;
  created_at: string;
}

export interface ImageProviderConfig {
  id: string;
  name: string;
  provider_type: string;
  base_url: string;
  model_name: string;
  api_key_env_var: string;
  extra_settings: Record<string, unknown>;
  is_active: boolean;
  // Phase 7: admin fields — the key value itself never appears, only whether
  // the named environment variable currently holds one.
  is_default: boolean;
  models: string[];
  key_configured: boolean;
  last_tested_at: string | null;
  created_at: string;
}

export interface ImageProviderTestResult {
  ok: boolean;
  provider_type: string;
  model_name: string;
  latency_ms: number | null;
  error: string | null;
  tested_at: string;
}

export interface ImageProviderModelsResult {
  models: string[];
  source: "remote" | "configured" | "none";
}

export interface ImageProviderConfigCreateInput {
  name: string;
  provider_type: string;
  base_url: string;
  model_name: string;
  api_key_env_var: string;
  extra_settings: Record<string, unknown>;
  is_active: boolean;
}

export interface ContentPlan {
  cycle_id: string;
  total_tasks: number;
  expected_counts: Record<string, number>;
  tasks: Array<{
    topic_id: string;
    topic_title: string;
    category_slug: string;
    channel: Channel;
    brief_id: string;
    brief_version: number;
    brief_validation_status: string;
  }>;
  created_by: string | null;
  created_at: string | null;
}

export interface OpportunityMember {
  topic_id: string;
  title: string;
  status: string;
  overall_score: number;
  long_form_suitability: string;
  keyword: string | null;
  sources: Array<{
    url: string;
    title: string | null;
    snippet: string | null;
    provider: string;
    published_at: string | null;
  }>;
}

export interface Opportunity {
  id: string;
  discovery_cycle_id: string;
  category_slug: string;
  category_name: string;
  title: string;
  summary: string | null;
  status: string;
  member_count: number;
  opportunity_score: number;
  score_breakdown: Record<string, unknown>;
  members: OpportunityMember[];
  created_at: string;
}

// ---------------------------------------------------------------- admin & auth

export interface CountBucket {
  key: string;
  count: number;
}

export interface AdminOverview {
  users: CountBucket[];
  cycles: CountBucket[];
  topics: CountBucket[];
  content_items: CountBucket[];
  approvals: CountBucket[];
  selections: CountBucket[];
  research_runs: CountBucket[];
  research_briefs: number;
  workflows: CountBucket[];
  publications: CountBucket[];
  published_archive: number;
  llm_usage: {
    requests: number;
    input_tokens: number;
    output_tokens: number;
    duration_ms_total: number;
    estimated_cost_usd: number;
    queue_pending: number;
  };
}

export interface AuditEvent {
  id: string;
  event_type: string;
  entity_type: string;
  entity_id: string | null;
  actor: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AuditPage {
  items: AuditEvent[];
  total: number;
}

export interface FailedWorkflow {
  id: string;
  workflow_type: string;
  status: string;
  error_message: string | null;
  attempts: number;
  max_attempts: number;
  discovery_cycle_id: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface FailedJob {
  id: string;
  content_item_id: string;
  channel: string;
  status: string;
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  target_channel: string | null;
  created_at: string;
  updated_at: string;
}

export interface ErrorCenterPage {
  failed_workflows: FailedWorkflow[];
  failed_jobs: FailedJob[];
  failure_events: AuditEvent[];
  counts: {
    failed_workflows: number;
    failed_jobs: number;
    failure_events: number;
  };
}

export interface LLMUsageRow {
  id: string;
  provider: string;
  model: string;
  prompt_name: string | null;
  prompt_version: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  request_duration_ms: number | null;
  estimated_cost_usd: number | null;
  created_at: string;
}

export interface LLMUsagePage {
  items: LLMUsageRow[];
  total: number;
  totals: {
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number;
  };
}

export interface UserAccount {
  id: string;
  username: string;
  email: string | null;
  full_name: string | null;
  role: string;
  is_active: boolean;
  must_change_password: boolean;
  category_ids: string[];
  last_login_at: string | null;
  created_at: string;
}

export const USER_ROLES = ["admin", "editor", "reviewer", "viewer"] as const;
export type UserRole = (typeof USER_ROLES)[number];

// ---------------------------------------------------------------------- blog

export interface BlogArticlePublic {
  id: string;
  slug: string;
  title: string;
  excerpt: string | null;
  body_html: string;
  meta_description: string | null;
  category_slug: string;
  category_name: string;
  published_at: string | null;
  updated_at: string;
  cover_url: string | null;
}

export interface BlogArticleAdmin {
  id: string;
  content_item_id: string;
  topic_id: string;
  slug: string;
  title: string;
  excerpt: string | null;
  body_markdown: string;
  body_html: string;
  meta_description: string | null;
  status: string;
  cover_asset_id: string | null;
  scheduled_at: string | null;
  published_at: string | null;
  published_by: string | null;
  category_id: string;
  category_slug: string;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export const BLOG_STATUS_LABELS: Record<string, string> = {
  draft: "پیش‌نویس",
  in_review: "در بازبینی",
  approved: "تأییدشده",
  scheduled: "زمان‌بندی‌شده",
  published: "منتشرشده",
};

export interface BlogCategoryPublic {
  slug: string;
  name: string;
  count: number;
}

export interface PublishingPolicy {
  id: string | null;
  category_id: string;
  category_slug: string;
  category_name: string;
  channel: string;
  enabled: boolean;
  auto_publish: boolean;
  target_channel: string | null;
  configured: boolean;
  updated_by: string | null;
  updated_at: string | null;
}

export interface PublishingPreview {
  content_item_id: string;
  title: string | null;
  category_slug: string;
  eligible: boolean;
  reason: string | null;
  policy: {
    enabled: boolean;
    auto_publish: boolean;
    target_channel: string | null;
    configured: boolean;
  };
  kind: "message" | "photo";
  character_count: number;
  chunks: string[] | null;
  caption: string | null;
  remainder: string[] | null;
  photo_asset_id: string | null;
}

export interface PublishingAttempt {
  id: string;
  attempt_number: number;
  status: string;
  error_code: string | null;
  error_message: string | null;
  http_status: number | null;
  duration_ms: number | null;
  created_at: string;
}

export interface TelegramMessageRead {
  id: string;
  chat_username: string;
  message_id: string;
  kind: string;
  text_preview: string | null;
  sent_at: string;
}

export interface PublishingChannelSummary {
  label_fa: string;
  delivery: "automatic" | "manual" | "editorial" | string;
  implemented: boolean;
  description: string;
  total: number;
  sent: number;
  by_status: Record<string, number>;
}

export interface PublishingOverview {
  totals: Record<string, number>;
  telegram_by_status: Record<string, number>;
  blog_by_status: Record<string, number>;
  channels: Record<string, PublishingChannelSummary>;
  policies: PublishingPolicy[];
  telegram_jobs: PublishingJob[];
  manual_jobs: PublishingJob[];
  blog_articles: BlogPublishingArticle[];
}

export interface ChannelCapability {
  channel: string;
  label_fa: string;
  delivery: "automatic" | "manual" | "editorial" | string;
  implemented: boolean;
  description: string;
}

export interface BlogPublishingArticle {
  id: string;
  title: string;
  slug: string;
  status: string;
  scheduled_at: string | null;
  published_at: string | null;
  published_by: string | null;
  category_id: string;
  category_slug: string;
  updated_at: string;
}

export interface PublishingJob {
  id: string;
  content_item_id: string;
  channel: string;
  status: "pending" | "scheduled" | "running" | "sent" | "failed" | "cancelled";
  attempts: number;
  max_attempts: number;
  scheduled_at: string | null;
  next_attempt_at: string | null;
  sent_at: string | null;
  last_error: string | null;
  message_id: string | null;
  target_channel: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  title: string | null;
  topic_title: string;
  category_id: string | null;
  category_slug: string;
  category_name: string;
  publication_mode: "automatic" | "manual" | string;
  external_reference: string | null;
  published_by: string | null;
  note: string | null;
}

export interface PublishingJobDetail extends PublishingJob {
  payload: Record<string, unknown>;
  attempts_log: PublishingAttempt[];
  messages: TelegramMessageRead[];
}

export interface PublishingJobList {
  items: PublishingJob[];
  total: number;
}

export const PUBLISHING_JOB_LABELS: Record<string, string> = {
  pending: "در صف",
  scheduled: "زمان‌بندی‌شده",
  running: "در حال ارسال",
  sent: "ارسال‌شده",
  failed: "ناموفق",
  cancelled: "لغوشده",
};

// ------------------------------------------------------------- notifications

export interface Notification {
  id: string;
  kind: string;
  title: string;
  body: string | null;
  link: string | null;
  category_id: string | null;
  cycle_id: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationList {
  items: Notification[];
  total: number;
  unread: number;
}

export interface UnreadCount {
  unread: number;
}

export interface ReadAllResult {
  marked: number;
  unread: number;
}

export const VISUAL_GENERATION_LABELS: Record<string, string> = {
  idle: "آماده تولید",
  queued: "در صف تولید",
  running: "در حال تولید",
  completed: "تولید شد",
  failed: "تولید ناموفق",
};

export const PUBLICATION_MODE_LABELS: Record<string, string> = {
  automatic: "خودکار",
  manual: "تحویل دستی",
};
