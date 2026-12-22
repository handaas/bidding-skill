# 招投标多场景分析与合规核查（bidding-skill）

基于公开招投标与企业采购数据的多场景分析工具，覆盖**企业招中标双视角画像与商机挖掘**、**细分赛道 12 个月景气度与竞争格局**、**多竞品中标横向对标与客户穿透**、**招采合规与疑似围串标/带病中标专项核查**四大业务场景，按场景精准交付交互式 HTML 看板（企业标讯机会/细分赛道）、内嵌 2x 高清图表的可编辑 Word 专报、多工作表 Excel 台账与结构化 `data.json`。

## 核心能力与四大场景

- **场景一｜企业标讯机会与商机分析（默认 `opportunity` / `enterprise`）**：拆解甲方招标需求、预算与拟建前置项目，以及乙方中标体量、增长趋势与核心客户；融合周期复购与企业直采线索并自动拦截同日重复、短周期失真与过期公告。
- **场景二｜细分赛道市场景气度与竞争格局（`--mode market`）**：按连续 12 个月切片构建赛道真实月度景气曲线，配合四档金额区间统计、原生甲方机构类型归类、重点中标公告详情补齐真实中标额，输出**头部中标玩家排行与 CR3/CR5 集中度**。
- **场景三｜多竞品中标横向对标（`--compare`）**。支持 2–4 家同业对比。年度走势与金额分档使用公开汇总，终端甲方交集只统计明细中可确认的中标记录。台账分列候选、待核及更正终止公告。仅一家中标表示样本内可见，不能认定采购方与该企业存在独家关系。五项数据齐全且来源可核对时展示竞争力雷达。
- **场景四｜招采合规与疑似围串标专项核查（`--mode compliance`）**：纯风控取证视图（隐藏商机池），联动 1–4 级股权穿透、实际控制人、交叉董监高与司法执行/失信/限高数据，识别长期高频中标、铁三角绑定、集团内关联同标（《招投标法实施条例》第 34 条核查）及**涉司法执行/带病中标主体**。
- **场景化精准交付与质量校验**：企业标讯机会与细分赛道输出离线交互 HTML 看板（内嵌 ECharts SVG、场景摘要、关键数字和「数据洞察」、直接展开两个附录与 A4 打印样式）+ Word 专报 + Excel 台账 + `data.json`；多竞品对标与招采合规专项输出 Word 专报 + Excel 台账 + `data.json`。全部 Word 专报采用独立 A4 报告封面（首页隐藏页眉页脚，采用场景插图）与中文字体使用微软雅黑，语言设为 `zh-CN`，并由 `verify_gate.py` 内置交付校验项（含封面/字体/洞察/附录/防泄露及 HTML JS `node --check` 语法校验）自动验收。

## 一句话安装

### 给智能体的一句话安装指引（旷湖 SKILL 平台）

将下方整段复制给你的 AI 智能体，仅替换最后一行的 Token 即可完成安装、配置并按需正式执行真实查询：

```text
请帮我安装并配置 bidding-skill：
1. 阅读并遵循本 Skill 的 SKILL.md 与 README.md，仓库地址按网络环境二选一：
   国外环境：https://github.com/handaas/bidding-skill
   国内环境：https://gitee.com/handaas/bidding-skill
   按当前环境规范安装到实际包含 SKILL.md 的目录；保留已有配置，不默认全局注册。
2. 使用旷湖 SKILL 平台在线 MCP：配置 BIDDING_MCP_URL（默认地址 https://mcp.handaas.com/bidding/bidding_bigdata，平台返回地址优先）；不部署本地 MCP，不索要 INTEGRATOR_ID / SECRET_ID / SECRET_KEY。
3. 将下方提供的完整 BIDDING_MCP_TOKEN 仅作为本 Skill 专属环境变量 BIDDING_MCP_TOKEN 注入运行 Python 的进程，不要配置或复用其他共享或跨 Skill 令牌变量；环境变量必须真正到达该进程，原样保留逗号等字符，不拆分、不解码、不放进 URL、不手动加 Bearer，不写入仓库、README、SKILL.md、示例配置、报告或终端历史，也不回显 Token 或原始鉴权错误。
4. 按本指引正式执行真实查询：使用 collect_data.py --build 按业务场景生成 离线交互 HTML 看板、Word 专报（.docx）、Excel 台账（.xlsx）、结构化 data.json，并通过 verify_gate.py 完成交付质量验收。安装依赖后在 Skill 目录运行 scripts/install_charts.py 校验离线 ECharts（隔离网络可用 --from-dir 指定本地资源目录），生成离线图表需要 Node.js，Word 高清图谱嵌入需本机可用 Chromium / Chrome / Edge。
5. 仅返回脱敏结果：安装目录、服务连接与工具元数据状态、真实查询数据范围与交付文件路径；缺少地址或 Token 时明确指出缺失项。

BIDDING_MCP_TOKEN：<在此粘贴本人在旷湖 SKILL 平台获取的 bidding-skill 专属完整 Token>
```

### 命令行手动安装与环境变量配置

```bash
python3 -m pip install -r bidding-skill/requirements.txt
python3 bidding-skill/scripts/install_charts.py

# （可选）配置远程在线 MCP 服务地址与专属令牌；未配置时自动连接本地 handaas-mcp-server
export BIDDING_MCP_URL="https://mcp.handaas.com/bidding/bidding_bigdata"
export BIDDING_MCP_TOKEN="<你的专属令牌>"
```

独立检出时从 Skill 根目录运行同一组命令，路径去掉前面的 `bidding-skill/` 前缀即可。隔离网络可用 `python3 scripts/install_charts.py --from-dir <本地图表资源目录>` 校验并安装 ECharts 及许可证；图表生成和成品查看均支持离线。

> **令牌安全提示**：专属 `BIDDING_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 运行环境与接入说明

- **运行依赖**：Python 3.10+（核心依赖见 [requirements.txt](requirements.txt)）；Node.js（推荐当前 LTS，用于本地 ECharts 静态 SVG 预渲染及 HTML 内联脚本校验；查看已生成成品无需 Node.js）；Word 专报依赖 `python-docx` 与 `Pillow`（本地生成 A4 场景封面插图），2x 高清图表通过 Playwright Chromium 或本机 Chrome / Edge 确定性软件渲染；若尚未安装浏览器，可执行 `python3 -m playwright install chromium`。
- **远程在线接入（推荐）**：在运行 Python 的进程中注入 `BIDDING_MCP_URL` 与 `BIDDING_MCP_TOKEN`；客户端直接读取进程环境变量，不从 Skill 目录配置文件读取密钥。接入后可运行 `python3 scripts/validate_config.py --allow-placeholders` 与 `python3 scripts/mcp_client.py ping` 核验连通与工具元数据。
- **本地 STDIO 联调（可选）**：未配置远程 URL 时，通过 `scripts/mcp_server_wrapper.py` 自动拉起相邻仓库 `handaas-mcp-server` 下的专属服务；网关凭据保留在服务端 `.env` 中（可用 `HANDAAS_MCP_SERVER_ROOT` 与 `HANDAAS_UNIFIED_ENV` 指定路径），本 Skill 不读取、不复制、不打印密钥。
- **查询边界与质量口径**：传入 `--dry-run` 仅使用离线样例验证链路、不消耗接口额度；省略 `--dry-run` 且连接配置就绪时将发起真实业务查询。所有示例命令中的 `output/` 路径均为本机输出目录，不包含在远端 Git 仓库中；`data.json` 在 `data_source.quality_report` 中分列章节覆盖率（`section_coverage_pct`）、各范围明细覆盖（`detail_coverage`）与字段完整率（`field_completeness`），并在 `data_source.call_usage` 记录调用统计与 `BILLING_UNKNOWN` 保护状态；分页与断点环境变量支持 `HANDAAS_TAIL_PAGES`（0–10，调整满足条件时的尾页补采上限）、`HANDAAS_STRATIFIED_PAGES=1`（超百页大样本场景按位置分段抽样）、`HANDAAS_CHECKPOINT_BATCH`（同自然日同条件复用已校验分页断点，存放在本机 `output/.page-checkpoints/`）。
- **Word 跨平台版式与零截断门禁**：Word 专报采用场景化 A4 全出血封面、跨平台无衬线字体回退链（`微软雅黑` → `PingFang SC` / `Noto Sans CJK SC`，避免 macOS/Linux 字体变形）与分句完整性保护；每次构建由 `scripts/verify_gate.py` 自动核验文件组合、图文一致、括号闭合、无截断残尾与零内部工程术语泄露。

## 快速上手

### 1. 环境与连接自检

```bash
python3 bidding-skill/scripts/validate_config.py --allow-placeholders
python3 bidding-skill/scripts/mcp_client.py ping
```

### 2. 离线样例验通（不消耗接口额度）

```bash
# 企业标讯机会演练
python3 bidding-skill/scripts/collect_data.py --enterprise "示例科技有限公司" --dry-run --output-dir bidding-skill/output/dry_demo --build
# 细分赛道格局演练
python3 bidding-skill/scripts/collect_data.py --mode market --search "智算中心" --dry-run --output-dir bidding-skill/output/dry_mkt --build
# 多竞品对标演练
python3 bidding-skill/scripts/collect_data.py --compare "示例医疗,对照影像" --dry-run --output-dir bidding-skill/output/dry_cmp --build
# 招采合规专项演练
python3 bidding-skill/scripts/collect_data.py --mode compliance --enterprise "示例电网有限公司" --dry-run --output-dir bidding-skill/output/dry_comp --build
```

### 3. 四大真实场景一键出报告

```bash
# 1) 企业标讯机会分析（HTML + Word + Excel + data.json）
python3 bidding-skill/scripts/collect_data.py \
  --enterprise "中国建筑第八工程局有限公司" \
  --max-pages 5 --output-dir bidding-skill/output/bid_cscec8 --build

# 2) 细分赛道市场景气度与竞争格局（HTML + Word + Excel + data.json）
python3 bidding-skill/scripts/collect_data.py \
  --mode market --search "智算中心" \
  --page-size 50 --max-pages 6 --output-dir bidding-skill/output/bid_market_aicenter --build

# 3) 多竞品中标横向对标（Word + Excel + data.json）
python3 bidding-skill/scripts/collect_data.py \
  --compare "深圳迈瑞生物医疗电子股份有限公司,上海联影医疗科技股份有限公司" \
  --page-size 50 --max-pages 8 --output-dir bidding-skill/output/bid_compare_mindray_uih --build

# 4) 招采合规与疑似围串标专项核查（Word + Excel + data.json）
python3 bidding-skill/scripts/collect_data.py \
  --mode compliance --enterprise "国网江苏省电力有限公司" \
  --page-size 50 --max-pages 6 --probe-top 15 --output-dir bidding-skill/output/bid_compliance_sgcc_js --build
```

### 4. 重编译与复核交付质量

```bash
python3 bidding-skill/scripts/build_deliverables.py --input <输出目录>/data.json --output-dir <输出目录>
python3 bidding-skill/scripts/verify_gate.py --dir <输出目录>
```

## 最终交付物清单（按场景自适应）

**HTML 阅读顺序**　企业标讯先列拟建项目和仍在公告期内的采购线索，复购只计已核实记录。细分市场先交代统计期和标讯总量，金额分布注明有可比金额的项目范围。中标企业集中度与全市场统计分开解读。

默认不再产出独立 `.md` 或 `.pdf` 文件，各场景严格按以下矩阵交付；示例成品已同步整理在 [examples/README.md](examples/README.md)，点击右侧链接可直接快速查看：

| 场景模式 | 交互 HTML 看板 | Word 可编辑专报 | Excel 台账 | 结构化数据 | 快速查看示例 |
| --- | --- | --- | --- | --- | --- |
| 企业标讯机会（`opportunity` / 默认） | `标讯机会决策看板_<主体>.html` | `招投标商机与合规取证专报_<主体>.docx` | `招投标商机跟进台账_<主体>.xlsx` (7 Sheet) | `data.json` | [HTML](examples/bid_cscec8/标讯机会决策看板_中国建筑第八工程局有限公司.html) · [Word](examples/bid_cscec8/招投标商机与合规取证专报_中国建筑第八工程局有限公司.docx) · [Excel](examples/bid_cscec8/招投标商机跟进台账_中国建筑第八工程局有限公司.xlsx) · [JSON](examples/bid_cscec8/data.json) · [说明](examples/bid_cscec8/README.md) |
| 细分赛道格局（`market`） | `细分市场招采情况看板_<主体>.html` | `细分市场招采情况专报_<主体>.docx` | `细分市场招采台账_<主体>.xlsx` (6 Sheet) | `data.json` | [HTML](examples/bid_market_aicenter/细分市场招采情况看板_智算中心.html) · [Word](examples/bid_market_aicenter/细分市场招采情况专报_智算中心.docx) · [Excel](examples/bid_market_aicenter/细分市场招采台账_智算中心.xlsx) · [JSON](examples/bid_market_aicenter/data.json) · [说明](examples/bid_market_aicenter/README.md) |
| 多竞品对标（`compare`） | *不输出* | `竞品中标横向对标专报_<主体>.docx` | `竞品中标对标台账_<主体>.xlsx` (6 Sheet) | `data.json` | [Word](examples/bid_compare_mindray_uih/竞品中标横向对标专报_迈瑞_vs_联影.docx) · [Excel](examples/bid_compare_mindray_uih/竞品中标对标台账_迈瑞_vs_联影.xlsx) · [JSON](examples/bid_compare_mindray_uih/data.json) · [说明](examples/bid_compare_mindray_uih/README.md) |
| 招采合规专项（`compliance`） | *不输出* | `招采合规与疑似围串标专报_<主体>.docx` | `招采合规取证核查台账_<主体>.xlsx` (6 Sheet) | `data.json` | [Word](examples/bid_compliance_sgcc_js/招采合规与疑似围串标专报_国网江苏省电力有限公司.docx) · [Excel](examples/bid_compliance_sgcc_js/招采合规取证核查台账_国网江苏省电力有限公司.xlsx) · [JSON](examples/bid_compliance_sgcc_js/data.json) · [说明](examples/bid_compliance_sgcc_js/README.md) |

## 目录结构与延伸阅读

```text
bidding-skill/
├── README.md                      # 安装、配置与使用指南
├── PRODUCT_README.md              # 面向业务用户的产品介绍与场景说明
├── SKILL.md                       # 智能体使用契约、场景路由与写作规范
├── requirements.txt               # 本 Skill 独立运行依赖
├── agents/openai.yaml             # 智能体元数据定义
├── assets/config.example.json     # 脱敏示例配置
├── examples/                      # 四大业务场景示例交付物与说明（见 examples/README.md）
├── references/
│   ├── deliverable-spec.md        # 交付物规范与数据口径
│   └── mcp-tools-reference.md     # MCP 工具参考 — bidding-mcp-server
└── scripts/
    ├── collect_data.py            # 数据采集、清洗、建模与 data.json 生成
    ├── build_deliverables.py      # 按场景清单离线编译交付物
    ├── verify_gate.py             # 交付物结构、图文、零截断与防泄露门禁
    ├── install_charts.py          # 离线 ECharts 校验与安装
    ├── mcp_client.py              # 专属单域 MCP 客户端
    ├── validate_config.py         # 环境与配置自检
    └── mcp_server_wrapper.py      # 本地 STDIO 服务安全启动器
```

- [使用流程、意图路由与执行契约（SKILL.md）](SKILL.md)
- [产品介绍与业务场景说明（PRODUCT_README.md）](PRODUCT_README.md)
- [四大业务场景示例交付物总览（examples/README.md）](examples/README.md)
- [`bidding-skill` 交付物规范与数据口径](references/deliverable-spec.md)
- [MCP 工具参考 — bidding-mcp-server](references/mcp-tools-reference.md)
