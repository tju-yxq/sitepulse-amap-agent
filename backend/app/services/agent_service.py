from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Literal, Optional

import httpx

from app.config import Settings, get_settings
from app.db import DatabaseRepository
from app.presets import (
    get_category_config,
    get_city_center,
    get_default_candidates_for_city,
)
from app.schemas import (
    AnalysisRunResponse,
    AnalysisStats,
    AnalyzeRequest,
    CandidateEvaluation,
    CandidateInput,
    CandidateMetrics,
    DebateTurn,
    DecisionReport,
    JsonRpcRequest,
    PoiPoint,
    ReActStep,
    ToolCallRecord,
    WhatIfDelta,
    WhatIfRequest,
    WhatIfResponse,
)
from app.services.amap_client import AmapClient
from app.services.amap_mcp import AmapMCPAdapter
from app.services.spatial_engine import (
    build_hex_potential_grid,
    build_highlights_and_warnings,
    build_isochrone,
    compute_cannibalization,
    compute_composite_score,
    compute_dimension_scores,
    destination_point,
    haversine_m,
    run_monte_carlo_simulation,
)

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _extract_json_obj(text: str) -> Optional[dict[str, Any]]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except Exception:
        m = re.search(r"\{[\s\S]*\}", text)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
    return None


def _parse_poi_list(raw_pois: list[dict[str, Any]], brand_keyword: str = "") -> list[PoiPoint]:
    out: list[PoiPoint] = []
    for idx, p in enumerate(raw_pois):
        loc = str(p.get("location", ""))
        if "," not in loc:
            continue
        try:
            lng_s, lat_s = loc.split(",", 1)
            lng, lat = float(lng_s), float(lat_s)
        except ValueError:
            continue
        name = str(p.get("name", f"POI-{idx+1}"))
        addr_raw = p.get("address", "")
        addr = addr_raw if isinstance(addr_raw, str) else ""
        dist_raw = p.get("distance")
        dist_val: Optional[float] = None
        if dist_raw not in (None, "", []):
            try:
                dist_val = float(dist_raw)
            except (ValueError, TypeError):
                dist_val = None
        rating_val: Optional[float] = None
        biz = p.get("biz_ext")
        if isinstance(biz, dict) and biz.get("rating") not in (None, "", []):
            try:
                rating_val = float(biz["rating"])
            except (ValueError, TypeError):
                rating_val = None
        out.append(
            PoiPoint(
                id=str(p.get("id") or f"poi-{idx+1}"),
                name=name,
                address=addr,
                lng=round(lng, 6),
                lat=round(lat, 6),
                category=str(p.get("type", "")),
                distance_m=dist_val,
                rating=rating_val,
                brand_match=bool(brand_keyword and brand_keyword.lower() in name.lower()),
            )
        )
    return out


class SitePulseAgentService:
    """
    v2.0 Spatial Site Selection & Cannibalization Simulation Agent:
      1. Candidate geocoding & existing brand store discovery (Amap MCP JSON-RPC 2.0)
      2. Multi-ring POI profiling + 15-min isochrone + Huff cannibalization
      3. 19-cell Hexagonal Net-Incremental Potential Field & Optimal Shift Solver
      4. Monte Carlo N=500 Uncertainty & Win-Probability Simulation
      5. DeepSeek Native Function Calling ReAct Loop (autonomously invokes MCP tools on high cannibalization)
      6. 3-Role Multi-Agent Adversarial Debate (Growth BD vs Risk CFO -> Chief Judge)
      7. Executive Report Streaming + Map-Click Counterfactual What-If Simulation
    """

    def __init__(
        self,
        db: DatabaseRepository,
        settings: Optional[Settings] = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.amap_client = AmapClient(db=db, settings=self.settings)
        self.mcp = AmapMCPAdapter(client=self.amap_client)

    async def _llm_chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 380,
        temperature: float = 0.3,
    ) -> Optional[dict[str, Any]]:
        if not self.settings.has_llm_key:
            return None
        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        try:
            async with httpx.AsyncClient(timeout=min(20.0, self.settings.llm_timeout_seconds)) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
                content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
                return _extract_json_obj(content)
        except Exception as exc:
            logger.warning("LLM JSON call failed: %s", exc)
            return None

    async def _resolve_candidates(
        self,
        req: AnalyzeRequest,
        emit_tool: Any,
    ) -> list[tuple[str, str, float, float]]:
        inputs: list[CandidateInput] = list(req.candidates)
        if not inputs:
            inputs = get_default_candidates_for_city(req.city)

        resolved: list[tuple[str, str, float, float]] = []
        for c in inputs[:5]:
            if c.lng is not None and c.lat is not None:
                resolved.append((c.name, c.address or c.name, round(c.lng, 6), round(c.lat, 6)))
                continue

            query_addr = c.address or c.name
            data, rec = await self.mcp.invoke_tool(
                "maps_geo",
                {"address": query_addr, "city": req.city},
                summary_fn=lambda d, nm=c.name: (
                    f"地理编码「{nm}」-> {d['geocodes'][0]['location']}"
                    if d.get("geocodes")
                    else f"地理编码「{nm}」回退至城市中心"
                ),
            )
            await emit_tool(rec)
            geos = data.get("geocodes") or []
            if geos and "," in str(geos[0].get("location", "")):
                lng_s, lat_s = str(geos[0]["location"]).split(",", 1)
                fmt_addr = str(geos[0].get("formatted_address") or query_addr)
                resolved.append((c.name, fmt_addr, round(float(lng_s), 6), round(float(lat_s), 6)))
            else:
                cx, cy = get_city_center(req.city)
                resolved.append((c.name, query_addr, cx, cy))
        return resolved

    async def _evaluate_candidate(
        self,
        idx: int,
        name: str,
        address: str,
        lng: float,
        lat: float,
        req: AnalyzeRequest,
        existing_stores: list[PoiPoint],
        emit_tool: Any,
        candidate_id: Optional[str] = None,
    ) -> CandidateEvaluation:
        loc_str = f"{lng},{lat}"
        cat_cfg = get_category_config(req.category)

        comp_task = self.mcp.invoke_tool(
            "maps_around_search",
            {
                "location": loc_str,
                "keywords": cat_cfg["keywords"],
                "types": cat_cfg["types"],
                "radius": 1500,
                "offset": 25,
                "category_hint": req.category,
                "seed_label": f"{req.city}:{name}:comp",
            },
            summary_fn=lambda d, nm=name: f"「{nm}」1.5km 检索到 {len(d.get('pois') or [])} 家同类竞品 POI",
        )
        transit_task = self.mcp.invoke_tool(
            "maps_around_search",
            {
                "location": loc_str,
                "keywords": "地铁站|公交站",
                "types": "150500|150700",
                "radius": 800,
                "offset": 20,
                "category_hint": "交通设施",
                "seed_label": f"{req.city}:{name}:transit",
            },
            summary_fn=lambda d, nm=name: f"「{nm}」800m 检索到 {len(d.get('pois') or [])} 个地铁/公交站点",
        )
        office_task = self.mcp.invoke_tool(
            "maps_around_search",
            {
                "location": loc_str,
                "keywords": "写字楼|住宅区",
                "types": "120201|120300",
                "radius": 1000,
                "offset": 25,
                "category_hint": "商务住宅",
                "seed_label": f"{req.city}:{name}:office",
            },
            summary_fn=lambda d, nm=name: f"「{nm}」1km 检索到 {len(d.get('pois') or [])} 处写字楼/住宅客源",
        )
        comm_task = self.mcp.invoke_tool(
            "maps_around_search",
            {
                "location": loc_str,
                "keywords": "购物中心|商场",
                "types": "060100|060101",
                "radius": 1000,
                "offset": 20,
                "category_hint": "购物服务",
                "seed_label": f"{req.city}:{name}:comm",
            },
            summary_fn=lambda d, nm=name: f"「{nm}」1km 检索到 {len(d.get('pois') or [])} 处商业配套",
        )

        (comp_data, comp_rec), (tr_data, tr_rec), (of_data, of_rec), (cm_data, cm_rec) = await asyncio.gather(
            comp_task, transit_task, office_task, comm_task
        )
        for rec in (comp_rec, tr_rec, of_rec, cm_rec):
            await emit_tool(rec)

        all_comp_pois = _parse_poi_list(comp_data.get("pois") or [], brand_keyword=req.brand)
        competitors = [p for p in all_comp_pois if not p.brand_match]
        transit_pois = _parse_poi_list(tr_data.get("pois") or [])
        office_pois = _parse_poi_list(of_data.get("pois") or [])
        comm_pois = _parse_poi_list(cm_data.get("pois") or [])

        for p in competitors:
            if p.distance_m is None:
                p.distance_m = round(haversine_m(lng, lat, p.lng, p.lat), 1)
        for p in transit_pois:
            if p.distance_m is None:
                p.distance_m = round(haversine_m(lng, lat, p.lng, p.lat), 1)

        probe_dist_m = (72.0 if req.transport_mode == "walking" else 360.0) * req.isochrone_minutes
        dir_tool = "maps_direction_walking" if req.transport_mode == "walking" else "maps_direction_driving"
        cardinal_bearings = [0, 90, 180, 270]
        cardinal_labels = {0: "正北", 90: "正东", 180: "正南", 270: "正西"}

        dir_tasks = []
        for b in cardinal_bearings:
            dlng, dlat = destination_point(lng, lat, b, probe_dist_m)
            dir_tasks.append(
                self.mcp.invoke_tool(
                    dir_tool,
                    {"origin": loc_str, "destination": f"{dlng},{dlat}"},
                    summary_fn=lambda d, nm=name, lbl=cardinal_labels[b]: (
                        f"「{nm}」{lbl}等时圈采样：路网 {int(float(d['route']['paths'][0]['distance']))}m / "
                        f"{max(1, int(round(float(d['route']['paths'][0]['duration']) / 60)))}min"
                        if ((d.get("route") or {}).get("paths"))
                        else f"「{nm}」{lbl}等时圈采样完成"
                    ),
                )
            )
        dir_results = await asyncio.gather(*dir_tasks)

        cardinal_ratios: dict[int, float] = {}
        target_sec = req.isochrone_minutes * 60.0
        for b, (d_data, d_rec) in zip(cardinal_bearings, dir_results):
            await emit_tool(d_rec)
            paths = ((d_data.get("route") or {}).get("paths")) or []
            if paths:
                dur_s = max(60.0, float(paths[0].get("duration", target_sec)))
                cardinal_ratios[b] = round(max(0.45, min(1.12, target_sec / dur_s)), 3)
            else:
                cardinal_ratios[b] = 0.82

        isochrone = build_isochrone(
            lng=lng,
            lat=lat,
            mode=req.transport_mode,
            minutes=req.isochrone_minutes,
            cardinal_ratios=cardinal_ratios,
        )

        real_travel_times: dict[str, float] = {}
        if existing_stores:
            nearest_store = min(existing_stores, key=lambda s: haversine_m(lng, lat, s.lng, s.lat))
            nearest_dist = haversine_m(lng, lat, nearest_store.lng, nearest_store.lat)
            if 5.0 < nearest_dist <= 3500.0:
                d_data, d_rec = await self.mcp.invoke_tool(
                    dir_tool,
                    {"origin": loc_str, "destination": f"{nearest_store.lng},{nearest_store.lat}"},
                    summary_fn=lambda d, sn=nearest_store.name: (
                        f"核验至最近既有门店「{sn}」真实通勤："
                        f"{max(1, int(round(float(d['route']['paths'][0]['duration']) / 60)))} 分钟"
                        if ((d.get("route") or {}).get("paths"))
                        else f"核验至「{sn}」通勤完成"
                    ),
                )
                await emit_tool(d_rec)
                paths = ((d_data.get("route") or {}).get("paths")) or []
                if paths:
                    real_travel_times[nearest_store.id] = float(paths[0].get("duration", 0)) / 60.0

        cann_rate, cann_risk, most_affected, cann_links = compute_cannibalization(
            cand_lng=lng,
            cand_lat=lat,
            existing_stores=existing_stores,
            mode=req.transport_mode,
            real_travel_times_min=real_travel_times,
        )

        own_dists = [haversine_m(lng, lat, s.lng, s.lat) for s in existing_stores]
        metrics = CandidateMetrics(
            competitors_500m=sum(1 for p in competitors if (p.distance_m or 9999) <= 500),
            competitors_1000m=sum(1 for p in competitors if (p.distance_m or 9999) <= 1000),
            competitors_1500m=len(competitors),
            own_stores_1500m=sum(1 for d in own_dists if d <= 1500),
            own_stores_3000m=sum(1 for d in own_dists if d <= 3000),
            transit_stations_800m=len(transit_pois),
            office_residential_pois_1000m=len(office_pois),
            commercial_pois_1000m=len(comm_pois),
            nearest_own_store_m=round(min(own_dists), 1) if own_dists else None,
            nearest_transit_m=round(min(p.distance_m for p in transit_pois if p.distance_m is not None), 1)
            if any(p.distance_m is not None for p in transit_pois)
            else None,
        )

        dims, gross_idx, cann_idx, net_inc = compute_dimension_scores(metrics, isochrone, cann_rate)
        composite = compute_composite_score(dims, req.weights)
        highlights, warnings = build_highlights_and_warnings(
            dims, metrics, isochrone, cann_rate, most_affected
        )

        # v2.0: 19-cell Hexagonal Net Incremental Potential Field & Optimal Shift Solver (<3ms)
        hex_grid, optimal_shift = build_hex_potential_grid(
            center_lng=lng,
            center_lat=lat,
            base_gross_traffic=gross_idx,
            base_cannibalization_rate=cann_rate,
            existing_stores=existing_stores,
            nearby_competitors=competitors,
            mode=req.transport_mode,
        )

        return CandidateEvaluation(
            candidate_id=candidate_id or f"cand-{idx + 1}",
            rank=idx + 1,
            name=name,
            address=address,
            lng=lng,
            lat=lat,
            composite_score=composite,
            net_incremental_score=net_inc,
            gross_traffic_index=gross_idx,
            cannibalized_traffic_index=cann_idx,
            cannibalization_rate=cann_rate,
            cannibalization_risk=cann_risk,
            most_affected_store=most_affected,
            cannibalization_links=cann_links,
            dimension_scores=dims,
            metrics=metrics,
            isochrone=isochrone,
            nearby_competitors=competitors[:15],
            highlights=highlights,
            warnings=warnings,
            hex_grid=hex_grid,
            optimal_shift=optimal_shift,
        )

    # ---------------- v2.0 DeepSeek Native Function Calling ReAct Loop ----------------

    async def _run_react_loop(
        self,
        req: AnalyzeRequest,
        candidates: list[CandidateEvaluation],
        existing_stores: list[PoiPoint],
        emit_tool: Any,
    ) -> list[ReActStep]:
        """
        Genuine DeepSeek native Function Calling (`tools=[...]`) ReAct Loop (3-5 steps).
        When any candidate has high cannibalization (>50%), autonomously calls
        `maps_optimal_shift_search` (and `maps_regeo` on the shift point) via MCP JSON-RPC 2.0.
        Gracefully runs deterministic ReAct execution when LLM key is absent or times out.
        """
        steps: list[ReActStep] = []
        high_cann = [c for c in candidates if c.cannibalization_rate >= 50.0]
        target_cand = high_cann[0] if high_cann else max(candidates, key=lambda c: c.cannibalization_rate)

        step_idx = 1
        steps.append(
            ReActStep(
                step_index=step_idx,
                phase="thought",
                title="空间态势诊断与自主规划",
                tool_name=None,
                rpc_request=None,
                summary=(
                    f"检测到「{target_cand.name}」同城蚕食率高达 {target_cand.cannibalization_rate:.1f}%（超过 50% 警戒线），"
                    f"触发自主反事实偏移规划：调用 MCP JSON-RPC `maps_optimal_shift_search` 搜索 1.2km 六边形低蚕食洼地。"
                    if target_cand.cannibalization_rate >= 50.0
                    else f"已完成 {len(candidates)} 个候选点位基础评估，最高蚕食点位为「{target_cand.name}」({target_cand.cannibalization_rate:.1f}%)，"
                    f"执行 MCP 反事实微调核验以确认局部最优落位。"
                ),
                timestamp=_now_iso(),
            )
        )
        step_idx += 1

        executed_via_llm = False
        if self.settings.has_llm_key:
            try:
                url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
                headers = {
                    "Authorization": f"Bearer {self.settings.llm_api_key}",
                    "Content-Type": "application/json",
                }
                brief = [
                    {
                        "name": c.name,
                        "lng": c.lng,
                        "lat": c.lat,
                        "composite_score": c.composite_score,
                        "cannibalization_rate": c.cannibalization_rate,
                        "gross_traffic_index": c.gross_traffic_index,
                    }
                    for c in candidates
                ]
                messages: list[dict[str, Any]] = [
                    {
                        "role": "system",
                        "content": (
                            "你是商址智策空间智能 ReAct Agent。请先调用 `maps_optimal_shift_search` 对高蚕食或重点候选点位执行反事实偏移搜索，"
                            "拿到结果后再用 1 句简短中文总结反思（不超过 80 字）。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"城市:{req.city}, 品牌:{req.brand}, 出行:{req.transport_mode}。"
                            f"候选评估:{json.dumps(brief, ensure_ascii=False)}。"
                            f"重点关注点位「{target_cand.name}」(lng={target_cand.lng}, lat={target_cand.lat}, 蚕食率={target_cand.cannibalization_rate}%)。"
                        ),
                    },
                ]
                tools = self.mcp.openai_tool_schemas(["maps_optimal_shift_search", "maps_regeo"])

                async with httpx.AsyncClient(timeout=18.0) as client:
                    # Round 1: DeepSeek native Function Calling
                    resp1 = await client.post(
                        url,
                        headers=headers,
                        json={
                            "model": self.settings.llm_model,
                            "messages": messages,
                            "tools": tools,
                            "tool_choice": "auto",
                            "temperature": 0.2,
                            "max_tokens": 260,
                        },
                    )
                    resp1.raise_for_status()
                    msg1 = (resp1.json().get("choices") or [{}])[0].get("message") or {}
                    tool_calls = msg1.get("tool_calls") or []

                    if tool_calls:
                        executed_via_llm = True
                        messages.append(msg1)
                        for tc in tool_calls[:2]:
                            fn_name = tc.get("function", {}).get("name", "maps_optimal_shift_search")
                            raw_args = tc.get("function", {}).get("arguments", "{}")
                            try:
                                fn_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                            except Exception:
                                fn_args = {}

                            if fn_name == "maps_optimal_shift_search":
                                fn_args.setdefault("lng", target_cand.lng)
                                fn_args.setdefault("lat", target_cand.lat)
                                fn_args.setdefault("city", req.city)
                                fn_args.setdefault("brand", req.brand)
                                fn_args.setdefault("base_gross_traffic", target_cand.gross_traffic_index)
                                fn_args.setdefault("transport_mode", req.transport_mode)

                            rpc_req = JsonRpcRequest(
                                id=f"rpc-{uuid.uuid4().hex[:6]}",
                                method="tools/call",
                                params={"name": fn_name, "arguments": fn_args},
                            )
                            steps.append(
                                ReActStep(
                                    step_index=step_idx,
                                    phase="tool_call",
                                    title=f"DeepSeek 自主调用 MCP `{fn_name}`",
                                    tool_name=fn_name,
                                    rpc_request=rpc_req.model_dump(),
                                    summary=f"JSON-RPC 2.0 `tools/call` -> {fn_name}({json.dumps(fn_args, ensure_ascii=False)[:110]})",
                                    timestamp=_now_iso(),
                                )
                            )
                            step_idx += 1

                            # Execute via standard MCP JSON-RPC 2.0 server
                            rpc_exec_args = dict(fn_args)
                            if fn_name == "maps_optimal_shift_search":
                                rpc_exec_args["_existing_stores"] = existing_stores
                            rpc_resp = await self.mcp.handle_jsonrpc(
                                JsonRpcRequest(
                                    id=rpc_req.id,
                                    method="tools/call",
                                    params={"name": fn_name, "arguments": rpc_exec_args},
                                )
                            )
                            obs_text = ""
                            if rpc_resp.result:
                                meta_rec = (rpc_resp.result.get("_meta") or {}).get("tool_record")
                                if meta_rec:
                                    await emit_tool(ToolCallRecord.model_validate(meta_rec))
                                obs_text = ((rpc_resp.result.get("content") or [{}])[0]).get("text", "{}")
                                obs_summary = (meta_rec or {}).get("summary", obs_text[:120])
                            else:
                                obs_summary = rpc_resp.error.message if rpc_resp.error else "工具调用异常"
                                obs_text = json.dumps({"error": obs_summary}, ensure_ascii=False)

                            steps.append(
                                ReActStep(
                                    step_index=step_idx,
                                    phase="observation",
                                    title=f"MCP 工具观测返回 (`{fn_name}`)",
                                    tool_name=fn_name,
                                    rpc_request=None,
                                    summary=obs_summary,
                                    timestamp=_now_iso(),
                                )
                            )
                            step_idx += 1

                            messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": tc.get("id", "call_1"),
                                    "content": obs_text[:800],
                                }
                            )

                        # Round 2: DeepSeek Reflection
                        resp2 = await client.post(
                            url,
                            headers=headers,
                            json={
                                "model": self.settings.llm_model,
                                "messages": messages,
                                "temperature": 0.25,
                                "max_tokens": 180,
                            },
                        )
                        resp2.raise_for_status()
                        refl_text = (
                            ((resp2.json().get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
                        )
                        if refl_text:
                            steps.append(
                                ReActStep(
                                    step_index=step_idx,
                                    phase="reflection",
                                    title="DeepSeek 空间反思与策略收敛",
                                    tool_name=None,
                                    rpc_request=None,
                                    summary=refl_text[:240],
                                    timestamp=_now_iso(),
                                )
                            )
            except Exception as exc:
                logger.warning("DeepSeek ReAct tool calling fallback triggered: %s", exc)

        if not executed_via_llm:
            fn_args = {
                "lng": target_cand.lng,
                "lat": target_cand.lat,
                "city": req.city,
                "brand": req.brand,
                "base_gross_traffic": target_cand.gross_traffic_index,
                "transport_mode": req.transport_mode,
            }
            rpc_req = JsonRpcRequest(
                id=f"rpc-{uuid.uuid4().hex[:6]}",
                method="tools/call",
                params={"name": "maps_optimal_shift_search", "arguments": fn_args},
            )
            steps.append(
                ReActStep(
                    step_index=step_idx,
                    phase="tool_call",
                    title="自主调用 MCP `maps_optimal_shift_search`",
                    tool_name="maps_optimal_shift_search",
                    rpc_request=rpc_req.model_dump(),
                    summary=f"JSON-RPC 2.0 `tools/call` -> maps_optimal_shift_search({target_cand.name})",
                    timestamp=_now_iso(),
                )
            )
            step_idx += 1

            rpc_resp = await self.mcp.handle_jsonrpc(
                JsonRpcRequest(
                    id=rpc_req.id,
                    method="tools/call",
                    params={
                        "name": "maps_optimal_shift_search",
                        "arguments": {**fn_args, "_existing_stores": existing_stores},
                    },
                )
            )
            meta_rec = ((rpc_resp.result or {}).get("_meta") or {}).get("tool_record")
            if meta_rec:
                await emit_tool(ToolCallRecord.model_validate(meta_rec))
            obs_summary = (meta_rec or {}).get("summary", "六边形微调搜索完成")
            steps.append(
                ReActStep(
                    step_index=step_idx,
                    phase="observation",
                    title="MCP 工具观测返回 (`maps_optimal_shift_search`)",
                    tool_name="maps_optimal_shift_search",
                    rpc_request=None,
                    summary=obs_summary,
                    timestamp=_now_iso(),
                )
            )
            step_idx += 1

            sh = target_cand.optimal_shift
            steps.append(
                ReActStep(
                    step_index=step_idx,
                    phase="reflection",
                    title="空间反思与策略收敛",
                    tool_name=None,
                    rpc_request=None,
                    summary=(
                        sh.reason
                        if sh
                        else f"已完成对「{target_cand.name}」的蚕食敏感性复核，建议结合首选点位与净增量排序推进选址。"
                    ),
                    timestamp=_now_iso(),
                )
            )

        return steps

    # ---------------- v2.0 Multi-Agent Adversarial Debate ----------------

    async def run_adversarial_debate(
        self,
        city: str,
        brand: str,
        category: str,
        candidates: list[CandidateEvaluation],
    ) -> list[DebateTurn]:
        """
        3-Role Multi-Agent Adversarial Debate:
          1. 增长派 BD Agent (growth_bd) & 风控派 CFO Agent (risk_cfo) run in parallel via asyncio.gather
          2. 首席裁判 Agent (chief_judge) synthesizes final verdict: 建议立即落地 | 建议偏移选址 | 建议暂缓
        """
        top = candidates[0]
        worst_cann = max(candidates, key=lambda c: c.cannibalization_rate)
        compact = [
            {
                "rank": c.rank,
                "name": c.name,
                "score": c.composite_score,
                "gross_traffic": c.gross_traffic_index,
                "cannibalization_pct": c.cannibalization_rate,
                "net_incremental": c.net_incremental_score,
                "win_prob_pct": c.monte_carlo.win_probability if c.monte_carlo else None,
                "ci_95": (
                    [c.monte_carlo.ci_95_low, c.monte_carlo.ci_95_high] if c.monte_carlo else None
                ),
                "optimal_shift": (
                    {
                        "dir": c.optimal_shift.direction_label,
                        "dist_m": c.optimal_shift.shift_distance_m,
                        "cann_after": c.optimal_shift.cannibalization_after,
                        "net_gain_pct": c.optimal_shift.net_gain_delta_pct,
                    }
                    if c.optimal_shift
                    else None
                ),
            }
            for c in candidates
        ]
        ctx_json = json.dumps(compact, ensure_ascii=False)

        async def _run_bd() -> DebateTurn:
            if self.settings.has_llm_key:
                res = await self._llm_chat_json(
                    system_prompt=(
                        "你是连锁品牌【增长派 BD Agent】，立场是抢占核心高客流点位与品牌曝光。"
                        "严格输出 JSON: {\"stance\":\"一句话核心主张\",\"headline\":\"15字内标题\",\"key_points\":[\"论据1\",\"论据2\",\"论据3\"]}"
                    ),
                    user_prompt=f"{city} · {brand}({category}) 候选数据：{ctx_json}",
                    max_tokens=280,
                )
                if res and res.get("stance"):
                    return DebateTurn(
                        role="growth_bd",
                        role_label="增长派 BD Agent",
                        stance=str(res["stance"])[:180],
                        headline=str(res.get("headline") or f"优先卡位「{top.name}」抢占核心客流")[:60],
                        key_points=[str(x)[:100] for x in (res.get("key_points") or [])[:3]],
                        verdict=None,
                        confidence=None,
                        model_name=self.settings.llm_model,
                    )
            best_gross = max(candidates, key=lambda c: c.gross_traffic_index)
            return DebateTurn(
                role="growth_bd",
                role_label="增长派 BD Agent",
                stance=f"建议优先锁定「{top.name}」（综合 {top.composite_score:.1f} 分），同时关注「{best_gross.name}」的头部毛客流曝光（{best_gross.gross_traffic_index:.1f}）。",
                headline=f"抢占高势能商圈，扩大{city}品牌声量",
                key_points=[
                    f"「{top.name}」净增量客流指数达 {top.net_incremental_score:.1f}，Monte Carlo 500次模拟胜率 {top.monte_carlo.win_probability if top.monte_carlo else 75.0:.1f}%",
                    f"15分钟覆盖 {top.isochrone.area_sqkm:.2f} km²，周边写字楼/住宅与商业配套形成天然复购闭环",
                    f"竞争格局验证需求真实存在，晚入场将被竞品锁定黄金铺位",
                ],
                verdict=None,
                confidence=None,
                model_name=None,
            )

        async def _run_cfo() -> DebateTurn:
            if self.settings.has_llm_key:
                res = await self._llm_chat_json(
                    system_prompt=(
                        "你是连锁品牌【风控派 CFO Agent】，立场是严控同城蚕食、单店回收期与不确定性风险。"
                        "严格输出 JSON: {\"stance\":\"一句话风控主张\",\"headline\":\"15字内标题\",\"key_points\":[\"风险点1\",\"风险点2\",\"风险点3\"]}"
                    ),
                    user_prompt=f"{city} · {brand}({category}) 候选数据：{ctx_json}",
                    max_tokens=280,
                )
                if res and res.get("stance"):
                    return DebateTurn(
                        role="risk_cfo",
                        role_label="风控派 CFO Agent",
                        stance=str(res["stance"])[:180],
                        headline=str(res.get("headline") or "严守同城蚕食红线，保障单店净增量")[:60],
                        key_points=[str(x)[:100] for x in (res.get("key_points") or [])[:3]],
                        verdict=None,
                        confidence=None,
                        model_name=self.settings.llm_model,
                    )
            return DebateTurn(
                role="risk_cfo",
                role_label="风控派 CFO Agent",
                stance=f"警惕「{worst_cann.name}」高达 {worst_cann.cannibalization_rate:.1f}% 的同城蚕食风险，切忌用新店租金换取老店存量客流转移。",
                headline="严控内部蚕食损耗，优先考核净增量 ROI",
                key_points=[
                    f"「{worst_cann.name}」毛客流 {worst_cann.gross_traffic_index:.1f} 但被自身门店分流 {worst_cann.cannibalized_traffic_index:.1f}",
                    (
                        f"通过六边形势能场向{worst_cann.optimal_shift.direction_label}偏移 {int(worst_cann.optimal_shift.shift_distance_m)}m 可将蚕食降至 {worst_cann.optimal_shift.cannibalization_after:.1f}%"
                        if worst_cann.optimal_shift and worst_cann.optimal_shift.shift_distance_m >= 40
                        else f"首选「{top.name}」95% 置信区间为 [{top.monte_carlo.ci_95_low:.1f}, {top.monte_carlo.ci_95_high:.1f}]，需核验租金坪效"
                        if top.monte_carlo
                        else "建议严格控制 500m 内同品牌保护半径"
                    ),
                    f"1km 内已有 {top.metrics.competitors_1000m} 家同类竞品，需预留获客补贴与爬坡现金流",
                ],
                verdict=None,
                confidence=None,
                model_name=None,
            )

        bd_turn, cfo_turn = await asyncio.gather(_run_bd(), _run_cfo())

        # Determine sensible default verdict from quantitative thresholds
        default_verdict: Literal["建议立即落地", "建议偏移选址", "建议暂缓"]
        if top.cannibalization_rate < 20.0 and top.composite_score >= 70.0:
            default_verdict = "建议立即落地"
        elif top.optimal_shift and top.optimal_shift.shift_distance_m >= 40.0 and top.optimal_shift.net_gain_delta_pct >= 8.0:
            default_verdict = "建议偏移选址"
        elif top.composite_score < 58.0 or top.cannibalization_rate >= 45.0:
            default_verdict = "建议暂缓"
        else:
            default_verdict = "建议立即落地"

        judge_turn: Optional[DebateTurn] = None
        if self.settings.has_llm_key:
            res_j = await self._llm_chat_json(
                system_prompt=(
                    "你是【首席裁判 Agent】，综合增长派 BD 与风控派 CFO 的辩论给出最终裁决。"
                    "verdict 必须严格从 [\"建议立即落地\", \"建议偏移选址\", \"建议暂缓\"] 中选一个。"
                    "严格输出 JSON: {\"verdict\":\"建议立即落地\",\"confidence\":86,\"headline\":\"18字内裁决标题\",\"stance\":\"一句话最终裁决\",\"key_points\":[\"裁决依据1\",\"裁决依据2\",\"下一步动作\"]}"
                ),
                user_prompt=(
                    f"{city} · {brand}({category}) 首选点位：{top.name} (综合{top.composite_score}, 蚕食{top.cannibalization_rate}%, 净增量{top.net_incremental_score})。\n"
                    f"BD 观点：{bd_turn.stance}\nCFO 观点：{cfo_turn.stance}"
                ),
                max_tokens=300,
            )
            if res_j and res_j.get("stance"):
                raw_v = str(res_j.get("verdict", default_verdict))
                verdict_val: Literal["建议立即落地", "建议偏移选址", "建议暂缓"] = (
                    raw_v if raw_v in ("建议立即落地", "建议偏移选址", "建议暂缓") else default_verdict  # type: ignore[assignment]
                )
                conf_raw = res_j.get("confidence")
                conf_val = float(conf_raw) if isinstance(conf_raw, (int, float)) else 84.0
                judge_turn = DebateTurn(
                    role="chief_judge",
                    role_label="首席裁判 Agent",
                    stance=str(res_j["stance"])[:200],
                    headline=str(res_j.get("headline") or f"终审裁决：{verdict_val}（{top.name}）")[:60],
                    key_points=[str(x)[:110] for x in (res_j.get("key_points") or [])[:3]],
                    verdict=verdict_val,
                    confidence=round(max(50.0, min(99.0, conf_val)), 1),
                    model_name=self.settings.llm_model,
                )

        if judge_turn is None:
            conf_val = round(
                min(96.0, max(62.0, (top.monte_carlo.win_probability if top.monte_carlo else 78.0) * 0.45 + 48.0)),
                1,
            )
            judge_turn = DebateTurn(
                role="chief_judge",
                role_label="首席裁判 Agent",
                stance=(
                    f"综合增长势能与蚕食风控，对首选点位「{top.name}」给出【{default_verdict}】裁决"
                    f"（综合得分 {top.composite_score:.1f}，净增量 {top.net_incremental_score:.1f}，蚕食率 {top.cannibalization_rate:.1f}%）。"
                ),
                headline=f"终审裁决：{default_verdict} · {top.name}",
                key_points=[
                    f"采纳 BD 对「{top.name}」客流与交通可达性的核心判断，同时以 CFO 净增量口径过滤高蚕食商圈",
                    (
                        f"Monte Carlo 500次扰动稳健度评级 {top.monte_carlo.robustness_grade}（95% CI: {top.monte_carlo.ci_95_low:.1f}–{top.monte_carlo.ci_95_high:.1f}）"
                        if top.monte_carlo
                        else "多维指标表现均衡"
                    ),
                    (
                        f"执行建议：{top.optimal_shift.reason}"
                        if top.optimal_shift
                        else "建议进入物业谈租与人流实测阶段"
                    ),
                ],
                verdict=default_verdict,
                confidence=conf_val,
                model_name=None,
            )

        return [bd_turn, cfo_turn, judge_turn]

    # ---------------- v2.0 Map-Click Counterfactual What-If ----------------

    async def simulate_whatif(self, req: WhatIfRequest) -> WhatIfResponse:
        t0 = time.perf_counter()
        tool_trace: list[ToolCallRecord] = []

        async def _emit(rec: ToolCallRecord) -> None:
            tool_trace.append(rec)

        loc_str = f"{round(req.lng, 6)},{round(req.lat, 6)}"
        regeo_data, regeo_rec = await self.mcp.invoke_tool(
            "maps_regeo",
            {"location": loc_str},
            summary_fn=lambda d: f"逆地理编码地图选点 -> {((d.get('regeocode') or {}).get('formatted_address') or loc_str)[:40]}",
        )
        await _emit(regeo_rec)
        resolved_addr = (
            ((regeo_data.get("regeocode") or {}).get("formatted_address")) or f"地图选点 ({loc_str})"
        )
        short_name = resolved_addr.replace(req.city, "").replace("市", "").strip()[:18] or f"模拟选点({req.lng:.3f},{req.lat:.3f})"

        # Reuse existing stores & top1 reference from saved run if available
        existing_stores: list[PoiPoint] = list(req.existing_brand_stores or [])
        top1_ref: Optional[CandidateEvaluation] = None
        if req.run_id:
            saved = self.db.get_run(req.run_id)
            if saved:
                if not existing_stores:
                    existing_stores = [PoiPoint.model_validate(s) for s in saved.get("existing_brand_stores", [])]
                saved_cands = saved.get("candidates") or []
                if saved_cands:
                    top1_ref = CandidateEvaluation.model_validate(saved_cands[0])

        if not existing_stores:
            stores_data, stores_rec = await self.mcp.invoke_tool(
                "maps_text_search",
                {"keywords": req.brand, "city": req.city, "offset": 25},
                summary_fn=lambda d: f"检索到 {len(d.get('pois') or [])} 家「{req.brand}」既有门店",
            )
            await _emit(stores_rec)
            existing_stores = _parse_poi_list(stores_data.get("pois") or [], brand_keyword=req.brand)
            for s in existing_stores:
                s.brand_match = True

        pseudo_req = AnalyzeRequest(
            city=req.city,
            brand=req.brand,
            category=req.category,
            weights=req.weights,
            transport_mode=req.transport_mode,
            isochrone_minutes=req.isochrone_minutes,
        )

        cand = await self._evaluate_candidate(
            idx=0,
            name=f"What-If · {short_name}",
            address=resolved_addr,
            lng=round(req.lng, 6),
            lat=round(req.lat, 6),
            req=pseudo_req,
            existing_stores=existing_stores,
            emit_tool=_emit,
            candidate_id=f"whatif-{uuid.uuid4().hex[:6]}",
        )

        mc_pool = [cand, top1_ref] if top1_ref is not None else [cand]
        mc_map = run_monte_carlo_simulation(mc_pool, req.weights, trials=500)
        cand = cand.model_copy(update={"monte_carlo": mc_map.get(cand.candidate_id)})

        delta: Optional[WhatIfDelta] = None
        if top1_ref is not None:
            sc_delta = round(cand.composite_score - top1_ref.composite_score, 1)
            net_delta = round(cand.net_incremental_score - top1_ref.net_incremental_score, 1)
            cann_delta = round(cand.cannibalization_rate - top1_ref.cannibalization_rate, 1)
            verdict: Literal["better", "comparable", "worse"]
            if sc_delta >= 2.0:
                verdict = "better"
            elif sc_delta >= -3.5:
                verdict = "comparable"
            else:
                verdict = "worse"
            summary = (
                f"对比当前 #1「{top1_ref.name}」：综合分 {sc_delta:+.1f}，"
                f"净增量 {net_delta:+.1f}，同城蚕食率 {cann_delta:+.1f}%。"
            )
            delta = WhatIfDelta(
                top1_name=top1_ref.name,
                composite_score_delta=sc_delta,
                net_incremental_delta=net_delta,
                cannibalization_rate_delta=cann_delta,
                verdict=verdict,
                summary=summary,
            )

        return WhatIfResponse(
            candidate=cand,
            resolved_address=resolved_addr,
            delta_vs_top1=delta,
            tool_trace=tool_trace,
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
        )

    # ---------------- Executive Report & Streaming Orchestrator ----------------

    def _build_deterministic_report(
        self,
        req: AnalyzeRequest,
        candidates: list[CandidateEvaluation],
        existing_stores: list[PoiPoint],
        data_mode: str,
    ) -> DecisionReport:
        top = candidates[0]
        worst_cann = max(candidates, key=lambda c: c.cannibalization_rate)
        mode_cn = "步行" if req.transport_mode == "walking" else "驾车"

        cann_warn = (
            f"「{worst_cann.name}」同城蚕食风险最高（预计蚕食率 {worst_cann.cannibalization_rate:.1f}%），"
            + (
                f"核心受影响既有门店为「{worst_cann.most_affected_store.existing_store_name}」"
                f"（直线距离 {int(worst_cann.most_affected_store.distance_m)}m，预计单店分流 "
                f"{worst_cann.most_affected_store.diversion_rate:.1f}%）。"
                if worst_cann.most_affected_store
                else "周边既有门店密集度较高。"
            )
            if worst_cann.cannibalization_rate >= 12.0
            else f"本次评估的 {len(candidates)} 个候选点位整体同城蚕食率均低于 12%，与既有门店网络互补性良好。"
        )

        methodology = (
            f"本次推演基于高德开放平台 MCP JSON-RPC 2.0 / Web Service 空间数据"
            f"（{'实时高德 API 数据' if data_mode == 'live' else '演示预置空间快照，配置 AMAP_WEB_KEY 后自动切换 100% 实时接口'}）："
            f"1）采用 4 方向真实道路{mode_cn}路径耗时采样插值构建 12 方位 {req.isochrone_minutes} 分钟等时圈；"
            f"2）基于 Huff 重力衰减模型与 19 格六边形净增量势能场求解反事实最优偏移点；"
            f"3）通过 Monte Carlo N=500 次参数扰动（β ~ N(1.8, 0.25)、权重 ±15%、客流噪声 ±12%）输出 95% 置信区间与胜率。\n"
            f"**口径与局限性提示**：POI 密度与路网可达性反映静态供给与潜在客群基数，未直接包含商场内部楼层动线、"
            f"具体铺位租金及外卖骑手实时运力；建议在初筛锁定的 Top 1-2 点位上结合门店租金坪效模型进行现场复核。"
        )

        transferability = (
            f"本评估引擎对城市与业态完全解耦：只需切换城市名称、品牌关键字与行业分类（当前：{req.city} · {req.brand} · {req.category}），"
            f"系统即可自动调用高德 MCP 工具链重建等时圈、六边形势能场与 Huff 蚕食矩阵，无需人工重标底图或硬编码商圈规则。"
        )

        rows = []
        for c in candidates:
            ci_str = (
                f"[{c.monte_carlo.ci_95_low:.1f}, {c.monte_carlo.ci_95_high:.1f}] ({c.monte_carlo.win_probability:.0f}%)"
                if c.monte_carlo
                else "-"
            )
            rows.append(
                f"| #{c.rank} | {c.name} | **{c.composite_score:.1f}** | {ci_str} | "
                f"{c.cannibalization_rate:.1f}% | **{c.net_incremental_score:.1f}** | {c.metrics.competitors_1000m} 家 |"
            )
        table_md = "\n".join(rows)

        summary = (
            f"综合 5 维空间指标、Huff 同城蚕食模型与 Monte Carlo 500 次稳健性模拟，推荐优先落地「{top.name}」"
            f"（综合得分 {top.composite_score:.1f}，净增量客流指数 {top.net_incremental_score:.1f}，同城蚕食率 {top.cannibalization_rate:.1f}%）。"
        )

        markdown = f"""## 一、核心选址建议（Executive Summary）

{summary}

| 排名 | 候选点位 | 综合得分 | 95% 置信区间 (胜率) | 同城蚕食率 | 净增量指数 | 1km 竞品 |
|:---:|:---|---:|:---:|---:|---:|---:|
{table_md}

### 首选推荐：{top.name}
- **核心优势**：{'；'.join(top.highlights) if top.highlights else '综合指标均衡'}。
- **空间微调建议**：{top.optimal_shift.reason if top.optimal_shift else '当前落位已接近局部最优。'}
- **既有网络关系**：全市共检索到 {len(existing_stores)} 家「{req.brand}」存量门店，该点位 1.5km 内有 {top.metrics.own_stores_1500m} 家既有门店，预计净增量客流转化率达到 **{100.0 - top.cannibalization_rate:.1f}%**。

## 二、同城蚕食风险预警

{cann_warn}

## 三、数据口径与局限性说明

{methodology}

## 四、跨城市与跨业态复用说明

{transferability}
"""
        return DecisionReport(
            markdown=markdown.strip(),
            summary=summary,
            recommended_candidate_id=top.candidate_id,
            recommended_candidate_name=top.name,
            cannibalization_warning=cann_warn,
            methodology_and_caveats=methodology,
            cross_city_transferability=transferability,
            generated_by="deterministic_fallback",
            model_name=None,
        )

    async def _stream_llm_report(
        self,
        req: AnalyzeRequest,
        candidates: list[CandidateEvaluation],
        existing_stores: list[PoiPoint],
        data_mode: str,
    ) -> AsyncGenerator[str, None]:
        top = candidates[0]
        compact_data = [
            {
                "rank": c.rank,
                "name": c.name,
                "composite_score": c.composite_score,
                "gross_traffic_index": c.gross_traffic_index,
                "cannibalization_rate_pct": c.cannibalization_rate,
                "net_incremental_score": c.net_incremental_score,
                "monte_carlo": c.monte_carlo.model_dump() if c.monte_carlo else None,
                "optimal_shift": c.optimal_shift.model_dump() if c.optimal_shift else None,
                "competitors_500m": c.metrics.competitors_500m,
                "competitors_1000m": c.metrics.competitors_1000m,
                "transit_800m": c.metrics.transit_stations_800m,
                "isochrone_sqkm": c.isochrone.area_sqkm,
            }
            for c in candidates
        ]

        prompt = (
            f"你是资深连锁品牌空间选址专家（商址智策 SitePulse v2.0 AI Agent）。\n"
            f"请严格基于以下高德空间推演、六边形最优偏移求解与 Monte Carlo 500次不确定性模拟结果，为「{req.city} · {req.brand}（{req.category}）」撰写专业 Markdown 决策报告。\n"
            f"既有门店数：{len(existing_stores)}，出行模式：{req.transport_mode}（{req.isochrone_minutes}分钟等时圈），首选点位：{top.name}。\n"
            f"量化结果：\n{json.dumps(compact_data, ensure_ascii=False, indent=2)}\n\n"
            f"按以下 4 个二级标题输出（严格基于上述数据，650-950 字）：\n"
            f"## 一、核心选址建议\n"
            f"## 二、同城蚕食风险预警与最优偏移建议\n"
            f"## 三、数据口径、Monte Carlo 稳健性与局限性说明\n"
            f"## 四、跨城市与跨业态复用说明"
        )

        url = f"{self.settings.llm_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": "你是一位严谨的数据驱动型连锁零售选址与空间智能分析师。"},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.35,
            "stream": True,
        }

        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_seconds) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk_str = line[5:].strip()
                    if chunk_str == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk_str)
                        delta = (obj.get("choices") or [{}])[0].get("delta", {})
                        content = delta.get("content")
                        if content:
                            yield content
                    except Exception:
                        continue

    async def analyze_stream(self, req: AnalyzeRequest) -> AsyncGenerator[tuple[str, dict[str, Any]], None]:
        run_id = str(uuid.uuid4())
        created_at = _now_iso()
        tool_trace: list[ToolCallRecord] = []
        pending_tool_events: list[ToolCallRecord] = []

        async def _record_tool(rec: ToolCallRecord) -> None:
            tool_trace.append(rec)
            pending_tool_events.append(rec)

        # Stage 1: Geocode & Existing Brand Store Discovery
        yield (
            "step",
            {
                "step_id": "discover",
                "stage": 1,
                "total_stages": 6,
                "title": "地理编码与存量门店检索",
                "detail": f"正在解析 {req.city} 候选点位并检索「{req.brand}」既有门店网络...",
                "progress": 12,
            },
        )

        resolved_candidates = await self._resolve_candidates(req, _record_tool)
        while pending_tool_events:
            yield ("tool_call", pending_tool_events.pop(0).model_dump())

        stores_data, stores_rec = await self.mcp.invoke_tool(
            "maps_text_search",
            {"keywords": req.brand, "city": req.city, "offset": 25},
            summary_fn=lambda d: f"在{req.city}检索到 {len(d.get('pois') or [])} 家「{req.brand}」存量门店",
        )
        await _record_tool(stores_rec)
        while pending_tool_events:
            yield ("tool_call", pending_tool_events.pop(0).model_dump())

        existing_stores = _parse_poi_list(stores_data.get("pois") or [], brand_keyword=req.brand)
        for s in existing_stores:
            s.brand_match = True

        # Stage 2: Spatial Profiling, Isochrone, Huff & Hex Optimal Shift
        yield (
            "step",
            {
                "step_id": "spatial_eval",
                "stage": 2,
                "total_stages": 6,
                "title": "POI 剖析、15 分钟等时圈与六边形势能场",
                "detail": f"正在并行评估 {len(resolved_candidates)} 个候选点位并构建 19 格六边形最优偏移势能场...",
                "progress": 32,
            },
        )

        evaluations: list[CandidateEvaluation] = []
        for idx, (cname, caddr, clng, clat) in enumerate(resolved_candidates):
            ev = await self._evaluate_candidate(
                idx=idx,
                name=cname,
                address=caddr,
                lng=clng,
                lat=clat,
                req=req,
                existing_stores=existing_stores,
                emit_tool=_record_tool,
            )
            while pending_tool_events:
                yield ("tool_call", pending_tool_events.pop(0).model_dump())
            evaluations.append(ev)

        # Stage 3: Ranking + Monte Carlo N=500 Uncertainty Simulation
        yield (
            "step",
            {
                "step_id": "monte_carlo",
                "stage": 3,
                "total_stages": 6,
                "title": "Huff 排序与 Monte Carlo 500 次稳健性模拟",
                "detail": "正在执行 500 次参数扰动模拟计算 95% 置信区间与胜率...",
                "progress": 52,
            },
        )

        evaluations.sort(key=lambda c: (-c.composite_score, -c.net_incremental_score, c.candidate_id))
        mc_map = run_monte_carlo_simulation(evaluations, req.weights, trials=500)
        ranked_candidates = [
            c.model_copy(update={"rank": i + 1, "monte_carlo": mc_map.get(c.candidate_id)})
            for i, c in enumerate(evaluations)
        ]

        for cand in ranked_candidates:
            yield ("candidate_scored", cand.model_dump())

        # Stage 4: DeepSeek Native Function Calling ReAct Loop
        yield (
            "step",
            {
                "step_id": "react",
                "stage": 4,
                "total_stages": 6,
                "title": "ReAct 自主规划与 MCP 反事实偏移核验",
                "detail": "Agent 正在自主诊断高蚕食点位并通过 MCP JSON-RPC 2.0 触发最优偏移求解...",
                "progress": 66,
            },
        )

        react_trace = await self._run_react_loop(req, ranked_candidates, existing_stores, _record_tool)
        while pending_tool_events:
            yield ("tool_call", pending_tool_events.pop(0).model_dump())
        for rs in react_trace:
            yield ("react_step", rs.model_dump())

        # Stage 5: Multi-Agent Adversarial Debate
        yield (
            "step",
            {
                "step_id": "debate",
                "stage": 5,
                "total_stages": 6,
                "title": "多智能体三方博弈辩论（BD vs CFO → 首席裁判）",
                "detail": "增长派 BD 与风控派 CFO 正在并行交锋，首席裁判汇总最终裁决...",
                "progress": 78,
            },
        )

        debate_turns = await self.run_adversarial_debate(
            city=req.city,
            brand=req.brand,
            category=req.category,
            candidates=ranked_candidates,
        )
        for dt in debate_turns:
            yield ("debate_turn", dt.model_dump())

        used_live = any(r.provider == "amap_mcp" for r in tool_trace)
        data_mode: str = "live" if used_live else "demo"

        # Stage 6: Executive AI Report Synthesis
        yield (
            "step",
            {
                "step_id": "report",
                "stage": 6,
                "total_stages": 6,
                "title": "AI 选址决策报告生成与归档",
                "detail": "正在流式撰写可执行选址决策报告...",
                "progress": 88,
            },
        )

        base_report = self._build_deterministic_report(req, ranked_candidates, existing_stores, data_mode)
        final_report = base_report

        if self.settings.has_llm_key:
            t_llm = time.perf_counter()
            chunks: list[str] = []
            try:
                async for piece in self._stream_llm_report(req, ranked_candidates, existing_stores, data_mode):
                    chunks.append(piece)
                    yield ("report_chunk", {"chunk": piece, "accumulated_length": sum(len(x) for x in chunks)})
                full_md = "".join(chunks).strip()
                if full_md:
                    final_report = base_report.model_copy(
                        update={
                            "markdown": full_md,
                            "generated_by": "llm",
                            "model_name": self.settings.llm_model,
                        }
                    )
                    llm_rec = ToolCallRecord(
                        id=f"tc-{uuid.uuid4().hex[:8]}",
                        tool_name="llm.executive_report",
                        mcp_tool="llm_synthesize_report",
                        endpoint="/chat/completions",
                        provider="llm",
                        params={"model": self.settings.llm_model, "candidates": len(ranked_candidates)},
                        status="ok",
                        latency_ms=max(1, int((time.perf_counter() - t_llm) * 1000)),
                        cached=False,
                        summary=f"LLM ({self.settings.llm_model}) 生成 {len(full_md)} 字决策报告",
                        timestamp=_now_iso(),
                    )
                    tool_trace.append(llm_rec)
                    yield ("tool_call", llm_rec.model_dump())
            except Exception as exc:
                logger.warning("LLM report generation failed, using deterministic fallback: %s", exc)
                for line in base_report.markdown.splitlines(keepends=True):
                    yield ("report_chunk", {"chunk": line, "accumulated_length": len(base_report.markdown)})
        else:
            acc = 0
            for para in base_report.markdown.split("\n\n"):
                piece = para + "\n\n"
                acc += len(piece)
                yield ("report_chunk", {"chunk": piece, "accumulated_length": acc})

        if ranked_candidates:
            avg_lng = round(sum(c.lng for c in ranked_candidates) / len(ranked_candidates), 6)
            avg_lat = round(sum(c.lat for c in ranked_candidates) / len(ranked_candidates), 6)
            city_center = [avg_lng, avg_lat]
        else:
            cx, cy = get_city_center(req.city)
            city_center = [cx, cy]

        stats = AnalysisStats(
            total_tool_calls=len(tool_trace),
            cache_hits=sum(1 for t in tool_trace if t.cached),
            total_latency_ms=sum(t.latency_ms for t in tool_trace),
            existing_store_count=len(existing_stores),
            total_competitors_analyzed=sum(c.metrics.competitors_1500m for c in ranked_candidates),
        )

        response = AnalysisRunResponse(
            run_id=run_id,
            created_at=created_at,
            data_mode=data_mode,  # type: ignore[arg-type]
            city=req.city,
            city_center=city_center,
            brand=req.brand,
            category=req.category,
            transport_mode=req.transport_mode,
            isochrone_minutes=req.isochrone_minutes,
            weights=req.weights,
            existing_brand_stores=existing_stores,
            candidates=ranked_candidates,
            report=final_report,
            tool_trace=tool_trace,
            stats=stats,
            react_trace=react_trace,
            debate=debate_turns,
        )

        result_dict = response.model_dump()
        self.db.save_run(
            run_id=run_id,
            city=req.city,
            brand=req.brand,
            category=req.category,
            request_payload=req.model_dump(),
            result_payload=result_dict,
        )
        self.db.log_tool_calls(run_id, [t.model_dump() for t in tool_trace])

        yield ("complete", result_dict)

    async def analyze(self, req: AnalyzeRequest) -> AnalysisRunResponse:
        final_payload: Optional[dict[str, Any]] = None
        async for event_name, payload in self.analyze_stream(req):
            if event_name == "complete":
                final_payload = payload
        if final_payload is None:
            raise RuntimeError("Analysis stream terminated without complete payload")
        return AnalysisRunResponse.model_validate(final_payload)
