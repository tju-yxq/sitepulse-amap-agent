from __future__ import annotations

import hashlib
import math
import random
import time
from typing import Literal, Optional

from app.schemas import (
    CandidateEvaluation,
    CandidateMetrics,
    CannibalizationLink,
    DimensionScores,
    HexCell,
    IsochronePolygon,
    MonteCarloStats,
    OptimalShift,
    PoiPoint,
    Weights,
)


EARTH_RADIUS_M = 6371000.0


def haversine_m(lng1: float, lat1: float, lng2: float, lat2: float) -> float:
    """Great-circle distance in meters between two [lng, lat] points."""
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def destination_point(lng: float, lat: float, bearing_deg: float, distance_m: float) -> tuple[float, float]:
    """Compute [lng, lat] displaced by distance_m along bearing_deg (0=N, 90=E)."""
    lat_r = math.radians(lat)
    lng_r = math.radians(lng)
    brng = math.radians(bearing_deg)
    ang = distance_m / EARTH_RADIUS_M

    lat2 = math.asin(
        math.sin(lat_r) * math.cos(ang) + math.cos(lat_r) * math.sin(ang) * math.cos(brng)
    )
    lng2 = lng_r + math.atan2(
        math.sin(brng) * math.sin(ang) * math.cos(lat_r),
        math.cos(ang) - math.sin(lat_r) * math.sin(lat2),
    )
    return (round(math.degrees(lng2), 6), round(math.degrees(lat2), 6))


def _compass_label(dx_m: float, dy_m: float) -> str:
    if math.hypot(dx_m, dy_m) < 40.0:
        return "原地最优"
    angle = (math.degrees(math.atan2(dx_m, dy_m)) + 360.0) % 360.0
    labels = ["正北", "东北", "正东", "东南", "正南", "西南", "正西", "西北"]
    return labels[int((angle + 22.5) // 45) % 8]


def _polygon_area_sqkm(center_lat: float, ring: list[list[float]]) -> float:
    """Planar Shoelace area in km^2 for a small local polygon."""
    if len(ring) < 4:
        return 0.0
    lat_m = 111320.0
    lng_m = 111320.0 * max(0.2, math.cos(math.radians(center_lat)))
    pts = [(p[0] * lng_m, p[1] * lat_m) for p in ring]
    area2 = 0.0
    for i in range(len(pts) - 1):
        area2 += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
    return round(abs(area2) * 0.5 / 1_000_000.0, 3)


def build_isochrone(
    lng: float,
    lat: float,
    mode: Literal["walking", "driving"] = "walking",
    minutes: int = 15,
    cardinal_ratios: Optional[dict[int, float]] = None,
    num_bearings: int = 12,
) -> IsochronePolygon:
    """
    Construct a multi-directional reachability polygon (12 compass bearings) grounded in
    Amap real road-network detour ratios sampled along N(0°), E(90°), S(180°), W(270°).
    """
    base_speed_m_per_min = 72.0 if mode == "walking" else 360.0
    nominal_radius_m = base_speed_m_per_min * max(5, minutes)

    ratios = cardinal_ratios or {0: 0.82, 90: 0.85, 180: 0.79, 270: 0.83}
    cardinal_keys = [0, 90, 180, 270]

    coords: list[list[float]] = []
    radii: list[float] = []
    step = 360.0 / num_bearings

    for i in range(num_bearings):
        bearing = (i * step) % 360.0
        q_idx = int(bearing // 90) % 4
        b_start = cardinal_keys[q_idx]
        b_end = cardinal_keys[(q_idx + 1) % 4]
        frac = (bearing - b_start) / 90.0
        r_start = max(0.45, min(1.15, float(ratios.get(b_start, 0.82))))
        r_end = max(0.45, min(1.15, float(ratios.get(b_end, 0.82))))
        mu = (1.0 - math.cos(frac * math.pi)) * 0.5
        ratio = r_start * (1.0 - mu) + r_end * mu
        dist_m = nominal_radius_m * ratio
        radii.append(dist_m)
        pt = destination_point(lng, lat, bearing, dist_m)
        coords.append([pt[0], pt[1]])

    if coords:
        coords.append(list(coords[0]))

    area_sqkm = _polygon_area_sqkm(lat, coords)
    avg_radius_m = round(sum(radii) / len(radii), 1) if radii else round(nominal_radius_m, 1)

    return IsochronePolygon(
        mode=mode,
        minutes=minutes,
        center=[round(lng, 6), round(lat, 6)],
        coordinates=coords,
        area_sqkm=area_sqkm,
        avg_radius_m=avg_radius_m,
    )


def compute_cannibalization(
    cand_lng: float,
    cand_lat: float,
    existing_stores: list[PoiPoint],
    mode: Literal["walking", "driving"] = "walking",
    real_travel_times_min: Optional[dict[str, float]] = None,
    beta: float = 2.0,
) -> tuple[float, Literal["low", "medium", "high"], Optional[CannibalizationLink], list[CannibalizationLink]]:
    """
    Huff-Model Same-Brand Cannibalization Estimator (同城蚕食率模型).
    Computes expected customer diversion from each existing own-brand store using
    travel-time decay:
        O(t) = 1 / (1 + (t / tau)^beta)
        pairwise_diversion = 0.55 * O(t)
        total_rate = 1 - prod(1 - pairwise_diversion)
    """
    if not existing_stores:
        return 0.0, "low", None, []

    max_interaction_m = 3500.0 if mode == "walking" else 8000.0
    tau = 9.0 if mode == "walking" else 11.0
    speed_m_per_min = 72.0 if mode == "walking" else 360.0
    detour_factor = 1.25

    links: list[CannibalizationLink] = []
    survival_prob = 1.0

    for store in existing_stores:
        dist_m = haversine_m(cand_lng, cand_lat, store.lng, store.lat)
        if dist_m > max_interaction_m:
            continue

        if real_travel_times_min and store.id in real_travel_times_min:
            travel_min = max(0.0, float(real_travel_times_min[store.id]))
        else:
            travel_min = (dist_m * detour_factor) / speed_m_per_min

        overlap = 1.0 / (1.0 + (travel_min / tau) ** beta)
        pairwise_share = 0.55 * overlap
        diversion_pct = round(pairwise_share * 100.0, 1)

        if diversion_pct < 1.0:
            continue

        survival_prob *= max(0.0, 1.0 - pairwise_share)

        severity: Literal["low", "medium", "high"]
        if diversion_pct >= 22.0:
            severity = "high"
        elif diversion_pct >= 10.0:
            severity = "medium"
        else:
            severity = "low"

        links.append(
            CannibalizationLink(
                existing_store_id=store.id,
                existing_store_name=store.name,
                existing_lng=store.lng,
                existing_lat=store.lat,
                distance_m=round(dist_m, 1),
                travel_time_min=round(travel_min, 1),
                diversion_rate=diversion_pct,
                severity=severity,
            )
        )

    links.sort(key=lambda x: (-x.diversion_rate, x.distance_m))
    top_links = links[:5]

    total_rate = round(min(95.0, max(0.0, (1.0 - survival_prob) * 100.0)), 1)
    if total_rate >= 25.0:
        risk: Literal["low", "medium", "high"] = "high"
    elif total_rate >= 12.0:
        risk = "medium"
    else:
        risk = "low"

    most_affected = top_links[0] if top_links else None
    return total_rate, risk, most_affected, top_links


# ---------------- v2.0 Hexagonal Micro-Grid & Optimal Shift Solver ----------------


def build_hex_potential_grid(
    center_lng: float,
    center_lat: float,
    base_gross_traffic: float,
    base_cannibalization_rate: float,
    existing_stores: list[PoiPoint],
    nearby_competitors: list[PoiPoint],
    mode: Literal["walking", "driving"] = "walking",
    hex_radius_m: float = 280.0,
    rings: int = 2,
) -> tuple[list[HexCell], OptimalShift]:
    """
    Generate a 19-cell (rings=2) axial geodesic hexagonal micro-grid (~1.2km radius)
    around the candidate location. Evaluates Net Incremental Potential for every hex cell
    and identifies the counterfactual Optimal Shift Point (纯 Python, <3ms).
    """
    lat_m_per_deg = 111320.0
    lng_m_per_deg = 111320.0 * max(0.2, math.cos(math.radians(center_lat)))

    # Pointy-top hex axial coordinates (q, r) for distance <= rings => 1 + 6 + 12 = 19 cells
    axial_coords: list[tuple[int, int]] = []
    for q in range(-rings, rings + 1):
        r1 = max(-rings, -q - rings)
        r2 = min(rings, -q + rings)
        for r in range(r1, r2 + 1):
            axial_coords.append((q, r))

    raw_cells: list[dict] = []
    sqrt3 = math.sqrt(3.0)

    for q, r in axial_coords:
        # Center displacement in meters
        dx_m = hex_radius_m * sqrt3 * (q + r * 0.5)
        dy_m = hex_radius_m * 1.5 * r
        cell_lng = round(center_lng + dx_m / lng_m_per_deg, 6)
        cell_lat = round(center_lat + dy_m / lat_m_per_deg, 6)

        # Build closed 7-vertex pointy-top hexagon ring
        poly: list[list[float]] = []
        for k in range(6):
            ang = math.radians(60.0 * k - 30.0)
            vx = dx_m + hex_radius_m * 0.94 * math.cos(ang)
            vy = dy_m + hex_radius_m * 0.94 * math.sin(ang)
            poly.append(
                [
                    round(center_lng + vx / lng_m_per_deg, 6),
                    round(center_lat + vy / lat_m_per_deg, 6),
                ]
            )
        poly.append(list(poly[0]))

        # Spatial traffic potential decays gently away from anchor center (~12% at 1.2km)
        dist_from_anchor = math.hypot(dx_m, dy_m)
        distance_decay = math.exp(-((dist_from_anchor / 1850.0) ** 2))
        local_traffic = max(25.0, min(100.0, base_gross_traffic * (0.78 + 0.22 * distance_decay)))

        # Huff cannibalization at this micro-cell
        if q == 0 and r == 0:
            cell_cann = base_cannibalization_rate
        else:
            cell_cann, _, _, _ = compute_cannibalization(
                cell_lng, cell_lat, existing_stores, mode=mode
            )

        # Competitor drag within 450m of this hex cell
        local_comp_count = sum(
            1 for p in nearby_competitors if haversine_m(cell_lng, cell_lat, p.lng, p.lat) <= 450.0
        )
        comp_drag = min(18.0, local_comp_count * 2.2)

        net_pot = round(
            max(5.0, min(100.0, local_traffic * (1.0 - cell_cann / 100.0) - comp_drag * 0.45)),
            1,
        )

        raw_cells.append(
            {
                "cell_id": f"hex_{q}_{r}",
                "q": q,
                "r": r,
                "dx_m": dx_m,
                "dy_m": dy_m,
                "dist_m": dist_from_anchor,
                "center": [cell_lng, cell_lat],
                "polygon": poly,
                "net_potential": net_pot,
                "traffic_index": round(local_traffic, 1),
                "cannibalization_rate": round(cell_cann, 1),
            }
        )

    center_cell = next(c for c in raw_cells if c["q"] == 0 and c["r"] == 0)
    best_cell = max(raw_cells, key=lambda c: (c["net_potential"], -c["cannibalization_rate"]))

    # Only recommend shifting if improvement is meaningful (>= +2.0 net potential)
    if best_cell["net_potential"] < center_cell["net_potential"] + 2.0:
        best_cell = center_cell

    hex_cells: list[HexCell] = [
        HexCell(
            cell_id=c["cell_id"],
            q=c["q"],
            r=c["r"],
            center=c["center"],
            polygon=c["polygon"],
            net_potential=c["net_potential"],
            traffic_index=c["traffic_index"],
            cannibalization_rate=c["cannibalization_rate"],
            is_optimal=(c["cell_id"] == best_cell["cell_id"]),
        )
        for c in raw_cells
    ]

    shift_dist = round(best_cell["dist_m"], 0)
    direction = _compass_label(best_cell["dx_m"], best_cell["dy_m"])
    base_net = max(1.0, center_cell["net_potential"])
    gain_pct = round(((best_cell["net_potential"] - center_cell["net_potential"]) / base_net) * 100.0, 1)

    if shift_dist < 40.0:
        reason = "当前落位已处于周边 1.2km 六边形净增量势能场局部最优网格，无需偏移。"
    else:
        reason = (
            f"向{direction}方向微调约 {int(shift_dist)}m，同城蚕食率可由 "
            f"{center_cell['cannibalization_rate']:.1f}% 降至 {best_cell['cannibalization_rate']:.1f}%，"
            f"净增量势能预计提升 {gain_pct:+.1f}%。"
        )

    optimal_shift = OptimalShift(
        lng=best_cell["center"][0],
        lat=best_cell["center"][1],
        shift_distance_m=shift_dist,
        direction_label=direction,
        cannibalization_before=center_cell["cannibalization_rate"],
        cannibalization_after=best_cell["cannibalization_rate"],
        net_gain_delta_pct=gain_pct,
        reason=reason,
    )
    return hex_cells, optimal_shift


# ---------------- v2.0 Monte Carlo Uncertainty Simulation (N=500) ----------------


def run_monte_carlo_simulation(
    candidates: list[CandidateEvaluation],
    weights: Weights,
    trials: int = 500,
) -> dict[str, MonteCarloStats]:
    """
    Fast Monte Carlo robustness simulation (N=500, <10ms in pure Python):
      - Huff distance-decay beta ~ N(1.8, 0.25) -> perturbs cannibalization sensitivity
      - Weight perturbations +/- 15%
      - Traffic & synergy observation noise +/- 12%
    Returns map of candidate_id -> MonteCarloStats (95% CI, std_dev, win_probability, grade).
    """
    if not candidates:
        return {}

    norm_w = weights.normalized()
    w_tp = norm_w["traffic_potential"]
    w_cp = norm_w["competition_pressure"]
    w_ta = norm_w["transit_access"]
    w_cn = norm_w["cannibalization_penalty"]
    w_cs = norm_w["commercial_synergy"]

    # Deterministic seed keyed on candidate IDs + weights so UI stays stable on reload
    seed_str = "|".join(f"{c.candidate_id}:{c.composite_score}" for c in candidates) + str(norm_w)
    seed_int = int(hashlib.md5(seed_str.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed_int)

    n_cands = len(candidates)
    scores_by_cand: list[list[float]] = [[] for _ in range(n_cands)]
    wins = [0] * n_cands

    # Pre-extract tuple per candidate for maximum inner-loop speed
    cand_tuples = [
        (
            c.dimension_scores.traffic_potential,
            c.dimension_scores.competition_pressure,
            c.dimension_scores.transit_access,
            c.cannibalization_rate,
            c.dimension_scores.commercial_synergy,
        )
        for c in candidates
    ]

    for _ in range(trials):
        # Sample Huff beta ~ N(1.8, 0.25), clamped to [1.1, 2.8]
        beta = max(1.1, min(2.8, rng.gauss(1.8, 0.25)))
        # Higher beta => sharper decay => slightly lower cannibalization at mid-distance
        cann_scale = (2.0 / beta) ** 0.55

        # Sample +/-15% weight perturbations and renormalize
        pw_tp = max(0.001, w_tp * rng.uniform(0.85, 1.15))
        pw_cp = max(0.001, w_cp * rng.uniform(0.85, 1.15))
        pw_ta = max(0.001, w_ta * rng.uniform(0.85, 1.15))
        pw_cn = max(0.001, w_cn * rng.uniform(0.85, 1.15))
        pw_cs = max(0.001, w_cs * rng.uniform(0.85, 1.15))
        pw_sum = pw_tp + pw_cp + pw_ta + pw_cn + pw_cs
        pw_tp /= pw_sum
        pw_cp /= pw_sum
        pw_ta /= pw_sum
        pw_cn /= pw_sum
        pw_cs /= pw_sum

        best_idx = 0
        best_val = -1.0

        for idx, (tp, cp, ta, cann_rate, cs) in enumerate(cand_tuples):
            # Traffic & commercial observation noise +/-12%
            tp_s = max(0.0, min(100.0, tp * rng.uniform(0.88, 1.12)))
            cs_s = max(0.0, min(100.0, cs * rng.uniform(0.90, 1.10)))
            cp_s = max(0.0, min(100.0, cp * rng.uniform(0.92, 1.08)))
            ta_s = max(0.0, min(100.0, ta * rng.uniform(0.94, 1.06)))
            cann_s = max(0.0, min(95.0, cann_rate * cann_scale * rng.uniform(0.92, 1.08)))
            cn_score = 100.0 - cann_s

            total = tp_s * pw_tp + cp_s * pw_cp + ta_s * pw_ta + cn_score * pw_cn + cs_s * pw_cs
            scores_by_cand[idx].append(total)
            if total > best_val:
                best_val = total
                best_idx = idx

        wins[best_idx] += 1

    results: dict[str, MonteCarloStats] = {}
    lo_idx = max(0, int(trials * 0.025))
    hi_idx = min(trials - 1, int(trials * 0.975))

    for idx, cand in enumerate(candidates):
        arr = sorted(scores_by_cand[idx])
        mean_val = sum(arr) / trials
        var = sum((x - mean_val) ** 2 for x in arr) / trials
        std = math.sqrt(var)
        win_prob = (wins[idx] / trials) * 100.0

        grade: Literal["A", "B", "C"]
        if std <= 3.5:
            grade = "A"
        elif std <= 6.0:
            grade = "B"
        else:
            grade = "C"

        results[cand.candidate_id] = MonteCarloStats(
            trials=trials,
            mean_score=round(mean_val, 1),
            ci_95_low=round(arr[lo_idx], 1),
            ci_95_high=round(arr[hi_idx], 1),
            std_dev=round(std, 2),
            win_probability=round(win_prob, 1),
            robustness_grade=grade,
        )
    return results


def compute_dimension_scores(
    metrics: CandidateMetrics,
    isochrone: IsochronePolygon,
    cannibalization_rate: float,
) -> tuple[DimensionScores, float, float, float]:
    area_factor = min(1.0, isochrone.area_sqkm / (3.2 if isochrone.mode == "walking" else 45.0))
    office_factor = min(1.0, metrics.office_residential_pois_1000m / 22.0)
    comm_factor = min(1.0, metrics.commercial_pois_1000m / 15.0)
    transit_factor = min(1.0, metrics.transit_stations_800m / 10.0)
    traffic_potential = round(
        min(100.0, max(20.0, 22.0 + 34.0 * office_factor + 22.0 * comm_factor + 14.0 * transit_factor + 8.0 * area_factor)),
        1,
    )

    c500 = metrics.competitors_500m
    c1000 = metrics.competitors_1000m
    pressure_penalty = c500 * 6.5 + max(0, c1000 - c500) * 2.4
    competition_pressure = round(min(98.0, max(15.0, 96.0 - pressure_penalty)), 1)

    nearest_t = metrics.nearest_transit_m if metrics.nearest_transit_m is not None else 900.0
    prox_bonus = max(0.0, 1.0 - nearest_t / 1000.0) * 35.0
    density_bonus = min(1.0, metrics.transit_stations_800m / 10.0) * 45.0
    transit_access = round(min(100.0, max(18.0, 20.0 + prox_bonus + density_bonus)), 1)

    cannibalization_penalty = round(min(100.0, max(0.0, 100.0 - cannibalization_rate)), 1)

    commercial_synergy = round(
        min(100.0, max(22.0, 24.0 + 48.0 * comm_factor + 28.0 * office_factor)),
        1,
    )

    dims = DimensionScores(
        traffic_potential=traffic_potential,
        competition_pressure=competition_pressure,
        transit_access=transit_access,
        cannibalization_penalty=cannibalization_penalty,
        commercial_synergy=commercial_synergy,
    )

    gross_traffic = round(
        0.55 * traffic_potential + 0.25 * transit_access + 0.20 * commercial_synergy,
        1,
    )
    cannibalized_traffic = round(gross_traffic * (cannibalization_rate / 100.0), 1)
    net_incremental = round(max(0.0, gross_traffic - cannibalized_traffic), 1)
    return dims, gross_traffic, cannibalized_traffic, net_incremental


def compute_composite_score(dims: DimensionScores, weights: Weights) -> float:
    w = weights.normalized()
    score = (
        dims.traffic_potential * w["traffic_potential"]
        + dims.competition_pressure * w["competition_pressure"]
        + dims.transit_access * w["transit_access"]
        + dims.cannibalization_penalty * w["cannibalization_penalty"]
        + dims.commercial_synergy * w["commercial_synergy"]
    )
    return round(min(100.0, max(0.0, score)), 1)


def build_highlights_and_warnings(
    dims: DimensionScores,
    metrics: CandidateMetrics,
    isochrone: IsochronePolygon,
    cannibalization_rate: float,
    most_affected: Optional[CannibalizationLink],
) -> tuple[list[str], list[str]]:
    highlights: list[str] = []
    warnings: list[str] = []

    mode_cn = "步行" if isochrone.mode == "walking" else "驾车"
    highlights.append(f"{isochrone.minutes}分钟{mode_cn}覆盖约 {isochrone.area_sqkm:.2f} km²")

    if cannibalization_rate < 12.0:
        highlights.append(f"低同城蚕食风险 ({cannibalization_rate:.1f}%)，净增量转化率高")
    if dims.traffic_potential >= 75.0:
        highlights.append(f"1km 商务/住宅及商业客源密集 ({metrics.office_residential_pois_1000m + metrics.commercial_pois_1000m} 处)")
    if dims.transit_access >= 75.0:
        highlights.append(f"800m 内覆盖 {metrics.transit_stations_800m} 个公交/地铁站点")
    if dims.competition_pressure >= 72.0:
        highlights.append(f"500m 同类竞品仅 {metrics.competitors_500m} 家，竞争格局较健康")

    if cannibalization_rate >= 25.0 and most_affected is not None:
        warnings.append(
            f"高蚕食预警：距「{most_affected.existing_store_name}」仅 {int(most_affected.distance_m)}m，"
            f"预计总体蚕食率 {cannibalization_rate:.1f}%"
        )
    elif cannibalization_rate >= 12.0 and most_affected is not None:
        warnings.append(
            f"存在中度同城分流：对「{most_affected.existing_store_name}」预计分流 {most_affected.diversion_rate:.1f}%"
        )

    if metrics.competitors_500m >= 6:
        warnings.append(f"500m 核心圈已有 {metrics.competitors_500m} 家同类竞品，需关注租金与获客成本")
    if metrics.transit_stations_800m <= 2:
        warnings.append("800m 内公共交通站点偏少，依赖目的性消费或外卖履约")

    return highlights[:4], warnings[:3]


def rescore_candidates(
    candidates: list[CandidateEvaluation],
    weights: Weights,
) -> tuple[list[CandidateEvaluation], dict[str, float], int]:
    """
    Zero-external-API, sub-20ms rescoring, re-ranking, and Monte Carlo N=500 recomputation.
    """
    t0 = time.perf_counter()
    norm = weights.normalized()

    updated: list[CandidateEvaluation] = []
    for cand in candidates:
        new_score = compute_composite_score(cand.dimension_scores, weights)
        updated.append(cand.model_copy(update={"composite_score": new_score}))

    updated.sort(key=lambda c: (-c.composite_score, -c.net_incremental_score, c.candidate_id))
    mc_map = run_monte_carlo_simulation(updated, weights, trials=500)
    ranked = [
        c.model_copy(update={"rank": idx + 1, "monte_carlo": mc_map.get(c.candidate_id)})
        for idx, c in enumerate(updated)
    ]
    latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
    return ranked, norm, latency_ms
