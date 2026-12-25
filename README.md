# 商址智策 · SitePulse v2.0

> **连锁门店 3D AI 空间选址与同城蚕食推演 Agent**  
> 2026 高德空间智能开发者大赛 · 赛道 B（使用高德 AI 能力的应用）参赛作品

- **线上公网体验地址（HTTPS）**：[https://tju203.top/sitepulse/](https://tju203.top/sitepulse/)（免登录、免配置 Key，实时高德空间数据 + DeepSeek 大模型开箱即用）
- **作品方案文档**：[docs/proposal.md](docs/proposal.md)
- **演示录屏脚本**：[docs/demo_script.md](docs/demo_script.md)
- **后端接口契约（v2.0）**：[backend/API_CONTRACT.md](backend/API_CONTRACT.md)

---

## 项目简介

连锁品牌在加密开店阶段，极易陷入**“开新店抢老店客流”（同城蚕食 / Cannibalization）**的决策盲区；传统人工踩点单轮耗时 1–2 周，难以量化 15 分钟真实路网等时圈、不确定性置信区间与微观偏移最优解。

**「商址智策 · SitePulse v2.0」** 将 **高德开放平台空间智能（标准 MCP JSON-RPC 2.0 + Web 服务 API + JS API 2.0 3D + Loca 2.0）** 与 **DeepSeek 原生 Tool Calling ReAct / 多智能体博弈** 深度结合，支持中国大陆**任意城市、任意连锁品牌、多业态**的分钟级空间推演：

1. **标准 MCP JSON-RPC 2.0 服务 + DeepSeek 原生 ReAct 循环**：通过 `POST /api/mcp/rpc` 完整实现 MCP 协议（`initialize` / `tools/list` / `tools/call`，注册 8 大高德空间与优化工具）；DeepSeek 自主执行 `Thought -> Tool Call -> Observation -> Reflection`，当候选点蚕食率 >50% 时自动触发 `maps_optimal_shift_search` 寻找最优偏移方案，并在底部双标签抽屉实时展示「ReAct 自主规划轨迹」与「高德 MCP 协议日志」。
2. **Huff 重力蚕食 + 19 格六边形微网格最优偏移求解**：量化单店分流与多老店联合蚕食率、拆解「毛客流 vs 蚕食分流 vs 净增量」；在候选点 1.2km 内生成 19 格测地六边形净增量势能场，`<5ms` 求解并输出「AI 最优偏移建议点」（方位、距离、蚕食降幅与净增量提升 %）。
3. **蒙特卡洛（N=500）不确定性与鲁棒性仿真**：联合抽样 Huff 衰减系数 $\beta$、权重扰动（±15%）与客流噪声（±12%），输出每个候选点的 **95% 置信区间**、**夺冠胜率（Win Prob %）**与鲁棒性评级（A/B/C）；拖拽 5 维权重滑块调用 `POST /api/rescore` 时在 **<20ms、0 次外部 API 调用**内同步重算排名与蒙特卡洛胜率。
4. **高德 JS API 2.0 3D + Loca 2.0 可视化 & 地图点击 What-If 模拟**：支持 2D/3D 建筑白模切换、Loca 2.0 `PulseLinkLayer` 动态 3D 脉冲蚕食弧线与 `PolygonLayer` 3D 挤出六边形势能场；开启「地图选点模拟 (What-If)」点击地图任意位置即可调用 `POST /api/whatif`（`maps_regeo` + 实时空间计算）秒级对比当前 #1 候选点。
5. **多智能体三方对抗博弈 & 报告导出**：并行运行「增长派 BD Agent」与「风控派 CFO Agent」，由「首席裁判 Agent」输出最终裁决（`建议立即落地` / `建议偏移选址` / `建议暂缓`），并流式生成含数据口径、局限性说明与跨城市复用分析的报告，支持一键导出 Markdown / HTML。

---

## 系统架构

```mermaid
flowchart LR
    Browser["浏览器\nReact 18 + TS + Tailwind\nRecharts + 高德 JS API 2.0 (3D) + Loca 2.0"] --> Nginx["Nginx (:80)\n静态资源 / SSE 代理\n/_AMapService 服务端注入 jscode"]
    Nginx --> FastAPI["FastAPI v2.0 (:8000)\n/analyze/stream · /rescore · /whatif · /debate · /mcp/rpc"]
    FastAPI --> MCP["标准 MCP JSON-RPC 2.0 Server\namap_mcp.py (8 Tools)"]
    FastAPI --> Spatial["空间与优化引擎\nHuff · 12方位等时圈 · 19格六边形偏移 · Monte Carlo N=500"]
    FastAPI --> Agent["Agentic AI 引擎\nDeepSeek ReAct + 三方博弈辩论 + 流式报告"]
    Agent --> MCP
    MCP --> Amap["高德开放平台\nWeb Service API v3/v5"]
    MCP --> DB[("TDSQL MySQL\namap_api_cache (24h TTL)\nanalysis_runs\ntool_call_logs")]
    Agent --> LLM["DeepSeek API (deepseek-chat)"]
```

---

## 核心高德开放平台能力

| 高德能力 | MCP 工具 / 接口 | 核心用途 |
| :--- | :--- | :--- |
| 标准 MCP JSON-RPC 2.0 | `POST /api/mcp/rpc` (`initialize` / `tools/list` / `tools/call`) | 标准化 8 工具注册与执行，供 DeepSeek 原生 Function Calling ReAct 自主调用与审计 |
| 地理编码 & 逆地理编码 | `maps_geo` (`/v3/geocode/geo`) · `maps_regeo` (`/v3/geocode/regeo`) | 地址解析为 GCJ-02 坐标；支撑「地图选点模拟 (What-If)」点击坐标反查地址 |
| POI 关键字 & 周边检索 | `maps_text_search` (`/v3/place/text`) · `maps_around_search` (`/v3/place/around`) | 检索既有同品牌门店、500m–1.5km 竞品、800m 轨交站点与 1km 办公/住宅/商业配套 |
| 步行 / 驾车 / 公交路径规划 | `maps_direction_walking` / `driving` / `transit_integrated` | 真实路网通行耗时测算与 12 方位基点校准 15 分钟等时圈采样 |
| 空间最优偏移求解 | `maps_optimal_shift_search` | 19 格六边形微网格求解高蚕食点位的低蚕食最优偏移坐标（`<5ms`，0 额外配额消耗） |
| JS API 2.0 (3D) + Loca 2.0 | `AMap.Map (3D)` · `Loca.PulseLinkLayer` · `Loca.PolygonLayer` | 3D 建筑白模底图、动态脉冲蚕食弧线、3D 挤出六边形势能场与等时圈渲染 |
| 安全密钥代理 | Nginx `/_AMapService/` + `window._AMapSecurityConfig` | 服务端安全代理注入 `jscode`，前端零暴露 `AMAP_WEB_KEY` 与 `AMAP_SECURITY_JS_CODE` |

---

## 核心 API 接口（v2.0）

完整请求与响应 Schema 请参阅 [backend/API_CONTRACT.md](backend/API_CONTRACT.md)：

- `GET /api/health` — 服务健康检查、数据库连接与高德/LLM 运行模式
- `GET /api/config/public` — 前端公开配置（JS Key、安全代理路径、预设场景与默认权重）
- `GET /api/mcp/tools` & `POST /api/mcp/rpc` — 8 大高德 MCP 工具目录与标准 MCP JSON-RPC 2.0 端点
- `POST /api/analyze` / `POST /api/analyze/stream` — 同步 / SSE 流式空间推演（含 `react_step`、`tool_call`、`candidate_scored`、`debate_turn`、`report_chunk`、`complete`）
- `POST /api/rescore` — `<20ms`、0 外部 API 调用的实时权重重排与 **Monte Carlo N=500** 胜率重算
- `POST /api/whatif` — 地图任意点击反事实 What-If 模拟（`maps_regeo` + 差值对比）
- `POST /api/debate` — 独立 3 角色多智能体对抗辩论接口
- `GET /api/runs` / `GET /api/runs/{run_id}` — 历史推演列表与详情回放

---

## 实测界面截图

### 1. 高德 3D + Loca 2.0 空间画布、蒙特卡洛胜率与 ReAct 自主规划轨迹
![3D 空间工作台与 ReAct 轨迹](docs/assets/01_3d_map_montecarlo_react.png)

### 2. 多智能体三方对抗博弈（BD vs CFO vs 首席裁判）与 DeepSeek 决策报告
![多智能体三方博弈与决策报告](docs/assets/02_debate_and_report.png)

### 3. 地图点击反事实 What-If 选点模拟（`maps_regeo` + 差值对比）
![地图点击 What-If 反事实选点模拟](docs/assets/03_whatif_map_click.png)

---

## 本地运行指南

### 1. 环境准备

- Python 3.11+（生产环境：Python 3.12.3）
- Node.js 18+ / npm
- 可选：MySQL 8.0+ / TDSQL（未配置时自动降级为内存 LRU 缓存，仍可完整运行）

### 2. 启动后端（FastAPI）

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
```

在 `backend/.env` 中按需配置环境变量（未配置 `AMAP_WEB_KEY` / `LLM_API_KEY` 时自动启用内置演示与结构化报告兜底模式；高德 JS 安全密钥 `jscode` 仅配置于服务端 Nginx `/_AMapService/` 代理中，不进入前端或后端公开接口）：

```env
AMAP_WEB_KEY=your_amap_web_service_key
AMAP_JS_KEY=your_amap_js_api_key
AMAP_SECURITY_PROXY=/_AMapService
AMAP_CACHE_TTL_SECONDS=86400

LLM_API_KEY=your_llm_api_key
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat

# 可选 MySQL / TDSQL 缓存与持久化
DB_HOST=127.0.0.1
DB_PORT=29699
DB_USER=root
DB_PASSWORD=your_password
DB_NAME=amap_site_agent
```

启动后端服务与单元测试：

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 运行单元测试
pytest -v
```

### 3. 启动前端（React + Vite）

```bash
cd frontend
npm install
npm run dev
```

生产构建：

```bash
npm run build
```

---

## 目录结构

```text
amap-site-agent/
├── backend/          # FastAPI v2.0 后端、标准 MCP JSON-RPC 2.0、Huff/六边形/Monte Carlo 引擎、ReAct & 三方辩论
├── frontend/         # React 18 + Vite + TS + Tailwind + Recharts + 高德 JS API 2.0 (3D) + Loca 2.0 前端
├── deploy/           # Nginx 安全代理配置、systemd 服务单元、MySQL 表结构与一键部署脚本
├── docs/             # 作品方案文档 (proposal.md) 与 4 分 30 秒演示录屏脚本 (demo_script.md)
└── README.md         # 项目主页文档
```
