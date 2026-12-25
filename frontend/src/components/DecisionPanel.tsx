import React, { useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  ResponsiveContainer,
  RadarChart,
  PolarGrid,
  PolarAngleAxis,
  PolarRadiusAxis,
  Radar,
  Tooltip,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Legend,
} from 'recharts';
import {
  SlidersHorizontal,
  GitFork,
  FileText,
  RotateCcw,
  Zap,
  Download,
  FileCode2,
  AlertTriangle,
  CheckCircle2,
  Award,
  ArrowRight,
  Globe2,
  Info,
  Sparkles,
  Navigation,
  Scale,
  TrendingUp,
  ShieldAlert,
  Gavel,
} from 'lucide-react';
import type {
  AnalysisRunResponse,
  CandidateEvaluation,
  DebateTurn,
  Weights,
} from '../types/api';
import { exportHtmlReport, exportMarkdownReport } from '../utils/exportReport';

export type DecisionTab = 'ranking' | 'cannibalization' | 'report';

interface DecisionPanelProps {
  activeTab: DecisionTab;
  onTabChange: (tab: DecisionTab) => void;
  run: AnalysisRunResponse | null;
  candidates: CandidateEvaluation[];
  selectedCandidateId: string | null;
  weights: Weights;
  rescoreMeta: { latencyMs: number; externalApiCalls: number } | null;
  debateTurns: DebateTurn[];
  streamingMarkdown: string;
  isAnalyzing: boolean;
  onSelectCandidate: (candidateId: string) => void;
  onFlyToShift: (candidateId: string, lng: number, lat: number) => void;
  onWeightChange: (key: keyof Weights, value: number) => void;
  onResetWeights: () => void;
}

const WEIGHT_ITEMS: { key: keyof Weights; label: string; desc: string; color: string }[] = [
  { key: 'traffic_potential', label: '客流潜力', desc: '写字楼/住宅/人流聚合', color: '#4F46E5' },
  { key: 'competition_pressure', label: '抗竞争度', desc: '竞品密度反向评估', color: '#0D9488' },
  { key: 'transit_access', label: '交通可达', desc: '地铁/公交站点覆盖', color: '#0284C7' },
  { key: 'cannibalization_penalty', label: '蚕食惩罚', desc: '同城既有门店保护', color: '#E11D48' },
  { key: 'commercial_synergy', label: '商业配套', desc: '商圈成熟度与协同', color: '#D97706' },
];

const SERIES_COLORS = ['#059669', '#4F46E5', '#0D9488', '#D97706', '#64748B'];

function getVerdictBadgeClass(verdict: DebateTurn['verdict']): string {
  if (verdict === '建议立即落地') {
    return 'bg-emerald-600 text-white border-emerald-700';
  }
  if (verdict === '建议偏移选址') {
    return 'bg-indigo-600 text-white border-indigo-700';
  }
  if (verdict === '建议暂缓') {
    return 'bg-rose-600 text-white border-rose-700';
  }
  return 'bg-slate-700 text-white border-slate-800';
}

export const DecisionPanel: React.FC<DecisionPanelProps> = ({
  activeTab,
  onTabChange,
  run,
  candidates,
  selectedCandidateId,
  weights,
  rescoreMeta,
  debateTurns,
  streamingMarkdown,
  isAnalyzing,
  onSelectCandidate,
  onFlyToShift,
  onWeightChange,
  onResetWeights,
}) => {
  const totalWeight =
    weights.traffic_potential +
    weights.competition_pressure +
    weights.transit_access +
    weights.cannibalization_penalty +
    weights.commercial_synergy;

  const radarData = useMemo(() => {
    const dims: { key: keyof CandidateEvaluation['dimension_scores']; label: string }[] = [
      { key: 'traffic_potential', label: '客流潜力' },
      { key: 'competition_pressure', label: '抗竞争度' },
      { key: 'transit_access', label: '交通可达' },
      { key: 'cannibalization_penalty', label: '防蚕食度' },
      { key: 'commercial_synergy', label: '商业配套' },
    ];
    return dims.map((dim) => {
      const row: Record<string, string | number> = { dimension: dim.label };
      candidates.slice(0, 4).forEach((cand) => {
        row[cand.candidate_id] = Math.round(cand.dimension_scores[dim.key]);
      });
      return row;
    });
  }, [candidates]);

  const cannibalizationChartData = useMemo(
    () =>
      candidates.map((c) => ({
        name: c.name.length > 7 ? `${c.name.slice(0, 7)}…` : c.name,
        fullName: c.name,
        毛客流指数: Number(c.gross_traffic_index.toFixed(1)),
        蚕食分流: Number(c.cannibalized_traffic_index.toFixed(1)),
        净增量价值: Number(c.net_incremental_score.toFixed(1)),
      })),
    [candidates]
  );

  const reportMarkdown = run?.report?.markdown || streamingMarkdown;
  const effectiveDebate = debateTurns.length > 0 ? debateTurns : run?.debate || [];

  const growthTurn = effectiveDebate.find((t) => t.role === 'growth_bd');
  const riskTurn = effectiveDebate.find((t) => t.role === 'risk_cfo');
  const judgeTurn = effectiveDebate.find((t) => t.role === 'chief_judge');

  return (
    <aside className="flex h-full flex-col border-l border-slate-200/90 bg-white overflow-hidden">
      {/* Tab Bar */}
      <div className="flex items-center border-b border-slate-200/90 bg-slate-50/70 px-3 pt-2 gap-1 flex-shrink-0">
        <button
          type="button"
          onClick={() => onTabChange('ranking')}
          className={`inline-flex items-center gap-1.5 rounded-t-lg px-2.5 py-2 text-xs font-semibold transition-all border-b-2 ${
            activeTab === 'ranking'
              ? 'border-indigo-600 bg-white text-indigo-700'
              : 'border-transparent text-slate-500 hover:text-slate-800 hover:bg-slate-100/70'
          }`}
        >
          <SlidersHorizontal className="h-3.5 w-3.5" />
          综合排名 & 调权
        </button>

        <button
          type="button"
          onClick={() => onTabChange('cannibalization')}
          className={`inline-flex items-center gap-1.5 rounded-t-lg px-2.5 py-2 text-xs font-semibold transition-all border-b-2 ${
            activeTab === 'cannibalization'
              ? 'border-indigo-600 bg-white text-indigo-700'
              : 'border-transparent text-slate-500 hover:text-slate-800 hover:bg-slate-100/70'
          }`}
        >
          <GitFork className="h-3.5 w-3.5" />
          同城蚕食推演
        </button>

        <button
          type="button"
          onClick={() => onTabChange('report')}
          className={`inline-flex items-center gap-1.5 rounded-t-lg px-2.5 py-2 text-xs font-semibold transition-all border-b-2 ${
            activeTab === 'report'
              ? 'border-indigo-600 bg-white text-indigo-700'
              : 'border-transparent text-slate-500 hover:text-slate-800 hover:bg-slate-100/70'
          }`}
        >
          <FileText className="h-3.5 w-3.5" />
          多智能体博弈 & 报告
          {isAnalyzing && (streamingMarkdown || effectiveDebate.length > 0) && (
            <span className="h-1.5 w-1.5 rounded-full bg-indigo-500 animate-pulse" />
          )}
        </button>
      </div>

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {candidates.length === 0 && !isAnalyzing && !reportMarkdown ? (
          <div className="flex h-full flex-col items-center justify-center text-center px-6 py-12">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600 mb-3">
              <Sparkles className="h-6 w-6" />
            </div>
            <h3 className="text-sm font-bold text-slate-800">
              选择预设场景或输入任意城市品牌开始推演
            </h3>
            <p className="mt-1.5 text-xs text-slate-500 max-w-xs leading-relaxed">
              系统将调用高德 MCP JSON-RPC 2.0 检索既有门店与竞品，构建 3D 六边形潜力场、Monte Carlo N=500 置信区间与多智能体博弈报告。
            </p>
          </div>
        ) : (
          <>
            {/* TAB 1: RANKING, MONTE CARLO CI, OPTIMAL SHIFT & WEIGHT SLIDERS */}
            {activeTab === 'ranking' && (
              <>
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      候选点位排名 · Monte Carlo N=500
                    </h3>
                    {run && (
                      <span className="text-[10px] text-slate-400">
                        点击卡片高亮 3D 潜力场与蚕食流
                      </span>
                    )}
                  </div>

                  {candidates.map((cand) => {
                    const isSel = cand.candidate_id === selectedCandidateId;
                    const isTop = cand.rank === 1;
                    const mc = cand.monte_carlo;
                    const opt = cand.optimal_shift;

                    return (
                      <div
                        key={cand.candidate_id}
                        onClick={() => onSelectCandidate(cand.candidate_id)}
                        className={`cursor-pointer rounded-xl border p-3 transition-all ${
                          isSel
                            ? 'border-indigo-400 bg-indigo-50/40 ring-2 ring-indigo-100'
                            : 'border-slate-200/90 bg-white hover:border-slate-300 hover:bg-slate-50/60'
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-start gap-2.5 min-w-0">
                            <div
                              className={`flex h-6 w-6 flex-shrink-0 items-center justify-center rounded-lg text-xs font-bold text-white ${
                                isTop ? 'bg-emerald-600' : 'bg-indigo-600'
                              }`}
                            >
                              #{cand.rank}
                            </div>
                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <span className="text-sm font-bold text-slate-900 truncate">
                                  {cand.name}
                                </span>
                                {isTop && (
                                  <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-50 border border-emerald-200 px-1.5 py-0.2 text-[10px] font-semibold text-emerald-700 flex-shrink-0">
                                    <Award className="h-2.5 w-2.5" />
                                    首选推荐
                                  </span>
                                )}
                                {mc && (
                                  <span
                                    className="inline-flex items-center gap-0.5 rounded-full bg-indigo-50 border border-indigo-200 px-1.5 py-0.2 font-mono text-[10px] font-semibold text-indigo-700 flex-shrink-0"
                                    title={`Monte Carlo ${mc.trials} 次模拟夺冠胜率 / 稳健度 ${mc.robustness_grade}`}
                                  >
                                    胜率 {mc.win_probability.toFixed(0)}% · {mc.robustness_grade}
                                  </span>
                                )}
                              </div>
                              <p className="text-[11px] text-slate-500 truncate mt-0.5">
                                {cand.address}
                              </p>
                            </div>
                          </div>

                          <div className="text-right flex-shrink-0">
                            <div className="font-mono text-lg font-bold leading-none text-slate-900">
                              {cand.composite_score.toFixed(1)}
                            </div>
                            <div className="text-[10px] text-slate-400 mt-0.5">综合分</div>
                          </div>
                        </div>

                        {/* Monte Carlo 95% Confidence Interval Bar */}
                        {mc && (
                          <div className="mt-2.5 rounded-lg bg-slate-50/90 border border-slate-100 px-2.5 py-1.5">
                            <div className="flex items-center justify-between text-[10px] text-slate-500 mb-1">
                              <span>95% 置信区间 (N={mc.trials})</span>
                              <span className="font-mono font-semibold text-slate-700">
                                [{mc.ci_95_low.toFixed(1)} – {mc.ci_95_high.toFixed(1)}] ±{mc.std_dev.toFixed(1)}
                              </span>
                            </div>
                            <div className="relative h-1.5 w-full rounded-full bg-slate-200/80">
                              <div
                                className="absolute top-0 bottom-0 rounded-full bg-indigo-400/75"
                                style={{
                                  left: `${Math.max(0, Math.min(100, mc.ci_95_low))}%`,
                                  width: `${Math.max(
                                    3,
                                    Math.min(100, mc.ci_95_high) - Math.max(0, Math.min(100, mc.ci_95_low))
                                  )}%`,
                                }}
                              />
                              <div
                                className="absolute top-[-2px] h-2.5 w-1 rounded-full bg-indigo-700"
                                style={{
                                  left: `${Math.max(0, Math.min(99, cand.composite_score))}%`,
                                }}
                              />
                            </div>
                          </div>
                        )}

                        {/* Compact Metrics Row */}
                        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                          <span className="inline-flex items-center rounded-md bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700">
                            净增量 {cand.net_incremental_score.toFixed(1)}
                          </span>
                          <span
                            className={`inline-flex items-center rounded-md px-2 py-0.5 font-medium ${
                              cand.cannibalization_risk === 'high'
                                ? 'bg-rose-50 text-rose-700'
                                : cand.cannibalization_risk === 'medium'
                                  ? 'bg-amber-50 text-amber-700'
                                  : 'bg-slate-100 text-slate-600'
                            }`}
                          >
                            蚕食率 {cand.cannibalization_rate.toFixed(1)}%
                          </span>
                          <span className="inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 text-slate-600">
                            1km竞品 {cand.metrics.competitors_1000m}
                          </span>
                          <span className="inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 text-slate-600">
                            交通 {cand.metrics.transit_stations_800m}
                          </span>
                        </div>

                        {/* AI Optimal Shift Callout */}
                        {opt && opt.shift_distance_m > 0 && (
                          <div className="mt-2 flex items-center justify-between gap-2 rounded-lg border border-emerald-200/90 bg-emerald-50/70 px-2.5 py-1.5 text-[11px]">
                            <div className="min-w-0 text-emerald-900">
                              <span className="font-bold">✦ AI 最优偏移：</span>
                              <span>
                                向{opt.direction_label}偏移 {opt.shift_distance_m}m，蚕食率{' '}
                                <strong className="font-mono">
                                  {opt.cannibalization_before.toFixed(0)}%→
                                  {opt.cannibalization_after.toFixed(0)}%
                                </strong>
                                ，净增量{' '}
                                <strong className="font-mono text-emerald-700">
                                  +{opt.net_gain_delta_pct.toFixed(1)}%
                                </strong>
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onFlyToShift(cand.candidate_id, opt.lng, opt.lat);
                              }}
                              className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2 py-1 text-[10px] font-semibold text-white hover:bg-emerald-700 flex-shrink-0 transition-colors"
                            >
                              <Navigation className="h-2.5 w-2.5" />
                              定位
                            </button>
                          </div>
                        )}

                        {/* Highlights / Warnings */}
                        {(cand.highlights.length > 0 || cand.warnings.length > 0) && (
                          <div className="mt-2 flex flex-wrap gap-1.5 pt-2 border-t border-slate-100">
                            {cand.highlights.slice(0, 2).map((h, i) => (
                              <span
                                key={`h-${i}`}
                                className="inline-flex items-center gap-1 text-[10px] text-emerald-700 bg-emerald-50/70 rounded px-1.5 py-0.5"
                              >
                                <CheckCircle2 className="h-2.5 w-2.5 flex-shrink-0" />
                                {h}
                              </span>
                            ))}
                            {cand.warnings.slice(0, 1).map((w, i) => (
                              <span
                                key={`w-${i}`}
                                className="inline-flex items-center gap-1 text-[10px] text-amber-700 bg-amber-50/80 rounded px-1.5 py-0.5"
                              >
                                <AlertTriangle className="h-2.5 w-2.5 flex-shrink-0" />
                                {w}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>

                {/* Interactive Weight Sliders */}
                <div className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-3.5">
                  <div className="flex items-center justify-between mb-2.5">
                    <div>
                      <h3 className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                        <SlidersHorizontal className="h-3.5 w-3.5 text-indigo-600" />
                        实时多维权重推演
                      </h3>
                      <p className="text-[10px] text-slate-500 mt-0.5">
                        拖动滑块毫秒级重算排名与 Monte Carlo 胜率（0 外部调用）
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      {rescoreMeta && (
                        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-700">
                          <Zap className="h-2.5 w-2.5" />
                          {rescoreMeta.latencyMs}ms · {rescoreMeta.externalApiCalls} API
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={onResetWeights}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[10px] font-medium text-slate-600 hover:bg-slate-100"
                      >
                        <RotateCcw className="h-2.5 w-2.5" />
                        重置
                      </button>
                    </div>
                  </div>

                  <div className="space-y-2.5">
                    {WEIGHT_ITEMS.map((item) => {
                      const val = weights[item.key];
                      const pct = totalWeight > 0 ? Math.round((val / totalWeight) * 100) : 20;
                      return (
                        <div key={item.key} className="space-y-1">
                          <div className="flex items-center justify-between text-[11px]">
                            <div className="flex items-center gap-1.5">
                              <span
                                className="h-2 w-2 rounded-full"
                                style={{ backgroundColor: item.color }}
                              />
                              <span className="font-semibold text-slate-700">{item.label}</span>
                              <span className="text-[10px] text-slate-400 hidden sm:inline">
                                {item.desc}
                              </span>
                            </div>
                            <span className="font-mono font-semibold text-slate-800">
                              {val}{' '}
                              <span className="text-[10px] font-normal text-slate-400">
                                ({pct}%)
                              </span>
                            </span>
                          </div>
                          <input
                            type="range"
                            min={0}
                            max={60}
                            step={5}
                            value={val}
                            onChange={(e) => onWeightChange(item.key, Number(e.target.value))}
                            className="studio-slider w-full"
                          />
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* 5-Dimension Radar Chart */}
                {candidates.length > 0 && (
                  <div className="rounded-xl border border-slate-200/90 bg-white p-3.5">
                    <h3 className="text-xs font-bold text-slate-800 mb-1">
                      五维空间能力雷达对比
                    </h3>
                    <div className="h-56 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <RadarChart data={radarData} outerRadius="72%">
                          <PolarGrid stroke="#E2E8F0" />
                          <PolarAngleAxis
                            dataKey="dimension"
                            tick={{ fill: '#475569', fontSize: 11 }}
                          />
                          <PolarRadiusAxis
                            angle={90}
                            domain={[0, 100]}
                            tick={{ fill: '#94A3B8', fontSize: 9 }}
                          />
                          {candidates.slice(0, 4).map((cand, idx) => (
                            <Radar
                              key={cand.candidate_id}
                              name={`#${cand.rank} ${cand.name}`}
                              dataKey={cand.candidate_id}
                              stroke={SERIES_COLORS[idx % SERIES_COLORS.length]}
                              fill={SERIES_COLORS[idx % SERIES_COLORS.length]}
                              fillOpacity={cand.candidate_id === selectedCandidateId ? 0.25 : 0.08}
                              strokeWidth={cand.candidate_id === selectedCandidateId ? 2.4 : 1.5}
                            />
                          ))}
                          <Tooltip
                            contentStyle={{
                              borderRadius: '10px',
                              border: '1px solid #E2E8F0',
                              fontSize: '11px',
                              boxShadow: '0 4px 12px rgba(15,23,42,0.08)',
                            }}
                          />
                          <Legend wrapperStyle={{ fontSize: '11px' }} />
                        </RadarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                )}
              </>
            )}

            {/* TAB 2: CANNIBALIZATION SIMULATION */}
            {activeTab === 'cannibalization' && (
              <>
                <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/50 p-3">
                  <div className="text-xs font-bold text-indigo-900">
                    Huff 重力同城蚕食率模型（Gross vs Cannibalized vs Net Incremental）
                  </div>
                  <p className="mt-1 text-[11px] text-indigo-700/90 leading-relaxed">
                    基于候选点位与「{run?.brand || '本品牌'}」既有存量门店的真实空间距离与通勤衰减系数，测算新店对老店客流的分流比例，并通过 19 格六边形微网格求解反事实最优偏移点。
                  </p>
                </div>

                {cannibalizationChartData.length > 0 && (
                  <div className="rounded-xl border border-slate-200/90 bg-white p-3.5">
                    <h3 className="text-xs font-bold text-slate-800 mb-2">
                      毛客流 vs 蚕食分流 vs 净增量价值对比
                    </h3>
                    <div className="h-56 w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart
                          data={cannibalizationChartData}
                          margin={{ top: 6, right: 8, left: -16, bottom: 0 }}
                        >
                          <CartesianGrid strokeDasharray="3 3" stroke="#F1F5F9" />
                          <XAxis
                            dataKey="name"
                            tick={{ fill: '#475569', fontSize: 11 }}
                            axisLine={{ stroke: '#E2E8F0' }}
                          />
                          <YAxis
                            domain={[0, 100]}
                            tick={{ fill: '#94A3B8', fontSize: 10 }}
                            axisLine={{ stroke: '#E2E8F0' }}
                          />
                          <Tooltip
                            contentStyle={{
                              borderRadius: '10px',
                              border: '1px solid #E2E8F0',
                              fontSize: '11px',
                            }}
                          />
                          <Legend wrapperStyle={{ fontSize: '11px' }} />
                          <Bar dataKey="毛客流指数" fill="#94A3B8" radius={[4, 4, 0, 0]} />
                          <Bar dataKey="蚕食分流" fill="#F43F5E" radius={[4, 4, 0, 0]} />
                          <Bar dataKey="净增量价值" fill="#059669" radius={[4, 4, 0, 0]} />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                )}

                <div className="space-y-2.5">
                  {candidates.map((cand) => {
                    const isSel = cand.candidate_id === selectedCandidateId;
                    return (
                      <div
                        key={cand.candidate_id}
                        onClick={() => onSelectCandidate(cand.candidate_id)}
                        className={`cursor-pointer rounded-xl border p-3.5 transition-all ${
                          isSel
                            ? 'border-indigo-400 bg-indigo-50/30 ring-1 ring-indigo-100'
                            : 'border-slate-200/90 bg-white hover:border-slate-300'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 min-w-0">
                            <span className="inline-flex h-5 w-5 items-center justify-center rounded-md bg-slate-900 text-[10px] font-bold text-white">
                              #{cand.rank}
                            </span>
                            <span className="text-xs font-bold text-slate-900 truncate">
                              {cand.name}
                            </span>
                          </div>
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                              cand.cannibalization_risk === 'high'
                                ? 'bg-rose-100 text-rose-700'
                                : cand.cannibalization_risk === 'medium'
                                  ? 'bg-amber-100 text-amber-700'
                                  : 'bg-emerald-100 text-emerald-700'
                            }`}
                          >
                            蚕食率 {cand.cannibalization_rate.toFixed(1)}% ·{' '}
                            {cand.cannibalization_risk === 'high'
                              ? '高风险'
                              : cand.cannibalization_risk === 'medium'
                                ? '中风险'
                                : '低风险'}
                          </span>
                        </div>

                        <div className="mt-2.5">
                          <div className="flex justify-between text-[10px] text-slate-500 mb-1">
                            <span>
                              净增量{' '}
                              <strong className="text-emerald-700">
                                {cand.net_incremental_score.toFixed(1)}
                              </strong>
                            </span>
                            <span>
                              蚕食分流{' '}
                              <strong className="text-rose-600">
                                {cand.cannibalized_traffic_index.toFixed(1)}
                              </strong>{' '}
                              / 毛客流 {cand.gross_traffic_index.toFixed(1)}
                            </span>
                          </div>
                          <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-100">
                            <div
                              className="bg-emerald-500 transition-all"
                              style={{ width: `${Math.min(100, cand.net_incremental_score)}%` }}
                            />
                            <div
                              className="bg-rose-400 transition-all"
                              style={{ width: `${Math.min(100, cand.cannibalized_traffic_index)}%` }}
                            />
                          </div>
                        </div>

                        {cand.most_affected_store ? (
                          <div className="mt-2.5 rounded-lg border border-amber-200/80 bg-amber-50/60 px-2.5 py-2 text-[11px]">
                            <div className="flex items-center justify-between font-semibold text-amber-900">
                              <span className="inline-flex items-center gap-1 truncate">
                                <AlertTriangle className="h-3 w-3 text-amber-600 flex-shrink-0" />
                                受影响最重门店：{cand.most_affected_store.existing_store_name}
                              </span>
                              <span className="font-mono text-rose-600 flex-shrink-0 ml-2">
                                -{cand.most_affected_store.diversion_rate.toFixed(1)}%
                              </span>
                            </div>
                            <div className="mt-0.5 text-[10px] text-amber-700">
                              直线/路网距离 {cand.most_affected_store.distance_m}m · 预计通勤{' '}
                              {cand.most_affected_store.travel_time_min.toFixed(1)} 分钟
                            </div>
                          </div>
                        ) : (
                          <div className="mt-2.5 rounded-lg border border-emerald-200/80 bg-emerald-50/50 px-2.5 py-1.5 text-[11px] text-emerald-700">
                            周边 3km 内无明显受蚕食既有门店，属于纯增量空白区域。
                          </div>
                        )}

                        {cand.cannibalization_links.length > 1 && (
                          <div className="mt-2 space-y-1">
                            {cand.cannibalization_links.slice(1, 4).map((link) => (
                              <div
                                key={link.existing_store_id}
                                className="flex items-center justify-between text-[10px] text-slate-500 px-1"
                              >
                                <span className="inline-flex items-center gap-1 truncate">
                                  <ArrowRight className="h-2.5 w-2.5 text-slate-400" />
                                  {link.existing_store_name} ({link.distance_m}m)
                                </span>
                                <span className="font-mono font-semibold text-slate-700">
                                  -{link.diversion_rate.toFixed(1)}%
                                </span>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </>
            )}

            {/* TAB 3: MULTI-AGENT ADVERSARIAL DEBATE & EXECUTIVE REPORT */}
            {activeTab === 'report' && (
              <>
                {/* Multi-Agent Adversarial Debate Section */}
                {effectiveDebate.length > 0 && (
                  <div className="space-y-2.5">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                        <Scale className="h-3.5 w-3.5 text-indigo-600" />
                        Multi-Agent 三方对抗博弈裁决
                      </h3>
                      <span className="text-[10px] text-slate-400">
                        增长派 BD vs 风控派 CFO → 首席裁判
                      </span>
                    </div>

                    {/* Growth BD & Risk CFO */}
                    <div className="grid grid-cols-1 gap-2">
                      {growthTurn && (
                        <div className="rounded-xl border border-emerald-200/90 bg-emerald-50/40 p-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-emerald-900">
                              <TrendingUp className="h-3.5 w-3.5 text-emerald-600" />
                              {growthTurn.role_label}
                            </span>
                            <span className="rounded-full bg-white border border-emerald-200 px-2 py-0.2 text-[10px] font-semibold text-emerald-700">
                              增长视角
                            </span>
                          </div>
                          <div className="mt-1 text-xs font-semibold text-slate-900">
                            {growthTurn.headline}
                          </div>
                          <p className="mt-0.5 text-[11px] text-slate-600">{growthTurn.stance}</p>
                          {growthTurn.key_points.length > 0 && (
                            <ul className="mt-1.5 space-y-0.5 text-[11px] text-slate-700 list-disc pl-4">
                              {growthTurn.key_points.map((pt, idx) => (
                                <li key={idx}>{pt}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}

                      {riskTurn && (
                        <div className="rounded-xl border border-rose-200/90 bg-rose-50/40 p-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-rose-900">
                              <ShieldAlert className="h-3.5 w-3.5 text-rose-600" />
                              {riskTurn.role_label}
                            </span>
                            <span className="rounded-full bg-white border border-rose-200 px-2 py-0.2 text-[10px] font-semibold text-rose-700">
                              风控视角
                            </span>
                          </div>
                          <div className="mt-1 text-xs font-semibold text-slate-900">
                            {riskTurn.headline}
                          </div>
                          <p className="mt-0.5 text-[11px] text-slate-600">{riskTurn.stance}</p>
                          {riskTurn.key_points.length > 0 && (
                            <ul className="mt-1.5 space-y-0.5 text-[11px] text-slate-700 list-disc pl-4">
                              {riskTurn.key_points.map((pt, idx) => (
                                <li key={idx}>{pt}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}

                      {/* Chief Judge Verdict Card */}
                      {judgeTurn && (
                        <div className="rounded-xl border-2 border-indigo-200 bg-indigo-50/50 p-3.5">
                          <div className="flex items-center justify-between gap-2 flex-wrap">
                            <span className="inline-flex items-center gap-1.5 text-xs font-bold text-indigo-950">
                              <Gavel className="h-3.5 w-3.5 text-indigo-600" />
                              {judgeTurn.role_label}
                            </span>
                            <div className="flex items-center gap-1.5">
                              {judgeTurn.verdict && (
                                <span
                                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold shadow-2xs ${getVerdictBadgeClass(
                                    judgeTurn.verdict
                                  )}`}
                                >
                                  {judgeTurn.verdict}
                                </span>
                              )}
                              {judgeTurn.confidence != null && (
                                <span className="rounded-full bg-white border border-indigo-200 px-2 py-0.5 font-mono text-[10px] font-bold text-indigo-700">
                                  置信度 {judgeTurn.confidence.toFixed(0)}%
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="mt-1.5 text-xs font-bold text-slate-900">
                            {judgeTurn.headline}
                          </div>
                          <p className="mt-0.5 text-[11px] text-slate-700 leading-relaxed">
                            {judgeTurn.stance}
                          </p>
                          {judgeTurn.key_points.length > 0 && (
                            <ul className="mt-1.5 space-y-0.5 text-[11px] text-slate-700 list-disc pl-4">
                              {judgeTurn.key_points.map((pt, idx) => (
                                <li key={idx}>{pt}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Report Header & Export Actions */}
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200/90 bg-slate-50/80 p-3">
                  <div>
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-bold text-slate-900">
                        AI 空间选址决策报告
                      </span>
                      {run?.report && (
                        <span className="rounded-full bg-indigo-50 border border-indigo-200 px-2 py-0.2 text-[10px] font-semibold text-indigo-700">
                          {run.report.generated_by === 'llm'
                            ? `LLM · ${run.report.model_name || 'AI'}`
                            : '结构化决策引擎'}
                        </span>
                      )}
                    </div>
                    {run?.report?.recommended_candidate_name && (
                      <div className="mt-0.5 text-[11px] text-emerald-700 font-medium">
                        首选建议：{run.report.recommended_candidate_name}
                      </div>
                    )}
                  </div>

                  {run && (
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => exportMarkdownReport(run)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-slate-100 transition-colors"
                      >
                        <Download className="h-3 w-3 text-indigo-600" />
                        导出 Markdown
                      </button>
                      <button
                        type="button"
                        onClick={() => exportHtmlReport(run)}
                        className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium text-white hover:bg-slate-800 transition-colors"
                      >
                        <FileCode2 className="h-3 w-3" />
                        导出 HTML 报告
                      </button>
                    </div>
                  )}
                </div>

                {/* Main Markdown Body */}
                <div className="rounded-xl border border-slate-200/90 bg-white p-4">
                  {reportMarkdown ? (
                    <div className="report-prose">
                      <ReactMarkdown remarkPlugins={[remarkGfm]}>
                        {reportMarkdown}
                      </ReactMarkdown>
                      {isAnalyzing && (
                        <span className="inline-block h-3.5 w-1.5 bg-indigo-600 animate-pulse ml-0.5 align-middle" />
                      )}
                    </div>
                  ) : (
                    <div className="py-10 text-center text-xs text-slate-400">
                      正在等待空间推演完成以生成决策报告...
                    </div>
                  )}
                </div>

                {/* Contest Rubric Callouts */}
                {run?.report && (
                  <div className="space-y-2.5">
                    {run.report.methodology_and_caveats && (
                      <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3.5">
                        <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800 mb-1">
                          <Info className="h-3.5 w-3.5 text-indigo-600" />
                          数据口径与局限性说明
                        </div>
                        <p className="text-[11px] text-slate-600 leading-relaxed whitespace-pre-line">
                          {run.report.methodology_and_caveats}
                        </p>
                      </div>
                    )}

                    {run.report.cross_city_transferability && (
                      <div className="rounded-xl border border-teal-200/80 bg-teal-50/50 p-3.5">
                        <div className="flex items-center gap-1.5 text-xs font-bold text-teal-900 mb-1">
                          <Globe2 className="h-3.5 w-3.5 text-teal-600" />
                          跨城市 / 跨品类可复用性说明
                        </div>
                        <p className="text-[11px] text-teal-800/90 leading-relaxed whitespace-pre-line">
                          {run.report.cross_city_transferability}
                        </p>
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </>
        )}
      </div>
    </aside>
  );
};
