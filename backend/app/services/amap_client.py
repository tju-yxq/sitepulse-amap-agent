from __future__ import annotations

import hashlib
import json
import logging
import math
import time
from typing import Any, Optional

import httpx

from app.config import Settings, get_settings
from app.db import DatabaseRepository
from app.presets import (
    KNOWN_PLACES,
    build_demo_existing_stores,
    deterministic_offset,
    get_category_config,
    get_city_center,
)

logger = logging.getLogger(__name__)


def _parse_location(loc: str) -> Optional[tuple[float, float]]:
    if not loc or "," not in loc:
        return None
    parts = loc.split(",")
    try:
        return (float(parts[0]), float(parts[1]))
    except (ValueError, IndexError):
        return None


def _haversine_m(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


class AmapClient:
    """
    Amap Web Service REST API v3/v5 client with:
      - Two-tier caching (in-memory LRU + TDSQL/MySQL `amap_api_cache`)
      - Automatic quota protection (never calls Amap twice for identical params within TTL)
      - Graceful deterministic demo fallback when AMAP_WEB_KEY is not configured
    """

    def __init__(
        self,
        db: DatabaseRepository,
        settings: Optional[Settings] = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()

    @property
    def is_live(self) -> bool:
        return self.settings.has_amap_web_key

    def _make_cache_key(self, endpoint: str, params: dict[str, Any]) -> str:
        canonical = json.dumps(
            {"ep": endpoint, "params": params, "live": self.is_live},
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:64]

    async def _request(
        self,
        endpoint: str,
        params: dict[str, Any],
        demo_builder: Any,
    ) -> tuple[dict[str, Any], bool, int, str]:
        """
        Returns (payload, cached, latency_ms, provider_used).
        provider_used is 'amap_mcp' (live Amap REST via MCP) or 'amap_demo'.
        """
        t0 = time.perf_counter()
        cache_key = self._make_cache_key(endpoint, params)
        cached_val = self.db.get_cache(cache_key)
        if cached_val is not None:
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            provider = "amap_mcp" if self.is_live else "amap_demo"
            return cached_val, True, latency_ms, provider

        if not self.is_live:
            payload = demo_builder()
            self.db.set_cache(cache_key, endpoint, params, payload)
            latency_ms = max(2, int((time.perf_counter() - t0) * 1000))
            return payload, False, latency_ms, "amap_demo"

        url = f"{self.settings.amap_base_url.rstrip('/')}{endpoint}"
        query = {k: v for k, v in params.items() if v is not None and v != ""}
        query["key"] = self.settings.amap_web_key
        query.setdefault("output", "JSON")

        try:
            async with httpx.AsyncClient(timeout=self.settings.amap_timeout_seconds) as client:
                resp = await client.get(url, params=query)
                resp.raise_for_status()
                data = resp.json()
            if str(data.get("status")) != "1":
                logger.warning("Amap API returned non-1 status on %s: %s", endpoint, data.get("info"))
                # Fall back to demo payload on quota/key error so the user never sees a crash
                payload = demo_builder()
                latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
                return payload, False, latency_ms, "amap_demo"
            self.db.set_cache(cache_key, endpoint, params, data)
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            return data, False, latency_ms, "amap_mcp"
        except Exception as exc:
            logger.warning("Amap HTTP error on %s (%s), falling back to demo data", endpoint, exc)
            payload = demo_builder()
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            return payload, False, latency_ms, "amap_demo"

    # ---------------- 1. Geocode (/v3/geocode/geo) ----------------

    async def geocode(self, address: str, city: str) -> tuple[dict[str, Any], bool, int, str]:
        params = {"address": address, "city": city}

        def _demo() -> dict[str, Any]:
            for key, (lng, lat, fmt_addr) in KNOWN_PLACES.items():
                if key in address or address in key:
                    return {
                        "status": "1",
                        "geocodes": [
                            {
                                "formatted_address": fmt_addr,
                                "location": f"{lng},{lat}",
                                "city": city,
                            }
                        ],
                    }
            cx, cy = get_city_center(city)
            dlng, dlat = deterministic_offset(f"{city}:{address}", 2600.0, 0)
            lng, lat = round(cx + dlng, 6), round(cy + dlat, 6)
            return {
                "status": "1",
                "geocodes": [
                    {
                        "formatted_address": f"{city}{address}",
                        "location": f"{lng},{lat}",
                        "city": city,
                    }
                ],
            }

        return await self._request("/v3/geocode/geo", params, _demo)

    # ---------------- 1b. Reverse Geocode (/v3/geocode/regeo) ----------------

    async def regeocode(self, location: str) -> tuple[dict[str, Any], bool, int, str]:
        params = {"location": location, "extensions": "base", "radius": 500}

        def _demo() -> dict[str, Any]:
            parsed = _parse_location(location)
            lng, lat = parsed if parsed else (120.1551, 30.2741)
            nearest_name = None
            nearest_addr = None
            nearest_dist = 1e9
            for k, (klng, klat, kaddr) in KNOWN_PLACES.items():
                d = _haversine_m(lng, lat, klng, klat)
                if d < nearest_dist:
                    nearest_dist = d
                    nearest_name = k
                    nearest_addr = kaddr
            if nearest_name and nearest_dist < 4000:
                fmt = f"{nearest_addr} 附近 ({int(nearest_dist)}m · {nearest_name}片区)"
            else:
                fmt = f"自定义选点 ({lng:.4f}, {lat:.4f})"
            return {
                "status": "1",
                "regeocode": {
                    "formatted_address": fmt,
                    "addressComponent": {
                        "district": "核心城区",
                        "township": "商业片区",
                    },
                },
            }

        return await self._request("/v3/geocode/regeo", params, _demo)

    # ---------------- 2. Text POI Search (/v3/place/text) ----------------

    async def place_text_search(
        self,
        keywords: str,
        city: str,
        types: str = "",
        offset: int = 20,
        page: int = 1,
    ) -> tuple[dict[str, Any], bool, int, str]:
        params = {
            "keywords": keywords,
            "city": city,
            "citylimit": "true",
            "types": types,
            "offset": offset,
            "page": page,
            "extensions": "all",
        }

        def _demo() -> dict[str, Any]:
            stores = build_demo_existing_stores(city, keywords, types or "商业")
            pois = [
                {
                    "id": s["id"],
                    "name": s["name"],
                    "address": s["address"],
                    "location": f"{s['lng']},{s['lat']}",
                    "type": s["category"],
                    "biz_ext": {"rating": str(s["rating"])},
                }
                for s in stores[:offset]
            ]
            return {"status": "1", "count": str(len(pois)), "pois": pois}

        return await self._request("/v3/place/text", params, _demo)

    # ---------------- 3. Around POI Search (/v3/place/around) ----------------

    async def place_around_search(
        self,
        location: str,
        keywords: str = "",
        types: str = "",
        radius: int = 1500,
        offset: int = 25,
        page: int = 1,
        category_hint: str = "咖啡茶饮",
        seed_label: str = "",
    ) -> tuple[dict[str, Any], bool, int, str]:
        params = {
            "location": location,
            "keywords": keywords,
            "types": types,
            "radius": radius,
            "offset": offset,
            "page": page,
            "sortrule": "distance",
            "extensions": "all",
        }

        def _demo() -> dict[str, Any]:
            parsed = _parse_location(location)
            lng0, lat0 = parsed if parsed else (120.1551, 30.2741)
            seed = f"{seed_label}:{location}:{keywords}:{types}:{radius}"
            h = int(hashlib.md5(seed.encode("utf-8")).hexdigest()[:8], 16)

            if "地铁" in keywords or "公交" in keywords or types.startswith("150"):
                count = 4 + (h % 9)
                names = ["地铁站A口", "地铁站C口", "中心公交枢纽", "商业街公交站", "科创园地铁站", "CBD东站", "文化广场站", "体育中心站"]
                cat_label = "交通设施"
            elif "写字楼" in keywords or "住宅" in keywords or types.startswith("120"):
                count = 10 + (h % 14)
                names = ["国际金融中心", "科技大厦", "创新中心A座", "世纪商务广场", "锦绣家园", "滨江华府", "时代广场写字楼", "云谷园区"]
                cat_label = "商务住宅"
            elif "购物" in keywords or "商场" in keywords or types.startswith("060"):
                count = 6 + (h % 11)
                names = ["银泰百货", "万象城", "印象城", "商业中心", "潮流街区", "生活广场", "凯德MALL", "盒马鲜生"]
                cat_label = "购物服务"
            else:
                cfg = get_category_config(category_hint)
                names = [n.strip() for n in cfg["competitor_samples"].split(",") if n.strip()]
                count = 6 + (h % 14)
                cat_label = category_hint

            pois = []
            for i in range(min(count, offset)):
                dlng, dlat = deterministic_offset(seed, float(radius) * 0.92, i)
                plng, plat = round(lng0 + dlng, 6), round(lat0 + dlat, 6)
                dist = int(round(_haversine_m(lng0, lat0, plng, plat)))
                base_name = names[i % len(names)]
                pois.append(
                    {
                        "id": f"demo-poi-{h % 10000}-{i+1}",
                        "name": f"{base_name}({i+1}号店)" if cat_label == category_hint else f"{base_name}",
                        "address": f"距中心约{dist}米商圈路{10 + i * 7}号",
                        "location": f"{plng},{plat}",
                        "distance": str(dist),
                        "type": cat_label,
                        "biz_ext": {"rating": f"{4.1 + (i % 8) * 0.1:.1f}"},
                    }
                )
            pois.sort(key=lambda x: int(x["distance"]))
            return {"status": "1", "count": str(len(pois)), "pois": pois}

        return await self._request("/v3/place/around", params, _demo)

    # ---------------- 4. Walking Direction (/v3/direction/walking) ----------------

    async def direction_walking(
        self, origin: str, destination: str
    ) -> tuple[dict[str, Any], bool, int, str]:
        params = {"origin": origin, "destination": destination}

        def _demo() -> dict[str, Any]:
            p1 = _parse_location(origin) or (120.1551, 30.2741)
            p2 = _parse_location(destination) or (120.1651, 30.2741)
            straight = _haversine_m(p1[0], p1[1], p2[0], p2[1])
            # Realistic urban street-network detour factor ~1.25x, walking speed ~1.25 m/s (75m/min)
            h = int(hashlib.md5(f"{origin}->{destination}".encode("utf-8")).hexdigest()[:4], 16)
            detour = 1.18 + (h % 22) / 100.0
            road_dist = int(round(straight * detour))
            duration_s = int(round(road_dist / 1.25))
            return {
                "status": "1",
                "route": {
                    "origin": origin,
                    "destination": destination,
                    "paths": [{"distance": str(road_dist), "duration": str(duration_s)}],
                },
            }

        return await self._request("/v3/direction/walking", params, _demo)

    # ---------------- 5. Driving Direction (/v3/direction/driving) ----------------

    async def direction_driving(
        self, origin: str, destination: str
    ) -> tuple[dict[str, Any], bool, int, str]:
        params = {"origin": origin, "destination": destination, "strategy": "0"}

        def _demo() -> dict[str, Any]:
            p1 = _parse_location(origin) or (120.1551, 30.2741)
            p2 = _parse_location(destination) or (120.1651, 30.2741)
            straight = _haversine_m(p1[0], p1[1], p2[0], p2[1])
            h = int(hashlib.md5(f"drv:{origin}->{destination}".encode("utf-8")).hexdigest()[:4], 16)
            detour = 1.22 + (h % 25) / 100.0
            road_dist = int(round(straight * detour))
            # Urban driving speed ~7.5 m/s (~27 km/h)
            duration_s = int(round(road_dist / 7.5))
            return {
                "status": "1",
                "route": {
                    "origin": origin,
                    "destination": destination,
                    "paths": [{"distance": str(road_dist), "duration": str(duration_s)}],
                },
            }

        return await self._request("/v3/direction/driving", params, _demo)

    # ---------------- 6. Integrated Transit (/v3/direction/transit/integrated) ----------------

    async def direction_transit(
        self, origin: str, destination: str, city: str
    ) -> tuple[dict[str, Any], bool, int, str]:
        params = {"origin": origin, "destination": destination, "city": city}

        def _demo() -> dict[str, Any]:
            p1 = _parse_location(origin) or (120.1551, 30.2741)
            p2 = _parse_location(destination) or (120.1651, 30.2741)
            straight = _haversine_m(p1[0], p1[1], p2[0], p2[1])
            road_dist = int(round(straight * 1.3))
            duration_s = int(round(300 + road_dist / 5.5))
            return {
                "status": "1",
                "route": {
                    "origin": origin,
                    "destination": destination,
                    "distance": str(road_dist),
                    "transits": [{"duration": str(duration_s), "walking_distance": "380"}],
                },
            }

        return await self._request("/v3/direction/transit/integrated", params, _demo)
