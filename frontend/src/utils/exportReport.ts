import type { AnalysisRunResponse } from '../types/api';

function triggerDownload(filename: string, content: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export function exportMarkdownReport(run: AnalysisRunResponse) {
  const lines: string[] = [
    `# 商址智策 · SitePulse 空间选址决策报告`,
    ``,
    `- **目标城市**：${run.city}`,
    `- **品牌 / 业态**：${run.brand}（${run.category}）`,
    `- **等时圈口径**：${run.transport_mode === 'walking' ? '步行' : '驾车'} ${run.isochrone_minutes} 分钟`,
    `- **数据模式**：${run.data_mode === 'live' ? '高德实时空间数据 (Live)' : '演示推演数据 (Demo)'}`,
    `- **生成时间**：${new Date(run.created_at).toLocaleString('zh-CN')}`,
    `- **推荐首选点位**：${run.report.recommended_candidate_name}`,
    ``,
    `## 候选点位综合评分总览`,
    ``,
    `| 排名 | 候选点位 | 综合评分 | 净增量评分 | 毛客流指数 | 同城蚕食率 | 蚕食风险 | 最近既有门店 |`,
    `| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |`,
    ...run.candidates.map(
      (c) =>
        `| #${c.rank} | ${c.name} | ${c.composite_score.toFixed(1)} | ${c.net_incremental_score.toFixed(
          1
        )} | ${c.gross_traffic_index.toFixed(1)} | ${c.cannibalization_rate.toFixed(1)}% | ${
          c.cannibalization_risk === 'high'
            ? '高风险'
            : c.cannibalization_risk === 'medium'
              ? '中风险'
              : '低风险'
        } | ${c.metrics.nearest_own_store_m != null ? `${c.metrics.nearest_own_store_m}m` : '无近距门店'} |`
    ),
    ``,
    `---`,
    ``,
    run.report.markdown,
    ``,
    `---`,
    ``,
    `## 数据口径与局限性说明`,
    run.report.methodology_and_caveats,
    ``,
    `## 跨城市 / 跨品类可复用性说明`,
    run.report.cross_city_transferability,
    ``,
    `> 由「商址智策 · SitePulse」生成 · 高德 MCP / Web API 调用 ${run.stats.total_tool_calls} 次（缓存命中 ${run.stats.cache_hits} 次）`,
  ];

  const filename = `SitePulse_${run.city}_${run.brand}_${run.run_id.slice(0, 8)}.md`;
  triggerDownload(filename, lines.join('\n'), 'text/markdown;charset=utf-8');
}

function escapeHtml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function simpleMarkdownToHtml(md: string): string {
  const escaped = escapeHtml(md);
  return escaped
    .replace(/^### (.+)$/gm, '<h3>$1</h3>')
    .replace(/^## (.+)$/gm, '<h2>$1</h2>')
    .replace(/^# (.+)$/gm, '<h1>$1</h1>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/`(.+?)`/g, '<code>$1</code>')
    .replace(/^- (.+)$/gm, '<li>$1</li>')
    .replace(/(<li>.*<\/li>\n?)+/g, (m) => `<ul>${m}</ul>`)
    .replace(/\n{2,}/g, '</p><p>')
    .replace(/^/, '<p>')
    .replace(/$/, '</p>');
}

export function exportHtmlReport(run: AnalysisRunResponse) {
  const rows = run.candidates
    .map(
      (c) => `
      <tr>
        <td style="text-align:center;font-weight:700;color:#4F46E5">#${c.rank}</td>
        <td><strong>${escapeHtml(c.name)}</strong><br/><span style="color:#64748B;font-size:12px">${escapeHtml(
        c.address
      )}</span></td>
        <td style="text-align:center;font-weight:700">${c.composite_score.toFixed(1)}</td>
        <td style="text-align:center;color:#059669;font-weight:600">${c.net_incremental_score.toFixed(1)}</td>
        <td style="text-align:center">${c.gross_traffic_index.toFixed(1)}</td>
        <td style="text-align:center;color:${
          c.cannibalization_risk === 'high'
            ? '#E11D48'
            : c.cannibalization_risk === 'medium'
              ? '#D97706'
              : '#059669'
        };font-weight:600">${c.cannibalization_rate.toFixed(1)}%</td>
        <td style="text-align:center">${c.metrics.competitors_1000m} 家</td>
      </tr>`
    )
    .join('');

  const html = `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <title>商址智策 · SitePulse — ${escapeHtml(run.city)} ${escapeHtml(run.brand)} 选址决策报告</title>
  <style>
    body { font-family: "PingFang SC", "Microsoft YaHei", Inter, sans-serif; color: #0F172A; background: #F8FAFC; margin: 0; padding: 32px; line-height: 1.65; }
    .container { max-width: 920px; margin: 0 auto; background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 14px; padding: 36px 40px; box-shadow: 0 4px 16px rgba(15,23,42,0.06); }
    .header { display: flex; justify-content: space-between; align-items: flex-start; border-bottom: 2px solid #E2E8F0; padding-bottom: 20px; margin-bottom: 24px; }
    .badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; background: #EEF2FF; color: #4F46E5; }
    .kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-bottom: 24px; }
    .kpi { background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; padding: 14px; }
    .kpi-label { font-size: 12px; color: #64748B; }
    .kpi-value { font-size: 20px; font-weight: 700; color: #0F172A; margin-top: 4px; }
    table { width: 100%; border-collapse: collapse; margin: 16px 0 24px; font-size: 13px; }
    th { background: #F8FAFC; text-align: left; padding: 10px 12px; border-bottom: 2px solid #E2E8F0; color: #475569; }
    td { padding: 10px 12px; border-bottom: 1px solid #F1F5F9; }
    h2 { font-size: 17px; margin-top: 26px; color: #0F172A; border-left: 4px solid #4F46E5; padding-left: 10px; }
    .callout { background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; padding: 14px 16px; margin-top: 14px; font-size: 13px; color: #334155; }
    .footer { margin-top: 32px; padding-top: 16px; border-top: 1px solid #E2E8F0; font-size: 12px; color: #64748B; display: flex; justify-content: space-between; }
    @media print { body { background: #FFF; padding: 0; } .container { border: none; box-shadow: none; } }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <div class="badge">商址智策 · SitePulse 空间选址决策报告</div>
        <h1 style="margin: 10px 0 4px; font-size: 24px;">${escapeHtml(run.city)} · ${escapeHtml(run.brand)}（${escapeHtml(run.category)}）</h1>
        <div style="font-size: 13px; color: #64748B;">等时圈口径：${run.transport_mode === 'walking' ? '步行' : '驾车'} ${run.isochrone_minutes} 分钟 · 生成时间：${escapeHtml(new Date(run.created_at).toLocaleString('zh-CN'))}</div>
      </div>
      <div style="text-align:right">
        <div style="font-size:12px;color:#64748B">首选推荐点位</div>
        <div style="font-size:18px;font-weight:700;color:#059669;margin-top:4px">${escapeHtml(run.report.recommended_candidate_name)}</div>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="kpi-label">评估候选点位</div><div class="kpi-value">${run.candidates.length} 个</div></div>
      <div class="kpi"><div class="kpi-label">同城既有门店</div><div class="kpi-value">${run.stats.existing_store_count} 家</div></div>
      <div class="kpi"><div class="kpi-label">分析竞品样本</div><div class="kpi-value">${run.stats.total_competitors_analyzed} 家</div></div>
      <div class="kpi"><div class="kpi-label">高德 MCP/API 调用</div><div class="kpi-value">${run.stats.total_tool_calls} 次</div></div>
    </div>

    <h2>候选点位空间评估对比</h2>
    <table>
      <thead>
        <tr>
          <th style="text-align:center">排名</th>
          <th>候选点位</th>
          <th style="text-align:center">综合评分</th>
          <th style="text-align:center">净增量评分</th>
          <th style="text-align:center">毛客流指数</th>
          <th style="text-align:center">同城蚕食率</th>
          <th style="text-align:center">1km 竞品</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>

    <h2>AI 空间决策分析</h2>
    <div style="font-size:14px;color:#1E293B">${simpleMarkdownToHtml(run.report.markdown)}</div>

    <div class="callout"><strong>数据口径与局限性说明：</strong>${escapeHtml(run.report.methodology_and_caveats)}</div>
    <div class="callout"><strong>跨城市 / 跨品类可复用性说明：</strong>${escapeHtml(run.report.cross_city_transferability)}</div>

    <div class="footer">
      <span>商址智策 · SitePulse · 2026 高德空间智能开发者大赛</span>
      <span>Run ID: ${escapeHtml(run.run_id)} · 缓存命中 ${run.stats.cache_hits}/${run.stats.total_tool_calls}</span>
    </div>
  </div>
</body>
</html>`;

  const filename = `SitePulse_${run.city}_${run.brand}_${run.run_id.slice(0, 8)}.html`;
  triggerDownload(filename, html, 'text/html;charset=utf-8');
}
