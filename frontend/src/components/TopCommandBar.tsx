import React, { useState } from 'react';
import {
  Compass,
  Play,
  Square,
  Plus,
  X,
  History,
  Cpu,
  MapPin,
  ChevronDown,
  ChevronUp,
  Footprints,
  Car,
  Sparkles,
  CheckCircle2,
  Clock,
} from 'lucide-react';
import type {
  CandidateInput,
  PresetScenario,
  PublicConfig,
  RunListItem,
} from '../types/api';

interface TopCommandBarProps {
  config: PublicConfig;
  city: string;
  brand: string;
  category: string;
  transportMode: 'walking' | 'driving';
  isochroneMinutes: number;
  candidates: CandidateInput[];
  activePresetId: string | null;
  isAnalyzing: boolean;
  runs: RunListItem[];
  activeRunId: string | null;
  dataMode: 'live' | 'demo';
  onCityChange: (v: string) => void;
  onBrandChange: (v: string) => void;
  onCategoryChange: (v: string) => void;
  onTransportModeChange: (v: 'walking' | 'driving') => void;
  onIsochroneMinutesChange: (v: number) => void;
  onCandidatesChange: (v: CandidateInput[]) => void;
  onSelectPreset: (preset: PresetScenario) => void;
  onStartAnalyze: () => void;
  onCancelAnalyze: () => void;
  onSelectRun: (runId: string) => void;
  onOpenMcpModal: () => void;
}

export const TopCommandBar: React.FC<TopCommandBarProps> = ({
  config,
  city,
  brand,
  category,
  transportMode,
  isochroneMinutes,
  candidates,
  activePresetId,
  isAnalyzing,
  runs,
  activeRunId,
  dataMode,
  onCityChange,
  onBrandChange,
  onCategoryChange,
  onTransportModeChange,
  onIsochroneMinutesChange,
  onCandidatesChange,
  onSelectPreset,
  onStartAnalyze,
  onCancelAnalyze,
  onSelectRun,
  onOpenMcpModal,
}) => {
  const [candidatesOpen, setCandidatesOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [newCandName, setNewCandName] = useState('');
  const [newCandAddr, setNewCandAddr] = useState('');

  const handleAddCandidate = () => {
    const trimmed = newCandName.trim();
    if (!trimmed || candidates.length >= 5) return;
    onCandidatesChange([
      ...candidates,
      { name: trimmed, address: newCandAddr.trim() || undefined },
    ]);
    setNewCandName('');
    setNewCandAddr('');
  };

  const handleRemoveCandidate = (idx: number) => {
    onCandidatesChange(candidates.filter((_, i) => i !== idx));
  };

  return (
    <header className="relative z-30 flex-shrink-0 border-b border-slate-200/90 bg-white shadow-panel">
      {/* Row 1: Brand + Presets + Utility Actions */}
      <div className="flex items-center justify-between gap-3 px-4 py-2 border-b border-slate-100">
        <div className="flex items-center gap-3 min-w-0">
          {/* Brand Logo */}
          <div className="flex items-center gap-2.5 flex-shrink-0">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-teal-600 text-white shadow-sm">
              <Compass className="h-4.5 w-4.5" />
            </div>
            <div className="leading-tight">
              <div className="flex items-center gap-1.5">
                <span className="text-[15px] font-bold tracking-tight text-slate-900">
                  商址智策
                </span>
                <span className="text-xs font-semibold tracking-wide text-indigo-600">
                  SitePulse
                </span>
              </div>
              <p className="text-[10px] text-slate-500 hidden sm:block">
                连锁门店 AI 空间选址与同城蚕食推演工作台
              </p>
            </div>
          </div>

          <div className="h-5 w-px bg-slate-200 hidden md:block" />

          {/* Quick Preset Scenarios */}
          <div className="hidden lg:flex items-center gap-1.5 overflow-x-auto">
            <span className="text-[11px] font-medium text-slate-400 mr-0.5 flex-shrink-0">
              快捷场景:
            </span>
            {config.presets.map((preset) => {
              const active = activePresetId === preset.id;
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => onSelectPreset(preset)}
                  disabled={isAnalyzing}
                  title={preset.description}
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium transition-all flex-shrink-0 border ${
                    active
                      ? 'border-indigo-200 bg-indigo-50 text-indigo-700 shadow-xs'
                      : 'border-slate-200 bg-slate-50/70 text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                  } disabled:opacity-50`}
                >
                  <Sparkles className="h-3 w-3 text-indigo-500" />
                  {preset.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* Right Utility Badges & Actions */}
        <div className="flex items-center gap-2 flex-shrink-0">
          {/* Live / Demo Data Mode Badge */}
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium border ${
              dataMode === 'live'
                ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                : 'border-amber-200 bg-amber-50 text-amber-700'
            }`}
            title={
              dataMode === 'live'
                ? '已连接高德开放平台实时空间数据'
                : '当前为高德空间演示推演模式（配置密钥后自动切换 Live）'
            }
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                dataMode === 'live' ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'
              }`}
            />
            {dataMode === 'live' ? 'Amap Live' : 'Demo Mode'}
          </span>

          {/* MCP Tools Inspector */}
          <button
            type="button"
            onClick={onOpenMcpModal}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 hover:border-slate-300 transition-colors"
            title="查看已注册的高德 MCP 工具定义"
          >
            <Cpu className="h-3.5 w-3.5 text-indigo-600" />
            <span className="hidden sm:inline">MCP 协议栈</span>
          </button>

          {/* History Runs Switcher */}
          <div className="relative">
            <button
              type="button"
              onClick={() => setHistoryOpen((v) => !v)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 hover:border-slate-300 transition-colors"
            >
              <History className="h-3.5 w-3.5 text-slate-500" />
              <span className="hidden sm:inline">历史推演</span>
              {runs.length > 0 && (
                <span className="rounded-full bg-slate-100 px-1.5 py-0.2 text-[10px] font-semibold text-slate-600">
                  {runs.length}
                </span>
              )}
            </button>

            {historyOpen && (
              <>
                <div
                  className="fixed inset-0 z-40"
                  onClick={() => setHistoryOpen(false)}
                />
                <div className="absolute right-0 mt-1.5 w-80 rounded-xl border border-slate-200 bg-white shadow-floating z-50 overflow-hidden">
                  <div className="flex items-center justify-between border-b border-slate-100 bg-slate-50/70 px-3 py-2">
                    <span className="text-xs font-semibold text-slate-700">
                      历史空间推演记录
                    </span>
                    <span className="text-[11px] text-slate-400">共 {runs.length} 条</span>
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-slate-100">
                    {runs.length === 0 ? (
                      <div className="px-4 py-6 text-center text-xs text-slate-400">
                        暂无已保存的推演记录
                      </div>
                    ) : (
                      runs.map((item) => {
                        const isCurrent = item.run_id === activeRunId;
                        return (
                          <button
                            key={item.run_id}
                            type="button"
                            onClick={() => {
                              setHistoryOpen(false);
                              onSelectRun(item.run_id);
                            }}
                            className={`w-full text-left px-3 py-2.5 transition-colors hover:bg-indigo-50/50 ${
                              isCurrent ? 'bg-indigo-50/70' : ''
                            }`}
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-semibold text-slate-800 truncate">
                                {item.city} · {item.brand}
                              </span>
                              <span className="inline-flex items-center gap-0.5 text-xs font-bold text-indigo-600">
                                {item.top_composite_score.toFixed(1)}
                                <span className="text-[10px] font-normal text-slate-400">分</span>
                              </span>
                            </div>
                            <div className="mt-0.5 flex items-center justify-between text-[11px] text-slate-500">
                              <span className="truncate max-w-[170px]">
                                首选: {item.top_candidate_name}
                              </span>
                              <span className="inline-flex items-center gap-1 text-[10px] text-slate-400">
                                <Clock className="h-2.5 w-2.5" />
                                {new Date(item.created_at).toLocaleTimeString('zh-CN', {
                                  hour: '2-digit',
                                  minute: '2-digit',
                                })}
                              </span>
                            </div>
                          </button>
                        );
                      })
                    )}
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Row 2: Custom Analysis Controls */}
      <div className="flex flex-wrap items-center gap-2 px-4 py-2 bg-slate-50/70">
        {/* City */}
        <div className="flex items-center rounded-lg border border-slate-200 bg-white px-2.5 py-1 shadow-2xs focus-within:border-indigo-400 focus-within:ring-2 focus-within:ring-indigo-100">
          <span className="text-[11px] font-medium text-slate-400 mr-1.5">城市</span>
          <input
            type="text"
            value={city}
            onChange={(e) => onCityChange(e.target.value)}
            placeholder="任意城市，如 成都"
            className="w-20 sm:w-24 text-xs font-medium text-slate-900 bg-transparent outline-none placeholder:text-slate-300"
          />
        </div>

        {/* Brand */}
        <div className="flex items-center rounded-lg border border-slate-200 bg-white px-2.5 py-1 shadow-2xs focus-within:border-indigo-400 focus-within:ring-2 focus-within:ring-indigo-100">
          <span className="text-[11px] font-medium text-slate-400 mr-1.5">品牌</span>
          <input
            type="text"
            value={brand}
            onChange={(e) => onBrandChange(e.target.value)}
            placeholder="如 瑞幸咖啡"
            className="w-24 sm:w-28 text-xs font-medium text-slate-900 bg-transparent outline-none placeholder:text-slate-300"
          />
        </div>

        {/* Category */}
        <div className="flex items-center rounded-lg border border-slate-200 bg-white px-2 py-1 shadow-2xs">
          <span className="text-[11px] font-medium text-slate-400 mr-1.5">业态</span>
          <select
            value={category}
            onChange={(e) => onCategoryChange(e.target.value)}
            className="text-xs font-medium text-slate-900 bg-transparent outline-none cursor-pointer"
          >
            {config.categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>
        </div>

        {/* Transport & Isochrone */}
        <div className="flex items-center rounded-lg border border-slate-200 bg-white p-0.5 shadow-2xs">
          <button
            type="button"
            onClick={() => onTransportModeChange('walking')}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
              transportMode === 'walking'
                ? 'bg-indigo-600 text-white'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Footprints className="h-3 w-3" />
            步行
          </button>
          <button
            type="button"
            onClick={() => onTransportModeChange('driving')}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition-colors ${
              transportMode === 'driving'
                ? 'bg-indigo-600 text-white'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Car className="h-3 w-3" />
            驾车
          </button>
          <span className="mx-1.5 text-[11px] text-slate-400">|</span>
          <select
            value={isochroneMinutes}
            onChange={(e) => onIsochroneMinutesChange(Number(e.target.value))}
            className="pr-1.5 text-[11px] font-medium text-slate-700 bg-transparent outline-none cursor-pointer"
          >
            <option value={10}>10分钟等时圈</option>
            <option value={15}>15分钟等时圈</option>
            <option value={20}>20分钟等时圈</option>
            <option value={30}>30分钟等时圈</option>
          </select>
        </div>

        {/* Candidate Locations Trigger */}
        <button
          type="button"
          onClick={() => setCandidatesOpen((v) => !v)}
          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
            candidatesOpen
              ? 'border-indigo-300 bg-indigo-50 text-indigo-700'
              : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
          }`}
        >
          <MapPin className="h-3.5 w-3.5 text-indigo-500" />
          <span>
            候选点位 ({candidates.length > 0 ? `${candidates.length}个` : '自动发现'})
          </span>
          {candidatesOpen ? (
            <ChevronUp className="h-3.5 w-3.5" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5" />
          )}
        </button>

        {/* Action Button */}
        <div className="ml-auto flex items-center gap-2">
          {isAnalyzing ? (
            <button
              type="button"
              onClick={onCancelAnalyze}
              className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-rose-700 transition-colors"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              停止推演
            </button>
          ) : (
            <button
              type="button"
              onClick={onStartAnalyze}
              disabled={!city.trim() || !brand.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-indigo-700 active:scale-[0.99] transition-all disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Play className="h-3.5 w-3.5 fill-current" />
              开始空间推演
            </button>
          )}
        </div>
      </div>

      {/* Expandable Candidate Editor */}
      {candidatesOpen && (
        <div className="border-t border-slate-200 bg-white px-4 py-3">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold text-slate-800">
                候选点位配置（最多 5 个；留空则由 Agent 自动发掘目标城市热门商圈）
              </span>
              {candidates.length > 0 && (
                <button
                  type="button"
                  onClick={() => onCandidatesChange([])}
                  className="text-[11px] text-slate-400 hover:text-rose-600 underline"
                >
                  清空（切换自动发现）
                </button>
              )}
            </div>
            {/* Mobile presets */}
            <div className="flex lg:hidden items-center gap-1 flex-wrap">
              {config.presets.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => onSelectPreset(p)}
                  className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] text-slate-600 hover:bg-indigo-50 hover:text-indigo-700"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {candidates.map((cand, idx) => (
              <div
                key={`${cand.name}-${idx}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50/70 px-2.5 py-1 text-xs"
              >
                <span className="flex h-4 w-4 items-center justify-center rounded-full bg-indigo-600 text-[10px] font-bold text-white">
                  {idx + 1}
                </span>
                <span className="font-medium text-slate-800">{cand.name}</span>
                {cand.address && (
                  <span className="text-[11px] text-slate-500 hidden sm:inline">
                    ({cand.address})
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => handleRemoveCandidate(idx)}
                  className="ml-0.5 text-slate-400 hover:text-rose-600"
                  title="移除此候选点位"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}

            {candidates.length < 5 && (
              <div className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={newCandName}
                  onChange={(e) => setNewCandName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleAddCandidate();
                    }
                  }}
                  placeholder="输入商圈/点位名（如 太古里）"
                  className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-800 outline-none focus:border-indigo-400 w-44"
                />
                <input
                  type="text"
                  value={newCandAddr}
                  onChange={(e) => setNewCandAddr(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault();
                      handleAddCandidate();
                    }
                  }}
                  placeholder="详细地址（可选）"
                  className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs text-slate-800 outline-none focus:border-indigo-400 w-44 hidden sm:block"
                />
                <button
                  type="button"
                  onClick={handleAddCandidate}
                  disabled={!newCandName.trim()}
                  className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-40"
                >
                  <Plus className="h-3.5 w-3.5" />
                  添加
                </button>
              </div>
            )}
          </div>
          {candidates.length === 0 && (
            <div className="mt-2 inline-flex items-center gap-1.5 text-[11px] text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-md px-2.5 py-1">
              <CheckCircle2 className="h-3.5 w-3.5" />
              未指定候选点位，Agent 将自动在「{city || '目标城市'}」检索核心商圈并生成 3 个高潜力候选地址。
            </div>
          )}
        </div>
      )}
    </header>
  );
};
