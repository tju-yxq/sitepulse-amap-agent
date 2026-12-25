from __future__ import annotations

from typing import Any, Literal, Optional, Union
from pydantic import BaseModel, Field, field_validator


class Weights(BaseModel):
    traffic_potential: float = Field(default=25.0, ge=0.0, le=100.0)
    competition_pressure: float = Field(default=20.0, ge=0.0, le=100.0)
    transit_access: float = Field(default=20.0, ge=0.0, le=100.0)
    cannibalization_penalty: float = Field(default=20.0, ge=0.0, le=100.0)
    commercial_synergy: float = Field(default=15.0, ge=0.0, le=100.0)

    def normalized(self) -> dict[str, float]:
        raw = {
            "traffic_potential": float(self.traffic_potential),
            "competition_pressure": float(self.competition_pressure),
            "transit_access": float(self.transit_access),
            "cannibalization_penalty": float(self.cannibalization_penalty),
            "commercial_synergy": float(self.commercial_synergy),
        }
        total = sum(raw.values())
        if total <= 0.0:
            return {k: 0.2 for k in raw}
        return {k: round(v / total, 6) for k, v in raw.items()}


class CandidateInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    address: Optional[str] = Field(default=None, max_length=240)
    lng: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    lat: Optional[float] = Field(default=None, ge=-90.0, le=90.0)


class AnalyzeRequest(BaseModel):
    city: str = Field(..., min_length=1, max_length=60)
    brand: str = Field(..., min_length=1, max_length=80)
    category: str = Field(default="咖啡茶饮", min_length=1, max_length=60)
    candidates: list[CandidateInput] = Field(default_factory=list, max_length=5)
    weights: Weights = Field(default_factory=Weights)
    transport_mode: Literal["walking", "driving"] = "walking"
    isochrone_minutes: int = Field(default=15, ge=5, le=30)

    @field_validator("city", "brand", "category")
    @classmethod
    def strip_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("字段不能为空")
        return cleaned


class PoiPoint(BaseModel):
    id: str
    name: str
    address: str = ""
    lng: float
    lat: float
    category: str = ""
    distance_m: Optional[float] = None
    rating: Optional[float] = None
    brand_match: bool = False


class CannibalizationLink(BaseModel):
    existing_store_id: str
    existing_store_name: str
    existing_lng: float
    existing_lat: float
    distance_m: float
    travel_time_min: float
    diversion_rate: float = Field(..., ge=0.0, le=100.0)
    severity: Literal["low", "medium", "high"]


class IsochronePolygon(BaseModel):
    mode: Literal["walking", "driving"]
    minutes: int
    center: list[float]  # [lng, lat]
    coordinates: list[list[float]]  # [[lng, lat], ...]
    area_sqkm: float
    avg_radius_m: float


class DimensionScores(BaseModel):
    traffic_potential: float = Field(..., ge=0.0, le=100.0)
    competition_pressure: float = Field(..., ge=0.0, le=100.0)
    transit_access: float = Field(..., ge=0.0, le=100.0)
    cannibalization_penalty: float = Field(..., ge=0.0, le=100.0)
    commercial_synergy: float = Field(..., ge=0.0, le=100.0)


class CandidateMetrics(BaseModel):
    competitors_500m: int = 0
    competitors_1000m: int = 0
    competitors_1500m: int = 0
    own_stores_1500m: int = 0
    own_stores_3000m: int = 0
    transit_stations_800m: int = 0
    office_residential_pois_1000m: int = 0
    commercial_pois_1000m: int = 0
    nearest_own_store_m: Optional[float] = None
    nearest_transit_m: Optional[float] = None


# ---------------- v2.0 Spatial Optimization & Uncertainty ----------------


class HexCell(BaseModel):
    cell_id: str
    q: int
    r: int
    center: list[float]  # [lng, lat]
    polygon: list[list[float]]  # closed 7-vertex ring [[lng, lat], ...]
    net_potential: float = Field(..., ge=0.0, le=100.0)
    traffic_index: float = Field(..., ge=0.0, le=100.0)
    cannibalization_rate: float = Field(..., ge=0.0, le=100.0)
    is_optimal: bool = False


class OptimalShift(BaseModel):
    lng: float
    lat: float
    shift_distance_m: float
    direction_label: str
    cannibalization_before: float = Field(..., ge=0.0, le=100.0)
    cannibalization_after: float = Field(..., ge=0.0, le=100.0)
    net_gain_delta_pct: float
    reason: str


class MonteCarloStats(BaseModel):
    trials: int = 500
    mean_score: float = Field(..., ge=0.0, le=100.0)
    ci_95_low: float = Field(..., ge=0.0, le=100.0)
    ci_95_high: float = Field(..., ge=0.0, le=100.0)
    std_dev: float = Field(..., ge=0.0)
    win_probability: float = Field(..., ge=0.0, le=100.0)
    robustness_grade: Literal["A", "B", "C"]


class CandidateEvaluation(BaseModel):
    candidate_id: str
    rank: int
    name: str
    address: str
    lng: float
    lat: float
    composite_score: float = Field(..., ge=0.0, le=100.0)
    net_incremental_score: float = Field(..., ge=0.0, le=100.0)
    gross_traffic_index: float = Field(..., ge=0.0, le=100.0)
    cannibalized_traffic_index: float = Field(..., ge=0.0, le=100.0)
    cannibalization_rate: float = Field(..., ge=0.0, le=100.0)
    cannibalization_risk: Literal["low", "medium", "high"]
    most_affected_store: Optional[CannibalizationLink] = None
    cannibalization_links: list[CannibalizationLink] = Field(default_factory=list)
    dimension_scores: DimensionScores
    metrics: CandidateMetrics
    isochrone: IsochronePolygon
    nearby_competitors: list[PoiPoint] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    # v2.0 additions
    hex_grid: list[HexCell] = Field(default_factory=list)
    optimal_shift: Optional[OptimalShift] = None
    monte_carlo: Optional[MonteCarloStats] = None


class ToolCallRecord(BaseModel):
    id: str
    tool_name: str
    mcp_tool: str
    endpoint: str
    provider: Literal["amap_mcp", "amap_rest", "amap_demo", "llm"]
    params: dict[str, Any] = Field(default_factory=dict)
    status: Literal["ok", "error", "fallback"] = "ok"
    latency_ms: int = 0
    cached: bool = False
    summary: str = ""
    timestamp: str


class ReActStep(BaseModel):
    step_index: int
    phase: Literal["thought", "tool_call", "observation", "reflection"]
    title: str
    tool_name: Optional[str] = None
    rpc_request: Optional[dict[str, Any]] = None
    summary: str
    timestamp: str


class DebateTurn(BaseModel):
    role: Literal["growth_bd", "risk_cfo", "chief_judge"]
    role_label: str
    stance: str
    headline: str
    key_points: list[str] = Field(default_factory=list)
    verdict: Optional[Literal["建议立即落地", "建议偏移选址", "建议暂缓"]] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    model_name: Optional[str] = None


class DecisionReport(BaseModel):
    markdown: str
    summary: str
    recommended_candidate_id: str
    recommended_candidate_name: str
    cannibalization_warning: str
    methodology_and_caveats: str
    cross_city_transferability: str
    generated_by: Literal["llm", "deterministic_fallback"]
    model_name: Optional[str] = None


class AnalysisStats(BaseModel):
    total_tool_calls: int
    cache_hits: int
    total_latency_ms: int
    existing_store_count: int
    total_competitors_analyzed: int


class AnalysisRunResponse(BaseModel):
    run_id: str
    created_at: str
    data_mode: Literal["live", "demo"]
    city: str
    city_center: list[float]
    brand: str
    category: str
    transport_mode: Literal["walking", "driving"]
    isochrone_minutes: int
    weights: Weights
    existing_brand_stores: list[PoiPoint]
    candidates: list[CandidateEvaluation]
    report: DecisionReport
    tool_trace: list[ToolCallRecord]
    stats: AnalysisStats
    # v2.0 additions
    react_trace: list[ReActStep] = Field(default_factory=list)
    debate: list[DebateTurn] = Field(default_factory=list)


class RescoreRequest(BaseModel):
    run_id: Optional[str] = None
    weights: Weights
    candidates: Optional[list[CandidateEvaluation]] = None


class RescoreResponse(BaseModel):
    run_id: Optional[str] = None
    weights: Weights
    normalized_weights: dict[str, float]
    candidates: list[CandidateEvaluation]
    recommended_candidate_id: str
    recommended_candidate_name: str
    latency_ms: int
    external_api_calls: int = 0


# ---------------- v2.0 MCP JSON-RPC 2.0 ----------------


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Optional[Union[str, int]] = None
    method: str
    params: dict[str, Any] = Field(default_factory=dict)


class JsonRpcError(BaseModel):
    code: int
    message: str
    data: Optional[Any] = None


class JsonRpcResponse(BaseModel):
    jsonrpc: str = "2.0"
    id: Optional[Union[str, int]] = None
    result: Optional[dict[str, Any]] = None
    error: Optional[JsonRpcError] = None


# ---------------- v2.0 What-If & Debate ----------------


class WhatIfRequest(BaseModel):
    run_id: Optional[str] = None
    city: str = Field(..., min_length=1, max_length=60)
    brand: str = Field(..., min_length=1, max_length=80)
    category: str = Field(default="咖啡茶饮", min_length=1, max_length=60)
    lng: float = Field(..., ge=-180.0, le=180.0)
    lat: float = Field(..., ge=-90.0, le=90.0)
    weights: Weights = Field(default_factory=Weights)
    transport_mode: Literal["walking", "driving"] = "walking"
    isochrone_minutes: int = Field(default=15, ge=5, le=30)
    existing_brand_stores: Optional[list[PoiPoint]] = None


class WhatIfDelta(BaseModel):
    top1_name: str
    composite_score_delta: float
    net_incremental_delta: float
    cannibalization_rate_delta: float
    verdict: Literal["better", "comparable", "worse"]
    summary: str


class WhatIfResponse(BaseModel):
    candidate: CandidateEvaluation
    resolved_address: str
    delta_vs_top1: Optional[WhatIfDelta] = None
    tool_trace: list[ToolCallRecord] = Field(default_factory=list)
    latency_ms: int = 0


class DebateRequest(BaseModel):
    city: str = Field(..., min_length=1, max_length=60)
    brand: str = Field(..., min_length=1, max_length=80)
    category: str = Field(default="咖啡茶饮", min_length=1, max_length=60)
    candidates: list[CandidateEvaluation] = Field(..., min_length=1)


class DebateResponse(BaseModel):
    debate: list[DebateTurn]
    latency_ms: int = 0


class RunSummary(BaseModel):
    run_id: str
    city: str
    brand: str
    category: str
    data_mode: Literal["live", "demo"]
    candidate_count: int
    top_candidate_name: str
    top_composite_score: float
    created_at: str


class RunListResponse(BaseModel):
    items: list[RunSummary]
    total: int


class PresetScenario(BaseModel):
    id: str
    label: str
    description: str
    city: str
    brand: str
    category: str
    transport_mode: Literal["walking", "driving"] = "walking"
    isochrone_minutes: int = 15
    candidates: list[CandidateInput]


class PublicConfigResponse(BaseModel):
    app_name: str
    amap_js_key: str
    amap_security_proxy: str
    data_mode: Literal["live", "demo"]
    llm_enabled: bool
    categories: list[str]
    default_weights: Weights
    presets: list[PresetScenario]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    db_connected: bool
    amap_mode: Literal["live", "demo"]
    llm_mode: Literal["live", "fallback"]
    cache_backend: Literal["mysql", "memory"]
    timestamp: str
