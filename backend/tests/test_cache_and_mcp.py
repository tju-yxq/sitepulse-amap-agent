from __future__ import annotations

import pytest

from app.config import Settings
from app.db import DatabaseRepository
from app.services.amap_client import AmapClient
from app.services.amap_mcp import AmapMCPAdapter


@pytest.mark.asyncio
async def test_amap_client_caches_second_identical_call():
    settings = Settings(amap_web_key="", db_host="")
    db = DatabaseRepository(settings=settings)
    client = AmapClient(db=db, settings=settings)

    data1, cached1, _, provider1 = await client.geocode("湖滨银泰in77", "杭州")
    assert cached1 is False
    assert provider1 == "amap_demo"
    assert data1["status"] == "1"

    data2, cached2, _, provider2 = await client.geocode("湖滨银泰in77", "杭州")
    assert cached2 is True
    assert provider2 == "amap_demo"
    assert data2 == data1


@pytest.mark.asyncio
async def test_mcp_adapter_catalog_and_trace():
    settings = Settings(amap_web_key="", db_host="")
    db = DatabaseRepository(settings=settings)
    client = AmapClient(db=db, settings=settings)
    mcp = AmapMCPAdapter(client=client)

    tools = mcp.list_tools()
    tool_names = {t["name"] for t in tools}
    assert {
        "maps_geo",
        "maps_text_search",
        "maps_around_search",
        "maps_direction_walking",
        "maps_direction_driving",
        "maps_direction_transit_integrated",
    }.issubset(tool_names)

    data, rec = await mcp.invoke_tool("maps_text_search", {"keywords": "瑞幸咖啡", "city": "杭州"})
    assert data["status"] == "1"
    assert rec.tool_name == "amap_mcp.maps_text_search"
    assert rec.mcp_tool == "maps_text_search"
    assert rec.endpoint == "/v3/place/text"
    assert rec.cached is False

    # Second call should hit cache
    _, rec2 = await mcp.invoke_tool("maps_text_search", {"keywords": "瑞幸咖啡", "city": "杭州"})
    assert rec2.cached is True
