import React from 'react';
import { X, Cpu, Server, ShieldCheck } from 'lucide-react';
import type { McpToolsResponse } from '../types/api';

interface McpToolsModalProps {
  isOpen: boolean;
  data: McpToolsResponse | null;
  loading: boolean;
  onClose: () => void;
}

export const McpToolsModal: React.FC<McpToolsModalProps> = ({
  isOpen,
  data,
  loading,
  onClose,
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 backdrop-blur-xs p-4">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-200 bg-white shadow-floating overflow-hidden flex flex-col max-h-[82vh]">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3.5 bg-slate-50/70">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
              <Cpu className="h-4 w-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                高德空间智能 MCP 工具协议栈
              </h3>
              <p className="text-[11px] text-slate-500">
                Protocol: <span className="font-mono">{data?.protocol || 'mcp-amap-adapter/1.0'}</span> · 支持 MySQL/LRU 响应缓存与全链路审计
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-200/60 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {loading ? (
            <div className="py-12 text-center text-xs text-slate-400">
              正在加载高德 MCP 工具清单...
            </div>
          ) : !data || data.tools.length === 0 ? (
            <div className="py-12 text-center text-xs text-slate-400">
              暂无已注册的 MCP 工具定义
            </div>
          ) : (
            data.tools.map((tool) => (
              <div
                key={tool.name}
                className="rounded-xl border border-slate-200/90 bg-slate-50/50 p-3.5 hover:border-indigo-200 transition-colors"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-xs font-bold text-indigo-700">
                    amap_mcp.{tool.name}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-md border border-teal-200 bg-teal-50 px-2 py-0.5 font-mono text-[10px] font-medium text-teal-700">
                    <Server className="h-2.5 w-2.5" />
                    {tool.amap_endpoint}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-600">{tool.description}</p>
                {tool.inputSchema && (
                  <pre className="mt-2 overflow-x-auto rounded-lg bg-slate-900/95 p-2.5 font-mono text-[10px] text-slate-200">
                    {JSON.stringify(tool.inputSchema, null, 2)}
                  </pre>
                )}
              </div>
            ))
          )}
        </div>

        <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50/70 px-5 py-2.5 text-[11px] text-slate-500">
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            高德 Web Key 仅驻留后端，JS API 安全密钥经 Nginx `/_AMapService` 代理隔离
          </span>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-800"
          >
            关闭
          </button>
        </div>
      </div>
    </div>
  );
};
