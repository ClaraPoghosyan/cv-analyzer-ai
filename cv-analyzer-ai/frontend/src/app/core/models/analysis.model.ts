// Mirrors backend/app/models/analysis.py
import { CareerReport, ReportManifest } from './career.model';
import { CandidateProfile, CVValidationReport } from './candidate.model';
import { JobInsights, JobRequirements } from './job.model';
import { MLAnalysis } from './ml.model';

export type AgentState = 'pending' | 'running' | 'completed' | 'failed' | 'skipped';

export type ScoreKey =
  | 'required_skills'
  | 'experience'
  | 'education'
  | 'certifications'
  | 'preferred_skills';

export interface ScoreComponent {
  key: ScoreKey;
  label: string;
  weight: number;
  applicable: boolean;
  score: number;
  effective_weight: number;
  points: number;
  details: string;
}

export interface ExperienceAnalysis {
  candidate_years: number | null;
  required_years: number | null;
  satisfied: boolean;
  summary: string;
}

export interface EducationAnalysis {
  candidate_education: string[];
  candidate_highest_level: string | null;
  requirements: string[];
  required_level: string | null;
  has_requirement: boolean;
  satisfied: boolean | null;
  summary: string;
}

export interface MatchAnalysis {
  overall_match_score: number;
  matched_skills: string[];
  missing_required_skills: string[];
  matched_preferred_skills: string[];
  missing_preferred_skills: string[];
  experience_match: boolean;
  education_match: boolean | null;
  certification_match: boolean | null;
  matched_certifications: string[];
  missing_certifications: string[];
  experience_analysis: ExperienceAnalysis;
  education_analysis: EducationAnalysis;
  score_breakdown: ScoreComponent[];
  summary: string;
  strengths: string[];
  gaps: string[];
  recommendations: string[];
}

export interface AgentStatus {
  agent: string;
  status: AgentState;
  message: string;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  error: string | null;
}

export interface DocumentInfo {
  filename: string;
  file_type: 'pdf' | 'docx';
  size_bytes: number;
  page_count: number | null;
  character_count: number;
}

export interface AnalysisResult {
  candidate: CandidateProfile;
  job: JobRequirements;
  match: MatchAnalysis;
  agent_statuses: AgentStatus[];
  document: DocumentInfo;
  model: string;
  processing_time: number;
  // Added by the 6-agent upgrade; null when an optional agent did not produce output.
  cv_validation?: CVValidationReport | null;
  job_insights?: JobInsights | null;
  ml_analysis?: MLAnalysis | null;
  career_report?: CareerReport | null;
  report?: ReportManifest | null;
}

export interface HealthResponse {
  status: 'ok';
  service: string;
  version: string;
  ai_configured: boolean;
  model: string;
}

export interface ErrorDetail {
  code: string;
  message: string;
}

export interface ErrorResponse {
  error: ErrorDetail;
  agent_statuses?: AgentStatus[];
  request_id?: string;
}

/** Events emitted by POST /api/analysis/stream (one JSON object per line). */
export type AnalysisStreamEvent =
  | { type: 'status'; agent_statuses: AgentStatus[] }
  | { type: 'result'; result: AnalysisResult }
  | { type: 'error'; status_code: number; error: ErrorDetail; agent_statuses?: AgentStatus[] };
