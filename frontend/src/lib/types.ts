export interface FeatureSet {
  id: number;
  name: string;
  entity_type: string;
  description: string;
  created_by: string | null;
  created_at: string;
}

export interface Feature {
  id: number;
  feature_set_id: number;
  name: string;
  description: string;
  sql_template: string;
  window_days: number;
  default_value: number;
  created_at: string;
}

export interface FeatureSpec {
  name: string;
  sql_template: string;
  window_days: number;
  default_value: number;
  description: string;
}

export interface Version {
  id: number;
  feature_set_id: number;
  version: string;
  spec: FeatureSpec[];
  spec_hash: string;
  created_by: string | null;
  created_at: string;
}

export interface FeatureSetDetail extends FeatureSet {
  features: Feature[];
  versions: Version[];
}

export interface Job {
  id: number;
  kind: "offline" | "online" | "train" | "consistency";
  status: "queued" | "running" | "succeeded" | "failed";
  params: Record<string, unknown>;
  result: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface ModelMetrics {
  n_train: number;
  n_test: number;
  positive_rate: number;
  accuracy: number;
  auc: number | null;
  score_histogram: number[];
  coefficients: Record<string, number>;
}

export interface Model {
  id: number;
  name: string;
  version_id: number;
  feature_names: string[];
  sha256: string;
  metrics: ModelMetrics;
  is_active: boolean;
  created_at: string;
}

export interface Prediction {
  model_id: number;
  entity_id: string;
  score: number;
  features: Record<string, number>;
  missing_features: string[];
  latency_ms: number;
}

export interface ConsistencyResult {
  feature: string;
  compared: number;
  mismatches: number;
  mismatch_rate: number;
  missing_online: number;
  missing_offline: number;
}

export interface ConsistencyReport {
  id: number;
  version_id: number;
  as_of: string;
  entities_checked: number;
  results: ConsistencyResult[];
  overall_mismatch_rate: number;
  created_at: string;
}

export interface Monitoring {
  model_id: number;
  window_hours: number;
  predictions: number;
  latency_ms: { p50: number | null; p95: number | null; p99: number | null };
  missing_feature_rate: number | null;
  score_histogram: number[];
  training_score_histogram: number[] | null;
  mean_score?: number;
  psi: number | null;
  drift: string;
  timeseries: { hour: string; count: number; avg_latency_ms: number; avg_score: number }[];
}

export interface VersionSummary {
  id: number;
  version: string;
  feature_set_id: number;
  feature_set_name: string;
  feature_names: string[];
  created_at: string;
}
