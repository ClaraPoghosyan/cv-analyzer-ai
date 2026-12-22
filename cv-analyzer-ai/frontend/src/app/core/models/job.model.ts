// Mirrors backend/app/models/job.py
import { DegreeLevel } from './candidate.model';

export type Seniority =
  | 'intern'
  | 'junior'
  | 'mid'
  | 'senior'
  | 'lead'
  | 'principal'
  | 'manager'
  | 'director'
  | 'unspecified';

export interface JobRequirements {
  job_title: string | null;
  company: string | null;
  location: string | null;
  employment_type: string | null;
  seniority: Seniority | null;
  required_skills: string[];
  preferred_skills: string[];
  required_experience_years: number | null;
  education_requirements: string[];
  minimum_education_level: DegreeLevel | null;
  education_mandatory: boolean;
  certifications: string[];
  responsibilities: string[];
  languages: string[];
  technologies: string[];
  soft_skills: string[];
}

// --- Job Description Analysis Agent insights (backend: JobInsights) ---
export type RequirementCategory =
  | 'technical_skill'
  | 'soft_skill'
  | 'certification'
  | 'education'
  | 'experience'
  | 'language';
export type RequirementImportance = 'critical' | 'high' | 'medium' | 'low';

export interface ClassifiedRequirement {
  name: string;
  category: RequirementCategory;
  importance: RequirementImportance;
  source: 'required' | 'preferred' | 'mentioned';
  mentions: number;
  reason: string;
}

export interface JobInsights {
  requirements: ClassifiedRequirement[];
  importance_counts: Record<RequirementImportance, number>;
  category_counts: Partial<Record<RequirementCategory, number>>;
  corrections: string[];
}
