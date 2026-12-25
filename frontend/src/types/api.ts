export interface Weights {
  traffic_potential: number;
  competition_pressure: number;
  transit_access: number;
  cannibalization_penalty: number;
  commercial_synergy: number;
}

export interface CandidateInput {
  name: string;
  address?: string;
  lng?: number | null;
  lat?: number | null;
}

export interface AnalyzeRequest {
  city: string;
  brand: string;
  category: string;
  candidates?: CandidateInput[];
  weights?: Weights;
  transport_mode?: 'walking' | 'driving';
  isochrone_minutes?: number;
}

export interface PoiPoint {
  id: string;
  name: string;
  address: string;
  lng: number;
  lat: number;
  category: string;
  distance_m: number | null;
  rating: number | null;
  brand_match: boolean;
}

export interface CannibalizationLink {
  existing_store_id: string;
  existing_store_name: string;
  existing_lng: number;
  existing_lat: number;
  distance_m: number;
  travel_time_min: number;
  diversion_rate: number;
  severity: 'low' | 'medium' | 'high';
}

export interface IsochronePolygon {
  mode: 'walking' | 'driving';
  minutes: number;
  center: [number, number];
  coordinates: [number, number][];
  area_sqkm: number;
  avg_radius_m: number;
}

export interface DimensionScores {
  traffic_potential: number;
  competition_pressure: number;
  transit_access: number;
  cannibalization_penalty: number;
  commercial_synergy: number;
}

export interface CandidateMetrics {
  competitors_500m: number;
  competitors_1000m: number;
  competitors_1500m: number;
  own_stores_1500m: number;
  own_stores_3000m: number;
  transit_stations_800m: number;
  office_residential_pois_1000m: number;
  commercial_pois_1000m: number;
  nearest_own_store_m: number | null;
  nearest_transit_m: number | null;
}

// ---- v2.0 Spatial Optimization & Uncertainty Schemas ----

export interface HexCell {
  cell_id: string;
  q: number;
  r: number;
  center: [number, number];
  polygon: [number, number][];
  net_potential: number;
  traffic_index: number;
  cannibalization_rate: number;
  is_optimal: boolean;
}

export interface OptimalShift {
  lng: number;
  lat: number;
  shift_distance_m: number;
  direction_label: string;
  cannibalization_before: number;
  cannibalization_after: number;
  net_gain_delta_pct: number;
  reason: string;
}

export interface MonteCarloStats {
  trials: number;
  mean_score: number;
  ci_95_low: number;
  ci_95_high: number;
  std_dev: number;
  win_probability: number;
  robustness_grade: 'A' | 'B' | 'C';
}

export interface CandidateEvaluation {
  candidate_id: string;
  rank: number;
  name: string;
  address: string;
  lng: number;
  lat: number;
  composite_score: number;
  net_incremental_score: number;
  gross_traffic_index: number;
  cannibalized_traffic_index: number;
  cannibalization_rate: number;
  cannibalization_risk: 'low' | 'medium' | 'high';
  most_affected_store: CannibalizationLink | null;
  cannibalization_links: CannibalizationLink[];
  dimension_scores: DimensionScores;
  metrics: CandidateMetrics;
  isochrone: IsochronePolygon;
  nearby_competitors: PoiPoint[];
  highlights: string[];
  warnings: string[];
  // v2.0 additions (optional for backward compatibility with v1 saved runs)
  hex_grid?: HexCell[];
  optimal_shift?: OptimalShift | null;
  monte_carlo?: MonteCarloStats | null;
}

export interface ToolCallRecord {
  id: string;
  tool_name: string;
  mcp_tool: string;
  endpoint: string;
  provider: 'amap_mcp' | 'amap_rest' | 'amap_demo' | 'llm';
  params: Record<string, unknown>;
  status: 'ok' | 'error' | 'fallback';
  latency_ms: number;
  cached: boolean;
  summary: string;
  timestamp: string;
}

export interface ReActStep {
  step_index: number;
  phase: 'thought' | 'tool_call' | 'observation' | 'reflection';
  title: string;
  tool_name: string | null;
  rpc_request: Record<string, unknown> | null;
  summary: string;
  timestamp: string;
}

export interface DebateTurn {
  role: 'growth_bd' | 'risk_cfo' | 'chief_judge';
  role_label: string;
  stance: string;
  headline: string;
  key_points: string[];
  verdict: '建议立即落地' | '建议偏移选址' | '建议暂缓' | null;
  confidence: number | null;
  model_name: string | null;
}

export interface DecisionReport {
  markdown: string;
  summary: string;
  recommended_candidate_id: string;
  recommended_candidate_name: string;
  cannibalization_warning: string;
  methodology_and_caveats: string;
  cross_city_transferability: string;
  generated_by: 'llm' | 'deterministic_fallback';
  model_name: string | null;
}

export interface AnalysisStats {
  total_tool_calls: number;
  cache_hits: number;
  total_latency_ms: number;
  existing_store_count: number;
  total_competitors_analyzed: number;
}

export interface AnalysisRunResponse {
  run_id: string;
  created_at: string;
  data_mode: 'live' | 'demo';
  city: string;
  city_center: [number, number];
  brand: string;
  category: string;
  transport_mode: 'walking' | 'driving';
  isochrone_minutes: number;
  weights: Weights;
  existing_brand_stores: PoiPoint[];
  candidates: CandidateEvaluation[];
  report: DecisionReport;
  tool_trace: ToolCallRecord[];
  stats: AnalysisStats;
  // v2.0 additions
  react_trace?: ReActStep[];
  debate?: DebateTurn[];
}

export interface WhatIfRequest {
  run_id?: string;
  city: string;
  brand: string;
  category: string;
  lng: number;
  lat: number;
  weights?: Weights;
  transport_mode?: 'walking' | 'driving';
  isochrone_minutes?: number;
}

export interface WhatIfDelta {
  top1_name: string;
  composite_score_delta: number;
  net_incremental_delta: number;
  cannibalization_rate_delta: number;
  verdict: string;
  summary: string;
}

export interface WhatIfResponse {
  candidate: CandidateEvaluation;
  resolved_address: string;
  delta_vs_top1: WhatIfDelta | null;
  tool_trace: ToolCallRecord[];
  latency_ms: number;
}

export interface PresetScenario {
  id: string;
  label: string;
  description: string;
  city: string;
  brand: string;
  category: string;
  transport_mode: 'walking' | 'driving';
  isochrone_minutes: number;
  candidates: CandidateInput[];
}

export interface PublicConfig {
  app_name: string;
  amap_js_key: string;
  amap_security_proxy: string;
  data_mode: 'live' | 'demo';
  llm_enabled: boolean;
  categories: string[];
  default_weights: Weights;
  presets: PresetScenario[];
}

export interface HealthResponse {
  status: string;
  version: string;
  db_connected: boolean;
  amap_mode: 'live' | 'demo';
  llm_mode: 'live' | 'fallback' | 'demo';
  cache_backend: string;
  timestamp: string;
}

export interface McpToolDef {
  name: string;
  description: string;
  amap_endpoint: string;
  inputSchema: Record<string, unknown>;
}

export interface McpToolsResponse {
  protocol: string;
  tools: McpToolDef[];
}

export interface RescoreRequest {
  run_id?: string;
  weights: Weights;
  candidates?: CandidateEvaluation[];
}

export interface RescoreResponse {
  run_id?: string;
  weights: Weights;
  normalized_weights: Weights;
  candidates: CandidateEvaluation[];
  recommended_candidate_id: string;
  recommended_candidate_name: string;
  latency_ms: number;
  external_api_calls: number;
}

export interface RunListItem {
  run_id: string;
  city: string;
  brand: string;
  category: string;
  data_mode: 'live' | 'demo';
  candidate_count: number;
  top_candidate_name: string;
  top_composite_score: number;
  created_at: string;
}

export interface RunListResponse {
  items: RunListItem[];
  total: number;
}

export interface SseStepEvent {
  step_id: string;
  stage: number;
  total_stages: number;
  title: string;
  detail: string;
  progress: number;
}

export interface SseReportChunkEvent {
  chunk: string;
  accumulated_length: number;
}

export interface SseErrorEvent {
  code: string;
  message: string;
  detail?: string;
}

export interface MapLayerVisibility {
  candidates: boolean;
  ownStores: boolean;
  competitors: boolean;
  isochrone: boolean;
  cannibalization: boolean;
  hexGrid: boolean;
  optimalShift: boolean;
}
