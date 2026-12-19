export type UserRole =
  | 'uni_specialist'
  | 'dept_liaison'
  | 'uni_leader'
  | 'moe_officer'
  | 'sys_admin'

export interface University {
  id: number
  name: string
  short_name: string
  code: string
  region: string
  level: string
  status: string
  contact_name: string
  contact_email: string
  doc_count?: number
  active_doc_count?: number
  run_count?: number
}

export interface UserAccount {
  id: number
  username: string
  display_name: string
  role: UserRole
  university_id: number | null
  university_name?: string | null
  university_short_name?: string | null
  department: string
  email: string
  phone: string
  status: string
}

export interface IndicatorVersion {
  id: number
  version_code: string
  title: string
  source_file: string
  total_indicators: number
  total_checkpoints: number
  is_active: number
  created_at: string
}

export interface Checkpoint {
  id: number
  version_id: number
  indicator_code: string
  dim_code: string
  dim_name: string
  checkpoint_code: string
  checkpoint_name: string
  requirement_type: string
  weight_ref: string
  fulfill_condition: string
  evidence_requirement: string
  applicable_condition: string
  allow_na: string
  judge_method: string
  veto_type: string
  veto_condition: string
  basis_nature: string
  policy_basis: string
  policy_original_text: string
  application_note: string
}

export interface PolicyDocument {
  id: number
  university_id: number
  title: string
  original_filename: string
  file_type: string
  doc_no: string
  issue_date: string
  effective_status: string
  replaced_by: string
  category: string
  source_channel: string
  department: string
  char_count: number
  clause_count: number
  full_text?: string
  created_at: string
}

export interface Compilation {
  id: number
  university_id: number
  university_name?: string
  region?: string
  version_label: string
  title: string
  status: string
  document_ids: number[]
  documents?: PolicyDocument[]
  revision_note: string
  submitted_at: string
  moe_review_status: string
  moe_review_comment: string
  moe_reviewed_by: string
  moe_reviewed_at: string
  created_at: string
}

export interface ModelConfig {
  id: number
  name: string
  provider: string
  base_url: string
  api_key_masked: string
  model_id: string
  role_hint: string
  temperature: number
  max_tokens: number
  max_concurrency: number
  context_limit_chars: number
  verify_ssl: number
  bypass_proxy: number
  extra_params_json: string
  is_fallback: number
  scope?: string
  university_id?: number | null
  can_edit?: boolean
  is_active: number
  last_test_status: string
  last_test_msg: string
}

export interface DetectionRun {
  id: number
  university_id: number
  university_name?: string
  version_code?: string
  initiated_by_side: string
  compilation_id: number | null
  version_id: number
  title: string
  scope_type: string
  matter_type: string
  document_ids: number[]
  evaluator_model_ids: number[]
  arbiter_model_id: number | null
  reporter_model_id: number | null
  auto_generate_report: number
  status: string
  current_stage: string
  total_checkpoints: number
  stage1_done: number
  stage1_total: number
  stage2_done: number
  stage2_total: number
  total_tokens: number
  error_message: string
  started_at: string
  finished_at: string
  created_at: string
  latest_report?: {
    id: number
    report_version: number
    status: string
    title: string
    created_at: string
  } | null
  quick_stats?: {
    ok_cnt: number | null
    part_cnt: number | null
    no_cnt: number | null
    todo_cnt: number | null
    div_cnt: number | null
    risk_cnt: number | null
  }
}

export interface CheckpointEval {
  id: number
  run_id: number
  checkpoint_code: string
  model_config_id: number
  model_name: string
  status: string
  verdict: string
  has_issue: number
  high_risk: number
  evidence_doc: string
  evidence_clause: string
  evidence_quote: string
  analysis: string
  suggestion: string
  prompt_tokens: number
  completion_tokens: number
  latency_ms: number
  error_msg: string
}

export interface CheckpointArbitration {
  id: number
  run_id: number
  checkpoint_code: string
  checkpoint_name: string
  dim_code: string
  dim_name: string
  indicator_code: string
  requirement_type: string
  fulfill_condition: string
  policy_basis: string
  policy_original_text: string
  veto_type: string
  veto_condition: string
  status: string
  is_consistent: number
  divergence_type: string
  arbiter_verdict: string
  has_issue: number
  high_risk: number
  decision_rationale: string
  evidence_doc: string
  evidence_clause: string
  evidence_quote: string
  issue_analysis: string
  fix_suggestion: string
  human_review_status: string
  final_verdict: string
  final_has_issue: number
  final_evidence_doc: string
  final_evidence_clause: string
  final_evidence_quote: string
  final_fix_suggestion: string
  human_note: string
  reviewed_by: string
  reviewed_at: string
  evaluations: CheckpointEval[]
}

export interface FixItem {
  id: number
  university_id: number
  run_id: number | null
  checkpoint_code: string
  checkpoint_name: string
  verdict: string
  issue_analysis: string
  original_clause: string
  suggested_clause: string
  target_position: string
  policy_basis: string
  status: string
  assigned_dept: string
  due_date: string
  draft_version: string
  evidence_files: { filename: string; stored_name: string; note: string; uploaded_at: string }[]
}

export interface TaskItem {
  id: number
  university_id: number
  title: string
  category: string
  source_ref: string
  assigned_dept: string
  due_date: string
  status: string
  priority: string
  notes: string
  created_at: string
}

export const ROLE_LABELS: Record<UserRole, string> = {
  uni_specialist: '高校诚信专员',
  dept_liaison: '院系联络员',
  uni_leader: '分管校领导（只读+批示）',
  moe_officer: '教育部监管干部',
  sys_admin: '系统管理员',
}
