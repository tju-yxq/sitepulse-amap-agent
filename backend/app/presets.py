from __future__ import annotations

import hashlib
import math
from typing import Any

from app.schemas import CandidateInput, PresetScenario, Weights

SUPPORTED_CATEGORIES: list[str] = [
    "咖啡茶饮",
    "连锁药店",
    "休闲餐饮",
    "健身运动",
    "便利店",
]

# Category -> Amap POI keywords & Amap type codes (分类编码)
CATEGORY_AMAP_MAP: dict[str, dict[str, str]] = {
    "咖啡茶饮": {
        "keywords": "咖啡|奶茶|茶饮",
        "types": "050500|050600|050000",
        "competitor_samples": "星巴克,瑞幸咖啡,库迪咖啡,霸王茶姬,喜茶,奈雪的茶,Manner Coffee,古茗,茶百道",
    },
    "连锁药店": {
        "keywords": "药店|大药房",
        "types": "090601|090600",
        "competitor_samples": "益丰大药房,老百姓大药房,大参林,一心堂,海王星辰,国大药房,同仁堂",
    },
    "休闲餐饮": {
        "keywords": "快餐|轻食|面馆|汉堡",
        "types": "050100|050300",
        "competitor_samples": "麦当劳,肯德基,塔斯汀,老乡鸡,萨莉亚,和府捞面,必胜客,Wagas",
    },
    "健身运动": {
        "keywords": "健身房|瑜伽|普拉提",
        "types": "080111|080100",
        "competitor_samples": "乐刻运动,超级猩猩,威尔仕健身,一兆韦德,中田健身,纯K健身",
    },
    "便利店": {
        "keywords": "便利店|超市",
        "types": "060200|060201",
        "competitor_samples": "全家FamilyMart,罗森LAWSON,7-ELEVEN,美宜佳,便利蜂,十足便利店",
    },
}

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "杭州": (120.1551, 30.2741),
    "上海": (121.4737, 31.2304),
    "北京": (116.4074, 39.9042),
    "深圳": (114.0579, 22.5431),
    "广州": (113.2644, 23.1291),
    "成都": (104.0665, 30.5723),
    "南京": (118.7969, 32.0603),
    "武汉": (114.3054, 30.5931),
    "苏州": (120.5853, 31.2989),
    "西安": (108.9398, 34.3416),
    "重庆": (106.5516, 29.5630),
    "天津": (117.2010, 39.0842),
    "长沙": (112.9388, 28.2282),
    "青岛": (120.3826, 36.0671),
    "宁波": (121.5440, 29.8683),
    "合肥": (117.2272, 31.8206),
    "厦门": (118.0894, 24.4798),
    "郑州": (113.6254, 34.7466),
}

# Realistic coordinates for well-known preset candidates (GCJ-02)
KNOWN_PLACES: dict[str, tuple[float, float, str]] = {
    "湖滨银泰in77": (120.1636, 30.2564, "杭州市上城区延安路258号"),
    "未来科技城欧美金融城EFC": (119.9985, 30.2812, "杭州市余杭区景兴路999号"),
    "钱江新城万象城": (120.2143, 30.2517, "杭州市上城区富春路701号"),
    "武林广场银泰百货": (120.1631, 30.2712, "杭州市拱墅区延安路530号"),
    "静安寺久光百货": (121.4459, 31.2238, "上海市静安区南京西路1618号"),
    "陆家嘴正大广场": (121.4998, 31.2367, "上海市浦东新区陆家嘴西路168号"),
    "前滩太古里": (121.4793, 31.1518, "上海市浦东新区东育路500弄"),
    "徐家汇美罗城": (121.4384, 31.1932, "上海市徐汇区肇嘉浜路1111号"),
    "朝阳合生汇": (116.4791, 39.8931, "北京市朝阳区西大望路21号"),
    "望京SOHO": (116.4806, 39.9967, "北京市朝阳区望京街10号"),
    "回龙观龙域中心": (116.3227, 40.0706, "北京市昌平区龙域中街1号"),
    "中关村欧美汇": (116.3149, 39.9803, "北京市海淀区丹棱街甲1号"),
    "春熙路IFS": (104.0811, 30.6562, "成都市锦江区红星路三段1号"),
    "天府三街腾讯大厦": (104.0637, 30.5476, "成都市武侯区天府三街"),
    "金融城银泰in99": (104.0659, 30.5831, "成都市武侯区天府大道北段1199号"),
}

DEFAULT_WEIGHTS = Weights()

PRESET_SCENARIOS: list[PresetScenario] = [
    PresetScenario(
        id="hz-luckin",
        label="杭州 · 瑞幸咖啡选址",
        description="对比核心成熟商圈（高蚕食）与高潜科创园区（低蚕食高净增量），直观演示 Huff 模型同城蚕食推演",
        city="杭州",
        brand="瑞幸咖啡",
        category="咖啡茶饮",
        transport_mode="walking",
        isochrone_minutes=15,
        candidates=[
            CandidateInput(name="湖滨银泰in77", address="杭州市上城区延安路258号", lng=120.1636, lat=30.2564),
            CandidateInput(name="未来科技城欧美金融城EFC", address="杭州市余杭区景兴路999号", lng=119.9985, lat=30.2812),
            CandidateInput(name="钱江新城万象城", address="杭州市上城区富春路701号", lng=120.2143, lat=30.2517),
        ],
    ),
    PresetScenario(
        id="sh-chagee",
        label="上海 · 霸王茶姬选址",
        description="新茶饮标杆品牌跨商圈扩张评估，平衡高客流商场与同品牌保护半径",
        city="上海",
        brand="霸王茶姬",
        category="咖啡茶饮",
        transport_mode="walking",
        isochrone_minutes=15,
        candidates=[
            CandidateInput(name="静安寺久光百货", address="上海市静安区南京西路1618号", lng=121.4459, lat=31.2238),
            CandidateInput(name="陆家嘴正大广场", address="上海市浦东新区陆家嘴西路168号", lng=121.4998, lat=31.2367),
            CandidateInput(name="前滩太古里", address="上海市浦东新区东育路500弄", lng=121.4793, lat=31.1518),
        ],
    ),
    PresetScenario(
        id="bj-yifeng",
        label="北京 · 益丰大药房选址",
        description="跨品类验证：社区+写字楼医药零售选址，重点权衡社区密度、医保竞品与交通可达性",
        city="北京",
        brand="益丰大药房",
        category="连锁药店",
        transport_mode="walking",
        isochrone_minutes=15,
        candidates=[
            CandidateInput(name="朝阳合生汇", address="北京市朝阳区西大望路21号", lng=116.4791, lat=39.8931),
            CandidateInput(name="望京SOHO", address="北京市朝阳区望京街10号", lng=116.4806, lat=39.9967),
            CandidateInput(name="回龙观龙域中心", address="北京市昌平区龙域中街1号", lng=116.3227, lat=40.0706),
        ],
    ),
]


def get_city_center(city: str) -> tuple[float, float]:
    clean = city.replace("市", "").strip()
    if clean in CITY_CENTERS:
        return CITY_CENTERS[clean]
    # Deterministic fallback coordinate in China for unknown cities
    h = int(hashlib.md5(clean.encode("utf-8")).hexdigest()[:8], 16)
    lng = 108.0 + (h % 1300) / 100.0
    lat = 25.0 + ((h >> 8) % 1400) / 100.0
    return (round(lng, 4), round(lat, 4))


def get_category_config(category: str) -> dict[str, str]:
    if category in CATEGORY_AMAP_MAP:
        return CATEGORY_AMAP_MAP[category]
    return {
        "keywords": category,
        "types": "050000|060000",
        "competitor_samples": f"{category}严选店,{category}旗舰店,{category}人气店,{category}品牌馆",
    }


def deterministic_offset(seed_text: str, radius_m: float, idx: int) -> tuple[float, float]:
    """Generate deterministic (dlng, dlat) offsets for demo fallback mode."""
    h = hashlib.sha256(f"{seed_text}:{idx}".encode("utf-8")).digest()
    angle = (int.from_bytes(h[:2], "big") / 65535.0) * 2.0 * math.pi
    dist = radius_m * (0.18 + 0.82 * (int.from_bytes(h[2:4], "big") / 65535.0))
    dlat = (dist * math.cos(angle)) / 111320.0
    dlng = (dist * math.sin(angle)) / (111320.0 * 0.86)
    return (dlng, dlat)


def get_default_candidates_for_city(city: str) -> list[CandidateInput]:
    clean = city.replace("市", "").strip()
    for p in PRESET_SCENARIOS:
        if p.city.replace("市", "") == clean:
            return list(p.candidates)
    cx, cy = get_city_center(clean)
    return [
        CandidateInput(
            name=f"{clean}中心商业广场",
            address=f"{clean}市核心商圈中轴大道",
            lng=round(cx + 0.006, 6),
            lat=round(cy + 0.004, 6),
        ),
        CandidateInput(
            name=f"{clean}高新科创园区",
            address=f"{clean}市高新技术产业开发区",
            lng=round(cx - 0.032, 6),
            lat=round(cy + 0.018, 6),
        ),
        CandidateInput(
            name=f"{clean}万象城CBD片区",
            address=f"{clean}市新金融商务区",
            lng=round(cx + 0.025, 6),
            lat=round(cy - 0.015, 6),
        ),
    ]


def build_demo_existing_stores(city: str, brand: str, category: str) -> list[dict[str, Any]]:
    """Deterministic demo own-brand store distribution when AMAP_WEB_KEY is not configured."""
    clean = city.replace("市", "").strip()
    cx, cy = get_city_center(clean)
    stores: list[dict[str, Any]] = []

    # Place a few stores intentionally near preset #1 (creating high cannibalization contrast)
    # and sparse near preset #2 (low cannibalization opportunity)
    if clean == "杭州":
        anchors = [
            ("湖滨银泰B区店", "延安路258号B区1F", 120.1618, 30.2579),
            ("龙翔桥地铁站店", "平海路124号", 120.1645, 30.2542),
            ("西湖大道涌金店", "西湖大道218号", 120.1602, 30.2498),
            ("武林广场国大店", "延安路609号", 120.1638, 30.2725),
            ("钱江新城来福士店", "新业路228号", 120.2121, 30.2545),
            ("市民中心店", "解放东路18号", 120.2089, 30.2480),
            ("未来科技城海创园店", "文一西路998号", 120.0155, 30.2855),
            ("西溪印象城店", "五常大道1号", 120.0564, 30.2469),
            ("滨江宝龙城店", "滨盛路3867号", 120.1812, 30.1945),
        ]
    elif clean == "上海":
        anchors = [
            ("静安嘉里中心店", "南京西路1515号", 121.4501, 31.2244),
            ("静安寺晶品店", "愚园路68号", 121.4442, 31.2259),
            ("陆家嘴国金中心店", "世纪大道8号", 121.5018, 31.2361),
            ("八佰伴店", "张杨路501号", 121.5159, 31.2286),
            ("徐家汇港汇恒隆店", "虹桥路1号", 121.4375, 31.1955),
            ("前滩世贸中心店", "海阳西路555号", 121.4882, 31.1489),
            ("人民广场来福士店", "西藏中路268号", 121.4762, 31.2335),
        ]
    elif clean == "北京":
        anchors = [
            ("合生汇西大望路店", "西大望路23号", 116.4776, 39.8948),
            ("大望路SOHO现代城店", "建国路88号", 116.4765, 39.9082),
            ("望京麒麟社店", "阜通西大街11号", 116.4762, 39.9935),
            ("望京凯德MALL店", "广顺北大街33号", 116.4730, 40.0018),
            ("回龙观育知路店", "育知东路30号", 116.3388, 40.0752),
            ("中关村新中关店", "中关村大街19号", 116.3168, 39.9781),
        ]
    else:
        anchors = []
        suffixes = ["中心广场店", "地铁口旗舰店", "商务大厦店", "万达广场店", "软件园店", "CBD店"]
        for i, suf in enumerate(suffixes):
            dlng, dlat = deterministic_offset(f"{clean}:{brand}:own", 2800.0 if i > 1 else 650.0, i)
            anchors.append((suf, f"{clean}市商业区{i+1}0{i+2}号", round(cx + dlng, 6), round(cy + dlat, 6)))

    for idx, (suf, addr, lng, lat) in enumerate(anchors):
        stores.append(
            {
                "id": f"demo-own-{idx+1}",
                "name": f"{brand}({suf})",
                "address": addr,
                "lng": lng,
                "lat": lat,
                "category": category,
                "rating": round(4.3 + (idx % 6) * 0.1, 1),
                "brand_match": True,
            }
        )
    return stores
