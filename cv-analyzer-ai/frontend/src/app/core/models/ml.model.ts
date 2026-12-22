// Mirrors backend/app/models/ml.py (Machine Learning Agent output)

export interface TermContribution {
  term: string;
  contribution: number;
  cv_weight: number;
  jd_weight: number;
}

export interface TermWeight {
  term: string;
  weight: number;
}

export interface TextSimilarity {
  cosine_similarity: number;
  percentile_vs_reference_roles: number;
  top_shared_terms: TermContribution[];
  missing_job_terms: TermWeight[];
  vocabulary_size: number;
  corpus_documents: number;
}

export interface RolePrediction {
  role_id: string;
  title: string;
  family: string;
  similarity: number;
  shared_skills: string[];
  skills_to_learn: string[];
}

export interface ClusterAssignment {
  cluster_id: number;
  label: string;
  top_terms: string[];
  member_roles: string[];
  centroid_similarity: number;
}

export interface ClusterEvaluation {
  selected_k: number;
  silhouette: number;
  adjusted_rand_index: number;
  purity: number;
  k_candidates: { k: number; silhouette: number; inertia: number }[];
  cluster_sizes: Record<string, number>;
}

export interface MLModelInfo {
  status: 'trained' | 'insufficient_data';
  algorithms: string[];
  data_source: string;
  n_documents: number;
  n_families: number;
  vocabulary_size: number;
  trained_at: string | null;
  sklearn_version: string;
  evaluation: ClusterEvaluation | null;
  limitations: string[];
}

export interface ScoreAgreement {
  rule_based_score: number;
  ml_percentile: number;
  consistent: boolean;
  note: string;
}

export interface MLAnalysis {
  text_similarity: TextSimilarity;
  role_predictions: RolePrediction[];
  cluster: ClusterAssignment | null;
  agreement: ScoreAgreement | null;
  model: MLModelInfo;
  warnings: string[];
}
