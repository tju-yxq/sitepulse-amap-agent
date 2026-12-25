import React, { useState } from 'react';
import {
  Terminal,
  ChevronUp,
  ChevronDown,
  Zap,
  Database,
  CheckCircle2,
  AlertCircle,
  Clock,
  BrainCircuit,
  Wrench,
  Eye,
  Sparkles,
} from 'lucide-react';
import type { ReActStep, ToolCallRecord } from '../types/api';

interface ToolTraceDrawerProps {
  records: ToolCallRecord[];
  reactSteps: ReActStep[];
  isOpen: boolean;
  isStreaming: boolean;
  onToggle: () => void;
}

const PROVIDER_STYLE: Record<
  ToolCallRecord['provider'],
  { label: string; className: string }
> = {
  amap_mcp: {
    label: 'Amap MCP',
    className: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  },
  amap_rest: {
    label: 'Amap REST',
    className: 'bg-teal-50 text-teal-700 border-teal-200',
  },
  amap_demo: {
    label: 'Amap Demo',
    className: 'bg-amber-50 text-amber-700 border-amber-200',
  },
  llm: {
    label: 'AI Agent',
    className: 'bg-violet-50 text-violet-700 border-violet-200',
  },
};

const REACT_PHASE_META: Record<
  ReActStep['phase'],
  { label: string; badgeClass: string; icon: React.ReactNode }
> = {
  thought: {
    label: 'Thought',
    badgeClass: 'bg-indigo-50 text-indigo-700 border-indigo-200',
    icon: <BrainCircuit className="h-3 w-3" />,
  },
  tool_call: {
    label: 'MCP Call',
    badgeClass: 'bg-teal-50 text-teal-700 border-teal-200',
    icon: <Wrench className="h-3 w-3" />,
  },
  observation: {
    label: 'Observation',
    badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    icon: <Eye className="h-3 w-3" />,
  },
  reflection: {
    label: 'Reflection',
    badgeClass: 'bg-violet-50 text-violet-700 border-violet-200',
    icon: <Sparkles className="h-3 w-3" />,
  },
};

function formatParams(params: Record<string, unknown>): string {
  const entries = Object.entries(params || {}).slice(0, 3);
  if (entries.length === 0) return '-';
  return entries
    .map(([k, v]) => {
      const val = typeof v === 'string' ? v : JSON.stringify(v);
      return `${k}=${val.length > 24 ? `${val.slice(0, 24)}…` : val}`;
    })
    .join(', ');
}

export const ToolTraceDrawer: React.FC<ToolTraceDrawerProps> = ({
  records,
  reactSteps,
  isOpen,
  isStreaming,
  onToggle,
}) => {
  const [drawerTab, setDrawerTab] = useState<'react' | 'mcp'>('react');

  const cacheHits = records.filter((r) => r.cached).length;
  const totalLatency = records.reduce((acc, r) => acc + (r.latency_ms || 0), 0);
  const hitRate = records.length > 0 ? Math.round((cacheHits / records.length) * 100) : 0;

  return (
    <div
      className={`border-t border-slate-200 bg-white transition-all duration-200 flex flex-col flex-shrink-0 ${
        isOpen ? 'h-60' : 'h-10'
      }`}
    >
      {/* Header Bar */}
      <div className="flex h-10 w-full items-center justify-between px-3 border-b border-slate-100 flex-shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <button
            type="button"
            onClick={() => {
              setDrawerTab('react');
              if (!isOpen) onToggle();
            }}
            className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-semibold transition-colors ${
              drawerTab === 'react' && isOpen
                ? 'bg-indigo-50 text-indigo-700'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <BrainCircuit className="h-3.5 w-3.5 text-indigo-600" />
            <span>ReAct 自主规划轨迹</span>
            <span className="rounded-full bg-white/90 border border-slate-200 px-1.5 text-[10px] font-mono text-slate-600">
              {reactSteps.length}
            </span>
          </button>

          <button
            type="button"
            onClick={() => {
              setDrawerTab('mcp');
              if (!isOpen) onToggle();
            }}
            className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] font-semibold transition-colors ${
              drawerTab === 'mcp' && isOpen
                ? 'bg-teal-50 text-teal-700'
                : 'text-slate-600 hover:bg-slate-100'
            }`}
          >
            <Terminal className="h-3.5 w-3.5 text-teal-600" />
            <span>高德 MCP 协议日志</span>
            <span className="rounded-full bg-white/90 border border-slate-200 px-1.5 text-[10px] font-mono text-slate-600">
              {records.length}
            </span>
          </button>

          {isStreaming && (
            <span className="inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 ml-1">
              <span className="h-1.5 w-1.5 rounded-full bg-indigo-600 animate-ping" />
              实时推演中
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onToggle}
          className="flex items-center gap-3 flex-shrink-0 rounded-md px-2 py-1 hover:bg-slate-50 transition-colors"
        >
          <div className="hidden sm:flex items-center gap-2.5 text-[11px] text-slate-500">
            <span className="inline-flex items-center gap-1">
              <Zap className="h-3 w-3 text-indigo-500" />
              调用 <strong className="text-slate-800 font-mono">{records.length}</strong>
            </span>
            <span className="inline-flex items-center gap-1">
              <Database className="h-3 w-3 text-emerald-500" />
              缓存{' '}
              <strong className="text-emerald-700 font-mono">
                {cacheHits} ({hitRate}%)
              </strong>
            </span>
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3 w-3 text-slate-400" />
              <strong className="text-slate-700 font-mono">{totalLatency}ms</strong>
            </span>
          </div>
          {isOpen ? (
            <ChevronDown className="h-4 w-4 text-slate-400" />
          ) : (
            <ChevronUp className="h-4 w-4 text-slate-400" />
          )}
        </button>
      </div>

      {/* Body */}
      {isOpen && (
        <div className="flex-1 overflow-y-auto bg-slate-50/40">
          {drawerTab === 'react' ? (
            reactSteps.length === 0 ? (
              <div className="flex h-full items-center justify-center text-xs text-slate-400 px-4 text-center">
                开始空间推演后，此处将实时展示 DeepSeek Native Function Calling 的 ReAct 规划轨迹（Thought → MCP JSON-RPC 2.0 → Observation → Reflection）。
              </div>
            ) : (
              <div className="p-3 space-y-2">
                {reactSteps.map((step, idx) => {
                  const meta = REACT_PHASE_META[step.phase] || REACT_PHASE_META.thought;
                  return (
                    <div
                      key={`${step.step_index}-${step.phase}-${idx}`}
                      className="rounded-lg border border-slate-200/80 bg-white px-3 py-2 shadow-2xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="font-mono text-[10px] font-bold text-slate-400">
                            #{step.step_index}
                          </span>
                          <span
                            className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${meta.badgeClass}`}
                          >
                            {meta.icon}
                            {meta.label}
                          </span>
                          <span className="text-xs font-semibold text-slate-800 truncate">
                            {step.title}
                          </span>
                          {step.tool_name && (
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-teal-700">
                              {step.tool_name}
                            </span>
                          )}
                        </div>
                        <span className="font-mono text-[10px] text-slate-400 flex-shrink-0">
                          {step.timestamp
                            ? new Date(step.timestamp).toLocaleTimeString('zh-CN', {
                                hour12: false,
                              })
                            : ''}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-600 leading-relaxed">
                        {step.summary}
                      </p>
                      {step.rpc_request && (
                        <div className="mt-1.5 rounded bg-slate-900/95 px-2.5 py-1.5 font-mono text-[10px] text-slate-200 overflow-x-auto whitespace-nowrap">
                          {JSON.stringify(step.rpc_request)}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )
          ) : records.length === 0 ? (
            <div className="flex h-full items-center justify-center text-xs text-slate-400">
              点击「开始空间推演」后，此处将实时记录每一次高德 MCP / Web API 空间查询链路与缓存命中状态。
            </div>
          ) : (
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 bg-slate-50/95 backdrop-blur-xs border-b border-slate-200/80 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="py-1.5 pl-3.5 pr-2 w-24">来源协议</th>
                  <th className="py-1.5 px-2 w-48">工具 / 端点</th>
                  <th className="py-1.5 px-2">入参摘要</th>
                  <th className="py-1.5 px-2">返回结果摘要</th>
                  <th className="py-1.5 px-2 w-16 text-center">缓存</th>
                  <th className="py-1.5 pl-2 pr-3.5 w-20 text-right">耗时</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-[11px]">
                {records.map((rec) => {
                  const providerMeta =
                    PROVIDER_STYLE[rec.provider] || PROVIDER_STYLE.amap_rest;
                  return (
                    <tr key={rec.id} className="hover:bg-white transition-colors">
                      <td className="py-1.5 pl-3.5 pr-2 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold ${providerMeta.className}`}
                        >
                          {providerMeta.label}
                        </span>
                      </td>
                      <td className="py-1.5 px-2 whitespace-nowrap">
                        <div className="font-mono font-medium text-slate-800">
                          {rec.mcp_tool || rec.tool_name}
                        </div>
                        <div className="font-mono text-[10px] text-slate-400">
                          {rec.endpoint}
                        </div>
                      </td>
                      <td className="py-1.5 px-2 font-mono text-[10px] text-slate-500 max-w-[200px] truncate">
                        {formatParams(rec.params)}
                      </td>
                      <td className="py-1.5 px-2 text-slate-700 max-w-[260px] truncate">
                        <span className="inline-flex items-center gap-1">
                          {rec.status === 'ok' ? (
                            <CheckCircle2 className="h-3 w-3 text-emerald-500 flex-shrink-0" />
                          ) : (
                            <AlertCircle className="h-3 w-3 text-amber-500 flex-shrink-0" />
                          )}
                          <span className="truncate">{rec.summary}</span>
                        </span>
                      </td>
                      <td className="py-1.5 px-2 text-center whitespace-nowrap">
                        {rec.cached ? (
                          <span className="inline-flex rounded bg-emerald-50 border border-emerald-200 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700">
                            HIT
                          </span>
                        ) : (
                          <span className="inline-flex rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">
                            LIVE
                          </span>
                        )}
                      </td>
                      <td className="py-1.5 pl-2 pr-3.5 text-right font-mono text-slate-600 whitespace-nowrap">
                        {rec.latency_ms}ms
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
};
