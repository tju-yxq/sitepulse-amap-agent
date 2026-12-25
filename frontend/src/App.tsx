import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, X } from 'lucide-react';
import { TopCommandBar } from './components/TopCommandBar';
import { SpatialMapCanvas } from './components/SpatialMapCanvas';
import { ToolTraceDrawer } from './components/ToolTraceDrawer';
import { DecisionPanel, type DecisionTab } from './components/DecisionPanel';
import { McpToolsModal } from './components/McpToolsModal';
import {
  analyzeSync,
  computeLocalRescore,
  DEFAULT_WEIGHTS,
  FALLBACK_PUBLIC_CONFIG,
  fetchMcpTools,
  fetchPublicConfig,
  fetchRunById,
  fetchRuns,
  rescoreCandidates,
  runWhatIfSimulation,
  streamAnalyze,
} from './services/api';
import type {
  AnalysisRunResponse,
  CandidateEvaluation,
  CandidateInput,
  DebateTurn,
  MapLayerVisibility,
  McpToolsResponse,
  PresetScenario,
  PublicConfig,
  ReActStep,
  RunListItem,
  SseStepEvent,
  ToolCallRecord,
  Weights,
  WhatIfResponse,
} from './types/api';

export function App() {
  const [config, setConfig] = useState<PublicConfig>(FALLBACK_PUBLIC_CONFIG);

  // Scenario inputs
  const [city, setCity] = useState('杭州');
  const [brand, setBrand] = useState('瑞幸咖啡');
  const [category, setCategory] = useState('咖啡茶饮');
  const [transportMode, setTransportMode] = useState<'walking' | 'driving'>('walking');
  const [isochroneMinutes, setIsochroneMinutes] = useState(15);
  const [candidatesInput, setCandidatesInput] = useState<CandidateInput[]>(
    FALLBACK_PUBLIC_CONFIG.presets[0].candidates
  );
  const [activePresetId, setActivePresetId] = useState<string | null>(
    FALLBACK_PUBLIC_CONFIG.presets[0].id
  );
  const [weights, setWeights] = useState<Weights>(DEFAULT_WEIGHTS);

  // Analysis state
  const [run, setRun] = useState<AnalysisRunResponse | null>(null);
  const [candidates, setCandidates] = useState<CandidateEvaluation[]>([]);
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [toolTrace, setToolTrace] = useState<ToolCallRecord[]>([]);
  const [reactSteps, setReactSteps] = useState<ReActStep[]>([]);
  const [debateTurns, setDebateTurns] = useState<DebateTurn[]>([]);
  const [streamingMarkdown, setStreamingMarkdown] = useState('');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [streamStep, setStreamStep] = useState<SseStepEvent | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // v2.0 What-If & Camera Fly-To state
  const [whatIfMode, setWhatIfMode] = useState(false);
  const [whatIfLoading, setWhatIfLoading] = useState(false);
  const [whatIfResult, setWhatIfResult] = useState<WhatIfResponse | null>(null);
  const [flyToTarget, setFlyToTarget] = useState<{ lng: number; lat: number; ts: number } | null>(
    null
  );

  // UI state
  const [activeTab, setActiveTab] = useState<DecisionTab>('ranking');
  const [traceDrawerOpen, setTraceDrawerOpen] = useState(true);
  const [layers, setLayers] = useState<MapLayerVisibility>({
    candidates: true,
    ownStores: true,
    competitors: true,
    isochrone: true,
    cannibalization: true,
    hexGrid: true,
    optimalShift: true,
  });
  const [rescoreMeta, setRescoreMeta] = useState<{
    latencyMs: number;
    externalApiCalls: number;
  } | null>(null);

  // History & MCP modal
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [mcpModalOpen, setMcpModalOpen] = useState(false);
  const [mcpToolsData, setMcpToolsData] = useState<McpToolsResponse | null>(null);
  const [mcpToolsLoading, setMcpToolsLoading] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const rescoreTimerRef = useRef<number | null>(null);
  const initializedRef = useRef(false);

  const refreshRunsList = useCallback(async () => {
    try {
      const list = await fetchRuns(20, 0);
      setRuns(list.items || []);
      return list.items || [];
    } catch {
      return [];
    }
  }, []);

  const applyCompletedRun = useCallback((result: AnalysisRunResponse) => {
    setRun(result);
    setCandidates(result.candidates || []);
    setToolTrace(result.tool_trace || []);
    setReactSteps(result.react_trace || []);
    setDebateTurns(result.debate || []);
    setStreamingMarkdown(result.report?.markdown || '');
    setWeights(result.weights || DEFAULT_WEIGHTS);
    setWhatIfResult(null);
    if (result.candidates && result.candidates.length > 0) {
      setSelectedCandidateId(result.candidates[0].candidate_id);
    }
    setRescoreMeta(null);
  }, []);

  const runAnalysis = useCallback(
    async (override?: {
      city: string;
      brand: string;
      category: string;
      transport_mode: 'walking' | 'driving';
      isochrone_minutes: number;
      candidates: CandidateInput[];
      weights?: Weights;
    }) => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
      const controller = new AbortController();
      abortRef.current = controller;

      const reqPayload = {
        city: (override?.city ?? city).trim(),
        brand: (override?.brand ?? brand).trim(),
        category: override?.category ?? category,
        transport_mode: override?.transport_mode ?? transportMode,
        isochrone_minutes: override?.isochrone_minutes ?? isochroneMinutes,
        candidates: override?.candidates ?? candidatesInput,
        weights: override?.weights ?? weights,
      };

      if (!reqPayload.city || !reqPayload.brand) {
        setErrorMsg('请填写目标城市和品牌名称后再开始推演。');
        return;
      }

      setErrorMsg(null);
      setIsAnalyzing(true);
      setWhatIfMode(false);
      setWhatIfResult(null);
      setStreamStep({
        step_id: 'init',
        stage: 1,
        total_stages: 6,
        title: '初始化高德 MCP 空间推演引擎',
        detail: `正在连接 ${reqPayload.city} · ${reqPayload.brand} 空间数据通道...`,
        progress: 8,
      });
      setToolTrace([]);
      setReactSteps([]);
      setDebateTurns([]);
      setCandidates([]);
      setStreamingMarkdown('');
      setRescoreMeta(null);
      setTraceDrawerOpen(true);

      let receivedComplete = false;

      try {
        await streamAnalyze(
          reqPayload,
          {
            onStep: (step) => setStreamStep(step),
            onReactStep: (rstep) => {
              setReactSteps((prev) => [...prev, rstep]);
            },
            onToolCall: (record) => {
              setToolTrace((prev) => [...prev, record]);
            },
            onCandidateScored: (cand) => {
              setCandidates((prev) => {
                const exists = prev.some((c) => c.candidate_id === cand.candidate_id);
                const next = exists
                  ? prev.map((c) => (c.candidate_id === cand.candidate_id ? cand : c))
                  : [...prev, cand];
                next.sort((a, b) => a.rank - b.rank);
                return next;
              });
              setSelectedCandidateId((prev) => prev || cand.candidate_id);
            },
            onDebateTurn: (turn) => {
              setDebateTurns((prev) => {
                const exists = prev.some((t) => t.role === turn.role);
                return exists
                  ? prev.map((t) => (t.role === turn.role ? turn : t))
                  : [...prev, turn];
              });
            },
            onReportChunk: (ev) => {
              setStreamingMarkdown((prev) => prev + ev.chunk);
            },
            onComplete: (result) => {
              receivedComplete = true;
              applyCompletedRun(result);
              refreshRunsList();
            },
            onError: (err) => {
              setErrorMsg(err.message || err.detail || '空间推演发生异常');
            },
          },
          controller.signal
        );

        if (!receivedComplete && !controller.signal.aborted) {
          const fallbackRes = await analyzeSync(reqPayload);
          applyCompletedRun(fallbackRes);
          refreshRunsList();
        }
      } catch (err: unknown) {
        if (controller.signal.aborted) return;
        try {
          const fallbackRes = await analyzeSync(reqPayload);
          applyCompletedRun(fallbackRes);
          refreshRunsList();
        } catch (syncErr: unknown) {
          const message =
            syncErr instanceof Error
              ? syncErr.message
              : err instanceof Error
                ? err.message
                : '空间推演请求失败，请检查后端服务状态';
          setErrorMsg(message);
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsAnalyzing(false);
          setStreamStep(null);
        }
      }
    },
    [
      applyCompletedRun,
      brand,
      candidatesInput,
      category,
      city,
      isochroneMinutes,
      refreshRunsList,
      transportMode,
      weights,
    ]
  );

  // Initial load
  useEffect(() => {
    if (initializedRef.current) return;
    initializedRef.current = true;

    let cancelled = false;
    (async () => {
      const [pubConfig, historyItems] = await Promise.all([
        fetchPublicConfig(),
        refreshRunsList(),
      ]);
      if (cancelled) return;

      setConfig(pubConfig);
      if (pubConfig.default_weights) {
        setWeights(pubConfig.default_weights);
      }

      if (historyItems.length > 0) {
        try {
          const latest = await fetchRunById(historyItems[0].run_id);
          if (!cancelled) {
            setCity(latest.city);
            setBrand(latest.brand);
            setCategory(latest.category);
            setTransportMode(latest.transport_mode);
            setIsochroneMinutes(latest.isochrone_minutes);
            setCandidatesInput(
              latest.candidates.map((c) => ({ name: c.name, address: c.address }))
            );
            setActivePresetId(null);
            applyCompletedRun(latest);
            return;
          }
        } catch {
          // fall through to preset
        }
      }

      const firstPreset = pubConfig.presets?.[0];
      if (firstPreset && !cancelled) {
        setCity(firstPreset.city);
        setBrand(firstPreset.brand);
        setCategory(firstPreset.category);
        setTransportMode(firstPreset.transport_mode);
        setIsochroneMinutes(firstPreset.isochrone_minutes);
        setCandidatesInput(firstPreset.candidates);
        setActivePresetId(firstPreset.id);
        runAnalysis({
          city: firstPreset.city,
          brand: firstPreset.brand,
          category: firstPreset.category,
          transport_mode: firstPreset.transport_mode,
          isochrone_minutes: firstPreset.isochrone_minutes,
          candidates: firstPreset.candidates,
          weights: pubConfig.default_weights || DEFAULT_WEIGHTS,
        });
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [applyCompletedRun, refreshRunsList, runAnalysis]);

  const handleSelectPreset = (preset: PresetScenario) => {
    setActivePresetId(preset.id);
    setCity(preset.city);
    setBrand(preset.brand);
    setCategory(preset.category);
    setTransportMode(preset.transport_mode);
    setIsochroneMinutes(preset.isochrone_minutes);
    setCandidatesInput(preset.candidates);
    runAnalysis({
      city: preset.city,
      brand: preset.brand,
      category: preset.category,
      transport_mode: preset.transport_mode,
      isochrone_minutes: preset.isochrone_minutes,
      candidates: preset.candidates,
    });
  };

  const handleSelectRun = async (runId: string) => {
    setErrorMsg(null);
    try {
      const loaded = await fetchRunById(runId);
      setCity(loaded.city);
      setBrand(loaded.brand);
      setCategory(loaded.category);
      setTransportMode(loaded.transport_mode);
      setIsochroneMinutes(loaded.isochrone_minutes);
      setCandidatesInput(
        loaded.candidates.map((c) => ({ name: c.name, address: c.address }))
      );
      setActivePresetId(null);
      applyCompletedRun(loaded);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '加载历史推演失败');
    }
  };

  const handleCancelAnalyze = () => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    setIsAnalyzing(false);
    setStreamStep(null);
  };

  const syncServerRescore = useCallback(
    (nextWeights: Weights, currentCandidates: CandidateEvaluation[], currentRunId?: string) => {
      if (rescoreTimerRef.current) {
        window.clearTimeout(rescoreTimerRef.current);
      }
      rescoreTimerRef.current = window.setTimeout(async () => {
        try {
          const res = await rescoreCandidates({
            run_id: currentRunId,
            weights: nextWeights,
            candidates: currentCandidates,
          });
          setCandidates(res.candidates);
          setRescoreMeta({
            latencyMs: res.latency_ms,
            externalApiCalls: res.external_api_calls,
          });
        } catch {
          // optimistic local rescore already applied
        }
      }, 120);
    },
    []
  );

  const handleWeightChange = (key: keyof Weights, value: number) => {
    const nextWeights = { ...weights, [key]: value };
    setWeights(nextWeights);

    if (candidates.length > 0) {
      const localRanked = computeLocalRescore(candidates, nextWeights);
      setCandidates(localRanked);
      syncServerRescore(nextWeights, candidates, run?.run_id);
    }
  };

  const handleResetWeights = () => {
    const def = config.default_weights || DEFAULT_WEIGHTS;
    setWeights(def);
    if (candidates.length > 0) {
      const localRanked = computeLocalRescore(candidates, def);
      setCandidates(localRanked);
      syncServerRescore(def, candidates, run?.run_id);
    }
  };

  const handleToggleLayer = (key: keyof MapLayerVisibility) => {
    setLayers((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const handleMapWhatIfClick = useCallback(
    async (lng: number, lat: number) => {
      if (whatIfLoading) return;
      setWhatIfLoading(true);
      setErrorMsg(null);
      try {
        const res = await runWhatIfSimulation({
          run_id: run?.run_id,
          city: run?.city || city,
          brand: run?.brand || brand,
          category: run?.category || category,
          lng,
          lat,
          weights,
          transport_mode: transportMode,
          isochrone_minutes: isochroneMinutes,
        });
        setWhatIfResult(res);
        if (res.tool_trace && res.tool_trace.length > 0) {
          setToolTrace((prev) => [...prev, ...res.tool_trace]);
        }
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : 'What-If 反事实模拟失败');
      } finally {
        setWhatIfLoading(false);
      }
    },
    [
      whatIfLoading,
      run?.run_id,
      run?.city,
      run?.brand,
      run?.category,
      city,
      brand,
      category,
      weights,
      transportMode,
      isochroneMinutes,
    ]
  );

  const handleFlyToShift = (candidateId: string, lng: number, lat: number) => {
    setSelectedCandidateId(candidateId);
    setLayers((prev) => ({ ...prev, optimalShift: true, hexGrid: true }));
    setFlyToTarget({ lng, lat, ts: Date.now() });
  };

  const handleOpenMcpModal = async () => {
    setMcpModalOpen(true);
    if (!mcpToolsData) {
      setMcpToolsLoading(true);
      try {
        const res = await fetchMcpTools();
        setMcpToolsData(res);
      } catch {
        setMcpToolsData(null);
      } finally {
        setMcpToolsLoading(false);
      }
    }
  };

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[#F8FAFC] text-[#0F172A]">
      {/* Top Command Bar */}
      <TopCommandBar
        config={config}
        city={city}
        brand={brand}
        category={category}
        transportMode={transportMode}
        isochroneMinutes={isochroneMinutes}
        candidates={candidatesInput}
        activePresetId={activePresetId}
        isAnalyzing={isAnalyzing}
        runs={runs}
        activeRunId={run?.run_id ?? null}
        dataMode={run?.data_mode ?? config.data_mode}
        onCityChange={(v) => {
          setCity(v);
          setActivePresetId(null);
        }}
        onBrandChange={(v) => {
          setBrand(v);
          setActivePresetId(null);
        }}
        onCategoryChange={(v) => {
          setCategory(v);
          setActivePresetId(null);
        }}
        onTransportModeChange={setTransportMode}
        onIsochroneMinutesChange={setIsochroneMinutes}
        onCandidatesChange={(v) => {
          setCandidatesInput(v);
          setActivePresetId(null);
        }}
        onSelectPreset={handleSelectPreset}
        onStartAnalyze={() => runAnalysis()}
        onCancelAnalyze={handleCancelAnalyze}
        onSelectRun={handleSelectRun}
        onOpenMcpModal={handleOpenMcpModal}
      />

      {/* Error Banner */}
      {errorMsg && (
        <div className="flex items-center justify-between gap-2 border-b border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-800 flex-shrink-0">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-rose-600 flex-shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="rounded p-0.5 text-rose-500 hover:bg-rose-100"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Main Split Workspace */}
      <main className="flex flex-1 flex-col lg:flex-row min-h-0 overflow-hidden">
        {/* Left/Center 60%: 3D Spatial Map Canvas + ReAct/MCP Trace Drawer */}
        <section className="flex flex-col flex-1 lg:w-[60%] min-h-[340px] min-w-0 overflow-hidden">
          <SpatialMapCanvas
            amapJsKey={config.amap_js_key}
            amapSecurityProxy={config.amap_security_proxy}
            run={run}
            candidates={candidates}
            selectedCandidateId={selectedCandidateId}
            layers={layers}
            isAnalyzing={isAnalyzing}
            streamStep={streamStep}
            whatIfMode={whatIfMode}
            whatIfLoading={whatIfLoading}
            whatIfResult={whatIfResult}
            flyToTarget={flyToTarget}
            onToggleLayer={handleToggleLayer}
            onSelectCandidate={setSelectedCandidateId}
            onToggleWhatIfMode={() => setWhatIfMode((v) => !v)}
            onMapWhatIfClick={handleMapWhatIfClick}
            onClearWhatIf={() => setWhatIfResult(null)}
          />
          <ToolTraceDrawer
            records={toolTrace}
            reactSteps={reactSteps}
            isOpen={traceDrawerOpen}
            isStreaming={isAnalyzing}
            onToggle={() => setTraceDrawerOpen((v) => !v)}
          />
        </section>

        {/* Right 40%: Decision, Monte Carlo, Cannibalization, Debate & Report Panel */}
        <section className="w-full lg:w-[40%] lg:min-w-[400px] lg:max-w-[580px] h-[45vh] lg:h-full flex-shrink-0 overflow-hidden">
          <DecisionPanel
            activeTab={activeTab}
            onTabChange={setActiveTab}
            run={run}
            candidates={candidates}
            selectedCandidateId={selectedCandidateId}
            weights={weights}
            rescoreMeta={rescoreMeta}
            debateTurns={debateTurns}
            streamingMarkdown={streamingMarkdown}
            isAnalyzing={isAnalyzing}
            onSelectCandidate={setSelectedCandidateId}
            onFlyToShift={handleFlyToShift}
            onWeightChange={handleWeightChange}
            onResetWeights={handleResetWeights}
          />
        </section>
      </main>

      {/* MCP Tools Protocol Modal */}
      <McpToolsModal
        isOpen={mcpModalOpen}
        data={mcpToolsData}
        loading={mcpToolsLoading}
        onClose={() => setMcpModalOpen(false)}
      />
    </div>
  );
}

export default App;
