from __future__ import annotations

import json
import time
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas import PoiPoint, Weights
from app.services.spatial_engine import build_hex_potential_grid, run_monte_carlo_simulation


@pytest.fixture
def client():
    return TestClient(create_app())


def test_hex_grid_19_cells_and_optimal_shift_avoids_existing_store():
    # Place an existing store directly on top of the candidate center -> high cannibalization at (0,0)
    existing = [
        PoiPoint(id="s1", name="既有核心店", lng=120.1636, lat=30.2564, brand_match=True),
        PoiPoint(id="s2", name="既有邻近店", lng=120.1645, lat=30.2558, brand_match=True),
    ]
    t0 = time.perf_counter()
    cells, shift = build_hex_potential_grid(
        center_lng=120.1636,
        center_lat=30.2564,
        base_gross_traffic=82.0,
        base_cannibalization_rate=72.0,
        existing_stores=existing,
        nearby_competitors=[],
        mode="walking",
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 25.0
    assert len(cells) == 19
    assert sum(1 for c in cells if c.is_optimal) == 1
    for cell in cells:
        assert len(cell.polygon) == 7
        assert cell.polygon[0] == cell.polygon[-1]

    # Optimal shift should move away from the co-located stores and reduce cannibalization
    assert shift.shift_distance_m > 100.0
    assert shift.cannibalization_after < shift.cannibalization_before
    assert shift.net_gain_delta_pct > 0.0
    assert shift.direction_label != "原地最优"


def test_mcp_jsonrpc_2_0_methods(client: TestClient):
    # 1. initialize
    r_init = client.post(
        "/api/mcp/rpc",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
    )
    assert r_init.status_code == 200
    body = r_init.json()
    assert body["jsonrpc"] == "2.0"
    assert body["id"] == 1
    assert body["result"]["protocolVersion"] == "2024-11-05"
    assert body["result"]["serverInfo"]["version"] == "2.0.0"

    # 2. tools/list
    r_list = client.post(
        "/api/mcp/rpc",
        json={"jsonrpc": "2.0", "id": "t-list", "method": "tools/list", "params": {}},
    )
    assert r_list.status_code == 200
    tools = r_list.json()["result"]["tools"]
    names = {t["name"] for t in tools}
    assert len(tools) == 8
    assert "maps_regeo" in names
    assert "maps_optimal_shift_search" in names

    # 3. tools/call -> maps_regeo
    r_regeo = client.post(
        "/api/mcp/rpc",
        json={
            "jsonrpc": "2.0",
            "id": "t-regeo",
            "method": "tools/call",
            "params": {"name": "maps_regeo", "arguments": {"location": "120.1636,30.2564"}},
        },
    )
    assert r_regeo.status_code == 200
    res_regeo = r_regeo.json()["result"]
    assert res_regeo["isError"] is False
    parsed = json.loads(res_regeo["content"][0]["text"])
    assert parsed["status"] == "1"
    assert parsed["regeocode"]["formatted_address"]

    # 4. tools/call -> maps_optimal_shift_search
    r_shift = client.post(
        "/api/mcp/rpc",
        json={
            "jsonrpc": "2.0",
            "id": "t-shift",
            "method": "tools/call",
            "params": {
                "name": "maps_optimal_shift_search",
                "arguments": {
                    "lng": 120.1636,
                    "lat": 30.2564,
                    "city": "杭州",
                    "brand": "瑞幸咖啡",
                    "base_gross_traffic": 84.0,
                },
            },
        },
    )
    assert r_shift.status_code == 200
    parsed_shift = json.loads(r_shift.json()["result"]["content"][0]["text"])
    assert parsed_shift["hex_count"] == 19
    assert "optimal_shift" in parsed_shift

    # 5. Unknown method -> -32601
    r_err = client.post(
        "/api/mcp/rpc",
        json={"jsonrpc": "2.0", "id": 99, "method": "unknown/method", "params": {}},
    )
    assert r_err.status_code == 200
    assert r_err.json()["error"]["code"] == -32601


def test_v2_stream_react_debate_monte_carlo_and_whatif(client: TestClient):
    payload = {
        "city": "杭州",
        "brand": "瑞幸咖啡",
        "category": "咖啡茶饮",
        "candidates": [
            {"name": "湖滨银泰in77", "lng": 120.1636, "lat": 30.2564},
            {"name": "未来科技城欧美金融城EFC", "lng": 119.9985, "lat": 30.2812},
            {"name": "钱江新城万象城", "lng": 120.2143, "lat": 30.2517},
        ],
    }

    events: list[str] = []
    react_events = []
    debate_events = []
    complete_data = None
    current_event = ""

    with client.stream("POST", "/api/analyze/stream", json=payload) as resp:
        assert resp.status_code == 200
        for line in resp.iter_lines():
            if line.startswith("event: "):
                current_event = line[7:].strip()
                events.append(current_event)
            elif line.startswith("data: "):
                obj = json.loads(line[6:])
                if current_event == "react_step":
                    react_events.append(obj)
                elif current_event == "debate_turn":
                    debate_events.append(obj)
                elif current_event == "complete":
                    complete_data = obj

    assert "react_step" in events
    assert "debate_turn" in events
    assert "complete" in events
    assert len(react_events) >= 3
    assert {d["role"] for d in debate_events} == {"growth_bd", "risk_cfo", "chief_judge"}
    judge = next(d for d in debate_events if d["role"] == "chief_judge")
    assert judge["verdict"] in ("建议立即落地", "建议偏移选址", "建议暂缓")

    assert complete_data is not None
    run_id = complete_data["run_id"]
    cands = complete_data["candidates"]
    assert len(cands) == 3

    # Verify hex_grid, optimal_shift, monte_carlo on every candidate
    total_win_prob = 0.0
    for c in cands:
        assert len(c["hex_grid"]) == 19
        assert c["optimal_shift"] is not None
        mc = c["monte_carlo"]
        assert mc is not None
        assert mc["trials"] == 500
        assert mc["ci_95_low"] <= mc["mean_score"] <= mc["ci_95_high"]
        assert mc["robustness_grade"] in ("A", "B", "C")
        total_win_prob += mc["win_probability"]
    assert total_win_prob == pytest.approx(100.0, abs=0.5)

    # Verify /api/rescore recomputes Monte Carlo in <50ms with 0 external calls
    r_rs = client.post(
        "/api/rescore",
        json={
            "run_id": run_id,
            "weights": {
                "traffic_potential": 50,
                "competition_pressure": 10,
                "transit_access": 10,
                "cannibalization_penalty": 20,
                "commercial_synergy": 10,
            },
        },
    )
    assert r_rs.status_code == 200
    rs = r_rs.json()
    assert rs["external_api_calls"] == 0
    assert rs["latency_ms"] < 50
    assert all(c["monte_carlo"] is not None for c in rs["candidates"])

    # Verify /api/whatif map-click counterfactual simulation
    r_wi = client.post(
        "/api/whatif",
        json={
            "run_id": run_id,
            "city": "杭州",
            "brand": "瑞幸咖啡",
            "category": "咖啡茶饮",
            "lng": 120.1852,
            "lat": 30.2615,
        },
    )
    assert r_wi.status_code == 200
    wi = r_wi.json()
    assert wi["resolved_address"]
    assert wi["candidate"]["hex_grid"] and len(wi["candidate"]["hex_grid"]) == 19
    assert wi["candidate"]["optimal_shift"] is not None
    assert wi["candidate"]["monte_carlo"] is not None
    assert wi["delta_vs_top1"] is not None
    assert wi["delta_vs_top1"]["verdict"] in ("better", "comparable", "worse")
    assert any(t["mcp_tool"] == "maps_regeo" for t in wi["tool_trace"])

    # Verify standalone /api/debate
    r_db = client.post(
        "/api/debate",
        json={
            "city": "杭州",
            "brand": "瑞幸咖啡",
            "category": "咖啡茶饮",
            "candidates": cands,
        },
    )
    assert r_db.status_code == 200
    assert len(r_db.json()["debate"]) == 3
