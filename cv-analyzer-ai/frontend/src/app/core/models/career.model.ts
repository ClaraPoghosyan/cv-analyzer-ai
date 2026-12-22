// Mirrors backend/app/models/career.py and report.py (Career Development + Export System Agents)

export type Priority = 'high' | 'medium' | 'low';

export interface SkillGap {
  skill: string;
  priority: Priority;
  source: 'required_skill' | 'preferred_skill' | 'certification' | 'experience' | 'education' | 'ml_keyword';
  reason: string;
}

export interface LearningResource {
  title: string;
  kind: 'documentation' | 'course' | 'certification' | 'practice';
  url: string | null;
}

export interface LearningStep {
  order: number;
  skill: string;
  phase: 'immediate' | 'short_term' | 'long_term';
  action: string;
  resources: LearningResource[];
}

export interface CareerReport {
  skill_gaps: SkillGap[];
  learning_path: LearningStep[];
  certifications: { name: string; reason: string }[];
  cv_improvements: { area: string; suggestion: string; priority: Priority }[];
  suitable_roles: { title: string; family: string; similarity: number; rationale: string; skills_to_learn: string[] }[];
  summary: string;
  action_plan: string[];
  narrative_source: 'ai' | 'rule_based';
}

export type ExportFormat = 'pdf' | 'docx';

export interface ReportManifest {
  sections_included: string[];
  sections_missing: string[];
  available_formats: ExportFormat[];
  generated_at: string;
}
