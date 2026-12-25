import type {
  AnalysisRunResponse,
  AnalyzeRequest,
  CandidateEvaluation,
  DebateTurn,
  HealthResponse,
  McpToolsResponse,
  PublicConfig,
  ReActStep,
  RescoreRequest,
  RescoreResponse,
  RunListResponse,
  SseErrorEvent,
  SseReportChunkEvent,
  SseStepEvent,
  ToolCallRecord,
  Weights,
  WhatIfRequest,
  WhatIfResponse,
} from '../types/api';

const API_BASE = './api';

export const DEFAULT_WEIGHTS: Weights = {
  traffic_potential: 25,
  competition_pressure: 20,
  transit_access: 20,
  cannibalization_penalty: 20,
  commercial_synergy: 15,
};

export const FALLBACK_PUBLIC_CONFIG: PublicConfig = {
  app_name: '商址智策 · SitePulse',
  amap_js_key: '',
  amap_security_proxy: '/_AMapService',
  data_mode: 'demo',
  llm_enabled: false,
  categories: ['咖啡茶饮', '连锁药店', '休闲餐饮', '健身运动', '便利店'],
  default_weights: DEFAULT_WEIGHTS,
  presets: [
    {
      id: 'hz-luckin',
      label: '杭州 · 瑞幸咖啡选址',
      description: '高密度茶饮咖啡核心商圈对比，演示同城蚕食率与15分钟步行等时圈',
      city: '杭州',
      brand: '瑞幸咖啡',
      category: '咖啡茶饮',
      transport_mode: 'walking',
      isochrone_minutes: 15,
      candidates: [
        { name: '湖滨银泰in77', address: '杭州市上城区延安路258号' },
        { name: '未来科技城欧美金融城EFC', address: '杭州市余杭区景兴路999号' },
        { name: '钱江新城万象城', address: '杭州市上城区富春路701号' },
      ],
    },
    {
      id: 'sh-chagee',
      label: '上海 · 霸王茶姬选址',
      description: '新茶饮核心商圈与办公副中心对比，量化存量分流与净增量客流',
      city: '上海',
      brand: '霸王茶姬',
      category: '咖啡茶饮',
      transport_mode: 'walking',
      isochrone_minutes: 15,
      candidates: [
        { name: '静安寺久光百货', address: '上海市静安区南京西路1618号' },
        { name: '徐家汇美罗城', address: '上海市徐汇区肇嘉浜路1111号' },
        { name: '前滩太古里', address: '上海市浦东新区东育路500号' },
      ],
    },
    {
      id: 'bj-yifeng',
      label: '北京 · 益丰大药房选址',
      description: '社区医疗与交通枢纽药房布点评估，平衡可达性与既有网点保护',
      city: '北京',
      brand: '益丰大药房',
      category: '连锁药店',
      transport_mode: 'walking',
      isochrone_minutes: 15,
      candidates: [
        { name: '望京SOHO周边', address: '北京市朝阳区望京街10号' },
        { name: '中关村食宝街', address: '北京市海淀区中关村大街15号' },
        { name: '丰台科技园万达广场', address: '北京市丰台区丰科路6号' },
      ],
    },
  ],
};

async function handleJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      msg = data.message || data.detail || msg;
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export async function fetchPublicConfig(): Promise<PublicConfig> {
  try {
    const res = await fetch(`${API_BASE}/config/public`);
    return await handleJson<PublicConfig>(res);
  } catch {
    return FALLBACK_PUBLIC_CONFIG;
  }
}

export async function fetchHealth(): Promise<HealthResponse | null> {
  try {
    const res = await fetch(`${API_BASE}/health`);
    return await handleJson<HealthResponse>(res);
  } catch {
    return null;
  }
}

export async function fetchMcpTools(): Promise<McpToolsResponse> {
  const res = await fetch(`${API_BASE}/mcp/tools`);
  return handleJson<McpToolsResponse>(res);
}

export async function fetchRuns(limit = 20, offset = 0): Promise<RunListResponse> {
  const res = await fetch(`${API_BASE}/runs?limit=${limit}&offset=${offset}`);
  return handleJson<RunListResponse>(res);
}

export async function fetchRunById(runId: string): Promise<AnalysisRunResponse> {
  const res = await fetch(`${API_BASE}/runs/${encodeURIComponent(runId)}`);
  return handleJson<AnalysisRunResponse>(res);
}

export async function analyzeSync(payload: AnalyzeRequest): Promise<AnalysisRunResponse> {
  const res = await fetch(`${API_BASE}/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return handleJson<AnalysisRunResponse>(res);
}

export async function rescoreCandidates(payload: RescoreRequest): Promise<RescoreResponse> {
  const res = await fetch(`${API_BASE}/rescore`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return handleJson<RescoreResponse>(res);
}

export async function runWhatIfSimulation(payload: WhatIfRequest): Promise<WhatIfResponse> {
  const res = await fetch(`${API_BASE}/whatif`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return handleJson<WhatIfResponse>(res);
}

export interface StreamAnalyzeCallbacks {
  onStep?: (event: SseStepEvent) => void;
  onReactStep?: (step: ReActStep) => void;
  onToolCall?: (record: ToolCallRecord) => void;
  onCandidateScored?: (candidate: CandidateEvaluation) => void;
  onDebateTurn?: (turn: DebateTurn) => void;
  onReportChunk?: (chunk: SseReportChunkEvent) => void;
  onComplete?: (result: AnalysisRunResponse) => void;
  onError?: (err: SseErrorEvent) => void;
}

export async function streamAnalyze(
  payload: AnalyzeRequest,
  callbacks: StreamAnalyzeCallbacks,
  signal?: AbortSignal
): Promise<AnalysisRunResponse | null> {
  const res = await fetch(`${API_BASE}/analyze/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!res.ok || !res.body) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      detail = errJson.message || errJson.detail || detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  let completedResult: AnalysisRunResponse | null = null;

  const processBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = 'message';
    const dataLines: string[] = [];

    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }

    if (dataLines.length === 0) return;
    const rawData = dataLines.join('\n');

    try {
      const parsed = JSON.parse(rawData);
      switch (eventName) {
        case 'step':
          callbacks.onStep?.(parsed as SseStepEvent);
          break;
        case 'react_step':
          callbacks.onReactStep?.(parsed as ReActStep);
          break;
        case 'tool_call':
          callbacks.onToolCall?.(parsed as ToolCallRecord);
          break;
        case 'candidate_scored':
          callbacks.onCandidateScored?.(parsed as CandidateEvaluation);
          break;
        case 'debate_turn':
          callbacks.onDebateTurn?.(parsed as DebateTurn);
          break;
        case 'report_chunk':
          callbacks.onReportChunk?.(parsed as SseReportChunkEvent);
          break;
        case 'complete':
          completedResult = parsed as AnalysisRunResponse;
          callbacks.onComplete?.(completedResult);
          break;
        case 'error':
          callbacks.onError?.(parsed as SseErrorEvent);
          break;
        default:
          break;
      }
    } catch {
      // ignore malformed keepalive
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? '';
    for (const block of blocks) {
      if (block.trim()) {
        processBlock(block);
      }
    }
  }

  if (buffer.trim()) {
    processBlock(buffer);
  }

  return completedResult;
}

/**
 * Instant client-side optimistic rescoring while POST /api/rescore syncs in <20ms.
 */
export function computeLocalRescore(
  candidates: CandidateEvaluation[],
  weights: Weights
): CandidateEvaluation[] {
  const total =
    weights.traffic_potential +
    weights.competition_pressure +
    weights.transit_access +
    weights.cannibalization_penalty +
    weights.commercial_synergy;

  const norm =
    total > 0
      ? {
          traffic_potential: weights.traffic_potential / total,
          competition_pressure: weights.competition_pressure / total,
          transit_access: weights.transit_access / total,
          cannibalization_penalty: weights.cannibalization_penalty / total,
          commercial_synergy: weights.commercial_synergy / total,
        }
      : {
          traffic_potential: 0.25,
          competition_pressure: 0.2,
          transit_access: 0.2,
          cannibalization_penalty: 0.2,
          commercial_synergy: 0.15,
        };

  const updated = candidates.map((c) => {
    const d = c.dimension_scores;
    const score =
      d.traffic_potential * norm.traffic_potential +
      d.competition_pressure * norm.competition_pressure +
      d.transit_access * norm.transit_access +
      d.cannibalization_penalty * norm.cannibalization_penalty +
      d.commercial_synergy * norm.commercial_synergy;

    return {
      ...c,
      composite_score: Math.round(score * 10) / 10,
    };
  });

  updated.sort((a, b) => b.composite_score - a.composite_score);
  return updated.map((c, idx) => ({ ...c, rank: idx + 1 }));
}
