# 「商址智策 · SitePulse v2.0」作品方案文档

> **参赛赛道**：2026 高德空间智能开发者大赛 · 赛道 B（使用高德 AI 能力的应用）  
> **作品名称**：商址智策 · SitePulse v2.0（连锁门店 AI 空间选址与同城蚕食推演 Agent）  
> **线上体验地址**：https://tju203.top/sitepulse/（免登录、免配置 Key，实时高德空间数据 + DeepSeek 大模型）

---

## 一、选题背景

### 1.1 连锁开店的真实痛点

国内咖啡茶饮、连锁药店、便利店和休闲餐饮早已过了“随便找个商场就能赚钱”的阶段，现在大部分扩张都是在已有城市里做**加密开店**。在一二线核心商圈，同一个品牌方圆 1 公里内开两三家店非常常见。跟一线拓展（BD）聊下来，实际选址最容易踩的坑主要有四个：

1. **新店抢老店客流（同城蚕食）算不清楚**  
   传统选址只盯着候选点周边人多不多、竞品多不多，经常忽略自家老店就在几百米外。比如我们在杭州实测瑞幸咖啡时，某核心商圈候选点表面客流极旺，但 308 米外就是自家地铁口门店，理论综合蚕食率超过 80%——这种店开出来，大部分营业额只是从老店口袋里倒腾过来的，既拉低单店坪效，还容易跟老加盟商起冲突。
2. **人工调研太慢，且发现问题后给不出替代位置**  
   BD 评估 3–5 个候选点，从看地图、跑现场数人流、查周边竞品到做 PPT 上会，通常要 **5–10 个工作日（1–2 周）**，等报告做完，好铺位早被人签走了。而且就算发现某个点位蚕食太高，人工调研很难马上回答：“那我往哪个方向挪 500–1000 米，既能保住客流又能把蚕食压下来？”
3. **单一打分经不起追问**  
   选址会上管理层常问：“如果这个季度我们更看重保护老店，权重调一下，第一名还会变吗？”或者“模型参数稍微偏一点，结论还稳吗？”。静态 Excel 和 PPT 没法现场重算，最后往往又退回到拍脑袋。
4. **单视角 AI 报告容易一边倒**  
   直接让大模型写选址总结，往往只捡好听的说，或者只挑毛病；真实投委会需要的是“管扩张的 BD”和“管钱的 CFO”把正反两面摆到桌面上吵清楚，再做拍板。

### 1.2 为什么用 AI Agent + 高德空间智能来解？

单靠通用大模型做选址行不通：模型不知道某条街上现在到底有几家瑞幸、离地铁口真实步行要走几分钟，直接问很容易胡编数据。反过来，传统 GIS 软件虽然地图准，但门槛高，没法自动串联多步推理、也没法把空间指标翻译成业务决策。

把**高德开放平台（标准 MCP JSON-RPC 2.0 + Web 服务 API + JS API 2.0 3D + Loca 2.0）**和 **DeepSeek 原生 Tool Calling** 接在一起，刚好把两边补齐：高德负责提供真实、权威的地理坐标、POI 生态、真实路网耗时和 3D 可视化；Agent 负责按步骤查数据、发现高蚕食时自动触发偏移求解、跑不确定性检验，最后用多角色辩论给出带依据的建议。

---

## 二、项目介绍

### 2.1 产品功能概览

「商址智策 · SitePulse v2.0」是一个开箱即用的 Web 空间选址工作台。用户输入**国内任意城市、品牌、业态及 2–5 个候选点位**（留空则由系统自动发现当地核心商圈），1–2 分钟内就能拿到完整推演结果：

- **高德 3D 地图 + Loca 2.0 动态可视化**：支持 2D / 3D 建筑白模一键切换；用 Loca 2.0 `PulseLinkLayer` 画出会动的 3D 蚕食弧线，用 `PolygonLayer` 渲染 19 格 3D 六边形净增量柱体，并标出「AI 最优偏移建议点」。
- **标准 MCP 协议 + ReAct 自主规划轨迹**：后端内置标准 MCP JSON-RPC 2.0 服务（`POST /api/mcp/rpc`，暴露 8 个工具），底部双标签抽屉实时展示 DeepSeek 的 ReAct 思考/调用过程，以及每一笔高德接口的耗时和 MySQL 缓存命中状态。
- **实时调权 + 蒙特卡洛（N=500）胜率检验**：拖动 5 个维度权重滑块，后端在 **<20ms（实测约 6ms）、0 次外部 API 调用**内完成重排，并同步重跑 500 次蒙特卡洛模拟，刷新 95% 置信区间和夺冠胜率。
- **地图点击 What-If 模拟**：打开「地图选点模拟」模式后，在 3D 地图上随便点一个路口，后台立刻调高德 `maps_regeo` 逆地理编码并现算等时圈、蚕食率和与当前 #1 的分差。
- **三方多智能体辩论 + 报告导出**：并行跑「增长派 BD」和「风控派 CFO」，再由「首席裁判」给出明确裁决，配合 DeepSeek 流式报告支持一键导出 Markdown / HTML。

![SitePulse v2.0 3D 地图、蒙特卡洛胜率与 ReAct 轨迹实测截图](assets/01_3d_map_montecarlo_react.png)

### 2.2 系统整体架构

系统采用 React + FastAPI 前后端分离架构，生产环境部署于 Linux 云服务器 + TDSQL MySQL，高德 JS 安全密钥严格隔离在 Nginx `/_AMapService/` 反向代理层，浏览器端零泄露：

```mermaid
flowchart TB
    Browser["浏览器前端\nReact 18 + TS + Tailwind + Recharts\n高德 JS API 2.0 (3D) + Loca 2.0"] --> Nginx["Nginx (:80)\n静态资源 · SSE 无缓冲代理\n/_AMapService 服务端注入 jscode"]

    Nginx -- "/api/*" --> FastAPI["FastAPI v2.0 (:8000)\n/analyze/stream · /rescore · /whatif · /debate · /mcp/rpc"]
    Nginx -- "/_AMapService/*" --> AmapJS["高德 JS API 2.0 & Loca 2.0 服务"]

    FastAPI --> MCP["标准 MCP JSON-RPC 2.0 Server\namap_mcp.py (8 个工具)"]
    FastAPI --> Engine["空间计算与优化引擎 (spatial_engine.py)\nHuff 蚕食 · 12方位等时圈 · 19格六边形偏移 · Monte Carlo N=500"]
    FastAPI --> Agent["Agentic AI 引擎 (agent_service.py)\nDeepSeek 原生 ReAct · 三方博弈辩论 · 流式报告"]

    Agent -- "Tool Calling" --> MCP
    MCP --> AmapClient["高德 Web API 客户端 (amap_client.py)\nLRU + MySQL 24h 双级缓存"]
    AmapClient -- "REST v3/v5" --> AmapWeb["高德开放平台 Web 服务 API\n地理/逆地理编码 · POI 检索 · 路径规划"]
    AmapClient --> DB[("TDSQL MySQL\namap_api_cache / analysis_runs / tool_call_logs")]
    Agent --> LLM["DeepSeek API (deepseek-chat)"]
```

### 2.3 核心算法实现

#### （1）Huff 重力同城蚕食率模型

针对候选点 $i$ 与作用半径内（步行 3,500m / 驾车 8,000m）的第 $j$ 家既有同品牌门店，优先采用高德路径规划返回的真实通行耗时 $t_{ij}$（分钟）；远距门店按球面距离 × 1.25 曲折系数折算时间（步行 72 m/min、驾车 360 m/min）。

单店分流率采用 Huff 时间衰减核：
$$O(t_{ij}) = \frac{1}{1 + (t_{ij} / \tau)^\beta}, \quad p_{ij} = 0.55 \times O(t_{ij})$$
其中 $\tau = 9.0\text{ min}$（步行）或 $11.0\text{ min}$（驾车），$\beta = 2.0$，单家同址老店的分流上限为 55%。过滤小于 1% 的微弱关联后，保留影响最大的前 5 家老店连线，并用概率留存连乘聚合综合蚕食率（上限 95%）：
$$\text{CannibalizationRate}_i = \min\left(95\%,\; \left(1 - \prod_{j}(1 - p_{ij})\right) \times 100\%\right)$$
综合蚕食率按 `<12%`（低）、`12%–25%`（中）、`>=25%`（高）分级。再结合总客流指数（$0.55 \cdot S_{\text{客流}} + 0.25 \cdot S_{\text{交通}} + 0.20 \cdot S_{\text{商业}}$）算出**净增量得分**：
$$\text{NetIncrementalScore}_i = \text{GrossTrafficIndex}_i \times \left(1 - \frac{\text{CannibalizationRate}_i}{100}\right)$$

#### （2）12 方位真实路网等时圈 + 19 格六边形最优偏移求解

- **15 分钟等时圈**：先沿东（90°）、南（180°）、西（270°）、北（0°）四个方向调用高德步行/驾车路径规划测出真实路网曲折比，再通过余弦插值生成 **12 方位闭合多边形**，用鞋带公式算出真实覆盖面积（`area_sqkm`）和平均可达半径（`avg_radius_m`），比直线画圆更贴近真实路网。
- **19 格六边形微网格与最优偏移点**：围绕每个候选点约 1.2km 半径，在 **<3ms** 内生成 19 个轴向测地六边形网格，逐格计算扣除蚕食和竞品阻力后的净增量势能（`net_potential`，直接驱动 Loca 2.0 3D 柱体高度），自动找出净增量最高的网格作为 `optimal_shift`。例如杭州瑞幸实测中，系统给出“向东北偏移 970m，蚕食率由 84% 降至 49%”的具体可执行建议。

#### （3）蒙特卡洛（N=500）不确定性检验与 <20ms 实时调权

为了验证排名的稳健性，系统在 **<10ms（0 次外部调用）**内执行 500 次随机仿真：对衰减指数 $\beta \sim \mathcal{N}(1.8, 0.25)$、5 维权重（±15%）和客流观测噪声（±12%）联合加扰，统计每个候选点的 **95% 置信区间**、标准差、**夺冠胜率（`win_probability`）**与稳健度评级（A/B/C）。用户在前端拖动权重滑块触发 `POST /api/rescore` 时，排名与 500 次蒙特卡洛胜率会一起在 **6ms 左右**实时刷新。

#### （4）DeepSeek 原生 ReAct 循环 + 三方对抗辩论

- **ReAct 自主工具调用**：DeepSeek 通过原生 Function Calling 调 `POST /api/mcp/rpc`。当检测到候选点蚕食率超过 50% 时，Agent 会自主决定补调 `maps_optimal_shift_search` 寻找偏移解，全过程通过 `react_step` SSE 推送给前端。
- **三方对抗辩论**：使用 `asyncio.gather` 并行运行「增长派 BD Agent」与「风控派 CFO Agent」，再由「首席裁判 Agent」综合给出 `建议立即落地` / `建议偏移选址` / `建议暂缓` 的最终判断及置信度。

![SitePulse v2.0 三方多智能体博弈与 DeepSeek 决策报告实测截图](assets/02_debate_and_report.png)

![SitePulse v2.0 地图点击 What-If 反事实选点对比实测截图](assets/03_whatif_map_click.png)

### 2.4 数据口径与局限性说明

为了让结论透明、不误导业务决策，系统在界面和导出报告中均明确说明以下边界：

1. **数据口径**：坐标全链路统一高德 **GCJ-02**（`[lng, lat]`）；客流潜力与商业配套是基于高德实时 POI 密度、轨交距离和路网耗时的空间代理指数（0–100 分）；同城蚕食率是 Huff 引力模型的理论分流估算，不是企业内部 POS 实测流水；模型对参数波动的敏感度已通过 Monte Carlo N=500 置信区间直接标出。
2. **明确局限**：系统目前拿不到具体铺位的**租金、转让费、门头宽度、楼层动线、上下水/排烟工程条件**，也无法精细区分工作日早高峰与周末晚高峰的分时段客流。因此产品定位非常明确——它是**初筛、偏移寻优与蚕食风控工具**，用来把十几个候选点快速缩到 1–2 个高净增量靶点；最终签约前必须结合 BD 线下看铺与财务回本周期测算。

### 2.5 跨城市与跨品类可复用性

系统没有任何写死的城市逻辑：所有地理/逆地理编码、既有门店查询、竞品周边检索、等时圈采样和地图点击 What-If，全部按用户输入的 `city` 和坐标实时调用高德接口。线上已实测通过杭州、上海、北京、成都等不同城市，以及咖啡茶饮、连锁药店、休闲餐饮、健身运动、便利店 5 类业态，并支持按业态在步行/驾车等时圈和 5 维权重间自由切换。

---

## 三、商业价值

### 3.1 服务角色

- **连锁品牌拓展经理（BD）**：快速过滤高蚕食伪热点，用最优偏移点和 What-If 地图选点在目标商圈找替代铺位。
- **加盟商审批与区域保护团队**：用可复算、可追溯的蚕食率与胜率数据替代拍脑袋审批，减少与老加盟商的纠纷。
- **商业地产招商与投拓分析师**：批量对比跨城点位，开会现场调权做敏感性推演。

### 3.2 人工选址 vs SitePulse v2.0 基准对比

| 对比维度 | 传统人工选址 | 商址智策 · SitePulse v2.0 | 实际收益 |
| :--- | :--- | :--- | :--- |
| **评估 3–5 个点位耗时** | 5–10 个工作日（1–2 周） | **1–2 分钟**出完整空间报告 | 效率提升 **95%+**，抢占铺位窗口期 |
| **同城蚕食与偏移寻优** | 靠经验猜，发现高蚕食只能重找 | **Huff 量化蚕食 + 19 格六边形自动给偏移坐标** | 直接给出可执行替代方案 |
| **服务圈测算方式** | 地图画 1km 直线圆 | 高德真实路网 **12 方位 15 分钟等时圈** | 剔除水系/高架阻隔误差 |
| **开会临时改权重/加点** | 需回工位重做表格和 PPT（半天） | **6ms 实时调权（0 外部调用）+ 地图随手点 What-If** | 投委会现场秒级推演 |
| **单轮初筛人力成本** | 约 1,500–3,000 元/轮 | 极低边际成本（MySQL 缓存复查命中率实测 90%–96%） | 初筛成本降低 **90%+** |

### 3.3 业务落地与商业模式

- **业务嵌入**：直接接入连锁企业“线上初筛 -> 会前调权与偏移寻优 -> 投委会评审归档（一键导出 Markdown/HTML）”三步流程。
- **商业化方向**：① 中小连锁 SaaS 按席位订阅；② 百店以上头部品牌私有化部署，接入企业真实 POS 流水校准 Huff 引力参数；③ 面向个体加盟商的按次防踩坑选址体检报告。
- **社会价值**：减少盲目开店和同品牌内卷带来的装修、租约浪费，让中小连锁也能低成本用上头部品牌同级的空间决策工具。

---

## 四、高德开放平台能力清单

本作品全面集成高德 **标准 MCP JSON-RPC 2.0、Web 服务 API、JS API 2.0 3D 与 Loca 2.0**，并配套 TDSQL MySQL 24 小时缓存与 Nginx 安全代理：

| 序号 | 高德能力 | MCP 工具名 / 接口 | 用途 | 关键入参 | 关键出参 | 缓存与配额保护 |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | **标准 MCP JSON-RPC 2.0 服务** | `POST /api/mcp/rpc` & `GET /api/mcp/tools` | 实现 `initialize` / `tools/list` / `tools/call`（`2024-11-05` 协议），统一封装 8 个工具供 DeepSeek ReAct 自主调用 | `jsonrpc`, `method`, `params` | 标准 MCP `content` + `_meta.tool_record` | 全量写入 `tool_call_logs` 审计表，SSE 实时推送前端 |
| 2 | **地理编码** | `maps_geo` (`/v3/geocode/geo`) | 将中文地址/商圈名转为 GCJ-02 坐标，定位城市中心 | `address`, `city` | `location`, `formatted_address`, `adcode` | 内存 LRU + MySQL `amap_api_cache` 24h TTL 缓存 |
| 3 | **逆地理编码** | `maps_regeo` (`/v3/geocode/regeo`) | 支撑地图点击 What-If 模拟，反查任意点击坐标的精确中文地址 | `location` (`lng,lat`) | `formatted_address`, `addressComponent` | 坐标规整后命中 MySQL 缓存，防重复点击耗配额 |
| 4 | **POI 关键字检索** | `maps_text_search` (`/v3/place/text`) | 查全市自家既有同品牌门店（算蚕食），或自动发现核心商圈 | `keywords`, `city`, `types` | POI 列表（`id`, `name`, `address`, `location`） | 按 `(api_name, params)` 哈希缓存，复查命中率 90%–96% |
| 5 | **POI 周边检索** | `maps_around_search` (`/v3/place/around`) | 分半径查 500m/1km/1.5km 竞品、800m 轨交站点、1km 办公住宅商业 | `location`, `keywords`, `types`, `radius` | 周边 POI 集合（含精确距离、坐标、分类） | 双级缓存保护，支撑高并发演示 |
| 6 | **步行路径规划** | `maps_direction_walking` (`/v3/direction/walking`) | 算候选点到既有老店的真实步行耗时，并采样 4 基点构建 12 方位等时圈 | `origin`, `destination` | `distance`（米）, `duration`（秒） | 仅对影响半径内关键老店与 4 基点调用并缓存 |
| 7 | **驾车路径规划** | `maps_direction_driving` (`/v3/direction/driving`) | 驾车模式下计算真实驾车耗时与驾车等时圈 | `origin`, `destination` | `distance`（米）, `duration`（秒） | 双级缓存 + 超时平滑降级 |
| 8 | **综合公交路径规划** | `maps_direction_transit_integrated` (`/v3/direction/transit/integrated`) | 评估跨片区公交/地铁换乘耗时与步行接驳距离 | `origin`, `destination`, `city` | 换乘方案、总耗时 | 经 MCP 统一封装与缓存审计 |
| 9 | **空间最优偏移求解工具** | `maps_optimal_shift_search` | 供 ReAct Agent 在蚕食 >50% 时自主调用，在 19 格六边形内求低蚕食偏移点 | 候选点坐标、既有门店拓扑 | `optimal_shift` 坐标、方向距离、蚕食前后对比 | 纯内存测地计算 `<3ms`，0 额外高德配额消耗 |
| 10 | **JS API 2.0 (3D) + Loca 2.0** | `AMap.Map (3D)` · `Loca.PulseLinkLayer` · `Loca.PolygonLayer` | 3D 建筑白模底图、动态发光蚕食弧线、3D 挤出六边形柱体、等时圈与偏移标记 | `/api/config/public` 返回 `amap_js_key` | 交互式 3D 地图与 What-If 点击拾取 | 客户端渲染；调权 `/api/rescore` 0 高德 API 调用 |
| 11 | **安全密钥代理** | Nginx `/_AMapService/` + `_AMapSecurityConfig` | 服务端 Nginx 自动注入 `jscode`，浏览器源码与网络包零暴露密钥 | `serviceHost: origin + '/_AMapService'` | 安全鉴权后的地图瓦片、矢量样式与 Loca 服务 | 服务端隔离密钥，实测 0 泄露 |
