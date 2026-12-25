/* eslint-disable @typescript-eslint/no-explicit-any */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Layers,
  MapPin,
  Store,
  Crosshair,
  Radar,
  GitBranch,
  Plus,
  Minus,
  Maximize2,
  X,
  AlertTriangle,
  TrendingUp,
  Train,
  Loader2,
  Hexagon,
  Navigation,
  MousePointerClick,
  Box,
  Sparkles,
} from 'lucide-react';
import type {
  AnalysisRunResponse,
  CandidateEvaluation,
  MapLayerVisibility,
  SseStepEvent,
  WhatIfResponse,
} from '../types/api';
import { loadAmapAndLoca } from '../utils/amapLoader';

interface SpatialMapCanvasProps {
  amapJsKey: string;
  amapSecurityProxy: string;
  run: AnalysisRunResponse | null;
  candidates: CandidateEvaluation[];
  selectedCandidateId: string | null;
  layers: MapLayerVisibility;
  isAnalyzing: boolean;
  streamStep: SseStepEvent | null;
  whatIfMode: boolean;
  whatIfLoading: boolean;
  whatIfResult: WhatIfResponse | null;
  flyToTarget: { lng: number; lat: number; ts: number } | null;
  onToggleLayer: (key: keyof MapLayerVisibility) => void;
  onSelectCandidate: (candidateId: string) => void;
  onToggleWhatIfMode: () => void;
  onMapWhatIfClick: (lng: number, lat: number) => void;
  onClearWhatIf: () => void;
}

const SEVERITY_COLOR: Record<'low' | 'medium' | 'high', string> = {
  low: '#059669',
  medium: '#D97706',
  high: '#E11D48',
};

const RANK_COLOR = ['#059669', '#4F46E5', '#0D9488', '#D97706', '#64748B'];

function hexPotentialColor(score: number, isOptimal: boolean): string {
  if (isOptimal) return '#059669';
  if (score >= 70) return '#10B981';
  if (score >= 52) return '#0D9488';
  if (score >= 36) return '#6366F1';
  if (score >= 22) return '#F59E0B';
  return '#F43F5E';
}

export const SpatialMapCanvas: React.FC<SpatialMapCanvasProps> = ({
  amapJsKey,
  amapSecurityProxy,
  run,
  candidates,
  selectedCandidateId,
  layers,
  isAnalyzing,
  streamStep,
  whatIfMode,
  whatIfLoading,
  whatIfResult,
  flyToTarget,
  onToggleLayer,
  onSelectCandidate,
  onToggleWhatIfMode,
  onMapWhatIfClick,
  onClearWhatIf,
}) => {
  const amapContainerRef = useRef<HTMLDivElement | null>(null);
  const amapInstanceRef = useRef<any>(null);
  const locaContainerRef = useRef<any>(null);
  const locaLayersRef = useRef<any[]>([]);
  const overlaysRef = useRef<any[]>([]);

  const whatIfModeRef = useRef(whatIfMode);
  const onMapWhatIfClickRef = useRef(onMapWhatIfClick);
  useEffect(() => {
    whatIfModeRef.current = whatIfMode;
    onMapWhatIfClickRef.current = onMapWhatIfClick;
  }, [whatIfMode, onMapWhatIfClick]);

  const [mapEngine, setMapEngine] = useState<'loading' | 'amap' | 'svg'>('svg');
  const [locaActive, setLocaActive] = useState(false);
  const [is3D, setIs3D] = useState(true);
  const [popoverDismissed, setPopoverDismissed] = useState(false);

  // SVG fallback pan/zoom state
  const [svgZoom, setSvgZoom] = useState(1);
  const [svgPan, setSvgPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const dragStartRef = useRef({ x: 0, y: 0, panX: 0, panY: 0, moved: false });
  const [hoveredPoi, setHoveredPoi] = useState<{
    title: string;
    subtitle: string;
  } | null>(null);

  const selectedCandidate = useMemo(
    () => candidates.find((c) => c.candidate_id === selectedCandidateId) || candidates[0] || null,
    [candidates, selectedCandidateId]
  );

  // Reset popover when selection changes
  useEffect(() => {
    setPopoverDismissed(false);
  }, [selectedCandidateId, run?.run_id]);

  // Reset SVG pan/zoom when run changes
  useEffect(() => {
    setSvgZoom(1);
    setSvgPan({ x: 0, y: 0 });
  }, [run?.run_id]);

  // Load Amap JS API 2.0 (3D) + Loca 2.0 when key is present
  useEffect(() => {
    if (!amapJsKey || !amapJsKey.trim()) {
      setMapEngine('svg');
      setLocaActive(false);
      return;
    }

    let cancelled = false;
    setMapEngine('loading');

    loadAmapAndLoca(amapJsKey, amapSecurityProxy)
      .then(({ AMap, Loca }) => {
        if (cancelled || !amapContainerRef.current) return;
        if (!amapInstanceRef.current) {
          const center = run?.city_center || [120.1551, 30.2741];
          const map = new AMap.Map(amapContainerRef.current, {
            zoom: 13,
            center,
            mapStyle: 'amap://styles/whitesmoke',
            viewMode: '3D',
            pitch: 46,
            rotation: -12,
            showBuildingBlock: true,
            resizeEnable: true,
          });
          if (AMap.Scale) {
            map.addControl(new AMap.Scale({ position: 'RB' }));
          }

          // Map click handler for What-If mode
          map.on('click', (ev: any) => {
            if (!whatIfModeRef.current) return;
            const lnglat = ev?.lnglat;
            if (lnglat && typeof lnglat.getLng === 'function') {
              onMapWhatIfClickRef.current(lnglat.getLng(), lnglat.getLat());
            }
          });

          amapInstanceRef.current = map;

          // Safe Loca 2.0 Container initialization
          if (Loca && Loca.Container) {
            try {
              const loca = new Loca.Container({ map });
              locaContainerRef.current = loca;
              setLocaActive(true);
            } catch {
              locaContainerRef.current = null;
              setLocaActive(false);
            }
          }
        }
        setMapEngine('amap');
      })
      .catch(() => {
        if (!cancelled) {
          setMapEngine('svg');
          setLocaActive(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [amapJsKey, amapSecurityProxy]);

  // Toggle 2D / 3D pitch & rotation on live Amap instance
  useEffect(() => {
    const map = amapInstanceRef.current;
    if (!map || mapEngine !== 'amap') return;
    try {
      if (is3D) {
        map.setPitch(46, false, 350);
        map.setRotation(-12, false, 350);
      } else {
        map.setPitch(0, false, 350);
        map.setRotation(0, false, 350);
      }
    } catch {
      // ignore if 2D fallback
    }
  }, [is3D, mapEngine]);

  // Fly camera to Optimal Shift or target coordinate
  useEffect(() => {
    if (!flyToTarget) return;
    const map = amapInstanceRef.current;
    if (map && mapEngine === 'amap') {
      try {
        map.setZoomAndCenter(15, [flyToTarget.lng, flyToTarget.lat], false, 450);
        if (is3D) {
          map.setPitch(52, false, 450);
        }
      } catch {
        // ignore
      }
    }
  }, [flyToTarget, mapEngine, is3D]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      try {
        if (locaContainerRef.current) {
          locaContainerRef.current.animate?.stop?.();
          locaContainerRef.current.destroy?.();
          locaContainerRef.current = null;
        }
      } catch {
        // ignore
      }
      if (amapInstanceRef.current) {
        amapInstanceRef.current.destroy();
        amapInstanceRef.current = null;
      }
    };
  }, []);

  // Sync Amap + Loca 2.0 overlays
  useEffect(() => {
    if (mapEngine !== 'amap' || !amapInstanceRef.current || !window.AMap) return;
    const AMap = window.AMap;
    const Loca = window.Loca;
    const map = amapInstanceRef.current;
    const loca = locaContainerRef.current;

    // Clear previous native overlays
    if (overlaysRef.current.length > 0) {
      map.remove(overlaysRef.current);
      overlaysRef.current = [];
    }

    // Clear previous Loca layers
    if (loca && locaLayersRef.current.length > 0) {
      try {
        loca.animate?.stop?.();
        locaLayersRef.current.forEach((layer) => {
          loca.remove(layer);
          layer.destroy?.();
        });
      } catch {
        // ignore
      }
      locaLayersRef.current = [];
    }

    const nextOverlays: any[] = [];
    const nextLocaLayers: any[] = [];
    const fitTargets: any[] = [];

    // 1. 15-min Isochrone polygons
    if (layers.isochrone) {
      candidates.forEach((cand) => {
        const isSel = cand.candidate_id === selectedCandidate?.candidate_id;
        if (cand.isochrone?.coordinates?.length >= 3) {
          const poly = new AMap.Polygon({
            path: cand.isochrone.coordinates,
            fillColor: isSel ? '#4F46E5' : '#0D9488',
            fillOpacity: isSel ? 0.14 : 0.05,
            strokeColor: isSel ? '#4F46E5' : '#0D9488',
            strokeWeight: isSel ? 2.2 : 1.2,
            strokeStyle: isSel ? 'solid' : 'dashed',
            strokeOpacity: isSel ? 0.9 : 0.5,
            zIndex: isSel ? 22 : 12,
            bubble: true,
          });
          nextOverlays.push(poly);
          if (isSel) fitTargets.push(poly);
        }
      });

      // What-If Isochrone
      if (whatIfResult?.candidate?.isochrone?.coordinates?.length) {
        const wiPoly = new AMap.Polygon({
          path: whatIfResult.candidate.isochrone.coordinates,
          fillColor: '#7C3AED',
          fillOpacity: 0.16,
          strokeColor: '#7C3AED',
          strokeWeight: 2.2,
          strokeStyle: 'dashed',
          strokeOpacity: 0.9,
          zIndex: 24,
          bubble: true,
        });
        nextOverlays.push(wiPoly);
      }
    }

    // 2. 3D Extruded Hexagonal Potential Field (Loca 2.0 PolygonLayer with safe native fallback)
    if (layers.hexGrid && selectedCandidate?.hex_grid && selectedCandidate.hex_grid.length > 0) {
      let renderedWithLoca = false;
      if (loca && Loca?.PolygonLayer && Loca?.GeoJSONSource) {
        try {
          const geojson = {
            type: 'FeatureCollection',
            features: selectedCandidate.hex_grid.map((cell) => ({
              type: 'Feature',
              properties: {
                net_potential: cell.net_potential,
                is_optimal: cell.is_optimal,
                cannibalization_rate: cell.cannibalization_rate,
              },
              geometry: {
                type: 'Polygon',
                coordinates: [cell.polygon],
              },
            })),
          };
          const hexLayer = new Loca.PolygonLayer({
            zIndex: 18,
            opacity: 0.72,
            cullface: 'none',
            shininess: 10,
            hasSide: true,
          });
          hexLayer.setSource(new Loca.GeoJSONSource({ data: geojson }));
          hexLayer.setStyle({
            topColor: (_idx: number, feat: any) =>
              hexPotentialColor(
                feat?.properties?.net_potential ?? 40,
                Boolean(feat?.properties?.is_optimal)
              ),
            sideTopColor: (_idx: number, feat: any) =>
              hexPotentialColor(
                feat?.properties?.net_potential ?? 40,
                Boolean(feat?.properties?.is_optimal)
              ),
            sideBottomColor: '#CBD5E1',
            height: (_idx: number, feat: any) =>
              is3D ? Math.max(30, (feat?.properties?.net_potential ?? 30) * 5.2) : 0,
            altitude: 0,
          });
          loca.add(hexLayer);
          nextLocaLayers.push(hexLayer);
          renderedWithLoca = true;
        } catch {
          renderedWithLoca = false;
        }
      }

      if (!renderedWithLoca) {
        selectedCandidate.hex_grid.forEach((cell) => {
          const color = hexPotentialColor(cell.net_potential, cell.is_optimal);
          const hexPoly = new AMap.Polygon({
            path: cell.polygon,
            fillColor: color,
            fillOpacity: cell.is_optimal ? 0.42 : 0.22,
            strokeColor: cell.is_optimal ? '#059669' : '#FFFFFF',
            strokeWeight: cell.is_optimal ? 2 : 1,
            zIndex: 18,
            bubble: true,
          });
          nextOverlays.push(hexPoly);
        });
      }
    }

    // 3. Cannibalization Flow Arcs (Loca 2.0 PulseLinkLayer + midpoint % badges, with native fallback)
    if (layers.cannibalization) {
      const linkSources: { cand: CandidateEvaluation; isWhatIf: boolean }[] = [];
      if (selectedCandidate) {
        linkSources.push({ cand: selectedCandidate, isWhatIf: false });
      }
      if (whatIfResult?.candidate) {
        linkSources.push({ cand: whatIfResult.candidate, isWhatIf: true });
      }

      const pulseFeatures: any[] = [];
      linkSources.forEach(({ cand, isWhatIf }) => {
        cand.cannibalization_links.forEach((link) => {
          pulseFeatures.push({
            type: 'Feature',
            properties: {
              diversion_rate: link.diversion_rate,
              severity: link.severity,
              isWhatIf,
            },
            geometry: {
              type: 'LineString',
              coordinates: [
                [cand.lng, cand.lat],
                [link.existing_lng, link.existing_lat],
              ],
            },
          });

          // Midpoint % diversion badge
          const color = isWhatIf ? '#7C3AED' : SEVERITY_COLOR[link.severity] || '#D97706';
          const midLng = (cand.lng + link.existing_lng) / 2;
          const midLat = (cand.lat + link.existing_lat) / 2;
          const badge = new AMap.Marker({
            position: [midLng, midLat],
            anchor: 'center',
            zIndex: 45,
            content: `<div style="background:${color};color:#fff;font-size:10px;font-weight:700;padding:1px 6px;border-radius:999px;border:1.5px solid #fff;box-shadow:0 2px 6px rgba(15,23,42,0.22);white-space:nowrap;">-${link.diversion_rate.toFixed(
              1
            )}%</div>`,
          });
          nextOverlays.push(badge);
        });
      });

      let renderedPulse = false;
      if (pulseFeatures.length > 0 && loca && Loca?.PulseLinkLayer && Loca?.GeoJSONSource) {
        try {
          const pulseLayer = new Loca.PulseLinkLayer({
            zIndex: 36,
            opacity: 0.95,
            visible: true,
          });
          pulseLayer.setSource(
            new Loca.GeoJSONSource({
              data: { type: 'FeatureCollection', features: pulseFeatures },
            })
          );
          pulseLayer.setStyle({
            unit: 'meter',
            dash: [40, 0, 40, 0],
            lineWidth: (_i: number, f: any) => {
              const rate = f?.properties?.diversion_rate ?? 20;
              const w = Math.max(8, Math.min(26, rate * 0.32));
              return [w, w * 0.5];
            },
            height: (_i: number, f: any) =>
              is3D ? Math.max(160, (f?.properties?.diversion_rate ?? 20) * 6.5) : 0,
            smoothSteps: 36,
            speed: (_i: number, f: any) =>
              Math.max(120, (f?.properties?.diversion_rate ?? 20) * 4),
            flowLength: 140,
            lineColors: (_i: number, f: any) => {
              if (f?.properties?.isWhatIf) return ['#7C3AED', '#C4B5FD'];
              const sev = f?.properties?.severity;
              if (sev === 'high') return ['#E11D48', '#FDA4AF'];
              if (sev === 'medium') return ['#D97706', '#FCD34D'];
              return ['#059669', '#6EE7B7'];
            },
            maxHeightScale: 0.38,
            headColor: '#FFFFFF',
            trailColor: 'rgba(225, 29, 72, 0.25)',
          });
          loca.add(pulseLayer);
          nextLocaLayers.push(pulseLayer);
          loca.animate?.start?.();
          renderedPulse = true;
        } catch {
          renderedPulse = false;
        }
      }

      if (!renderedPulse) {
        linkSources.forEach(({ cand, isWhatIf }) => {
          cand.cannibalization_links.forEach((link) => {
            const color = isWhatIf ? '#7C3AED' : SEVERITY_COLOR[link.severity] || '#D97706';
            const line = new AMap.Polyline({
              path: [
                [cand.lng, cand.lat],
                [link.existing_lng, link.existing_lat],
              ],
              strokeColor: color,
              strokeWeight: link.severity === 'high' ? 3 : 2,
              strokeStyle: 'dashed',
              strokeDasharray: [6, 4],
              strokeOpacity: 0.9,
              zIndex: 35,
            });
            nextOverlays.push(line);
          });
        });
      }
    }

    // 4. AI Optimal Shift Point + Dashed Shift Arrow
    if (
      layers.optimalShift &&
      selectedCandidate?.optimal_shift &&
      selectedCandidate.optimal_shift.shift_distance_m > 0
    ) {
      const opt = selectedCandidate.optimal_shift;
      const arrow = new AMap.Polyline({
        path: [
          [selectedCandidate.lng, selectedCandidate.lat],
          [opt.lng, opt.lat],
        ],
        strokeColor: '#059669',
        strokeWeight: 3,
        strokeStyle: 'dashed',
        strokeDasharray: [8, 5],
        showDir: true,
        zIndex: 42,
      });
      nextOverlays.push(arrow);

      const shiftMarker = new AMap.Marker({
        position: [opt.lng, opt.lat],
        anchor: 'bottom-center',
        zIndex: 58,
        content: `
          <div style="display:flex;flex-direction:column;align-items:center;">
            <div style="background:#059669;color:#FFFFFF;border:2px solid #FFFFFF;border-radius:10px;padding:3px 9px;font-size:11px;font-weight:700;box-shadow:0 6px 16px rgba(5,150,105,0.35);white-space:nowrap;display:flex;align-items:center;gap:4px;">
              <span>✦ AI 最优偏移 (${opt.direction_label} ${opt.shift_distance_m}m)</span>
              <span style="background:rgba(255,255,255,0.2);padding:0 5px;border-radius:6px;font-family:monospace;">+${opt.net_gain_delta_pct.toFixed(
                1
              )}%</span>
            </div>
            <div style="width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-top:7px solid #059669;margin-top:-1px;"></div>
          </div>
        `,
      });
      nextOverlays.push(shiftMarker);
    }

    // 5. Competitors
    if (layers.competitors) {
      const seen = new Set<string>();
      candidates.forEach((cand) => {
        cand.nearby_competitors.forEach((poi) => {
          if (seen.has(poi.id)) return;
          seen.add(poi.id);
          const circle = new AMap.CircleMarker({
            center: [poi.lng, poi.lat],
            radius: 4.5,
            fillColor: '#F43F5E',
            fillOpacity: 0.75,
            strokeColor: '#FFFFFF',
            strokeWeight: 1.5,
            zIndex: 20,
          });
          nextOverlays.push(circle);
        });
      });
    }

    // 6. Own existing stores
    if (layers.ownStores && run?.existing_brand_stores) {
      run.existing_brand_stores.forEach((store) => {
        const marker = new AMap.Marker({
          position: [store.lng, store.lat],
          anchor: 'center',
          zIndex: 30,
          title: `${store.name} (既有门店)`,
          content: `<div style="width:16px;height:16px;border-radius:50%;background:#0F172A;border:2.5px solid #FFFFFF;box-shadow:0 2px 6px rgba(15,23,42,0.28);display:flex;align-items:center;justify-content:center;"><div style="width:5px;height:5px;border-radius:50%;background:#38BDF8;"></div></div>`,
        });
        nextOverlays.push(marker);
      });
    }

    // 7. Candidate markers
    if (layers.candidates) {
      candidates.forEach((cand) => {
        const isSel = cand.candidate_id === selectedCandidate?.candidate_id;
        const color = RANK_COLOR[(cand.rank - 1) % RANK_COLOR.length];
        const marker = new AMap.Marker({
          position: [cand.lng, cand.lat],
          anchor: 'bottom-center',
          zIndex: isSel ? 60 : 50,
          content: `
            <div style="cursor:pointer;display:flex;flex-direction:column;align-items:center;transform:${
              isSel ? 'scale(1.1)' : 'scale(1)'
            };transition:transform 0.15s ease;">
              <div style="background:${isSel ? '#0F172A' : '#FFFFFF'};color:${
                isSel ? '#FFFFFF' : '#0F172A'
              };border:2px solid ${color};border-radius:10px;padding:3px 8px;font-size:11px;font-weight:700;box-shadow:0 4px 12px rgba(15,23,42,0.18);white-space:nowrap;display:flex;align-items:center;gap:5px;">
                <span style="background:${color};color:#fff;border-radius:999px;padding:0 5px;font-size:10px;">#${
                  cand.rank
                }</span>
                <span>${cand.name}</span>
                <span style="color:${
                  isSel ? '#34D399' : color
                };font-family:monospace;">${cand.composite_score.toFixed(1)}</span>
              </div>
              <div style="width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-top:7px solid ${color};margin-top:-1px;"></div>
            </div>
          `,
        });
        marker.on('click', () => onSelectCandidate(cand.candidate_id));
        nextOverlays.push(marker);
        fitTargets.push(marker);
      });
    }

    // 8. What-If Simulated Pin
    if (whatIfResult?.candidate) {
      const wi = whatIfResult.candidate;
      const wiMarker = new AMap.Marker({
        position: [wi.lng, wi.lat],
        anchor: 'bottom-center',
        zIndex: 65,
        content: `
          <div style="display:flex;flex-direction:column;align-items:center;">
            <div style="background:#7C3AED;color:#FFFFFF;border:2px solid #FFFFFF;border-radius:10px;padding:3px 9px;font-size:11px;font-weight:700;box-shadow:0 6px 16px rgba(124,58,237,0.38);white-space:nowrap;display:flex;align-items:center;gap:5px;">
              <span>What-If 模拟点</span>
              <span style="background:rgba(255,255,255,0.22);padding:0 5px;border-radius:6px;font-family:monospace;">${wi.composite_score.toFixed(
                1
              )}</span>
            </div>
            <div style="width:0;height:0;border-left:6px solid transparent;border-right:6px solid transparent;border-top:7px solid #7C3AED;margin-top:-1px;"></div>
          </div>
        `,
      });
      nextOverlays.push(wiMarker);
    }

    if (nextOverlays.length > 0) {
      map.add(nextOverlays);
      overlaysRef.current = nextOverlays;
    }
    locaLayersRef.current = nextLocaLayers;

    if (!whatIfResult && fitTargets.length > 0) {
      map.setFitView(fitTargets, false, [80, 80, 140, 80], 14);
    } else if (!whatIfResult && run?.city_center) {
      map.setCenter(run.city_center);
    }
  }, [
    mapEngine,
    run,
    candidates,
    selectedCandidate,
    layers,
    is3D,
    whatIfResult,
    onSelectCandidate,
  ]);

  // Compute spatial bounds & projection for SVG Fallback Canvas
  const svgProjection = useMemo(() => {
    const W = 900;
    const H = 560;
    const allPoints: [number, number][] = [];

    candidates.forEach((c) => {
      allPoints.push([c.lng, c.lat]);
      c.isochrone?.coordinates?.forEach((pt) => allPoints.push(pt));
      c.cannibalization_links?.forEach((l) => allPoints.push([l.existing_lng, l.existing_lat]));
      if (c.optimal_shift) {
        allPoints.push([c.optimal_shift.lng, c.optimal_shift.lat]);
      }
    });

    if (whatIfResult?.candidate) {
      allPoints.push([whatIfResult.candidate.lng, whatIfResult.candidate.lat]);
    }

    run?.existing_brand_stores?.slice(0, 24).forEach((s) => allPoints.push([s.lng, s.lat]));

    if (allPoints.length === 0) {
      const center = run?.city_center || [120.1551, 30.2741];
      allPoints.push([center[0] - 0.04, center[1] - 0.03]);
      allPoints.push([center[0] + 0.04, center[1] + 0.03]);
    }

    let minLng = Infinity;
    let maxLng = -Infinity;
    let minLat = Infinity;
    let maxLat = -Infinity;
    for (const [lng, lat] of allPoints) {
      if (lng < minLng) minLng = lng;
      if (lng > maxLng) maxLng = lng;
      if (lat < minLat) minLat = lat;
      if (lat > maxLat) maxLat = lat;
    }

    const rawSpanLng = Math.max(maxLng - minLng, 0.015);
    const rawSpanLat = Math.max(maxLat - minLat, 0.012);
    const padLng = rawSpanLng * 0.18;
    const padLat = rawSpanLat * 0.22;
    minLng -= padLng;
    maxLng += padLng;
    minLat -= padLat;
    maxLat += padLat;

    const midLatRad = (((minLat + maxLat) / 2) * Math.PI) / 180;
    const cosLat = Math.cos(midLatRad);
    const spanX = (maxLng - minLng) * cosLat;
    const spanY = maxLat - minLat;

    const scale = Math.min((W - 80) / spanX, (H - 80) / spanY);
    const centerLng = (minLng + maxLng) / 2;
    const centerLat = (minLat + maxLat) / 2;

    const project = (lng: number, lat: number): [number, number] => {
      const x = W / 2 + (lng - centerLng) * cosLat * scale;
      const y = H / 2 - (lat - centerLat) * scale;
      return [x, y];
    };

    const unproject = (x: number, y: number): [number, number] => {
      const lng = centerLng + (x - W / 2) / (cosLat * scale);
      const lat = centerLat - (y - H / 2) / scale;
      return [lng, lat];
    };

    const pxPerKm = (scale / 111.32) * svgZoom;

    return { W, H, project, unproject, pxPerKm };
  }, [candidates, run, svgZoom, whatIfResult]);

  const handleFitBounds = () => {
    if (mapEngine === 'amap' && amapInstanceRef.current) {
      amapInstanceRef.current.setFitView(null, false, [80, 80, 140, 80], 14);
    } else {
      setSvgZoom(1);
      setSvgPan({ x: 0, y: 0 });
    }
  };

  const handleZoom = (delta: number) => {
    if (mapEngine === 'amap' && amapInstanceRef.current) {
      const cur = amapInstanceRef.current.getZoom();
      amapInstanceRef.current.setZoom(cur + delta);
    } else {
      setSvgZoom((z) => Math.max(0.6, Math.min(3.5, z + delta * 0.25)));
    }
  };

  const uniqueCompetitors = useMemo(() => {
    const map = new Map<
      string,
      { id: string; name: string; lng: number; lat: number; category: string }
    >();
    candidates.forEach((c) => {
      c.nearby_competitors.forEach((p) => {
        if (!map.has(p.id)) {
          map.set(p.id, {
            id: p.id,
            name: p.name,
            lng: p.lng,
            lat: p.lat,
            category: p.category,
          });
        }
      });
    });
    return Array.from(map.values());
  }, [candidates]);

  const layerItems: {
    key: keyof MapLayerVisibility;
    label: string;
    icon: React.ReactNode;
    dotColor: string;
  }[] = [
    { key: 'candidates', label: '候选点位', icon: <MapPin className="h-3 w-3" />, dotColor: 'bg-indigo-600' },
    { key: 'ownStores', label: '存量门店', icon: <Store className="h-3 w-3" />, dotColor: 'bg-slate-900' },
    { key: 'competitors', label: '竞品分布', icon: <Crosshair className="h-3 w-3" />, dotColor: 'bg-rose-500' },
    {
      key: 'isochrone',
      label: `${run?.isochrone_minutes || 15}分等时圈`,
      icon: <Radar className="h-3 w-3" />,
      dotColor: 'bg-teal-500',
    },
    { key: 'cannibalization', label: '蚕食连线', icon: <GitBranch className="h-3 w-3" />, dotColor: 'bg-amber-500' },
    { key: 'hexGrid', label: '六边形潜力场', icon: <Hexagon className="h-3 w-3" />, dotColor: 'bg-emerald-500' },
    { key: 'optimalShift', label: 'AI最优偏移', icon: <Navigation className="h-3 w-3" />, dotColor: 'bg-emerald-600' },
  ];

  const handleSvgClick = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!whatIfMode || dragStartRef.current.moved) return;
    const svg = e.currentTarget;
    const rect = svg.getBoundingClientRect();
    const sx = ((e.clientX - rect.left) / rect.width) * svgProjection.W;
    const sy = ((e.clientY - rect.top) / rect.height) * svgProjection.H;
    // Invert pan/zoom transform
    const gx = (sx - svgProjection.W / 2 - svgPan.x) / svgZoom + svgProjection.W / 2;
    const gy = (sy - svgProjection.H / 2 - svgPan.y) / svgZoom + svgProjection.H / 2;
    const [lng, lat] = svgProjection.unproject(gx, gy);
    onMapWhatIfClick(Number(lng.toFixed(6)), Number(lat.toFixed(6)));
  };

  return (
    <div
      className={`relative flex-1 overflow-hidden bg-[#F1F5F9] select-none ${
        whatIfMode ? 'cursor-crosshair' : ''
      }`}
    >
      {/* Amap Live Container */}
      <div
        ref={amapContainerRef}
        className={`absolute inset-0 ${mapEngine === 'amap' ? 'block' : 'hidden'}`}
      />

      {/* Interactive GIS SVG Fallback Canvas */}
      {mapEngine !== 'amap' && (
        <div
          className={`absolute inset-0 overflow-hidden ${
            whatIfMode ? 'cursor-crosshair' : dragging ? 'cursor-grabbing' : 'cursor-grab'
          }`}
          onMouseDown={(e) => {
            setDragging(true);
            dragStartRef.current = {
              x: e.clientX,
              y: e.clientY,
              panX: svgPan.x,
              panY: svgPan.y,
              moved: false,
            };
          }}
          onMouseMove={(e) => {
            if (!dragging) return;
            const dx = e.clientX - dragStartRef.current.x;
            const dy = e.clientY - dragStartRef.current.y;
            if (Math.hypot(dx, dy) > 4) {
              dragStartRef.current.moved = true;
            }
            setSvgPan({
              x: dragStartRef.current.panX + dx,
              y: dragStartRef.current.panY + dy,
            });
          }}
          onMouseUp={() => setDragging(false)}
          onMouseLeave={() => {
            setDragging(false);
            setHoveredPoi(null);
          }}
          onWheel={(e) => {
            e.preventDefault();
            const factor = e.deltaY < 0 ? 0.15 : -0.15;
            setSvgZoom((z) => Math.max(0.6, Math.min(3.5, z + factor)));
          }}
        >
          <svg
            viewBox={`0 0 ${svgProjection.W} ${svgProjection.H}`}
            className="h-full w-full"
            preserveAspectRatio="xMidYMid slice"
            onClick={handleSvgClick}
          >
            <defs>
              <pattern id="gis-grid-minor" width="30" height="30" patternUnits="userSpaceOnUse">
                <path d="M 30 0 L 0 0 0 30" fill="none" stroke="#E2E8F0" strokeWidth="0.6" />
              </pattern>
              <pattern id="gis-grid-major" width="150" height="150" patternUnits="userSpaceOnUse">
                <rect width="150" height="150" fill="url(#gis-grid-minor)" />
                <path d="M 150 0 L 0 0 0 150" fill="none" stroke="#CBD5E1" strokeWidth="0.9" />
              </pattern>
              <filter id="pin-shadow" x="-30%" y="-30%" width="160%" height="160%">
                <feDropShadow dx="0" dy="2" stdDeviation="2.5" floodColor="#0F172A" floodOpacity="0.18" />
              </filter>
            </defs>

            <rect x="0" y="0" width={svgProjection.W} height={svgProjection.H} fill="#F8FAFC" />
            <rect
              x="0"
              y="0"
              width={svgProjection.W}
              height={svgProjection.H}
              fill="url(#gis-grid-major)"
            />

            <g
              transform={`translate(${svgProjection.W / 2 + svgPan.x}, ${
                svgProjection.H / 2 + svgPan.y
              }) scale(${svgZoom}) translate(${-svgProjection.W / 2}, ${-svgProjection.H / 2})`}
            >
              {/* Isochrone Polygons */}
              {layers.isochrone &&
                candidates.map((cand) => {
                  const isSel = cand.candidate_id === selectedCandidate?.candidate_id;
                  const coords = cand.isochrone?.coordinates || [];
                  if (coords.length < 3) return null;
                  const pointsStr = coords
                    .map(([lng, lat]) => {
                      const [x, y] = svgProjection.project(lng, lat);
                      return `${x.toFixed(1)},${y.toFixed(1)}`;
                    })
                    .join(' ');
                  return (
                    <polygon
                      key={`iso-${cand.candidate_id}`}
                      points={pointsStr}
                      fill={isSel ? '#4F46E5' : '#0D9488'}
                      fillOpacity={isSel ? 0.13 : 0.05}
                      stroke={isSel ? '#4F46E5' : '#0D9488'}
                      strokeWidth={isSel ? 2 / svgZoom : 1.1 / svgZoom}
                      strokeDasharray={isSel ? undefined : `${5 / svgZoom} ${4 / svgZoom}`}
                      strokeOpacity={isSel ? 0.85 : 0.5}
                      className="cursor-pointer"
                      onClick={(e) => {
                        if (whatIfMode) return;
                        e.stopPropagation();
                        onSelectCandidate(cand.candidate_id);
                      }}
                    />
                  );
                })}

              {/* Hexagonal Micro-Grid Potential Field */}
              {layers.hexGrid &&
                selectedCandidate?.hex_grid?.map((cell) => {
                  const pts = cell.polygon
                    .map(([lng, lat]) => {
                      const [x, y] = svgProjection.project(lng, lat);
                      return `${x.toFixed(1)},${y.toFixed(1)}`;
                    })
                    .join(' ');
                  const color = hexPotentialColor(cell.net_potential, cell.is_optimal);
                  return (
                    <polygon
                      key={cell.cell_id}
                      points={pts}
                      fill={color}
                      fillOpacity={cell.is_optimal ? 0.42 : 0.22}
                      stroke={cell.is_optimal ? '#059669' : '#FFFFFF'}
                      strokeWidth={(cell.is_optimal ? 2 : 1) / svgZoom}
                    />
                  );
                })}

              {/* Cannibalization Curved Arcs */}
              {layers.cannibalization &&
                selectedCandidate &&
                selectedCandidate.cannibalization_links.map((link) => {
                  const [x1, y1] = svgProjection.project(
                    selectedCandidate.lng,
                    selectedCandidate.lat
                  );
                  const [x2, y2] = svgProjection.project(link.existing_lng, link.existing_lat);
                  const mx = (x1 + x2) / 2;
                  const my = (y1 + y2) / 2;
                  const dx = x2 - x1;
                  const dy = y2 - y1;
                  const dist = Math.hypot(dx, dy) || 1;
                  const curveOffset = Math.min(34, dist * 0.22);
                  const cx = mx - (dy / dist) * curveOffset;
                  const cy = my + (dx / dist) * curveOffset;
                  const labelX = 0.25 * x1 + 0.5 * cx + 0.25 * x2;
                  const labelY = 0.25 * y1 + 0.5 * cy + 0.25 * y2;
                  const color = SEVERITY_COLOR[link.severity] || '#D97706';

                  return (
                    <g key={`cannib-${selectedCandidate.candidate_id}-${link.existing_store_id}`}>
                      <path
                        d={`M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}`}
                        fill="none"
                        stroke={color}
                        strokeWidth={(link.severity === 'high' ? 2.6 : 1.9) / svgZoom}
                        strokeDasharray={`${6 / svgZoom} ${4 / svgZoom}`}
                        strokeOpacity={0.9}
                      />
                      <g transform={`translate(${labelX}, ${labelY}) scale(${1 / svgZoom})`}>
                        <rect
                          x="-24"
                          y="-9"
                          width="48"
                          height="18"
                          rx="9"
                          fill={color}
                          stroke="#FFFFFF"
                          strokeWidth="1.5"
                        />
                        <text
                          textAnchor="middle"
                          dominantBaseline="central"
                          fill="#FFFFFF"
                          fontSize="9.5"
                          fontWeight="700"
                          fontFamily="JetBrains Mono, monospace"
                        >
                          -{link.diversion_rate.toFixed(1)}%
                        </text>
                      </g>
                    </g>
                  );
                })}

              {/* Optimal Shift Arrow & Marker */}
              {layers.optimalShift &&
                selectedCandidate?.optimal_shift &&
                selectedCandidate.optimal_shift.shift_distance_m > 0 && (() => {
                  const [x1, y1] = svgProjection.project(
                    selectedCandidate.lng,
                    selectedCandidate.lat
                  );
                  const [x2, y2] = svgProjection.project(
                    selectedCandidate.optimal_shift.lng,
                    selectedCandidate.optimal_shift.lat
                  );
                  return (
                    <g>
                      <line
                        x1={x1}
                        y1={y1}
                        x2={x2}
                        y2={y2}
                        stroke="#059669"
                        strokeWidth={2.4 / svgZoom}
                        strokeDasharray={`${6 / svgZoom} ${4 / svgZoom}`}
                      />
                      <g transform={`translate(${x2}, ${y2}) scale(${1 / svgZoom})`}>
                        <circle r="11" fill="#059669" fillOpacity="0.2" stroke="#059669" strokeWidth="1.5" />
                        <circle r="5" fill="#059669" stroke="#FFFFFF" strokeWidth="2" />
                      </g>
                    </g>
                  );
                })()}

              {/* Competitors */}
              {layers.competitors &&
                uniqueCompetitors.map((poi) => {
                  const [x, y] = svgProjection.project(poi.lng, poi.lat);
                  return (
                    <circle
                      key={`comp-${poi.id}`}
                      cx={x}
                      cy={y}
                      r={4 / svgZoom}
                      fill="#F43F5E"
                      fillOpacity={0.75}
                      stroke="#FFFFFF"
                      strokeWidth={1.2 / svgZoom}
                      onMouseEnter={() =>
                        setHoveredPoi({ title: poi.name, subtitle: `竞品 · ${poi.category}` })
                      }
                      onMouseLeave={() => setHoveredPoi(null)}
                    />
                  );
                })}

              {/* Own Stores */}
              {layers.ownStores &&
                (run?.existing_brand_stores || []).map((store) => {
                  const [x, y] = svgProjection.project(store.lng, store.lat);
                  const isAffected = selectedCandidate?.cannibalization_links.some(
                    (l) => l.existing_store_id === store.id
                  );
                  return (
                    <g
                      key={`own-${store.id}`}
                      transform={`translate(${x}, ${y}) scale(${1 / svgZoom})`}
                      onMouseEnter={() =>
                        setHoveredPoi({
                          title: store.name,
                          subtitle: `${run?.brand || ''}既有存量门店`,
                        })
                      }
                      onMouseLeave={() => setHoveredPoi(null)}
                    >
                      {isAffected && (
                        <circle r="11" fill="#F59E0B" fillOpacity="0.22" stroke="#D97706" strokeWidth="1" />
                      )}
                      <circle r="6.5" fill="#0F172A" stroke="#FFFFFF" strokeWidth="2" />
                      <circle r="2.3" fill="#38BDF8" />
                    </g>
                  );
                })}

              {/* Candidate Pins */}
              {layers.candidates &&
                candidates.map((cand) => {
                  const [x, y] = svgProjection.project(cand.lng, cand.lat);
                  const isSel = cand.candidate_id === selectedCandidate?.candidate_id;
                  const color = RANK_COLOR[(cand.rank - 1) % RANK_COLOR.length];
                  const labelText = `#${cand.rank} ${cand.name}`;
                  const pillW = Math.max(94, labelText.length * 10 + 46);
                  return (
                    <g
                      key={`cand-${cand.candidate_id}`}
                      transform={`translate(${x}, ${y}) scale(${(isSel ? 1.08 : 0.96) / svgZoom})`}
                      className="cursor-pointer"
                      filter="url(#pin-shadow)"
                      onClick={(e) => {
                        if (whatIfMode) return;
                        e.stopPropagation();
                        onSelectCandidate(cand.candidate_id);
                      }}
                    >
                      {isSel && (
                        <circle r="18" fill={color} fillOpacity="0.18" stroke={color} strokeWidth="1.2" />
                      )}
                      <circle r="6" fill={color} stroke="#FFFFFF" strokeWidth="2.5" />
                      <g transform={`translate(${-pillW / 2}, -36)`}>
                        <rect
                          width={pillW}
                          height="24"
                          rx="8"
                          fill={isSel ? '#0F172A' : '#FFFFFF'}
                          stroke={color}
                          strokeWidth="1.8"
                        />
                        <rect x="4" y="4" width="22" height="16" rx="6" fill={color} />
                        <text
                          x="15"
                          y="12"
                          textAnchor="middle"
                          dominantBaseline="central"
                          fill="#FFFFFF"
                          fontSize="9.5"
                          fontWeight="700"
                        >
                          #{cand.rank}
                        </text>
                        <text
                          x="31"
                          y="12"
                          dominantBaseline="central"
                          fill={isSel ? '#FFFFFF' : '#0F172A'}
                          fontSize="10.5"
                          fontWeight="700"
                        >
                          {cand.name.length > 9 ? `${cand.name.slice(0, 9)}…` : cand.name}
                        </text>
                        <text
                          x={pillW - 7}
                          y="12"
                          textAnchor="end"
                          dominantBaseline="central"
                          fill={isSel ? '#34D399' : color}
                          fontSize="10"
                          fontWeight="700"
                          fontFamily="JetBrains Mono, monospace"
                        >
                          {cand.composite_score.toFixed(1)}
                        </text>
                      </g>
                    </g>
                  );
                })}

              {/* What-If Simulated Pin */}
              {whatIfResult?.candidate && (() => {
                const [x, y] = svgProjection.project(
                  whatIfResult.candidate.lng,
                  whatIfResult.candidate.lat
                );
                return (
                  <g transform={`translate(${x}, ${y}) scale(${1 / svgZoom})`} filter="url(#pin-shadow)">
                    <circle r="15" fill="#7C3AED" fillOpacity="0.22" stroke="#7C3AED" strokeWidth="1.5" />
                    <circle r="6" fill="#7C3AED" stroke="#FFFFFF" strokeWidth="2.5" />
                  </g>
                );
              })()}
            </g>
          </svg>

          {/* Scale Bar */}
          <div className="pointer-events-none absolute bottom-3 right-3 flex items-center gap-3 rounded-lg border border-slate-200/80 bg-white/90 px-2.5 py-1 text-[10px] font-mono text-slate-500 backdrop-blur-xs">
            <div className="flex items-center gap-1.5">
              <div
                className="h-1.5 border-x border-b border-slate-500"
                style={{ width: `${Math.max(28, Math.min(90, svgProjection.pxPerKm))}px` }}
              />
              <span>~1 km</span>
            </div>
            <span className="text-slate-300">|</span>
            <span>
              GCJ-02 · {run?.city || '中国'}
            </span>
          </div>

          {hoveredPoi && (
            <div className="pointer-events-none absolute top-14 left-3 z-20 rounded-lg border border-slate-200 bg-white/95 px-2.5 py-1.5 shadow-md">
              <div className="text-xs font-semibold text-slate-800">{hoveredPoi.title}</div>
              <div className="text-[10px] text-slate-500">{hoveredPoi.subtitle}</div>
            </div>
          )}
        </div>
      )}

      {/* Top-Left Multi-Layer Toggle Pills */}
      <div className="absolute top-3 left-3 z-20 flex flex-wrap items-center gap-1.5 max-w-[68%]">
        <div className="inline-flex items-center gap-1 rounded-lg border border-slate-200/90 bg-white/95 px-2 py-1 text-[11px] font-semibold text-slate-600 shadow-panel backdrop-blur-xs">
          <Layers className="h-3.5 w-3.5 text-indigo-600" />
          <span className="hidden sm:inline">图层</span>
        </div>
        {layerItems.map((item) => {
          const active = layers[item.key];
          return (
            <button
              key={item.key}
              type="button"
              onClick={() => onToggleLayer(item.key)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium shadow-2xs transition-all backdrop-blur-xs ${
                active
                  ? 'border-slate-300 bg-white/95 text-slate-900'
                  : 'border-slate-200/70 bg-white/60 text-slate-400 hover:bg-white/80'
              }`}
            >
              <span className={`h-2 w-2 rounded-full ${active ? item.dotColor : 'bg-slate-300'}`} />
              {item.label}
            </button>
          );
        })}
      </div>

      {/* Top-Right Controls: 2D/3D Toggle + What-If Mode + Map Engine Badge + Zoom */}
      <div className="absolute top-3 right-3 z-20 flex flex-col items-end gap-2">
        <div className="flex items-center gap-1.5">
          {/* Map-Click Counterfactual What-If Toggle */}
          <button
            type="button"
            onClick={onToggleWhatIfMode}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold shadow-panel transition-all backdrop-blur-xs ${
              whatIfMode
                ? 'border-violet-500 bg-violet-600 text-white shadow-md'
                : 'border-slate-200/90 bg-white/95 text-slate-700 hover:bg-violet-50 hover:border-violet-300 hover:text-violet-700'
            }`}
            title="开启后点击地图任意位置进行反事实模拟选址"
          >
            <MousePointerClick className="h-3.5 w-3.5" />
            <span>{whatIfMode ? '退出选点模拟' : '地图选点模拟 (What-If)'}</span>
          </button>

          {/* 2D / 3D Toggle Pill */}
          {mapEngine === 'amap' && (
            <button
              type="button"
              onClick={() => setIs3D((v) => !v)}
              className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-semibold shadow-panel transition-colors backdrop-blur-xs ${
                is3D
                  ? 'border-indigo-300 bg-indigo-50/95 text-indigo-700'
                  : 'border-slate-200/90 bg-white/95 text-slate-600 hover:bg-slate-50'
              }`}
              title="切换高德 2D / 3D 建筑与 Loca 立体视角"
            >
              <Box className="h-3.5 w-3.5" />
              {is3D ? '3D 视角' : '2D 视角'}
            </button>
          )}
        </div>

        {/* Engine Pill */}
        <div className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200/90 bg-white/95 px-2.5 py-1 text-[10px] font-medium text-slate-600 shadow-panel backdrop-blur-xs">
          <span
            className={`h-2 w-2 rounded-full ${
              mapEngine === 'amap' ? 'bg-emerald-500' : 'bg-indigo-500'
            }`}
          />
          {mapEngine === 'amap'
            ? locaActive
              ? '高德 JS API 2.0 · Loca 3D'
              : '高德地图 JS API 2.0'
            : mapEngine === 'loading'
              ? '加载高德 3D 底图...'
              : 'GIS 矢量空间画布'}
        </div>

        {/* Zoom Controls */}
        <div className="flex flex-col rounded-lg border border-slate-200/90 bg-white/95 shadow-panel overflow-hidden">
          <button
            type="button"
            onClick={() => handleZoom(1)}
            title="放大"
            className="p-1.5 text-slate-600 hover:bg-slate-100 border-b border-slate-100"
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => handleZoom(-1)}
            title="缩小"
            className="p-1.5 text-slate-600 hover:bg-slate-100 border-b border-slate-100"
          >
            <Minus className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={handleFitBounds}
            title="适配全图视野"
            className="p-1.5 text-slate-600 hover:bg-slate-100"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* What-If Active Prompt Banner */}
      {whatIfMode && (
        <div className="absolute top-14 left-1/2 -translate-x-1/2 z-30 inline-flex items-center gap-2 rounded-full border border-violet-300 bg-violet-600/95 px-4 py-1.5 text-xs font-semibold text-white shadow-floating backdrop-blur-xs">
          {whatIfLoading ? (
            <>
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              正在调用高德逆地理编码与 Huff 模型测算此点位...
            </>
          ) : (
            <>
              <Sparkles className="h-3.5 w-3.5" />
              What-If 反事实模式已开启：点击地图任意位置立即模拟新店落位与蚕食对比
            </>
          )}
        </div>
      )}

      {/* Streaming Progress Banner */}
      {isAnalyzing && streamStep && !whatIfMode && (
        <div className="absolute top-14 left-1/2 -translate-x-1/2 z-30 w-[340px] max-w-[90%] rounded-xl border border-indigo-200 bg-white/95 px-3.5 py-2.5 shadow-floating backdrop-blur-xs">
          <div className="flex items-center justify-between gap-2 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-indigo-700">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              [{streamStep.stage}/{streamStep.total_stages}] {streamStep.title}
            </span>
            <span className="font-mono text-[11px] font-bold text-indigo-600">
              {streamStep.progress}%
            </span>
          </div>
          <p className="mt-0.5 text-[11px] text-slate-500 truncate">{streamStep.detail}</p>
          <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-indigo-100">
            <div
              className="h-full rounded-full bg-indigo-600 transition-all duration-300"
              style={{ width: `${Math.min(100, Math.max(5, streamStep.progress))}%` }}
            />
          </div>
        </div>
      )}

      {/* Floating What-If Comparison Card (Bottom-Right above scale bar) */}
      {whatIfResult && (
        <div className="absolute bottom-10 right-3 z-30 w-[320px] max-w-[calc(100%-24px)] rounded-xl border border-violet-300 bg-white/95 p-3 shadow-floating backdrop-blur-sm">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="rounded-md bg-violet-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                  What-If 模拟点
                </span>
                <span className="font-mono text-[10px] text-slate-400">
                  {whatIfResult.latency_ms}ms
                </span>
              </div>
              <p className="mt-1 text-xs font-bold text-slate-900 truncate">
                {whatIfResult.resolved_address || whatIfResult.candidate.name}
              </p>
            </div>
            <button
              type="button"
              onClick={onClearWhatIf}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              title="清除模拟点"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="mt-2 grid grid-cols-3 gap-1.5">
            <div className="rounded-lg bg-violet-50/70 px-2 py-1.5 border border-violet-100">
              <div className="text-[10px] text-violet-700">综合分</div>
              <div className="font-mono text-sm font-bold text-violet-800">
                {whatIfResult.candidate.composite_score.toFixed(1)}
              </div>
              {whatIfResult.delta_vs_top1 && (
                <div
                  className={`font-mono text-[9px] font-semibold ${
                    whatIfResult.delta_vs_top1.composite_score_delta >= 0
                      ? 'text-emerald-600'
                      : 'text-rose-600'
                  }`}
                >
                  {whatIfResult.delta_vs_top1.composite_score_delta >= 0 ? '+' : ''}
                  {whatIfResult.delta_vs_top1.composite_score_delta.toFixed(1)} vs #1
                </div>
              )}
            </div>
            <div className="rounded-lg bg-emerald-50/70 px-2 py-1.5 border border-emerald-100">
              <div className="text-[10px] text-emerald-700">净增量</div>
              <div className="font-mono text-sm font-bold text-emerald-700">
                {whatIfResult.candidate.net_incremental_score.toFixed(1)}
              </div>
              {whatIfResult.delta_vs_top1 && (
                <div
                  className={`font-mono text-[9px] font-semibold ${
                    whatIfResult.delta_vs_top1.net_incremental_delta >= 0
                      ? 'text-emerald-600'
                      : 'text-rose-600'
                  }`}
                >
                  {whatIfResult.delta_vs_top1.net_incremental_delta >= 0 ? '+' : ''}
                  {whatIfResult.delta_vs_top1.net_incremental_delta.toFixed(1)} vs #1
                </div>
              )}
            </div>
            <div className="rounded-lg bg-slate-50 px-2 py-1.5 border border-slate-200/80">
              <div className="text-[10px] text-slate-600">蚕食率</div>
              <div className="font-mono text-sm font-bold text-slate-800">
                {whatIfResult.candidate.cannibalization_rate.toFixed(1)}%
              </div>
              {whatIfResult.delta_vs_top1 && (
                <div
                  className={`font-mono text-[9px] font-semibold ${
                    whatIfResult.delta_vs_top1.cannibalization_rate_delta <= 0
                      ? 'text-emerald-600'
                      : 'text-rose-600'
                  }`}
                >
                  {whatIfResult.delta_vs_top1.cannibalization_rate_delta >= 0 ? '+' : ''}
                  {whatIfResult.delta_vs_top1.cannibalization_rate_delta.toFixed(1)}%
                </div>
              )}
            </div>
          </div>

          {whatIfResult.delta_vs_top1?.summary && (
            <p className="mt-2 text-[11px] text-slate-600 leading-relaxed border-t border-slate-100 pt-1.5">
              {whatIfResult.delta_vs_top1.summary}
            </p>
          )}
        </div>
      )}

      {/* Selected Candidate Compact KPI Popover */}
      {selectedCandidate && !popoverDismissed && (
        <div className="absolute bottom-3 left-3 z-20 w-[310px] max-w-[calc(100%-24px)] rounded-xl border border-slate-200/90 bg-white/95 p-3 shadow-floating backdrop-blur-sm">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="inline-flex items-center rounded-md bg-indigo-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                  #{selectedCandidate.rank}
                </span>
                <h4 className="text-xs font-bold text-slate-900 truncate">
                  {selectedCandidate.name}
                </h4>
              </div>
              <p className="mt-0.5 text-[10px] text-slate-500 truncate">
                {selectedCandidate.address}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setPopoverDismissed(true)}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="mt-2.5 grid grid-cols-3 gap-1.5">
            <div className="rounded-lg bg-slate-50 px-2 py-1.5 border border-slate-100">
              <div className="text-[10px] text-slate-500">综合评分</div>
              <div className="font-mono text-sm font-bold text-indigo-600">
                {selectedCandidate.composite_score.toFixed(1)}
              </div>
            </div>
            <div className="rounded-lg bg-emerald-50/70 px-2 py-1.5 border border-emerald-100">
              <div className="text-[10px] text-emerald-700 flex items-center gap-0.5">
                <TrendingUp className="h-2.5 w-2.5" />
                净增量分
              </div>
              <div className="font-mono text-sm font-bold text-emerald-700">
                {selectedCandidate.net_incremental_score.toFixed(1)}
              </div>
            </div>
            <div
              className={`rounded-lg px-2 py-1.5 border ${
                selectedCandidate.cannibalization_risk === 'high'
                  ? 'bg-rose-50/70 border-rose-100'
                  : selectedCandidate.cannibalization_risk === 'medium'
                    ? 'bg-amber-50/70 border-amber-100'
                    : 'bg-emerald-50/50 border-emerald-100'
              }`}
            >
              <div className="text-[10px] text-slate-600 flex items-center gap-0.5">
                <AlertTriangle className="h-2.5 w-2.5" />
                蚕食率
              </div>
              <div
                className={`font-mono text-sm font-bold ${
                  selectedCandidate.cannibalization_risk === 'high'
                    ? 'text-rose-600'
                    : selectedCandidate.cannibalization_risk === 'medium'
                      ? 'text-amber-600'
                      : 'text-emerald-700'
                }`}
              >
                {selectedCandidate.cannibalization_rate.toFixed(1)}%
              </div>
            </div>
          </div>

          <div className="mt-2 flex items-center justify-between text-[10px] text-slate-500 border-t border-slate-100 pt-2">
            <span className="inline-flex items-center gap-1">
              <Train className="h-3 w-3 text-teal-600" />
              800m交通 {selectedCandidate.metrics.transit_stations_800m}
            </span>
            <span>1km竞品 {selectedCandidate.metrics.competitors_1000m}</span>
            <span>
              等时圈 {selectedCandidate.isochrone?.area_sqkm?.toFixed(2) ?? '-'} km²
            </span>
          </div>
        </div>
      )}
    </div>
  );
};
