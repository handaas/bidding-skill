# 报告输出 — 标讯大数据报告

本文件规定 `bidding-report` skill 产出的报告结构、质量底线与渲染工作流。所有产物遵循 `AGENTS.md` 的统一 JSON 骨架与本 skill 的领域裁剪。

## 默认展示模式与高价值交付物

`compose_report.py` 在产出向后兼容的 JSON + HTML + Markdown 报告同时，默认在同输出目录同步产出针对 **招投标项目机会挖掘** 场景的专属交付套件（可用 `--no-deliverables` 关闭）：

- **`招投标商机作战台账_<对象>.xlsx`**：5-Sheet CRM 作战台账（`总览与口径`、`定期复购潜在商机池`、`公告与拟建项目明细`、`采购方与标的区域聚合`、`分页覆盖与数据口径`），内含 Excel 动态公式（`COUNTA` / `SUM` / `COUNTIF`）与 CRM `跟进状态`（待核实 / 已立项 / 标书准备 / 已投标 / 暂不跟进）数据有效性下拉校验；缺失金额留空并在原始展示列标注 `-`，不把缺失金额视为 `0`。
- **`标讯机会雷达看板_<对象>.html`**：纯离线交互机会雷达大屏（Node 离线预渲染 4 幅 ECharts 静态 `<svg>` 图表 + 本地内嵌 ECharts JS 渐进增强，零外部 CDN），支持按公告类型、项目省份、最低金额、关键词与“仅看含金额”实时筛选并导出筛选 `.csv`，支持暗夜/晴空风格切换。
- **`标讯机会速报_<对象>.md`**：面向企业微信 / 飞书群分享的轻量商机速报。
- **`report.json` / `report.html` / `report.md`**：统一研究报告骨架（向后兼容上游审校与回归）。

`review_report.py --review` 在完成来源绑定 AI 审校并生成 `final/` 终稿时，自动联动重建上述三类专属交付物并更新 `deliverables` 字段。

## 两种报告模式

本 skill 支持两种模式（`--enterprise` 与 `--search` 互斥）：

1. **企业标讯报告**（`--enterprise`）：以企业为主体，调用中标/招标/采购统计 + 招投标明细 + 拟建项目。
2. **招投标市场检索报告**（`--search`）：以关键词 + 过滤条件检索招投标公告，不绑定企业主体。

## 报告结构（7 章）

1. **报告摘要**：分析对象、数据覆盖范围、核心发现、关键指标卡。
2. **查询对象与口径**：企业全称 / 检索关键词、匹配方式、数据范围、产品、局限。
3. **数据总览**：招投标参与记录、中标标的数、招标标的数、采购产品数、拟建项目数 / 检索命中数等指标卡。
4. **核心分析**（标讯专属子章节，由 `core_analysis.sections` 驱动渲染）：
   - 企业模式：中标标的分布、中标金额分布、中标区域分布、中标趋势；招标（同结构）；采购产品分布、采购区域分布；招投标参与明细；拟建项目。
   - 市场检索模式：招投标检索明细（公告标题 / 类型 / 项目类型 / 地区 / 时间 / 截止时间 / 项目编号）。
5. **代表性记录**：代表性招投标记录 Top N。
6. **特征与洞察**：结构化解读（招投标活跃度 / 中标标的集中度 / 招标需求方向 / 采购产品结构），每条含 `feature` / `evidence` / `interpretation`。
7. **数据口径与来源**：MCP server、数据产品、生成时间、是否 dry-run、是否市场检索模式。

## 质量底线

- 报告脱离 Skill 上下文也可独立阅读；正文只见标讯事实与结构化数据。
- 绝不出现工具名、入参（如 `matchKeyword=...`）、product_id、内部字段名、空表、调试信息。
- HTML 采用研究报告视觉风格：A4 风、灰色顶部条纹、蓝色报告横幅、左侧目录 / 范围侧栏、深蓝章节标题、深蓝表头、浅蓝斑马行、打印友好分页。
- 数据为空时明确说明数据范围 / 口径，不渲染空表、不臆造事实。
- 绝不打印 `secret_id` / `secret_key` / 签名 / token / 原始签名请求。
- 自动补全企业全称时，在报告口径中说明“由关键词模糊查询补全”。
- 市场检索模式须在口径中明确“按检索条件命中”，与企业主体统计区分。

### 数据格式约束（铁律）

以下约束适用于 compose_report.py 组装数据与 render_report.py 渲染输出的全过程：

1. **嵌套 JSON 字符串必须解析**：MCP 返回的某些字段（如 `regCapital`、`addressValue`、`subscriptionDetail`）可能是 JSON 字符串（例：`{"coinType":"人民币","value":430000000.0}`）。compose 层必须调用 `_unwrap_json_str()` / `_parse_reg_capital()` / `_flatten_addr()` 解析为可读文本（如"4.30 亿 人民币"、"浙江省杭州市滨江区..."）。绝不在报告正文、表格单元格或指标值中输出原始 JSON 字符串。

2. **section 标题必须用中文**：`core_analysis.sections` 数组中每个 section 的 `title` 字段必须使用中文（如"企业基本信息"、"对外投资"、"股东信息"）。`key` 字段用英文 snake_case 供程序索引，但 `title` 绝不可显示英文 key。即使缺少 sections 数组，渲染器回退逻辑也内置了 `_TITLE_MAP` 映射。

3. **指标值可读化**：所有 `metrics` 的 `value` 字段必须格式化为人类可读形式：
   - 金额：`10995210218.0` → `109.95 亿 人民币`（≥1 亿用亿，≥1 万用万）
   - 地址：嵌套 dict → 省+市+区拼接 或取 `value` 字段
   - 比率：`0.8858` → `88.58%`
   - 日期：保持 `yyyy-MM-dd` 格式
   - "-" 表示字段缺失（MCP 未返回）；`0` 表示真实为零

4. **企业画像指标提取**：有 fuzzy_search 的 skill 必须从返回的 record 中提取 `regCapitalValue` / `foundTime` / `operStatus` / `enterpriseType` / `legalRepresentative`，通过 `_enrich_metrics_with_profile()` 追加为指标卡。

5. **分布派生指标**：`_derive_core_metrics()` 从 core_analysis 各 section 计算分布指标（CR3 集中度、覆盖城市/平台/类目数、价格区间、正面占比等），确保指标总数 M ≥ 6。

## 内容口径与 AI 整理

- **分布截断**：`winbidStatList` / `tenderStatList` 常为前 N 项，`占比` 为全体占比。CR3 只能用占比合计，或注明“基准为返回项合计”；不得把返回项数量合计当全量分母。
- **样本范围**：金额合计、信息类型、采购方、角色来自当前展示明细时，名称/说明写“展示记录”并给出样本条数；缺失金额不作 0。
- **角色冲突**：公告类型与角色不一致时保留原值并提示核原文，不按公告类型反推角色或供应/采购身份。
- **拟建重复**：同项目多条审批/备案公告不合并删除；记录数不等于项目数，按名称+项目代码复核。原文摘录截断时标注。
- **趋势口径**：先按年份排序；当前年度未满全年时排除同比；并列峰值列全；不比较最老年度。
- **检索相关性**：命中数不是项目数/成交数；标题未命中标为需核正文；同题公告不按标题去重后当项目数。
- **内容整理**：正常 `build_payload` / `build_search_payload` 与 `--dry-run` 样例生成在写盘前自动调用 `apply_content_review(report)`；对既有 JSON 也可离线调用同一函数，只重算口径文案与集中度基准，不查询 MCP、不改原始记录。离线修订件写 `output/content-quality-review/<case>/`。

## AI 审校交付门禁（草稿 → final）

`compose_*` 正常生成与 `--dry-run` 只产出草稿：JSON 标记 `data_source.semantic_review.status=pending`，同名 HTML/Markdown 带“数据草稿（待AI语义审校）”提示，不能交付。`apply_content_review`/`organize_report` 是确定性整理，不是 AI 审校。

```bash
python scripts/review_report.py --input output/draft.json --request output/review-request.json
# 当前 AI 阅读请求中的 report 后写 output/ai-review.json
python scripts/review_report.py --input output/draft.json --review output/ai-review.json \
  --output output/final/report.json --report-output output/final/report.html
```

请求含 `source_sha256`、`report`、`visible_section_keys`、`instructions`、`response_fields`；响应：

```json
{
  "source_sha256": "<与请求一致>",
  "summary": [{"text": "逐句摘要", "sources": ["/core_analysis/..."], "kind": "fact"}],
  "normalizations": [{"sources": ["/core_analysis/..."], "category": "类别", "normalized": "规范表达", "evidence": "原文摘录", "reason": "理由"}],
  "insights": [{"feature": "特征", "evidence": "证据摘录", "interpretation": "解读", "sources": ["/metrics/0"]}]
}
```

- `source_sha256` 必须与请求一致；不一致须重新请求，不能沿用旧判断。
- `sources` 使用 JSON Pointer，只能指向本报告实际存在的 `/subject/…`、`/core_analysis/…`、`/metrics/…`、`/caliber/…`、`/data_source/…`、`/analysis_request/…`；`/core_analysis/sections`、`/data_source/semantic_review` 与旧 `abstract`/`summary`/`insights` 不是事实依据。
- 每项至少一个来源且不能重复路径；同一来源可支持多项判断；不能借其他企业、案例、记录或常识补本记录。
- `summary` 写 3–5 句有信息量的逐句摘要，`kind` 只能是 `fact`/`interpretation`/`limitation`；无数据依据只能写 `limitation`。`normalizations` 是独立视图，原文不改写；`evidence` 必填，由当前 AI 选择简洁可读的原文摘录作为“原文依据”列，并由同项 `sources` 支撑，完整原值仍保留在 draft/request 与来源 SHA 记录中；必须保留否定、最高、至少、至多、试用期、转正后、仅限、部分、疑似、待定、已失效等限定；不同主体、互斥金额或比例不能合并；没有实际归类需要时可为空；`insights` 的 `feature`、`evidence`、`interpretation` 都须由同一 `sources` 支撑；`evidence` 是实际 AI 写的简洁可读证据摘录，保留来源数字、单位与限定。
- 所有文本（含 `normalized`、`category`、`reason`、`evidence`、洞察）中的数字必须逐字出现在所引 values 中，不新造派生数字、不改精度；需要派生指标先在脚本计算再引用。
- 只使用本次数据，不调用 MCP/外部模型 API/新增查询。应用后 `status=reviewed` 并记录来源 SHA-256、原 `generated_at`、审校时间与判断证据；原查询时间和原件不变。`summary` 写入 `abstract`/`summary`/`executive_summary`，`normalizations` 写入 `core_analysis.ai_normalization`（独立表格），`insights` 写入 `insights`；原始字段不改写。

**展示与交付**：空板块连标题和目录一起隐藏，但只能影响展示，不能从 `quality_report` 分母抹去未覆盖维度或提高覆盖率；真实 `0`/`False` 保留，缺失/未查询不等于 0；失败只写口径限制，不推断“无风险”。AI 标准化/摘要是解释视图，不新增数据来源或覆盖率。核对最终 JSON/HTML/Markdown 后才交付；请求文件、草稿或手工润色件不算完成。

## 工作流

```bash
# 1. 干跑（不调真实 API，用样例数据组装报告骨架）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output output/bidding.json \
  --report-output output/bidding.html

# 2. 企业报告 + 渲染（需 MCP 连接就绪，产出 7-Sheet Excel + 雷达图谱 + 速报）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --probe-top 10 \
  --output output/bidding.json \
  --report-output output/bidding.html

# 可选禁用 L4 跨企业与风险穿透（仅做 L3 多次中标/铁三角与异常分析）
python scripts/compose_report.py --enterprise "示例科技有限公司" --no-deep-probe --output output/bidding_l3.json

# 3. 招投标市场检索
python scripts/compose_report.py \
  --search "智慧城市" \
  --bidding-region '[["福建省","厦门市"]]' \
  --bidding-type '["招标公告","中标公告"]' \
  --pub-start "2025-01-01" --pub-end "2025-12-31" \
  --min-amount 100 --max-amount 5000 \
  --report-output output/market.html

# 4. 重渲染已有 JSON
python scripts/render_report.py --input output/bidding.json --output output/bidding.html
python scripts/render_report.py --input output/bidding.json --output output/bidding.md
```

返回：JSON 路径、HTML 路径、Markdown 路径，以及企业全称映射 / 检索条件与数据口径摘要。

审校复核：完整保留有来源的摘要句子及采集层“数据缺口／主体解析受阻”提示；重审不得引用 `/core_analysis/ai_normalization` 等既有 AI 视图作为原始证据。HTML 与 Markdown 应使用一致的样本数量、趋势顺序及数据列，单元格中的竖线和换行不得破坏表格结构。
