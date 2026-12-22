// Mirrors backend/app/models/candidate.py

export type DegreeLevel =
  | 'none'
  | 'high_school'
  | 'associate'
  | 'bachelor'
  | 'master'
  | 'doctorate'
  | 'other';

export type CVIssueCategory =
  | 'contact_information'
  | 'skills'
  | 'descriptions'
  | 'achievements'
  | 'job_titles'
  | 'dates'
  | 'formatting'
  | 'structure'
  | 'other';

export type IssueSeverity = 'low' | 'medium' | 'high';

export interface Experience {
  job_title: string | null;
  company: string | null;
  location: string | null;
  start_date: string | null;
  end_date: string | null;
  is_current: boolean;
  duration_years: number | null;
  description: string | null;
  achievements: string[];
  technologies: string[];
}

export interface Education {
  degree: string | null;
  degree_level: DegreeLevel | null;
  field_of_study: string | null;
  institution: string | null;
  start_date: string | null;
  end_date: string | null;
  grade: string | null;
}

export interface Project {
  name: string | null;
  description: string | null;
  technologies: string[];
  url: string | null;
}

export interface CVQualityIssue {
  category: CVIssueCategory;
  severity: IssueSeverity;
  description: string;
  suggestion: string;
}

export interface CandidateProfile {
  full_name: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  linkedin_url: string | null;
  summary: string | null;
  skills: string[];
  programming_languages: string[];
  frameworks: string[];
  databases: string[];
  tools: string[];
  soft_skills: string[];
  experience: Experience[];
  total_experience_years: number | null;
  education: Education[];
  certifications: string[];
  languages: string[];
  projects: Project[];
  achievements: string[];
  cv_quality_issues: CVQualityIssue[];
}

// --- CV Parsing Agent validation report (backend: CVValidationReport) ---
export type CVSection =
  | 'contact'
  | 'summary'
  | 'skills'
  | 'experience'
  | 'education'
  | 'certifications'
  | 'languages';

export interface CVValidationReport {
  completeness_score: number;
  present_sections: CVSection[];
  missing_sections: CVSection[];
  corrections: string[];
  warnings: string[];
  computed_experience_years: number | null;
}
