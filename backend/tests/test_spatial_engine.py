from __future__ import annotations

import pytest

from app.schemas import (
    CandidateEvaluation,
    CandidateMetrics,
    DimensionScores,
    IsochronePolygon,
    PoiPoint,
    Weights,
)
from app.services.spatial_engine import (
    build_isochrone,
    compute_cannibalization,
    compute_dimension_scores,
    haversine_m,
    rescore_candidates,
)


def test_haversine_known_distance():
    # Hubin in77 to Qianjiang New Town MixC in Hangzhou (~4.9 km)
    d = haversine_m(120.1636, 30.2564, 120.2143, 30.2517)
    assert 4500.0 <= d <= 5300.0
    assert haversine_m(120.1636, 30.2564, 120.1636, 30.2564) == pytest.approx(0.0, abs=1e-6)


def test_isochrone_polygon_closure_and_scale():
    walk_iso = build_isochrone(120.1636, 30.2564, mode="walking", minutes=15)
    drive_iso = build_isochrone(120.1636, 30.2564, mode="driving", minutes=15)

    assert len(walk_iso.coordinates) == 13  # 12 bearings + closing point
    assert walk_iso.coordinates[0] == walk_iso.coordinates[-1]
    assert walk_iso.area_sqkm > 0.5
    assert drive_iso.area_sqkm > walk_iso.area_sqkm * 5.0


def test_cannibalization_zero_existing_stores():
    rate, risk, most_aff, links = compute_cannibalization(120.1636, 30.2564, [], mode="walking")
    assert rate == 0.0
    assert risk == "low"
    assert most_aff is None
    assert links == []


def test_cannibalization_overlapping_coordinates_no_div_zero():
    store = PoiPoint(id="s1", name="既有店", lng=120.1636, lat=30.2564, brand_match=True)
    rate, risk, most_aff, links = compute_cannibalization(120.1636, 30.2564, [store], mode="walking")
    assert rate == pytest.approx(55.0, abs=0.2)
    assert risk == "high"
    assert most_aff is not None
    assert most_aff.existing_store_id == "s1"
    assert most_aff.distance_m == 0.0
    assert len(links) == 1


def test_cannibalization_multiple_stores_bounded():
    stores = [
        PoiPoint(id=f"s{i}", name=f"既有店{i}", lng=120.1636 + i * 0.0002, lat=30.2564, brand_match=True)
        for i in range(10)
    ]
    rate, risk, most_aff, links = compute_cannibalization(120.1636, 30.2564, stores, mode="walking")
    assert 55.0 < rate <= 95.0
    assert risk == "high"
    assert len(links) == 5  # capped to top 5
    assert most_aff is not None and most_aff.existing_store_id == "s0"


def test_cannibalization_far_stores_ignored():
    far_store = PoiPoint(id="far", name="远郊店", lng=120.3000, lat=30.3500, brand_match=True)
    rate, risk, most_aff, links = compute_cannibalization(120.1636, 30.2564, [far_store], mode="walking")
    assert rate == 0.0
    assert risk == "low"
    assert most_aff is None
    assert links == []


def _make_dummy_candidate(cid: str, name: str, traffic: float, cann_safe: float) -> CandidateEvaluation:
    dims = DimensionScores(
        traffic_potential=traffic,
        competition_pressure=70.0,
        transit_access=75.0,
        cannibalization_penalty=cann_safe,
        commercial_synergy=72.0,
    )
    iso = IsochronePolygon(
        mode="walking",
        minutes=15,
        center=[120.16, 30.25],
        coordinates=[[120.16, 30.26], [120.17, 30.25], [120.16, 30.24], [120.16, 30.26]],
        area_sqkm=2.1,
        avg_radius_m=880.0,
    )
    cann_rate = round(100.0 - cann_safe, 1)
    gross = round(0.55 * traffic + 0.25 * 75.0 + 0.20 * 72.0, 1)
    return CandidateEvaluation(
        candidate_id=cid,
        rank=1,
        name=name,
        address=name,
        lng=120.16,
        lat=30.25,
        composite_score=75.0,
        net_incremental_score=round(gross * (1.0 - cann_rate / 100.0), 1),
        gross_traffic_index=gross,
        cannibalized_traffic_index=round(gross * (cann_rate / 100.0), 1),
        cannibalization_rate=cann_rate,
        cannibalization_risk="high" if cann_rate >= 25 else "low",
        dimension_scores=dims,
        metrics=CandidateMetrics(),
        isochrone=iso,
    )


def test_rescore_extreme_weights_flips_ranking_and_fast():
    c_high_traffic = _make_dummy_candidate("c1", "高客流高蚕食商圈", traffic=95.0, cann_safe=45.0)
    c_low_cann = _make_dummy_candidate("c2", "低蚕食潜力园区", traffic=72.0, cann_safe=94.0)

    # 100% weight on traffic_potential -> c1 wins
    w_traffic = Weights(
        traffic_potential=100,
        competition_pressure=0,
        transit_access=0,
        cannibalization_penalty=0,
        commercial_synergy=0,
    )
    ranked_t, norm_t, lat_t = rescore_candidates([c_high_traffic, c_low_cann], w_traffic)
    assert ranked_t[0].candidate_id == "c1"
    assert ranked_t[0].rank == 1
    assert norm_t["traffic_potential"] == pytest.approx(1.0)
    assert lat_t < 20

    # 100% weight on cannibalization_penalty -> c2 wins
    w_cann = Weights(
        traffic_potential=0,
        competition_pressure=0,
        transit_access=0,
        cannibalization_penalty=100,
        commercial_synergy=0,
    )
    ranked_c, norm_c, lat_c = rescore_candidates([c_high_traffic, c_low_cann], w_cann)
    assert ranked_c[0].candidate_id == "c2"
    assert ranked_c[0].rank == 1
    assert norm_c["cannibalization_penalty"] == pytest.approx(1.0)
    assert lat_c < 20


def test_rescore_all_zero_weights_fallback():
    c1 = _make_dummy_candidate("c1", "A", traffic=80.0, cann_safe=80.0)
    w_zero = Weights(
        traffic_potential=0,
        competition_pressure=0,
        transit_access=0,
        cannibalization_penalty=0,
        commercial_synergy=0,
    )
    ranked, norm, _ = rescore_candidates([c1], w_zero)
    assert all(v == pytest.approx(0.2) for v in norm.values())
    assert 0.0 <= ranked[0].composite_score <= 100.0


def test_dimension_scores_bounds():
    iso = build_isochrone(120.16, 30.25, mode="walking", minutes=15)
    metrics = CandidateMetrics(
        competitors_500m=3,
        competitors_1000m=8,
        competitors_1500m=12,
        transit_stations_800m=6,
        office_residential_pois_1000m=15,
        commercial_pois_1000m=9,
        nearest_transit_m=220.0,
    )
    dims, gross, cann, net_inc = compute_dimension_scores(metrics, iso, cannibalization_rate=18.5)
    assert 0.0 <= dims.traffic_potential <= 100.0
    assert 0.0 <= dims.competition_pressure <= 100.0
    assert 0.0 <= dims.transit_access <= 100.0
    assert dims.cannibalization_penalty == pytest.approx(81.5)
    assert gross == pytest.approx(cann + net_inc, abs=0.2)
