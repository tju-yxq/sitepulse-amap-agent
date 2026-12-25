from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app.config import get_settings
from app.db import DatabaseRepository
from app.presets import DEFAULT_WEIGHTS, PRESET_SCENARIOS, SUPPORTED_CATEGORIES
from app.schemas import (
    AnalysisRunResponse,
    AnalyzeRequest,
    CandidateEvaluation,
    DebateRequest,
    DebateResponse,
    HealthResponse,
    JsonRpcRequest,
    JsonRpcResponse,
    PublicConfigResponse,
    RescoreRequest,
    RescoreResponse,
    RunListResponse,
    RunSummary,
    WhatIfRequest,
    WhatIfResponse,
)
from app.services.agent_service import SitePulseAgentService
from app.services.amap_mcp import AmapMCPAdapter
from app.services.spatial_engine import rescore_candidates

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    settings = get_settings()
    db = DatabaseRepository(settings=settings)
    agent = SitePulseAgentService(db=db, settings=settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="连锁门店 AI 空间选址与同城蚕食推演 Agent（v2.0：MCP JSON-RPC 2.0 + DeepSeek ReAct + 六边形最优偏移 + Monte Carlo + 多智能体博弈）",
    )

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.settings = settings
    app.state.db = db
    app.state.agent = agent

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict):
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        code = "RUN_NOT_FOUND" if exc.status_code == 404 else "INVALID_REQUEST"
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": code, "message": str(exc.detail)},
        )

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        db_ok = app.state.db.check_connection()
        s = app.state.settings
        return HealthResponse(
            status="ok",
            version=s.app_version,
            db_connected=db_ok,
            amap_mode="live" if s.has_amap_web_key else "demo",
            llm_mode="live" if s.has_llm_key else "fallback",
            cache_backend="mysql" if db_ok else "memory",
            timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        )

    @app.get("/api/config/public", response_model=PublicConfigResponse)
    async def public_config() -> PublicConfigResponse:
        """
        Public configuration for frontend map & presets.
        SECURITY: Never returns AMAP_WEB_KEY, securityJsCode, DB credentials, or LLM_API_KEY.
        """
        s = app.state.settings
        return PublicConfigResponse(
            app_name=s.app_name,
            amap_js_key=s.amap_js_key,
            amap_security_proxy=s.amap_security_proxy,
            data_mode="live" if s.has_amap_web_key else "demo",
            llm_enabled=s.has_llm_key,
            categories=SUPPORTED_CATEGORIES,
            default_weights=DEFAULT_WEIGHTS,
            presets=PRESET_SCENARIOS,
        )

    @app.get("/api/mcp/tools")
    async def list_mcp_tools() -> dict:
        return {
            "protocol": "mcp-jsonrpc-2.0",
            "protocolVersion": "2024-11-05",
            "tools": AmapMCPAdapter.list_tools(),
        }

    @app.post("/api/mcp/rpc", response_model=JsonRpcResponse)
    async def mcp_jsonrpc(req: JsonRpcRequest) -> JsonRpcResponse:
        """Standard MCP JSON-RPC 2.0 endpoint supporting initialize, tools/list, tools/call."""
        return await app.state.agent.mcp.handle_jsonrpc(req)

    @app.post("/api/analyze", response_model=AnalysisRunResponse)
    async def analyze(req: AnalyzeRequest) -> AnalysisRunResponse:
        try:
            return await app.state.agent.analyze(req)
        except Exception as exc:
            logger.exception("Analysis failed")
            raise HTTPException(
                status_code=500,
                detail={"code": "ANALYSIS_ERROR", "message": "分析执行失败", "detail": str(exc)},
            ) from exc

    @app.post("/api/analyze/stream")
    async def analyze_stream(req: AnalyzeRequest) -> StreamingResponse:
        async def event_generator() -> AsyncGenerator[str, None]:
            try:
                async for event_name, payload in app.state.agent.analyze_stream(req):
                    data_str = json.dumps(payload, ensure_ascii=False)
                    yield f"event: {event_name}\ndata: {data_str}\n\n"
            except Exception as exc:
                logger.exception("SSE stream failed")
                err = json.dumps(
                    {"code": "ANALYSIS_ERROR", "message": "分析流执行失败", "detail": str(exc)},
                    ensure_ascii=False,
                )
                yield f"event: error\ndata: {err}\n\n"

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.post("/api/rescore", response_model=RescoreResponse)
    async def rescore(req: RescoreRequest) -> RescoreResponse:
        """
        Instant (<20ms) weight rescoring + Monte Carlo N=500 recomputation with ZERO external API calls.
        """
        candidates: list[CandidateEvaluation] = []
        if req.candidates:
            candidates = list(req.candidates)
        elif req.run_id:
            saved = app.state.db.get_run(req.run_id)
            if not saved:
                raise HTTPException(
                    status_code=404,
                    detail={"code": "RUN_NOT_FOUND", "message": "未找到对应的推演记录"},
                )
            candidates = [CandidateEvaluation.model_validate(c) for c in saved.get("candidates", [])]

        if not candidates:
            raise HTTPException(
                status_code=400,
                detail={"code": "INVALID_REQUEST", "message": "请提供有效的 candidates 或 run_id"},
            )

        ranked, norm_weights, latency_ms = rescore_candidates(candidates, req.weights)
        top = ranked[0]
        return RescoreResponse(
            run_id=req.run_id,
            weights=req.weights,
            normalized_weights=norm_weights,
            candidates=ranked,
            recommended_candidate_id=top.candidate_id,
            recommended_candidate_name=top.name,
            latency_ms=latency_ms,
            external_api_calls=0,
        )

    @app.post("/api/whatif", response_model=WhatIfResponse)
    async def whatif(req: WhatIfRequest) -> WhatIfResponse:
        """Map-click counterfactual What-If simulation."""
        try:
            return await app.state.agent.simulate_whatif(req)
        except Exception as exc:
            logger.exception("What-If simulation failed")
            raise HTTPException(
                status_code=500,
                detail={"code": "ANALYSIS_ERROR", "message": "What-If 选点模拟失败", "detail": str(exc)},
            ) from exc

    @app.post("/api/debate", response_model=DebateResponse)
    async def debate(req: DebateRequest) -> DebateResponse:
        """Standalone 3-role Multi-Agent adversarial debate."""
        t0 = time.perf_counter()
        turns = await app.state.agent.run_adversarial_debate(
            city=req.city,
            brand=req.brand,
            category=req.category,
            candidates=req.candidates,
        )
        return DebateResponse(
            debate=turns,
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
        )

    @app.get("/api/runs", response_model=RunListResponse)
    async def list_runs(
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> RunListResponse:
        items_raw, total = app.state.db.list_runs(limit=limit, offset=offset)
        items = [RunSummary.model_validate(i) for i in items_raw]
        return RunListResponse(items=items, total=total)

    @app.get("/api/runs/{run_id}", response_model=AnalysisRunResponse)
    async def get_run(run_id: str) -> AnalysisRunResponse:
        saved = app.state.db.get_run(run_id)
        if not saved:
            raise HTTPException(
                status_code=404,
                detail={"code": "RUN_NOT_FOUND", "message": "未找到对应的推演记录"},
            )
        return AnalysisRunResponse.model_validate(saved)

    return app


app = create_app()
