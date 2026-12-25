# 商址智策 · SitePulse — Backend API Contract (v2.0)

Base URL: `/api` (proxied by Nginx on port 80 to FastAPI on `http://127.0.0.1:8000`)

All JSON responses use UTF-8 encoding. Coordinates always follow Amap / GeoJSON order: `[lng, lat]` (GCJ-02).
v2.0 is **100% backward compatible** with v1.0: all new fields are additive.

---

## 1. Endpoints Overview

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/health` | Service health, DB status, Amap & LLM runtime mode (`version: "2.0.0"`) |
| `GET` | `/api/config/public` | Public frontend config (Amap JS key, security proxy path, presets, categories, default weights). **Never exposes `AMAP_WEB_KEY` or `AMAP_SECURITY_JS_CODE`.** |
| `GET` | `/api/mcp/tools` | Lists all 8 Amap MCP tool definitions (`maps_geo`, `maps_regeo`, `maps_text_search`, `maps_around_search`, `maps_direction_walking`, `maps_direction_driving`, `maps_direction_transit_integrated`, `maps_optimal_shift_search`) |
| `POST` | `/api/mcp/rpc` | **[v2.0]** Standard **MCP JSON-RPC 2.0** server endpoint (`initialize`, `tools/list`, `tools/call`) |
| `POST` | `/api/analyze` | Synchronous full spatial analysis + Huff cannibalization + Hex optimal shift + Monte Carlo N=500 + ReAct trace + 3-role Debate + AI report |
| `POST` | `/api/analyze/stream` | SSE (`text/event-stream`) streaming analysis with live `react_step`, `tool_call`, `candidate_scored`, `debate_turn`, `report_chunk`, `complete` |
| `POST` | `/api/rescore` | Sub-20ms zero-external-API weight rescoring, re-ranking, and **Monte Carlo N=500** recomputation |
| `POST` | `/api/whatif` | **[v2.0]** Map-click counterfactual What-If simulation (`maps_regeo` + live POI/direction + Huff + Hex + Monte Carlo + delta vs #1) |
| `POST` | `/api/debate` | **[v2.0]** Standalone 3-role Multi-Agent adversarial debate synthesis for given candidates |
| `GET` | `/api/runs` | Paginated list of historical analysis runs |
| `GET` | `/api/runs/{run_id}` | Full `AnalysisRunResponse` for a saved run |

---

## 2. Core Data Schemas (TypeScript Reference)

```ts
export interface Weights {
  traffic_potential: number;       // 客流潜力 (0-100, default 25)
  competition_pressure: number;    // 竞品压力/抗竞争 (0-100, default 20)
  transit_access: number;          // 交通可达 (0-100, default 20)
  cannibalization_penalty: number; // 蚕食惩罚 (0-100, default 20)
  commercial_synergy: number;      // 商业配套 (0-100, default 15)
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
  transport_mode?: "walking" | "driving";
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
  diversion_rate: number;          // 0-100 (%)
  severity: "low" | "medium" | "high";
}

export interface IsochronePolygon {
  mode: "walking" | "driving";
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
  cell_id: string;                 // e.g. "hex_0_0", "hex_1_-1"
  q: number;                       // axial coordinate q
  r: number;                       // axial coordinate r
  center: [number, number];        // [lng, lat]
  polygon: [number, number][];     // closed 7-vertex hexagon ring [[lng, lat], ...]
  net_potential: number;           // 0-100 net incremental potential (for 3D height extrusion)
  traffic_index: number;           // 0-100
  cannibalization_rate: number;    // 0-100 (%)
  is_optimal: boolean;             // true for best shift cell
}

export interface OptimalShift {
  lng: number;
  lat: number;
  shift_distance_m: number;
  direction_label: string;         // e.g. "东北", "正西", "原地最优"
  cannibalization_before: number;  // 0-100 (%)
  cannibalization_after: number;   // 0-100 (%)
  net_gain_delta_pct: number;      // e.g. +38.4 (%)
  reason: string;
}

export interface MonteCarloStats {
  trials: number;                  // 500
  mean_score: number;              // 0-100
  ci_95_low: number;               // 2.5th percentile
  ci_95_high: number;              // 97.5th percentile
  std_dev: number;
  win_probability: number;         // 0-100 (%) probability of ranking #1 across trials
  robustness_grade: "A" | "B" | "C";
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
  cannibalization_risk: "low" | "medium" | "high";
  most_affected_store: CannibalizationLink | null;
  cannibalization_links: CannibalizationLink[];
  dimension_scores: DimensionScores;
  metrics: CandidateMetrics;
  isochrone: IsochronePolygon;
  nearby_competitors: PoiPoint[];
  highlights: string[];
  warnings: string[];
  // v2.0 additions
  hex_grid: HexCell[];
  optimal_shift: OptimalShift | null;
  monte_carlo: MonteCarloStats | null;
}

export interface ToolCallRecord {
  id: string;
  tool_name: string;
  mcp_tool: string;
  endpoint: string;
  provider: "amap_mcp" | "amap_rest" | "amap_demo" | "llm";
  params: Record<string, unknown>;
  status: "ok" | "error" | "fallback";
  latency_ms: number;
  cached: boolean;
  summary: string;
  timestamp: string;
}

export interface ReActStep {
  step_index: number;
  phase: "thought" | "tool_call" | "observation" | "reflection";
  title: string;
  tool_name: string | null;
  rpc_request: Record<string, unknown> | null;
  summary: string;
  timestamp: string;
}

export interface DebateTurn {
  role: "growth_bd" | "risk_cfo" | "chief_judge";
  role_label: string;              // "增长派 BD Agent" | "风控派 CFO Agent" | "首席裁判 Agent"
  stance: string;                  // concise 1-sentence thesis
  headline: string;
  key_points: string[];
  verdict: "建议立即落地" | "建议偏移选址" | "建议暂缓" | null;
  confidence: number | null;       // 0-100 (%)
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
  generated_by: "llm" | "deterministic_fallback";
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
  data_mode: "live" | "demo";
  city: string;
  city_center: [number, number];
  brand: string;
  category: string;
  transport_mode: "walking" | "driving";
  isochrone_minutes: number;
  weights: Weights;
  existing_brand_stores: PoiPoint[];
  candidates: CandidateEvaluation[];
  report: DecisionReport;
  tool_trace: ToolCallRecord[];
  stats: AnalysisStats;
  // v2.0 additions
  react_trace: ReActStep[];
  debate: DebateTurn[];
}
```

---

## 3. v2.0 Endpoint Details

### `POST /api/mcp/rpc` (MCP JSON-RPC 2.0)
Standard JSON-RPC 2.0 request:
```json
{
  "jsonrpc": "2.0",
  "id": "req-1",
  "method": "tools/list",
  "params": {}
}
```
Supported methods:
- `initialize` -> `{ "jsonrpc": "2.0", "id": ..., "result": { "protocolVersion": "2024-11-05", "capabilities": { "tools": {} }, "serverInfo": { "name": "sitepulse-amap-mcp", "version": "2.0.0" } } }`
- `tools/list` -> `{ "jsonrpc": "2.0", "id": ..., "result": { "tools": [ /* 8 MCP tools with inputSchema */ ] } }`
- `tools/call` with `params: { "name": "maps_regeo", "arguments": { "location": "120.1636,30.2564" } }` ->
  ```json
  {
    "jsonrpc": "2.0",
    "id": "req-2",
    "result": {
      "content": [{ "type": "text", "text": "{...}" }],
      "isError": false,
      "_meta": { "tool_record": { /* ToolCallRecord */ } }
    }
  }
  ```

### `POST /api/whatif` (Map-Click Counterfactual Simulation)
Request:
```json
{
  "run_id": "optional-existing-run-id",
  "city": "杭州",
  "brand": "瑞幸咖啡",
  "category": "咖啡茶饮",
  "lng": 120.1852,
  "lat": 30.2615,
  "weights": { "traffic_potential": 25, "competition_pressure": 20, "transit_access": 20, "cannibalization_penalty": 20, "commercial_synergy": 15 },
  "transport_mode": "walking",
  "isochrone_minutes": 15
}
```
Response `200 OK`:
```json
{
  "candidate": { /* full CandidateEvaluation including hex_grid, optimal_shift, monte_carlo */ },
  "resolved_address": "杭州市上城区庆春东路...",
  "delta_vs_top1": {
    "top1_name": "未来科技城欧美金融城EFC",
    "composite_score_delta": -3.2,
    "net_incremental_delta": +4.1,
    "cannibalization_rate_delta": -8.5,
    "verdict": "comparable",
    "summary": "综合分较当前 #1 低 3.2 分，但同城蚕食率低 8.5%，净增量高 4.1 分"
  },
  "tool_trace": [ /* ToolCallRecord[] */ ],
  "latency_ms": 210
}
```

### `POST /api/analyze/stream` (SSE Events in v2.0)
Emits all v1.0 events plus two new v2.0 events:
- `event: step` -> `{ step_id, stage, total_stages, title, detail, progress }`
- `event: react_step` -> `ReActStep` (emitted during DeepSeek native Function Calling ReAct loop)
- `event: tool_call` -> `ToolCallRecord`
- `event: candidate_scored` -> `CandidateEvaluation` (now includes `hex_grid`, `optimal_shift`, `monte_carlo`)
- `event: debate_turn` -> `DebateTurn` (emitted for `growth_bd`, `risk_cfo`, `chief_judge`)
- `event: report_chunk` -> `{ chunk, accumulated_length }`
- `event: complete` -> `AnalysisRunResponse` (now includes `react_trace` & `debate`)
- `event: error` -> `{ code, message, detail }`

### `POST /api/rescore` (Enhanced in v2.0)
Same request/response structure as v1.0; additionally recomputes `monte_carlo` (N=500 trials) for all candidates in <15ms with `external_api_calls: 0`.

### `POST /api/debate` (Standalone Debate)
Request:
```json
{
  "city": "杭州",
  "brand": "瑞幸咖啡",
  "category": "咖啡茶饮",
  "candidates": [ /* CandidateEvaluation[] */ ]
}
```
Response `200 OK`: `{ "debate": [ /* 3 DebateTurn items */ ], "latency_ms": 1200 }`
