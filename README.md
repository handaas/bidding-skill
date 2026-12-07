# 招投标机会挖掘与决策分析 Skill（`bidding-skill` V2）

> 基于 HandaaS 公开招投标大数据 MCP，采用 **V2 高质量交付物驱动架构**，输出**单一旗舰双态 HTML（交互决策看板 + 原生 A4 打印/PDF）+ CRM 级 Excel 作战台账 + 可编辑 Word 会审专报 + IM 决策速报 + 结构化 `data.json`**，全面适配 Antigravity、WorkBuddy、Claude Code、Codex、Cursor 等多宿主智能体。

## 一句话安装

```bash
# 将 bidding-skill 目录放入宿主 Agent 的 skills 目录并安装依赖：
pip install -r bidding-skill/requirements.txt
# （可选）配置远端 MCP 专属环境变量；未配置时自动连接本地 handaas-mcp-server
export BIDDING_MCP_URL="https://mcp.handaas.com/bidding/bidding_bigdata"
export BIDDING_MCP_TOKEN="<你的专属令牌>"
```


> **令牌安全提示**：专属 `*_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，请勿写入 URL、代码仓库、日志或对话记录中，如发生泄露请立即轮换。
## 核心能力（V2 旗舰架构）

- **招标画像 × 中标画像双视角**：左侧拆解甲方发包需求/预算/区域/拟建前置信号，右侧剖析乙方交付优势/增长态势/大客户客群，顶部直观力量对比条 + 单侧精读切换。
- **数据问题发现以及处理方式**：MCP 采集后第一步自动完成跨平台转载去重、45 天多阶段归并、异常超短/不均衡周期拦截、过期直采分离与量纲校验，审计漏斗 + 卡片透明披露。
- **AI 潜在机会综合研判与排雷**：先排雷剔除伪高频与失效线索，再融合在期直采、拟建审批、可信复购与双侧画像，输出 P0/P1/P2 分级行动策略卡，并支持宿主 AI 注入 `ai_insights.json` 深度增强。
- **深度取证（L3 + L4）**：识别长期多次中标黏性、代理铁三角与时序门槛异常；按需穿透 1–4 级股权/高管关系，区分《招投标法实施条例》第 34 条集团内关联同标与外部疑似串标；单连接器环境下 0ms 自动平滑降级。
- **结论重点突出 + 双态打印完美**：7 类语义关键词高亮（数字/品目/正向/风险/合规/行动/标签），浏览器交互支持浅/深色、筛选与导出 CSV，打印/PDF 自动展开全部面板按 A4 出版级分页。

## 快速上手

### 1. 环境与连接自检

```bash
python3 bidding-skill/scripts/validate_config.py --allow-placeholders
python3 bidding-skill/scripts/mcp_client.py ping
```

### 2. 离线样例 5 秒验通（不消耗 MCP 额度）

```bash
python3 bidding-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir bidding-skill/output/v2/dry_demo \
  --build
```

### 3. 真实企业全维分析（含宿主 AI 深化研判）

```bash
# Step 1: 采集、清洗并建模
python3 bidding-skill/scripts/collect_data.py \
  --enterprise "中国建筑第八工程局有限公司" \
  --max-pages 1 \
  --output bidding-skill/output/v2/cscec8/data.json

# Step 2 (可选): 宿主 AI 阅读 data.json 后生成 ai_insights.json

# Step 3: 一键编译全套 V2 交付物 + 质量门禁（加 --pdf 同步导出 A4 PDF）
python3 bidding-skill/scripts/build_deliverables.py \
  --input bidding-skill/output/v2/cscec8/data.json \
  --output-dir bidding-skill/output/v2/cscec8 \
  --pdf
```

### 4. 按需裁剪模块（未选即隐藏，零空壳）

- 关闭商机模块：`--no-opportunities`（或细粒度 `--no-potential` / `--no-purchase`）
- 关闭 L4 跨工商穿透：`--no-deep-probe`
- 行业/市场检索模式：`--search "智能制造" --min-amount 100`

## V2 交付物清单

| 文件 | 用途 |
| --- | --- |
| `标讯机会决策看板_<主体>.html` | 唯一旗舰双态 HTML（交互看板 + 原生 `@media print` A4 打印排版，离线内嵌 SVG） |
| `招投标商机作战台账_<主体>.xlsx` | 5–7 Sheet CRM 作战台账（含跟进状态下拉、条件配色、口径与术语 Sheet） |
| `招投标商机与合规取证专报_<主体>.docx` | 可编辑 Word 会审与合规核查专报（独立首页决策封面、2× 高清内嵌全部可视化图表、机构级 A4 排版、语义高亮与会审清单） |
| `标讯机会速报_<主体>.md` | 企微/飞书群聊直发速报（关键词加粗、双侧画像与排雷后高优建议） |
| `data.json` | 完整清洗事实、建模结果与 `quality_report` 结构化数据包 |
| `标讯机会决策看板_<主体>.pdf` | 传入 `--pdf` 时由同一旗舰 HTML 导出的出版级 A4 PDF |
