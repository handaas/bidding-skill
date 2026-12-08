# 招投标机会挖掘与合规核查（bidding-skill）

基于公开招投标与企业采购数据的分析工具，面向企业招中标双视角画像、周期复购与直采商机核查、拟建项目追踪、合规关联初筛与招投标市场检索，输出交互式 HTML 看板、多工作表 Excel 跟进台账、Word 专报、Markdown 摘要与结构化 `data.json`。

## 一句话安装

```bash
pip install -r bidding-skill/requirements.txt
# （可选）配置远程服务专属环境变量；未配置时自动连接本地 handaas-mcp-server
export BIDDING_MCP_URL="https://mcp.handaas.com/bidding/bidding_bigdata"
export BIDDING_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `BIDDING_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 核心能力

- **招标画像与中标画像**：分别拆解甲方发包需求、预算区间、区域与拟建前置项目，以及乙方历史中标体量、增长走势与核心客户结构。
- **数据清洗与异常核查**：采集后自动执行跨平台转载去重、45 天同项目多阶段归并、异常短周期复购拦截、过期直采分离与金额量纲校验，并在报告中完整披露处理明细。
- **周期复购与潜在商机池**：融合拟建审批、在期直采与经核查有效的定期复购信号，按 P0/P1/P2 分级输出跟进建议与风险提示。
- **长期中标与股权关联初筛**：识别长期多次中标、代理机构高频共现及截标窗口异常；支持联动 1–4 级股权与董监高关系，区分同集团关联同标与外部疑点线索。
- **多形态离线交付**：交互式 HTML 内嵌离线静态 SVG，支持浅/深色切换、筛选、CSV 导出与 A4 打印；同步生成 Excel、Word、Markdown 与可选 PDF。

## 快速上手

### 1. 环境与连接自检

```bash
python3 bidding-skill/scripts/validate_config.py --allow-placeholders
python3 bidding-skill/scripts/mcp_client.py ping
```

### 2. 离线样例验通（不消耗接口额度）

`--dry-run` 仅使用内置示例数据验证脚本与渲染链路，不调用真实数据接口：

```bash
python3 bidding-skill/scripts/collect_data.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output-dir bidding-skill/output/dry_demo \
  --build
```

### 3. 真实企业全维分析（含可选 PDF 导出）

```bash
# 一步采集、清洗、建模并生成全部交付物
python3 bidding-skill/scripts/collect_data.py \
  --enterprise "中国建筑第八工程局有限公司" \
  --max-pages 1 \
  --output-dir bidding-skill/output/cscec8 \
  --build --pdf

# 如需分步执行或基于已有 data.json 重渲染
python3 bidding-skill/scripts/build_deliverables.py \
  --input bidding-skill/output/cscec8/data.json \
  --output-dir bidding-skill/output/cscec8 \
  --pdf
```

### 4. 行业市场检索与可选参数

- 行业/产品检索：`--search "智能制造" --min-amount 100 --bidding-region "广东省"`
- 关闭商机模块：`--no-opportunities`（或分别使用 `--no-potential` / `--no-purchase`）
- 关闭股权关联核查：`--no-deep-probe`
- 交付结果复检：`python3 bidding-skill/scripts/verify_gate.py --dir bidding-skill/output/cscec8`

## 交付物清单

| 文件 | 用途 |
| --- | --- |
| `标讯机会决策看板_<主体>.html` | 离线交互式 HTML 看板（支持筛选、CSV 导出与浏览器 A4 打印） |
| `招投标商机跟进台账_<主体>.xlsx` | 5–7 工作表 Excel 跟进台账（含跟进状态下拉、口径与术语说明） |
| `招投标商机与合规取证专报_<主体>.docx` | 可编辑 Word 专报（内嵌主要图表、双视角画像、商机与合规核查清单） |
| `标讯机会速报_<主体>.md` | 适合群聊与简报转发的 Markdown 摘要 |
| `data.json` | 清洗后的结构化数据与 `quality_report` 覆盖统计 |
| `标讯机会决策看板_<主体>.pdf` | 传入 `--pdf` 时由同一份 HTML 看板导出的 A4 PDF |
