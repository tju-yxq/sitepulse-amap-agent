from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client():
    app = create_app()
    return TestClient(app)


def test_health_and_public_config_security(client: TestClient):
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert body["amap_mode"] in ("live", "demo")

    r_cfg = client.get("/api/config/public")
    assert r_cfg.status_code == 200
    cfg = r_cfg.json()
    assert cfg["app_name"] == "商址智策 · SitePulse"
    assert cfg["amap_security_proxy"] == "/_AMapService"
    assert len(cfg["presets"]) >= 3
    # Security check: never leak secrets
    raw_text = r_cfg.text.lower()
    assert "amap_web_key" not in raw_text
    assert "securityjscode" not in raw_text
    assert "llm_api_key" not in raw_text


def test_mcp_tools_endpoint(client: TestClient):
    r = client.get("/api/mcp/tools")
    assert r.status_code == 200
    data = r.json()
    assert data["protocol"] == "mcp-jsonrpc-2.0"
    assert len(data["tools"]) == 8


def test_analyze_and_rescore_and_runs_history(client: TestClient):
    payload = {
        "city": "杭州",
        "brand": "瑞幸咖啡",
        "category": "咖啡茶饮",
        "candidates": [
            {"name": "湖滨银泰in77", "address": "杭州市上城区延安路258号"},
            {"name": "未来科技城欧美金融城EFC", "address": "杭州市余杭区景兴路999号"},
            {"name": "钱江新城万象城", "address": "杭州市上城区富春路701号"},
        ],
    }
    r = client.post("/api/analyze", json=payload)
    assert r.status_code == 200
    res = r.json()
    run_id = res["run_id"]
    assert res["city"] == "杭州"
    assert len(res["candidates"]) == 3
    assert res["candidates"][0]["rank"] == 1
    assert len(res["tool_trace"]) > 0
    assert res["stats"]["total_tool_calls"] == len(res["tool_trace"])
    assert "## 一、" in res["report"]["markdown"]

    # Rescore via run_id -> 0 external API calls
    r_rescore = client.post(
        "/api/rescore",
        json={
            "run_id": run_id,
            "weights": {
                "traffic_potential": 5,
                "competition_pressure": 5,
                "transit_access": 5,
                "cannibalization_penalty": 80,
                "commercial_synergy": 5,
            },
        },
    )
    assert r_rescore.status_code == 200
    rs = r_rescore.json()
    assert rs["external_api_calls"] == 0
    assert rs["latency_ms"] < 50
    assert len(rs["candidates"]) == 3
    assert [c["rank"] for c in rs["candidates"]] == [1, 2, 3]

    # Runs list & get by id
    r_list = client.get("/api/runs")
    assert r_list.status_code == 200
    assert any(item["run_id"] == run_id for item in r_list.json()["items"])

    r_get = client.get(f"/api/runs/{run_id}")
    assert r_get.status_code == 200
    assert r_get.json()["run_id"] == run_id

    r_404 = client.get("/api/runs/non-existent-id")
    assert r_404.status_code == 404
    assert r_404.json()["code"] == "RUN_NOT_FOUND"


def test_analyze_auto_discover_cross_city(client: TestClient):
    # Empty candidates list -> auto-discovers 3 candidate areas in Chengdu
    r = client.post(
        "/api/analyze",
        json={
            "city": "成都",
            "brand": "霸王茶姬",
            "category": "咖啡茶饮",
            "candidates": [],
        },
    )
    assert r.status_code == 200
    res = r.json()
    assert res["city"] == "成都"
    assert len(res["candidates"]) == 3


def test_analyze_stream_sse(client: TestClient):
    payload = {
        "city": "北京",
        "brand": "益丰大药房",
        "category": "连锁药店",
        "candidates": [
            {"name": "朝阳合生汇"},
            {"name": "望京SOHO"},
        ],
    }
    with client.stream("POST", "/api/analyze/stream", json=payload) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        events: list[str] = []
        complete_data = None
        current_event = ""
        for line in resp.iter_lines():
            if line.startswith("event: "):
                current_event = line[7:].strip()
                events.append(current_event)
            elif line.startswith("data: ") and current_event == "complete":
                complete_data = json.loads(line[6:])

    assert "step" in events
    assert "tool_call" in events
    assert "candidate_scored" in events
    assert "report_chunk" in events
    assert "complete" in events
    assert complete_data is not None
    assert len(complete_data["candidates"]) == 2
