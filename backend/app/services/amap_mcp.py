from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.schemas import JsonRpcError, JsonRpcRequest, JsonRpcResponse, PoiPoint, ToolCallRecord
from app.services.amap_client import AmapClient
from app.services.spatial_engine import build_hex_potential_grid, compute_cannibalization


MCP_TOOL_CATALOG: list[dict[str, Any]] = [
    {
        "name": "maps_geo",
        "description": "将中文地址或商圈名称解析为高德 GCJ-02 经纬度坐标",
        "amap_endpoint": "/v3/geocode/geo",
        "inputSchema": {
            "type": "object",
            "properties": {
                "address": {"type": "string", "description": "结构化地址或商圈名"},
                "city": {"type": "string", "description": "查询城市"},
            },
            "required": ["address"],
        },
    },
    {
        "name": "maps_regeo",
        "description": "逆地理编码：将地图点击坐标 lng,lat 解析为结构化中文地址与所属行政区商圈",
        "amap_endpoint": "/v3/geocode/regeo",
        "inputSchema": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "经纬度坐标 lng,lat"},
            },
            "required": ["location"],
        },
    },
    {
        "name": "maps_text_search",
        "description": "按关键字与城市检索品牌既有门店或地标 POI",
        "amap_endpoint": "/v3/place/text",
        "inputSchema": {
            "type": "object",
            "properties": {
                "keywords": {"type": "string", "description": "检索关键字"},
                "city": {"type": "string", "description": "限定城市"},
                "types": {"type": "string", "description": "高德 POI 分类编码"},
            },
            "required": ["keywords", "city"],
        },
    },
    {
        "name": "maps_around_search",
        "description": "以候选坐标为中心按半径检索竞品、交通枢纽、写字楼住宅及商业配套 POI",
        "amap_endpoint": "/v3/place/around",
        "inputSchema": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "中心点经纬度 lng,lat"},
                "keywords": {"type": "string", "description": "检索关键字"},
                "types": {"type": "string", "description": "高德 POI 分类编码"},
                "radius": {"type": "integer", "description": "查询半径(米)"},
            },
            "required": ["location"],
        },
    },
    {
        "name": "maps_direction_walking",
        "description": "计算两点间真实道路步行距离与耗时，用于15分钟步行等时圈边界采样与蚕食通勤衰减",
        "amap_endpoint": "/v3/direction/walking",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "起点 lng,lat"},
                "destination": {"type": "string", "description": "终点 lng,lat"},
            },
            "required": ["origin", "destination"],
        },
    },
    {
        "name": "maps_direction_driving",
        "description": "计算两点间真实道路驾车距离与耗时，用于驾车等时圈采样与跨商圈通达评估",
        "amap_endpoint": "/v3/direction/driving",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "起点 lng,lat"},
                "destination": {"type": "string", "description": "终点 lng,lat"},
            },
            "required": ["origin", "destination"],
        },
    },
    {
        "name": "maps_direction_transit_integrated",
        "description": "计算两点间公共交通（地铁/公交）综合换乘耗时与步行接驳距离",
        "amap_endpoint": "/v3/direction/transit/integrated",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "起点 lng,lat"},
                "destination": {"type": "string", "description": "终点 lng,lat"},
                "city": {"type": "string", "description": "所在城市"},
            },
            "required": ["origin", "destination", "city"],
        },
    },
    {
        "name": "maps_optimal_shift_search",
        "description": "反事实空间微调求解器：在候选点周边 1.2km 构建 19 格六边形净增量势能场，搜索更低蚕食率的最优偏移点位",
        "amap_endpoint": "/internal/spatial/hex-shift",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lng": {"type": "number", "description": "候选点经度"},
                "lat": {"type": "number", "description": "候选点纬度"},
                "city": {"type": "string", "description": "城市名称"},
                "brand": {"type": "string", "description": "品牌名称"},
                "base_gross_traffic": {"type": "number", "description": "基础毛客流指数 (0-100)"},
                "transport_mode": {"type": "string", "enum": ["walking", "driving"]},
            },
            "required": ["lng", "lat", "city", "brand"],
        },
    },
]

_ENDPOINT_BY_TOOL = {t["name"]: t["amap_endpoint"] for t in MCP_TOOL_CATALOG}


class AmapMCPAdapter:
    """
    Standard MCP JSON-RPC 2.0 + Amap tool adapter.
    Supports:
      - `initialize`, `tools/list`, `tools/call` via `handle_jsonrpc`
      - Direct structured `invoke_tool` producing traceable `ToolCallRecord`s
      - OpenAI/DeepSeek native Function Calling tool schema export
    """

    def __init__(self, client: AmapClient) -> None:
        self.client = client

    @staticmethod
    def list_tools() -> list[dict[str, Any]]:
        return list(MCP_TOOL_CATALOG)

    @staticmethod
    def openai_tool_schemas(allowed_names: Optional[list[str]] = None) -> list[dict[str, Any]]:
        tools = []
        for t in MCP_TOOL_CATALOG:
            if allowed_names and t["name"] not in allowed_names:
                continue
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["inputSchema"],
                    },
                }
            )
        return tools

    async def handle_jsonrpc(self, req: JsonRpcRequest) -> JsonRpcResponse:
        """Process standard MCP JSON-RPC 2.0 requests (initialize, tools/list, tools/call)."""
        method = req.method.strip()
        if method == "initialize":
            return JsonRpcResponse(
                id=req.id,
                result={
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {
                        "name": "sitepulse-amap-mcp",
                        "version": "2.0.0",
                    },
                },
            )

        if method == "tools/list":
            mcp_tools = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "inputSchema": t["inputSchema"],
                }
                for t in MCP_TOOL_CATALOG
            ]
            return JsonRpcResponse(id=req.id, result={"tools": mcp_tools})

        if method == "tools/call":
            tool_name = req.params.get("name")
            arguments = req.params.get("arguments") or {}
            if not tool_name or tool_name not in _ENDPOINT_BY_TOOL:
                return JsonRpcResponse(
                    id=req.id,
                    error=JsonRpcError(
                        code=-32602,
                        message=f"Unknown MCP tool: {tool_name}",
                    ),
                )
            try:
                data, record = await self.invoke_tool(str(tool_name), dict(arguments))
                return JsonRpcResponse(
                    id=req.id,
                    result={
                        "content": [
                            {
                                "type": "text",
                                "text": json.dumps(data, ensure_ascii=False),
                            }
                        ],
                        "isError": False,
                        "_meta": {"tool_record": record.model_dump()},
                    },
                )
            except KeyError as exc:
                return JsonRpcResponse(
                    id=req.id,
                    error=JsonRpcError(
                        code=-32602,
                        message=f"Missing required parameter: {exc}",
                    ),
                )
            except Exception as exc:
                return JsonRpcResponse(
                    id=req.id,
                    error=JsonRpcError(
                        code=-32603,
                        message=f"Tool execution error: {exc}",
                    ),
                )

        return JsonRpcResponse(
            id=req.id,
            error=JsonRpcError(
                code=-32601,
                message=f"Method not found: {method}",
            ),
        )

    async def invoke_tool(
        self,
        mcp_tool: str,
        arguments: dict[str, Any],
        summary_fn: Optional[Callable[[dict[str, Any]], str]] = None,
    ) -> tuple[dict[str, Any], ToolCallRecord]:
        if mcp_tool not in _ENDPOINT_BY_TOOL:
            raise ValueError(f"Unsupported Amap MCP tool: {mcp_tool}")

        endpoint = _ENDPOINT_BY_TOOL[mcp_tool]
        status: str = "ok"

        if mcp_tool == "maps_geo":
            data, cached, latency_ms, provider = await self.client.geocode(
                address=str(arguments["address"]),
                city=str(arguments.get("city", "")),
            )
        elif mcp_tool == "maps_regeo":
            data, cached, latency_ms, provider = await self.client.regeocode(
                location=str(arguments["location"]),
            )
        elif mcp_tool == "maps_text_search":
            data, cached, latency_ms, provider = await self.client.place_text_search(
                keywords=str(arguments["keywords"]),
                city=str(arguments.get("city", "")),
                types=str(arguments.get("types", "")),
                offset=int(arguments.get("offset", 20)),
                page=int(arguments.get("page", 1)),
            )
        elif mcp_tool == "maps_around_search":
            data, cached, latency_ms, provider = await self.client.place_around_search(
                location=str(arguments["location"]),
                keywords=str(arguments.get("keywords", "")),
                types=str(arguments.get("types", "")),
                radius=int(arguments.get("radius", 1500)),
                offset=int(arguments.get("offset", 25)),
                page=int(arguments.get("page", 1)),
                category_hint=str(arguments.get("category_hint", "咖啡茶饮")),
                seed_label=str(arguments.get("seed_label", "")),
            )
        elif mcp_tool == "maps_direction_walking":
            data, cached, latency_ms, provider = await self.client.direction_walking(
                origin=str(arguments["origin"]),
                destination=str(arguments["destination"]),
            )
        elif mcp_tool == "maps_direction_driving":
            data, cached, latency_ms, provider = await self.client.direction_driving(
                origin=str(arguments["origin"]),
                destination=str(arguments["destination"]),
            )
        elif mcp_tool == "maps_direction_transit_integrated":
            data, cached, latency_ms, provider = await self.client.direction_transit(
                origin=str(arguments["origin"]),
                destination=str(arguments["destination"]),
                city=str(arguments.get("city", "")),
            )
        elif mcp_tool == "maps_optimal_shift_search":
            t0 = time.perf_counter()
            lng = float(arguments["lng"])
            lat = float(arguments["lat"])
            city = str(arguments.get("city", ""))
            brand = str(arguments.get("brand", ""))
            mode = str(arguments.get("transport_mode", "walking"))
            base_gross = float(arguments.get("base_gross_traffic", 78.0))

            # Use pre-supplied stores if passed internally, otherwise fetch via cached place_text_search
            existing_raw = arguments.get("_existing_stores")
            if isinstance(existing_raw, list):
                existing_stores = existing_raw
            else:
                s_data, _, _, _ = await self.client.place_text_search(keywords=brand, city=city, offset=25)
                existing_stores = []
                for idx, p in enumerate(s_data.get("pois") or []):
                    loc = str(p.get("location", ""))
                    if "," not in loc:
                        continue
                    try:
                        plng, plat = [float(x) for x in loc.split(",", 1)]
                        existing_stores.append(
                            PoiPoint(
                                id=str(p.get("id") or f"st-{idx}"),
                                name=str(p.get("name") or brand),
                                lng=plng,
                                lat=plat,
                                brand_match=True,
                            )
                        )
                    except ValueError:
                        continue

            base_cann, _, _, _ = compute_cannibalization(lng, lat, existing_stores, mode=mode)  # type: ignore[arg-type]
            hex_cells, shift = build_hex_potential_grid(
                center_lng=lng,
                center_lat=lat,
                base_gross_traffic=base_gross,
                base_cannibalization_rate=base_cann,
                existing_stores=existing_stores,
                nearby_competitors=[],
                mode=mode,  # type: ignore[arg-type]
            )
            data = {
                "status": "1",
                "hex_count": len(hex_cells),
                "optimal_shift": shift.model_dump(),
            }
            cached = False
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            provider = "amap_mcp" if self.client.is_live else "amap_demo"
        else:
            raise ValueError(f"Unhandled MCP tool: {mcp_tool}")

        if provider == "amap_demo" and self.client.is_live:
            status = "fallback"

        if summary_fn is not None:
            summary = summary_fn(data)
        else:
            summary = self._default_summary(mcp_tool, data)

        clean_params = {
            k: v
            for k, v in arguments.items()
            if not k.startswith("_") and k not in ("category_hint", "seed_label") and v not in ("", None)
        }

        record = ToolCallRecord(
            id=f"tc-{uuid.uuid4().hex[:8]}",
            tool_name=f"amap_mcp.{mcp_tool}",
            mcp_tool=mcp_tool,
            endpoint=endpoint,
            provider=provider,  # type: ignore[arg-type]
            params=clean_params,
            status=status,  # type: ignore[arg-type]
            latency_ms=latency_ms,
            cached=cached,
            summary=summary,
            timestamp=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        )
        return data, record

    @staticmethod
    def _default_summary(mcp_tool: str, data: dict[str, Any]) -> str:
        if mcp_tool == "maps_geo":
            geos = data.get("geocodes") or []
            return f"解析坐标 {geos[0].get('location', '')}" if geos else "未命中坐标"
        if mcp_tool == "maps_regeo":
            addr = ((data.get("regeocode") or {}).get("formatted_address")) or ""
            return f"逆地理编码 -> {addr[:36]}" if addr else "逆地理编码完成"
        if mcp_tool in ("maps_text_search", "maps_around_search"):
            pois = data.get("pois") or []
            return f"返回 {len(pois)} 条 POI 记录"
        if mcp_tool in ("maps_direction_walking", "maps_direction_driving"):
            paths = ((data.get("route") or {}).get("paths")) or []
            if paths:
                dist = int(float(paths[0].get("distance", 0)))
                dur = max(1, int(round(float(paths[0].get("duration", 0)) / 60.0)))
                return f"路径 {dist}m，约 {dur} 分钟"
            return "路径规划完成"
        if mcp_tool == "maps_direction_transit_integrated":
            transits = ((data.get("route") or {}).get("transits")) or []
            if transits:
                dur = max(1, int(round(float(transits[0].get("duration", 0)) / 60.0)))
                return f"公交/地铁换乘约 {dur} 分钟"
            return "公共交通规划完成"
        if mcp_tool == "maps_optimal_shift_search":
            sh = data.get("optimal_shift") or {}
            return (
                f"19格六边形搜索最优偏移：{sh.get('direction_label', '原地')} {int(sh.get('shift_distance_m', 0))}m，"
                f"蚕食率 {sh.get('cannibalization_before', 0)}% → {sh.get('cannibalization_after', 0)}%"
            )
        return "调用完成"
