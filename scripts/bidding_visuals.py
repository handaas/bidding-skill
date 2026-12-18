#!/usr/bin/env python3
"""Unified rich visual component renderers for all bidding-skill sections.

Provides cohesive, executive-grade HTML/SVG/Markdown modules shared by both the
offline Interactive Opportunity Radar Cockpit (`deliver_radar.py`) and the formal
A4 Research Report (`render_report.py`), with full light/dark-mode & print support:
  1. Formal 「口径与边界」 Bento Card (数据范围 / 参考依据 / 需要注意的点)
  2. 「数据问题发现以及处理方式」 Audit Funnel + Issue-Action Remediation Cards
  3. 「AI 潜在机会分析与商机池」 Signal Purification Funnel, P0/P1/P2 Play Cards,
     Repeat-Cycle Timeline Cards, Active vs Expired Direct Purchases & Trap Quarantine
  4. 「深度取证」 Visual Evidence Chains, Repeat-Win Share Bars & Tabbed Views
  5. 「活跃采购方聚类」 Clickable Ranked Buyer Cards (filters ledger in radar mode)
"""
from __future__ import annotations

import html
import re
from typing import Any, Dict, List, Mapping, Sequence


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else "-"), quote=True)


_LEGACY_BUCK_PASSING_REPLACEMENTS = (
    (
        "明细含未完整采集的来源，数量与范围详见查询口径；不能据此推断总体。",
        "明细部分展示按分页范围获取的近期核心样本，具体覆盖条数与统计口径详见「口径与边界」。",
    ),
    ("；不能据此推断总体。", "。"),
    ("不能据此推断总体。", ""),
    ("不能据此推断总体", ""),
    (
        "，严禁将样本金额当作企业全量营收",
        "；金额指标为展示样本已披露金额统计，企业全量体量请结合公开历史趋势总量综合研判",
    ),
)


_MCP_JARGON_PATTERNS = (
    (re.compile(r"\btrademark-(?:mcp(?:-server)?|公开数据源)\b", re.I), "公开商标记录"),
    (re.compile(r"\bpatent-(?:mcp(?:-server)?|公开数据源)\b", re.I), "公开专利记录"),
    (re.compile(r"\bqualification-(?:mcp(?:-server)?|公开数据源)\b", re.I), "公开资质记录"),
    (re.compile(r"\b[a-z]+(?:-[a-z]+)*-mcp-server(?:（[^）]*）)?", re.I), "专项公开数据服务"),
    (re.compile(r"\b[a-z]+(?:-[a-z]+)*-公开数据源\b", re.I), "公开数据记录"),
    (re.compile(r"(?:单\s*MCP\s*内化|单\s*MCP)", re.I), "专项数据"),
    (re.compile(r"MCP\s*首步(?:数据)?质检(?:清洗)?", re.I), "首步数据核查"),
    (re.compile(r"MCP\s*实采", re.I), "公开数据实采"),
    (re.compile(r"来源\s*MCP", re.I), "数据来源"),
    (re.compile(r"跨\s*([\u4e00-\u9fa5/与及]+?)\s*MCP\s*", re.I), r"\1交叉"),
    (re.compile(r"跨\s*MCP\s*", re.I), "多维交叉"),
    (re.compile(r"\bMCP\b", re.I), "公开数据源"),
)


_SKILL_META_PATTERNS = (
    (re.compile(r"智能模式识别[:：]?\s*"), ""),
    (re.compile(r"当前自动启用\s*"), ""),
    (re.compile(r"，?自动启用[^，。；\n]{2,18}模式，?"), "，"),
    (re.compile(r"（自动路由依据：[^）]*）"), ""),
    (re.compile(r"\s*｜\s*识别依据：自动识别[^\n<]*"), ""),
    (re.compile(r"自动识别为"), "匹配为"),
    (re.compile(r"本服务内化的?"), "专项"),
    (re.compile(r"单独运行\s+[a-z]+(?:-[a-z]+)+-skill", re.I), "单独检索"),
    (re.compile(r"结合\s+[a-z]+(?:-[a-z]+)+-skill", re.I), "开展专项尽调"),
    (re.compile(r"[（(][a-z/]+-[a-z]+-skill[）)]", re.I), ""),
    (re.compile(r"\b[a-z]+(?:-[a-z]+)+-skill\b", re.I), "专项核查"),
    (re.compile(r"(?:未在)?本\s*Skill\s*(?:未查询|全面核验|全面查询)", re.I), "未纳入本次核查范围"),
    (re.compile(r"[（(]本\s*skill\s*未查询[）)]", re.I), "（未纳入本次核查范围）"),
    (re.compile(r"本\s*Skill\s*绝不", re.I), "本报告不"),
    (re.compile(r"，?如需可联动专项\s*Skill", re.I), "，可按需开展专项核查"),
    (re.compile(r"[，,]?\s*建议\s*--max-pages\s*\d+\s*扩样", re.I), "，建议扩大样本覆盖范围"),
    (re.compile(r"[，,]?\s*建议(?:扩大[^\n，。；]{0,10}至)?\s*--max-pages\s*\d+", re.I), "，建议按需补充核验"),
    (re.compile(r"[（(]--max-pages\s*\d+[）)]", re.I), ""),
    (re.compile(r"(?:可提高|请使用|可通过)\s*--max-pages(?:\s*\d+|\s*参数)?(?:\s*或更高预算)?(?:\s*扩展)?", re.I), "可按需补充核验"),
    (re.compile(r"--max-pages(?:\s*\d+)?", re.I), "分页采样范围"),
    (re.compile(r"（(?:招投标市场关键词检索模式|企业主体全维度分析模式)）"), ""),
)


def sanitize_scope_copy(val: Any) -> str:
    """Replace legacy defensive/buck-passing disclaimer fragments and internal MCP jargon with crisp, factual scope copy."""
    txt = str(val if val is not None else "-")
    for old, new in _LEGACY_BUCK_PASSING_REPLACEMENTS:
        if old in txt:
            txt = txt.replace(old, new)
    if "mcp" in txt.lower():
        for rx, repl in _MCP_JARGON_PATTERNS:
            txt = rx.sub(repl, txt)
    for rx, repl in _SKILL_META_PATTERNS:
        txt = rx.sub(repl, txt)
    return txt


# Single-pass, non-overlapping semantic highlight regex for conclusion prose.
# Applied strictly AFTER html.escape() so tags never nest and raw values stay intact.
_HL_PATTERN = re.compile(
    r"(?P<tag>【[^】]{2,36}】)"
    r"|(?P<risk>"
    r"(?:拦截|剔除|隔离|移出)\s*\d[\d,]*(?:\.\d+)?\s*(?:条|项|家|处|组)?"
    r"|(?:已过期(?:\s*\d[\d,]*\s*天)?|已截止|已超过报名截止日|超短间隔|同日重复|0\s*天|不足\s*15\s*天|低可信(?:（[^）]{1,18}）)?|依据不足的周期估计|失真预测|失真|伪高频|自动降级|移出高优商机|移出活跃(?:机会|线索)池|失效线索|同集团关联单位同标|不可直接采信)"
    r"|(?:下降|回落|缩减)\s*\d[\d,]*(?:\.\d+)?%"
    r"|阶段回落|小幅回调"
    r")"
    r"|(?P<up>"
    r"(?:增长|上升|提升)\s*\d[\d,]*(?:\.\d+)?%"
    r"|明显扩张|温和增长|高可信(?:（[^）]{1,18}）)?|在期有效|跟踪立项进度|立即跟进|优先推进|已核查处理|实质可跟进信号|经核查可用|竞争壁垒最高|显著交付优势|招中标双向均衡活跃型主体|中标供应主导|对外招标主导型甲方|高频规模化采购甲方|全国/区域领军型高频中标方"
    r")"
    r"|(?P<warn>"
    r"中可信(?:（[^）]{1,18}）)?|需人工复核|间隔不均衡|《[^》]{4,24}》第?\d*条?"
    r"|公开性边界|采样边界提示|金额与空值口径|重复与多阶段公告|适用场景|金额与样本边界|异常与重复公告影响|使用边界"
    r")"
    r"|(?P<kw>「[^」]{1,42}」)"
    r"|(?P<act>"
    r"合格供应商名录|供应商入库|技术标前置对接|前置对接|技术规格书|二次配套分包|联合体协同|联合体投标|备选二供|降本替代|同类客户的采购情况|标准化报价单|人工核实"
    r")"
    r"|(?P<num>"
    r"(?:CR\d|P[012](?:/P[012])?|L[34]|Q[1-4])(?:\s*[≈约]\s*\d+(?:\.\d+)?%?)?"
    r"|\d{4}-\d{2}-\d{2}(?:\s*[至–-]\s*\d{4}-\d{2}-\d{2})?"
    r"|\d{4}\s*[–-]\s*\d{4}"
    r"|\d{4}\s*年"
    r"|(?:约\s*)?\d[\d,]*(?:\.\d+)?(?:/\d[\d,]*)?(?:\s*[–-]\s*\d[\d,]*(?:\.\d+)?)?\s*(?:亿元|万元|%|项|条|家|次|个年度|个月|天|省区|地区|处|组)"
    r")"
)


def highlight_conclusion_html(val: Any) -> str:
    """Highlight key numbers, entities, trend/risk signals & action anchors in conclusion prose."""
    escaped = _esc(sanitize_scope_copy(val))
    if not escaped or escaped == "-":
        return escaped

    def _repl(m: re.Match[str]) -> str:
        kind = m.lastgroup or "num"
        txt = m.group(0)
        return f'<span class="hl-{kind}">{txt}</span>'

    return _HL_PATTERN.sub(_repl, escaped)


def highlight_conclusion_markdown(val: Any) -> str:
    """Emphasize key numbers, entities & risk/action phrases cleanly in Markdown conclusions."""
    raw = sanitize_scope_copy(val)
    if not raw or raw == "-":
        return raw

    def _repl(m: re.Match[str]) -> str:
        txt = m.group(0)
        return f"**{txt}**"

    return _HL_PATTERN.sub(_repl, raw)


def _confidence_dots(cred: str) -> str:
    """Render a 5-dot visual confidence gauge next to credibility label."""
    s = str(cred or "")
    if "低可信" in s or "异常" in s:
        filled, col = 1, "#dc2626"
    elif "高可信" in s and "中高" not in s:
        filled, col = 5, "#16a34a"
    elif "中高" in s:
        filled, col = 4, "#0284c7"
    elif "中可信" in s:
        filled, col = 3, "#d97706"
    else:
        filled, col = 3, "#64748b"
    dots = "".join(
        f'<span class="bv-dot" style="background:{col if i < filled else "var(--bv-dot-off, #cbd5e1)"};"></span>'
        for i in range(5)
    )
    return f'<span class="bv-conf" title="{_esc(s)}">{dots}<span>{_esc(s or "中可信")}</span></span>'


def _prio_meta(prio: str) -> tuple[str, str, str]:
    """Return (css_class, accent_hex, short_code) for P0/P1/P2 priority."""
    p = str(prio or "")
    if p.startswith("P0"):
        return ("bv-p0", "#dc2626", "P0")
    if p.startswith("P1"):
        return ("bv-p1", "#1d4ed8", "P1")
    return ("bv-p2", "#0f766e", "P2")


def _notice_type_badge_class(info_type: str) -> str:
    t = str(info_type or "")
    if "中标" in t or "成交" in t:
        return "bv-t-win"
    if "候选" in t:
        return "bv-t-cand"
    if "拟建" in t:
        return "bv-t-plan"
    if any(k in t for k in ("更正", "变更", "答疑", "流标", "废标")):
        return "bv-t-warn"
    return "bv-t-tender"


def _render_chain_nodes(chain: str) -> str:
    """Turn text evidence chain 'A ↔ B → C' into crisp visual node chips."""
    raw = str(chain or "-").strip()
    if not raw or raw == "-":
        return '<span class="bv-muted">-</span>'
    parts = re.split(r"\s*(?:──+|->|→|↔|⇄|←)\s*", raw)
    if len(parts) <= 1:
        return f'<span class="bv-chain-chip">{_esc(raw)}</span>'
    chips = []
    for idx, part in enumerate(parts):
        p = part.strip()
        if not p:
            continue
        if idx > 0:
            chips.append('<span class="bv-chain-arrow">→</span>')
        is_rel = p.startswith("[") and p.endswith("]")
        cls = "bv-chain-rel" if is_rel else "bv-chain-node"
        chips.append(f'<span class="{cls}">{_esc(p.strip("[]"))}</span>')
    return f'<div class="bv-chain">{"".join(chips)}</div>'


def render_bidding_visuals_css(*, variant: str = "radar") -> str:
    """Cohesive CSS shared across 口径与边界, 数据问题, AI机会, 深度取证, and 采购方聚类."""
    if variant == "report":
        return """
/* --- Semantic Conclusion Highlights (Institutional Report) --- */
.hl-tag{font-weight:800;color:#003b71;background:#e2eefb;border:1px solid #bfdbfe;padding:0 5px;border-radius:4px;margin-right:2px;}
.hl-num{font-weight:800;color:#003b71;font-variant-numeric:tabular-nums;}
.hl-kw{font-weight:700;color:#0f172a;background:#e8f2fc;padding:0 4px;border-radius:3px;}
.bv-play-act .hl-kw,.dp-action .hl-kw{background:rgba(255,255,255,.84);border:1px solid rgba(2,132,199,.25);}
.hl-up{font-weight:800;color:#15803d;background:#dcfce7;padding:0 4px;border-radius:3px;}
.hl-warn{font-weight:800;color:#b45309;background:#fef3c7;padding:0 4px;border-radius:3px;}
.hl-risk{font-weight:800;color:#b91c1c;background:#fee2e2;padding:0 4px;border-radius:3px;}
.hl-act{font-weight:800;color:#0369a1;border-bottom:1.5px solid #38bdf8;padding-bottom:0.5px;}
/* --- Unified Bidding Visual Sections (Formal Report A4) --- */
.bv-wrap{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;--bv-dot-off:#cbd5e1;}
.bv-note{background:#f8fafc;border:1px solid #dbe5f0;border-left:3px solid #64748b;border-radius:5px;padding:7px 11px;font-size:11.5px;color:#475569;line-height:1.58;margin:8px 0 10px;}
.bv-note strong{color:#0f172a;}
.bv-bento-caliber{display:flex;flex-direction:column;gap:10px;margin:6px 0 12px;}
.bv-cal-top{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-cal-box{background:#f8fafc;border:1px solid #cbd9ea;border-radius:6px;padding:11px 13px;border-top:3px solid #003b71;break-inside:avoid;}
.bv-cal-box.ref{border-top-color:#0284c7;}
.bv-cal-k{font-size:12px;font-weight:800;color:#003b71;margin-bottom:5px;display:flex;align-items:center;gap:6px;}
.bv-cal-box.ref .bv-cal-k{color:#0369a1;}
.bv-cal-v{font-size:12px;color:#334155;line-height:1.65;}
.bv-cal-attn{background:#fffbeb;border:1px solid #fde68a;border-left:4px solid #d97706;border-radius:6px;padding:11px 13px;break-inside:avoid;}
.bv-cal-attn .bv-cal-k{color:#92400e;}
.bv-attn-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:6px;}
.bv-attn-item{background:#fff;border:1px solid #fde68a;border-radius:5px;padding:7px 9px;font-size:11.5px;color:#451a03;display:flex;gap:7px;align-items:flex-start;line-height:1.5;}
.bv-attn-num{background:#d97706;color:#fff;font-size:10px;font-weight:800;border-radius:4px;padding:1px 5px;flex-shrink:0;margin-top:2px;}

.bv-funnel{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:10px;}
.bv-fcard{background:#f8fafc;border:1px solid #cbd9ea;border-radius:6px;padding:8px 10px;border-left:3px solid #003b71;}
.bv-fcard.ok{border-left-color:#16a34a;} .bv-fcard.info{border-left-color:#0284c7;} .bv-fcard.warn{border-left-color:#d97706;} .bv-fcard.danger{border-left-color:#dc2626;}
.bv-flbl{font-size:10.5px;color:#64748b;font-weight:600;}
.bv-fval{font-size:17px;font-weight:800;color:#0f172a;margin:2px 0;}
.bv-fcard.ok .bv-fval{color:#15803d;} .bv-fcard.info .bv-fval{color:#0369a1;} .bv-fcard.warn .bv-fval{color:#b45309;} .bv-fcard.danger .bv-fval{color:#b91c1c;}
.bv-fsub{font-size:10px;color:#64748b;}

.bv-issue-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-issue-card{background:#fff;border:1px solid #cbd9ea;border-radius:6px;padding:10px 12px;break-inside:avoid;display:flex;flex-direction:column;gap:7px;}
.bv-issue-head{display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;}
.bv-issue-title{font-size:12.5px;font-weight:800;color:#0f172a;}
.bv-issue-badge{background:#dcfce7;color:#166534;padding:1px 8px;border-radius:4px;font-size:10px;font-weight:700;}
.bv-issue-split{display:grid;grid-template-columns:1fr;gap:6px;}
.bv-issue-find{background:#fff7ed;border-left:3px solid #ea580c;border-radius:4px;padding:6px 9px;font-size:11.5px;color:#431407;line-height:1.5;}
.bv-issue-fix{background:#f0fdf4;border-left:3px solid #16a34a;border-radius:4px;padding:6px 9px;font-size:11.5px;color:#14532d;line-height:1.5;}

.bv-ai-hero{background:#f7faff;border:1px solid #cbd9ea;border-left:4px solid #0284c7;border-radius:6px;padding:12px 14px;margin-bottom:12px;break-inside:avoid;}
.bv-ai-head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;}
.bv-ai-pill{background:#003b71;color:#fff;padding:3px 10px;border-radius:4px;font-size:11px;font-weight:700;}
.bv-ai-exec{font-size:12.5px;font-weight:600;color:#0f172a;line-height:1.65;margin-bottom:8px;}
.bv-purify{background:#fff;border:1px solid #d5e2f2;border-radius:6px;padding:8px 10px;margin-top:6px;}
.bv-purify-head{display:flex;justify-content:space-between;font-size:11px;font-weight:700;margin-bottom:5px;flex-wrap:wrap;gap:6px;}
.bv-purify-bar{display:flex;height:11px;border-radius:999px;overflow:hidden;background:#e2e8f0;}
.bv-purify-good{background:linear-gradient(90deg,#16a34a,#22c55e);}
.bv-purify-bad{background:linear-gradient(90deg,#f59e0b,#ef4444);}
.bv-warn-box{background:#fffbeb;border:1px solid #fcd34d;border-radius:6px;padding:8px 11px;font-size:11.5px;color:#92400e;margin-bottom:10px;}
.bv-warn-box ul{margin:4px 0 0;padding-left:18px;}
.bv-play-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:12px;}
.bv-play-card{background:#fff;border:1px solid #cbd9ea;border-radius:6px;overflow:hidden;display:flex;flex-direction:column;break-inside:avoid;}
.bv-play-top{padding:9px 12px;border-bottom:1px solid #e2e8f0;background:#f8fafc;display:flex;flex-direction:column;gap:4px;}
.bv-play-card.bv-p0{border-top:3px solid #dc2626;} .bv-play-card.bv-p1{border-top:3px solid #003b71;} .bv-play-card.bv-p2{border-top:3px solid #0f766e;}
.bv-play-meta-row{display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;}
.bv-pbadge{padding:2px 8px;border-radius:4px;font-size:10.5px;font-weight:800;}
.bv-p0 .bv-pbadge{background:#fee2e2;color:#991b1b;} .bv-p1 .bv-pbadge{background:#dbeafe;color:#1e40af;} .bv-p2 .bv-pbadge{background:#ccfbf1;color:#115e59;}
.bv-play-title{font-size:13px;font-weight:800;color:#0f172a;}
.bv-play-target{font-size:11px;color:#475569;}
.bv-play-body{padding:10px 12px;display:flex;flex-direction:column;gap:7px;flex:1;font-size:11.5px;line-height:1.55;}
.bv-play-ev{background:#f8fafc;border-left:3px solid #94a3b8;border-radius:4px;padding:6px 8px;color:#334155;}
.bv-play-act{background:#eff6ff;border-left:3px solid #0284c7;border-radius:4px;padding:6px 8px;color:#1e3a8a;font-weight:600;}
.bv-play-risk{background:#fffbeb;border-radius:4px;padding:5px 8px;color:#92400e;font-size:11px;}
.bv-conf{display:inline-flex;align-items:center;gap:3px;font-size:10.5px;color:#475569;font-weight:600;}
.bv-dot{width:6px;height:6px;border-radius:50%;display:inline-block;}
.bv-trap-grid{display:grid;grid-template-columns:1fr;gap:8px;}
.bv-trap-card{background:#fff5f5;border:1px solid #fecaca;border-left:4px solid #dc2626;border-radius:6px;padding:9px 12px;font-size:11.5px;break-inside:avoid;}
.bv-trap-head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;}
.bv-trap-strike{text-decoration:line-through;color:#991b1b;background:#fee2e2;padding:1px 7px;border-radius:4px;font-size:10.5px;}
.bv-trap-reason{color:#7f1d1d;margin:3px 0;}
.bv-trap-fix{color:#334155;font-size:11px;}
.bv-gloss-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;}
.bv-gloss-item{background:#f8fafc;border:1px solid #dbe5f0;border-left:3px solid #003b71;border-radius:6px;padding:8px 11px;font-size:11.5px;line-height:1.55;break-inside:avoid;}
.bv-gloss-term{font-weight:800;color:#003b71;margin-bottom:3px;font-size:12px;}
.bv-gloss-def{color:#334155;}
@media (max-width:820px){.bv-cal-top,.bv-attn-grid,.bv-funnel,.bv-issue-grid,.bv-play-grid,.bv-gloss-grid{grid-template-columns:1fr;}}
"""

    # variant == "radar" (light + dark mode + interactive tabs & hover states)
    return """
/* --- Semantic Conclusion Highlights (Interactive Radar Light & Dark) --- */
.hl-tag{font-weight:800;color:var(--navy);background:var(--badge);border:1px solid var(--border);padding:1px 6px;border-radius:5px;margin-right:2px;}
body.theme-dark .hl-tag{color:#93c5fd;border-color:#1e3a5f;}
.hl-num{font-weight:800;color:var(--navy);font-variant-numeric:tabular-nums;}
body.theme-dark .hl-num{color:#7dd3fc;}
.hl-kw{font-weight:700;color:var(--ink);background:var(--badge);padding:1px 5px;border-radius:4px;}
.bv-play-act .hl-kw,.dp-action .hl-kw{background:rgba(255,255,255,.82);border:1px solid rgba(2,132,199,.28);}
body.theme-dark .bv-play-act .hl-kw,body.theme-dark .dp-action .hl-kw{background:rgba(15,23,42,.62);border-color:rgba(56,189,248,.35);}
.hl-up{font-weight:800;color:#15803d;background:#dcfce7;padding:1px 5px;border-radius:4px;}
body.theme-dark .hl-up{color:#86efac;background:rgba(22,163,74,.22);}
.hl-warn{font-weight:800;color:#b45309;background:#fef3c7;padding:1px 5px;border-radius:4px;}
body.theme-dark .hl-warn{color:#fde68a;background:rgba(217,119,6,.24);}
.hl-risk{font-weight:800;color:#b91c1c;background:#fee2e2;padding:1px 5px;border-radius:4px;}
body.theme-dark .hl-risk{color:#fca5a5;background:rgba(220,38,38,.24);}
.hl-act{font-weight:800;color:var(--accent);border-bottom:1.5px solid var(--accent);padding-bottom:0.5px;}
/* --- Unified Bidding Visual Sections (Interactive Radar Cockpit) --- */
.bv-wrap{--bv-dot-off:var(--border);}
.bv-sec-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;padding-bottom:10px;margin-bottom:12px;border-bottom:1px solid var(--border);}
.bv-sec-title-row{display:flex;align-items:center;gap:9px;flex-wrap:wrap;}
.bv-sec-num{display:inline-flex;align-items:center;justify-content:center;min-width:28px;height:24px;padding:0 7px;border-radius:6px;background:var(--navy);color:#fff;font-size:12px;font-weight:800;font-variant-numeric:tabular-nums;}
.bv-sec-h2{margin:0;font-size:15.5px;font-weight:800;color:var(--ink);}
.bv-sec-sub{margin:4px 0 0 37px;font-size:12px;color:var(--muted);line-height:1.5;}
.bv-note{background:var(--bg);border:1px solid var(--border);border-left:3px solid var(--accent);border-radius:7px;padding:8px 12px;font-size:11.5px;color:var(--muted);line-height:1.58;margin:8px 0 12px;}
.bv-note strong{color:var(--ink);}
.bv-gloss-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-gloss-item{background:var(--bg);border:1px solid var(--border);border-left:3px solid var(--navy);border-radius:8px;padding:10px 12px;font-size:12px;line-height:1.58;}
.bv-gloss-term{font-weight:800;color:var(--navy);margin-bottom:3px;font-size:12.5px;}
body.theme-dark .bv-gloss-term{color:#93c5fd;}
.bv-gloss-def{color:var(--ink);}
.bv-quicknav{position:sticky;top:0;z-index:20;background:var(--card);border-bottom:1px solid var(--border);padding:8px 20px;box-shadow:0 2px 10px rgba(15,23,42,.06);}
.bv-quicknav-inner{max-width:1340px;margin:0 auto;display:flex;gap:8px;flex-wrap:wrap;align-items:center;}
.bv-qlink{text-decoration:none;color:var(--muted);font-size:12px;font-weight:600;padding:4px 10px;border-radius:999px;border:1px solid var(--border);background:var(--bg);transition:all .15s;}
.bv-qlink:hover{color:#fff;background:var(--navy);border-color:var(--navy);}

.bv-bento-caliber{display:flex;flex-direction:column;gap:10px;}
.bv-cal-top{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-cal-box{background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:11px 13px;border-top:3px solid var(--navy);}
.bv-cal-box.ref{border-top-color:var(--accent);}
.bv-cal-k{font-size:12px;font-weight:800;color:var(--navy);margin-bottom:5px;display:flex;align-items:center;gap:6px;}
body.theme-dark .bv-cal-k{color:#93c5fd;}
.bv-cal-box.ref .bv-cal-k{color:var(--accent);}
.bv-cal-v{font-size:12px;color:var(--ink);line-height:1.6;}
.bv-cal-attn{background:#fffbeb;border:1px solid #fde68a;border-left:4px solid #d97706;border-radius:9px;padding:11px 13px;}
body.theme-dark .bv-cal-attn{background:#231b0e;border-color:#78350f;}
.bv-cal-attn .bv-cal-k{color:#92400e;} body.theme-dark .bv-cal-attn .bv-cal-k{color:#fde68a;}
.bv-attn-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:8px;margin-top:6px;}
.bv-attn-item{background:var(--card);border:1px solid rgba(217,119,6,.28);border-radius:7px;padding:7px 10px;font-size:11.5px;color:var(--ink);display:flex;gap:8px;align-items:flex-start;line-height:1.5;}
.bv-attn-num{background:#d97706;color:#fff;font-size:10px;font-weight:800;border-radius:4px;padding:1px 6px;flex-shrink:0;margin-top:2px;}

.bv-funnel{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px;margin-bottom:12px;}
.bv-fcard{background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:10px 12px;border-left:4px solid var(--navy);}
.bv-fcard.ok{border-left-color:#16a34a;} .bv-fcard.info{border-left-color:#0284c7;} .bv-fcard.warn{border-left-color:#d97706;} .bv-fcard.danger{border-left-color:#dc2626;}
.bv-flbl{font-size:11px;color:var(--muted);font-weight:600;}
.bv-fval{font-size:19px;font-weight:800;color:var(--ink);margin:3px 0 2px;}
.bv-fcard.ok .bv-fval{color:#16a34a;} .bv-fcard.info .bv-fval{color:var(--accent);} .bv-fcard.warn .bv-fval{color:#d97706;} .bv-fcard.danger .bv-fval{color:#dc2626;}
body.theme-dark .bv-fcard.ok .bv-fval{color:#4ade80;} body.theme-dark .bv-fcard.danger .bv-fval{color:#f87171;}
.bv-fsub{font-size:10.5px;color:var(--muted);}

.bv-issue-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;}
.bv-issue-card{background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:11px 13px;display:flex;flex-direction:column;gap:8px;}
.bv-issue-head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;}
.bv-issue-title{font-size:13px;font-weight:800;color:var(--ink);}
.bv-issue-badge{background:#dcfce7;color:#166534;padding:2px 9px;border-radius:999px;font-size:10.5px;font-weight:700;}
body.theme-dark .bv-issue-badge{background:#14532d;color:#bbf7d0;}
.bv-issue-split{display:grid;grid-template-columns:1fr;gap:6px;}
.bv-issue-find{background:rgba(234,88,12,.08);border-left:3px solid #ea580c;border-radius:6px;padding:7px 10px;font-size:12px;color:var(--ink);line-height:1.5;}
.bv-issue-fix{background:rgba(22,163,74,.08);border-left:3px solid #16a34a;border-radius:6px;padding:7px 10px;font-size:12px;color:var(--ink);line-height:1.5;}

.bv-ai-hero{background:var(--bg);border:1px solid var(--border);border-left:5px solid var(--accent);border-radius:10px;padding:13px 15px;margin-bottom:12px;}
.bv-ai-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px;}
.bv-ai-pill{background:var(--accent);color:#fff;padding:3px 11px;border-radius:999px;font-size:11.5px;font-weight:700;}
.bv-ai-exec{font-size:13px;font-weight:600;color:var(--ink);line-height:1.65;margin-bottom:10px;}
.bv-purify{background:var(--card);border:1px solid var(--border);border-radius:8px;padding:9px 12px;}
.bv-purify-head{display:flex;justify-content:space-between;font-size:11.5px;font-weight:700;margin-bottom:6px;flex-wrap:wrap;gap:6px;}
.bv-purify-bar{display:flex;height:12px;border-radius:999px;overflow:hidden;background:var(--border);}
.bv-purify-good{background:linear-gradient(90deg,#16a34a,#22c55e);}
.bv-purify-bad{background:linear-gradient(90deg,#f59e0b,#ef4444);}
.bv-warn-box{background:#fffbeb;border:1px solid #fcd34d;color:#92400e;border-radius:8px;padding:9px 12px;font-size:12px;margin-bottom:12px;}
body.theme-dark .bv-warn-box{background:#2b2111;border-color:#92400e;color:#fde68a;}
.bv-warn-box ul{margin:4px 0 0;padding-left:18px;}

.bv-subtabs{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:12px;align-items:center;justify-content:space-between;}
.bv-tab-group{display:inline-flex;flex-wrap:wrap;gap:4px;background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:3px;}
.bv-tab-btn{border:none;background:transparent;color:var(--muted);padding:5px 11px;border-radius:6px;font-size:11.5px;font-weight:600;cursor:pointer;}
.bv-tab-btn.active{background:var(--navy);color:#fff;}
.bv-prio-btn{border:1px solid var(--border);background:var(--card);color:var(--muted);padding:4px 10px;border-radius:999px;font-size:11px;font-weight:600;cursor:pointer;}
.bv-prio-btn.active{background:var(--accent);color:#fff;border-color:var(--accent);}

.bv-play-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-bottom:14px;}
.bv-play-card{background:var(--card);border:1px solid var(--border);border-radius:10px;overflow:hidden;display:flex;flex-direction:column;box-shadow:0 2px 6px rgba(15,23,42,.04);}
.bv-play-card.bv-p0{border-top:4px solid #dc2626;} .bv-play-card.bv-p1{border-top:4px solid #1d4ed8;} .bv-play-card.bv-p2{border-top:4px solid #0f766e;}
.bv-play-top{padding:11px 13px;background:var(--bg);border-bottom:1px solid var(--border);display:flex;flex-direction:column;gap:5px;}
.bv-play-meta-row{display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;}
.bv-pbadge{padding:2px 9px;border-radius:999px;font-size:11px;font-weight:800;}
.bv-p0 .bv-pbadge{background:#fee2e2;color:#991b1b;} .bv-p1 .bv-pbadge{background:#dbeafe;color:#1e40af;} .bv-p2 .bv-pbadge{background:#ccfbf1;color:#115e59;}
.bv-play-title{font-size:14px;font-weight:800;color:var(--ink);}
.bv-play-target{font-size:11.5px;color:var(--muted);}
.bv-play-body{padding:11px 13px;display:flex;flex-direction:column;gap:8px;flex:1;font-size:12px;line-height:1.58;}
.bv-play-ev{background:var(--bg);border-left:3px solid #94a3b8;border-radius:6px;padding:7px 10px;color:var(--ink);}
.bv-play-act{background:var(--badge);border-left:3px solid var(--accent);border-radius:6px;padding:7px 10px;color:var(--badge-fg);font-weight:600;}
.bv-play-risk{background:rgba(217,119,6,.08);border-radius:6px;padding:6px 10px;color:var(--muted);font-size:11.5px;}
.bv-conf{display:inline-flex;align-items:center;gap:4px;font-size:11px;color:var(--muted);font-weight:600;}
.bv-dot{width:7px;height:7px;border-radius:50%;display:inline-block;}

.bv-cycle-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:10px;margin-top:8px;}
.bv-cycle-card{background:var(--bg);border:1px solid var(--border);border-left:4px solid #0284c7;border-radius:9px;padding:11px 13px;display:flex;flex-direction:column;gap:7px;}
.bv-cycle-strip{display:flex;flex-wrap:wrap;gap:6px;align-items:center;}
.bv-cpill{background:var(--card);border:1px solid var(--border);border-radius:6px;padding:3px 8px;font-size:11px;color:var(--ink);}
.bv-cpill.next{background:var(--badge);border-color:var(--accent);color:var(--badge-fg);font-weight:700;}
.bv-timeline{display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:11px;color:var(--muted);padding:4px 0;}
.bv-tdate{background:var(--card);border:1px solid var(--border);border-radius:999px;padding:2px 8px;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:10.5px;color:var(--ink);}
.bv-tline{color:var(--accent);font-weight:700;}

.bv-trap-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:10px;margin-top:8px;}
.bv-trap-card{background:rgba(220,38,38,.05);border:1px solid rgba(220,38,38,.25);border-left:4px solid #dc2626;border-radius:9px;padding:10px 12px;font-size:12px;}
.bv-trap-head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:5px;}
.bv-trap-strike{text-decoration:line-through;color:#dc2626;background:rgba(220,38,38,.12);padding:2px 8px;border-radius:5px;font-size:11px;font-weight:600;}
.bv-trap-reason{color:var(--ink);margin:4px 0;font-weight:600;}
.bv-trap-fix{color:var(--muted);font-size:11.5px;}

.bv-chain{display:flex;flex-wrap:wrap;align-items:center;gap:5px;margin:4px 0;}
.bv-chain-node{background:var(--card);border:1px solid var(--border);border-radius:6px;padding:2px 8px;font-size:11.5px;font-weight:600;color:var(--ink);}
.bv-chain-rel{background:rgba(220,38,38,.12);color:#dc2626;border-radius:999px;padding:1px 8px;font-size:10.5px;font-weight:700;}
body.theme-dark .bv-chain-rel{color:#fca5a5;}
.bv-chain-arrow{color:var(--muted);font-weight:700;font-size:11px;}
.bv-chain-chip{background:var(--card);border:1px solid var(--border);border-radius:6px;padding:2px 8px;font-size:11.5px;color:var(--ink);}
.bv-share-bar{display:inline-flex;align-items:center;gap:6px;min-width:110px;}
.bv-share-track{flex:1;height:7px;background:var(--bg);border:1px solid var(--border);border-radius:999px;overflow:hidden;min-width:52px;}
.bv-share-fill{height:100%;background:linear-gradient(90deg,#38bdf8,#0284c7);border-radius:999px;}

.bv-buyer-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:10px;}
.bv-buyer-card{background:var(--bg);border:1px solid var(--border);border-radius:9px;padding:10px 12px;cursor:pointer;transition:all .15s;display:flex;flex-direction:column;gap:6px;text-align:left;width:100%;}
.bv-buyer-card:hover{border-color:var(--accent);transform:translateY(-1px);box-shadow:0 4px 12px rgba(2,132,199,.12);}
.bv-buyer-top{display:flex;justify-content:space-between;align-items:center;gap:8px;}
.bv-buyer-name{font-size:12.5px;font-weight:700;color:var(--ink);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.bv-buyer-meta{font-size:11px;color:var(--muted);display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap;}

.bv-qfilters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;}
.bv-qf-chip{border:1px solid var(--border);background:var(--bg);color:var(--muted);padding:4px 10px;border-radius:999px;font-size:11.5px;font-weight:600;cursor:pointer;}
.bv-qf-chip.active{background:var(--navy);color:#fff;border-color:var(--navy);}
.bv-t-tender{background:#dbeafe;color:#1e40af;}
.bv-t-win{background:#dcfce7;color:#166534;}
.bv-t-cand{background:#e0f2fe;color:#075985;}
.bv-t-plan{background:#f3e8ff;color:#6b21a8;}
.bv-t-warn{background:#fef3c7;color:#92400e;}
.bv-muted{color:var(--muted);}
.bv-hidden{display:none !important;}
@media (max-width:860px){.bv-cal-top,.bv-play-grid,.bv-cycle-grid,.bv-trap-grid,.bv-issue-grid,.bv-gloss-grid{grid-template-columns:1fr;}.bv-sec-sub{margin-left:0;}}
"""


# --------------------------------------------------------------------------- #
# 1. Formal 口径与边界 Bento Card
# --------------------------------------------------------------------------- #

def render_caliber_bento_html(
    caliber_formal: Mapping[str, Any],
    *,
    fallback_scope: str = "-",
    fallback_ref: str = "公开招投标与企业采购公示平台数据。",
    fallback_limit: str = "-",
    match_target: str = "",
    match_type: str = "",
) -> str:
    data_scope = str(caliber_formal.get("data_scope") or fallback_scope or "-")
    ref_basis = str(caliber_formal.get("reference_basis") or fallback_ref)
    attn_points = [str(x).strip() for x in (caliber_formal.get("attention_points") or []) if str(x).strip()]
    if not attn_points:
        raw_attn_txt = str(caliber_formal.get("attention_text") or "").strip()
        if not raw_attn_txt and fallback_limit and fallback_limit != "-":
            raw_attn_txt = str(fallback_limit).strip()
        if raw_attn_txt and raw_attn_txt != "-":
            attn_points = [
                seg.strip()
                for seg in re.split(r"(?:^|\s|(?<=。))\d+\.\s*", raw_attn_txt)
                if seg.strip()
            ] or [raw_attn_txt]

    meta_strip = ""
    if match_target or match_type:
        meta_bits = []
        if match_target:
            meta_bits.append(f"<span><strong>分析对象：</strong>{_esc(match_target)}</span>")
        if match_type:
            meta_bits.append(f"<span><strong>匹配方式：</strong>{_esc(match_type)}</span>")
        meta_strip = f'<div style="display:flex;flex-wrap:wrap;gap:14px;font-size:12px;margin-bottom:4px;opacity:.92;">{"".join(meta_bits)}</div>'

    attn_html = ""
    if attn_points:
        attn_cards = "".join(
            f'<div class="bv-attn-item"><span class="bv-attn-num">{idx:02d}</span><span>{highlight_conclusion_html(pt)}</span></div>'
            for idx, pt in enumerate(attn_points, start=1)
        )
        attn_html = (
            '<div class="bv-cal-attn">'
            '<div class="bv-cal-k">需要注意的点</div>'
            f'<div class="bv-attn-grid">{attn_cards}</div>'
            '</div>'
        )
    return (
        '<div class="bv-wrap bv-bento-caliber">'
        f'{meta_strip}'
        '<div class="bv-cal-top">'
        f'<div class="bv-cal-box"><div class="bv-cal-k">数据范围</div><div class="bv-cal-v">{highlight_conclusion_html(data_scope)}</div></div>'
        f'<div class="bv-cal-box ref"><div class="bv-cal-k">参考依据</div><div class="bv-cal-v">{highlight_conclusion_html(ref_basis)}</div></div>'
        '</div>'
        f'{attn_html}'
        '</div>'
    )


# --------------------------------------------------------------------------- #
# 2. 数据问题发现以及处理方式 Audit Funnel + Issue-Action Cards
# --------------------------------------------------------------------------- #

def render_data_issues_html(hygiene: Mapping[str, Any]) -> str:
    if not isinstance(hygiene, Mapping):
        return ""
    findings = [r for r in (hygiene.get("findings_and_actions") or []) if isinstance(r, Mapping)]
    if not findings and not hygiene.get("summary_text"):
        return ""

    raw_n = int(hygiene.get("raw_records") or 0)
    clean_n = int(hygiene.get("clean_records") or 0)
    dedup_n = int(hygiene.get("dedup_removed") or 0)
    life_n = int(hygiene.get("lifecycle_grouped") or 0)
    dist_n = int(hygiene.get("distorted_opportunities") or 0)
    exp_n = int(hygiene.get("expired_purchases") or 0)
    anom_n = int(hygiene.get("anomaly_count") or 0)
    noise_n = int(hygiene.get("noise_filtered") or 0)
    intercepted = dist_n + exp_n + noise_n

    funnel_html = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard"><div class="bv-flbl">核查原始记录</div><div class="bv-fval">{raw_n:,} 条</div><div class="bv-fsub">明细/拟建/商机全量核检</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">规范入库留痕</div><div class="bv-fval">{clean_n:,} 条</div><div class="bv-fsub">保留可追溯原档，不静默删除</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">重复与多阶段归并</div><div class="bv-fval">{dedup_n + life_n:,} 条</div><div class="bv-fsub">去重 {dedup_n} 条 · 多阶段归组 {life_n} 条</div></div>'
        f'<div class="bv-fcard {"warn" if (intercepted + anom_n) > 0 else "ok"}"><div class="bv-flbl">隔离与标注项次</div><div class="bv-fval">{intercepted + anom_n:,} 项</div><div class="bv-fsub">失真 {dist_n} · 过期 {exp_n} · 字段异常 {anom_n}</div></div>'
        '</div>'
        '<div class="bv-note"><strong>计数说明：</strong>为保障审计可追溯性，已过期的直采记录与异常周期线索保留在归档底稿中（计入“规范入库留痕”），但已从高优商机推荐中彻底隔离；单条记录可能同时存在多项字段异常（如金额量级背离 + 日期越界），故“隔离与标注项次”按检出问题项次累计。</div>'
    ) if raw_n > 0 else ""

    cards = []
    for r in findings:
        cards.append(
            '<article class="bv-issue-card">'
            '<div class="bv-issue-head">'
            f'<span class="bv-issue-title">{_esc(r.get("问题类型") or "-")}</span>'
            '<span class="bv-issue-badge">已核查处理</span>'
            '</div>'
            '<div class="bv-issue-split">'
            f'<div class="bv-issue-find"><strong>发现情况：</strong>{highlight_conclusion_html(r.get("发现情况") or "-")}</div>'
            f'<div class="bv-issue-fix"><strong>处理方式：</strong>{highlight_conclusion_html(r.get("处理方式") or "-")}</div>'
            '</div>'
            '</article>'
        )
    return f'<div class="bv-wrap">{funnel_html}<div class="bv-issue-grid">{"".join(cards)}</div></div>'


def render_data_issues_markdown(hygiene: Mapping[str, Any]) -> str:
    if not isinstance(hygiene, Mapping):
        return ""
    findings = [r for r in (hygiene.get("findings_and_actions") or []) if isinstance(r, Mapping)]
    if not findings:
        return ""
    lines = []
    if hygiene.get("summary_text"):
        lines.append(f"> {highlight_conclusion_markdown(hygiene['summary_text'])}\n")
    lines.append("| 问题类型 | 发现情况 | 处理方式 |")
    lines.append("| --- | --- | --- |")
    for r in findings:
        t = str(r.get("问题类型") or "-").replace("|", "\\|")
        f = str(r.get("发现情况") or "-").replace("|", "\\|")
        a = str(r.get("处理方式") or "-").replace("|", "\\|")
        lines.append(f"| **{t}** | {f} | {a} |")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 3. AI 潜在机会分析与商机池 (Rich Executive Panel)
# --------------------------------------------------------------------------- #

def _render_play_cards(priority_cards: Sequence[Mapping[str, Any]]) -> str:
    parts = []
    for c in priority_cards[:10]:
        prio = str(c.get("优先级") or "P2")
        p_cls, _, p_code = _prio_meta(prio)
        parts.append(
            f'<article class="bv-play-card {p_cls}" data-prio="{p_code}">'
            '<div class="bv-play-top">'
            '<div class="bv-play-meta-row">'
            f'<span class="bv-pbadge">{_esc(prio)}</span>'
            f'{_confidence_dots(str(c.get("可信度") or "中可信"))}'
            '</div>'
            f'<div class="bv-play-title">{_esc(c.get("机会主题") or "-")}</div>'
            f'<div class="bv-play-target"><strong>目标对象：</strong>{_esc(c.get("目标对象") or "-")} ｜ <strong>来源：</strong>{_esc(c.get("信号来源") or "-")}</div>'
            '</div>'
            '<div class="bv-play-body">'
            f'<div class="bv-play-ev"><strong>需求动因与证据链：</strong>{highlight_conclusion_html(c.get("需求动因与证据链") or "-")}</div>'
            f'<div class="bv-play-act">▸ <strong>跟进建议：</strong>{highlight_conclusion_html(c.get("AI 切入策略与建议") or "-")}</div>'
            f'<div class="bv-play-risk"><strong>注意事项：</strong>{highlight_conclusion_html(c.get("风险与排雷提示") or "-")}</div>'
            '</div>'
            '</article>'
        )
    return f'<div class="bv-play-grid" id="bvPlayGrid">{"".join(parts)}</div>' if parts else ""


def _render_trap_cards(rejected_rows: Sequence[Mapping[str, Any]]) -> str:
    if not rejected_rows:
        return ""
    cards = []
    for x in rejected_rows[:12]:
        cards.append(
            '<article class="bv-trap-card">'
            '<div class="bv-trap-head">'
            f'<strong>{_esc(x.get("目标主体/标题") or "-")}</strong>'
            f'<span class="bv-trap-strike">{_esc(x.get("原始预测") or "-")}</span>'
            '</div>'
            f'<div class="bv-trap-reason">失真原因：{highlight_conclusion_html(x.get("异常与失真原因") or "-")}</div>'
            f'<div class="bv-trap-fix">来源：{_esc(x.get("来源") or "-")} ｜ 处理结论：{highlight_conclusion_html(x.get("处理结论") or "-")}</div>'
            '</article>'
        )
    return f'<div class="bv-trap-grid">{"".join(cards)}</div>'


def render_ai_opportunity_html(
    opp_model: Mapping[str, Any],
    *,
    variant: str = "radar",
) -> str:
    """Render rich AI Opportunity Analysis + Signal Purification Funnel + Valid/Trap Pools."""
    if not isinstance(opp_model, Mapping):
        return ""
    enabled = opp_model.get("enabled_modules") or {}
    potentials = list(opp_model.get("potential_opportunities") or [])
    purchases = list(opp_model.get("purchase_leads") or [])
    planned = list(opp_model.get("planned_projects") or [])
    derived_kws = list(opp_model.get("derived_product_keywords") or [])
    pot_on = bool(enabled.get("potential_enabled", bool(potentials)))
    pur_on = bool(enabled.get("purchase_enabled", bool(purchases)))
    if not (pot_on or pur_on):
        return ""

    ai_opp = opp_model.get("ai_opportunity_analysis") or {}
    valid_pot = [p for p in potentials if not p.get("is_distorted")]
    dist_pot = [p for p in potentials if p.get("is_distorted")]
    active_pur = [r for r in purchases if not r.get("is_expired")]
    exp_pur = [r for r in purchases if r.get("is_expired")]
    prio_cards = [c for c in (ai_opp.get("priority_opportunities") or []) if isinstance(c, Mapping)]
    rejected_rows = [r for r in (ai_opp.get("rejected_or_downgraded") or []) if isinstance(r, Mapping)]
    warnings = [str(w).strip() for w in (ai_opp.get("data_distortion_warnings") or []) if str(w).strip()]

    good_total = len(planned) + len(active_pur) + len(valid_pot)
    bad_total = len(dist_pot) + len(exp_pur)
    sum_sig = good_total + bad_total
    good_pct = round(good_total / sum_sig * 100.0, 1) if sum_sig > 0 else 100.0
    bad_pct = round(100.0 - good_pct, 1) if sum_sig > 0 else 0.0

    # 1. AI Hero + 4-Tile Signal Funnel + Purification Ratio Bar
    purify_bar_html = (
        '<div class="bv-purify">'
        '<div class="bv-purify-head">'
        f'<span style="color:#15803d;">有效可跟进信号：{good_total} 项（约 {good_pct:.1f}%）</span>'
        f'<span style="color:#b45309;">已排除异常预测 / 过期直采：{bad_total} 项（约 {bad_pct:.1f}%）</span>'
        '</div>'
        '<div class="bv-purify-bar">'
        f'<div class="bv-purify-good" style="width:{max(3.0 if good_total else 0.0, good_pct):.1f}%;"></div>'
        f'<div class="bv-purify-bad" style="width:{max(3.0 if bad_total else 0.0, bad_pct):.1f}%;"></div>'
        '</div>'
        '</div>'
    ) if sum_sig > 0 else ""

    funnel_cards = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard info"><div class="bv-flbl">拟建前置项目</div><div class="bv-fval">{len(planned)} 项</div><div class="bv-fsub">3–9个月前置切入窗口</div></div>'
        f'<div class="bv-fcard ok"><div class="bv-flbl">在期有效直采</div><div class="bv-fval">{len(active_pur)} 条</div><div class="bv-fsub">已隔离过期参考 {len(exp_pur)} 条</div></div>'
        f'<div class="bv-fcard info"><div class="bv-flbl">经核查可用复购</div><div class="bv-fval">{len(valid_pot)} 家</div><div class="bv-fsub">已拦截异常周期 {len(dist_pot)} 家</div></div>'
        f'<div class="bv-fcard {"danger" if bad_total > 0 else "ok"}"><div class="bv-flbl">排除的异常记录</div><div class="bv-fval">{bad_total} 条</div><div class="bv-fsub">防止销售跟进伪周期/失效线索</div></div>'
        '</div>'
    )

    hero_html = (
        '<div class="bv-ai-hero">'
        '<div class="bv-ai-head">'
        f'<span class="bv-ai-pill">{_esc(ai_opp.get("analysis_mode") or "多维规则评估（已核查）")}</span>'
        f'<span style="font-size:11.5px;opacity:.85;">融合：双侧画像 + 拟建审批 + 在期直采 + 去噪周期复购</span>'
        '</div>'
        f'<div class="bv-ai-exec">{highlight_conclusion_html(ai_opp.get("executive_judgment") or "已完成多维标讯机会筛选与采购周期核查。")}</div>'
        f'{funnel_cards}{purify_bar_html}'
        '</div>'
    )

    warn_html = (
        '<div class="bv-warn-box"><strong>异常与重复数据异常记录说明：</strong><ul>'
        + "".join(f"<li>{highlight_conclusion_html(w)}</li>" for w in warnings)
        + '</ul></div>'
    ) if warnings else ""

    opp_legend_html = (
        '<div class="bv-note"><strong>分级与可信度注释：</strong>'
        '<strong>P0（立即跟进/跟踪立项进度）</strong>＝在期有效直采或领先招标 3–9 个月的拟建前置项目，建议优先介入；'
        '<strong>P1（重点跟进）</strong>＝有规律采购记录的单位或招标和中标记录中识别的高频核心品目/配套需求；'
        '<strong>P2（后续关注）</strong>＝中长期储备与培育方向。'
        '<strong>5 点可信度仪表</strong>综合核查样本跨度、发标间隔均衡度、同日重复与时效性；<strong>低可信</strong>线索自动隔离至“异常清单”以防误判。</div>'
    )

    # 2. Priority Play Cards
    plays_html = _render_play_cards(prio_cards)

    # For formal report variant: return clean executive hero + warnings + legend + play cards + trap cards (concise A4 fit)
    if variant == "report":
        trap_block = (
            '<div style="margin-top:10px;"><div style="font-size:13px;font-weight:800;color:#991b1b;margin-bottom:6px;">'
            f'未纳入估算的异常记录（已拦截 {len(rejected_rows)} 条）</div>{_render_trap_cards(rejected_rows)}</div>'
            if rejected_rows else ""
        )
        return f'<div class="bv-wrap">{hero_html}{warn_html}{opp_legend_html}{plays_html}{trap_block}</div>'

    # 3. Radar Cockpit variant: full interactive sub-tabs + timeline repeat cards + active/expired purchases + trap pool
    tabs_html = (
        '<div class="bv-subtabs">'
        '<div class="bv-tab-group" id="bvOppTabs">'
        '<button type="button" class="bv-tab-btn active" data-opp-tab="all">全部全景</button>'
        f'<button type="button" class="bv-tab-btn" data-opp-tab="plays">分级潜在商机 ({len(prio_cards)})</button>'
        + (f'<button type="button" class="bv-tab-btn" data-opp-tab="repeat">定期复购潜在商机池 ({len(valid_pot)})</button>' if pot_on else "")
        + (f'<button type="button" class="bv-tab-btn" data-opp-tab="purchase">企业直采线索 ({len(active_pur)}/{len(purchases)})</button>' if pur_on else "")
        + (f'<button type="button" class="bv-tab-btn" data-opp-tab="traps">异常记录清单 ({len(rejected_rows)})</button>' if rejected_rows else "")
        + '</div>'
        '<div style="display:flex;gap:5px;flex-wrap:wrap;" id="bvPrioFilters">'
        '<button type="button" class="bv-prio-btn active" data-prio-filter="ALL">全部优先级</button>'
        '<button type="button" class="bv-prio-btn" data-prio-filter="P0">P0 立即跟进</button>'
        '<button type="button" class="bv-prio-btn" data-prio-filter="P1">P1 重点推进</button>'
        '<button type="button" class="bv-prio-btn" data-prio-filter="P2">P2 生态协同</button>'
        '</div>'
        '</div>'
    )

    # Valid repeat cycle timeline cards
    repeat_panel = ""
    if pot_on:
        if valid_pot:
            rcards = []
            for p in valid_pot[:12]:
                r3_tokens = [x.strip() for x in re.split(r"[、,，]+", str(p.get("recent_3_dates") or "")) if x.strip() and x.strip() != "-"]
                tl_html = (
                    '<div class="bv-timeline"><span>近3次节奏：</span>'
                    + '<span class="bv-tline">—●→</span>'.join(f'<span class="bv-tdate">{_esc(d)}</span>' for d in r3_tokens)
                    + '</div>'
                ) if r3_tokens else ""
                rcards.append(
                    '<article class="bv-cycle-card">'
                    '<div class="bv-play-meta-row">'
                    f'<strong style="font-size:13.5px;">{_esc(p.get("enterprise"))}</strong>'
                    f'{_confidence_dots(str(p.get("credibility_level") or p.get("credibility") or "中可信"))}'
                    '</div>'
                    '<div class="bv-cycle-strip">'
                    f'<span class="bv-cpill">周期：<strong>{_esc(p.get("cycle_label"))}</strong></span>'
                    f'<span class="bv-cpill next">预计下次：{_esc(p.get("next_purchase_date"))}</span>'
                    f'<span class="bv-cpill">历史 {_esc(p.get("bidding_count"))} 次</span>'
                    f'<span class="bv-cpill">最近金额 {_esc(p.get("latest_amount"))}</span>'
                    '</div>'
                    f'{tl_html}'
                    f'<div class="opp-meta">标的：{_esc(p.get("subject_matter"))} ｜ 来源：{_esc(p.get("source_tag"))}</div>'
                    f'<div class="opp-sub">最近公告：{_esc(p.get("latest_title"))}</div>'
                    '</article>'
                )
            repeat_inner = f'<div class="bv-cycle-grid">{"".join(rcards)}</div>'
        else:
            tip = (
                f"原始返回 {len(dist_pot)} 条周期预测均触发重复公告或异常超短周期预警，已移入下方异常清单，当前无高可信周期复购线索。"
                if dist_pot else "已按当前口径检索，暂未命中高相关周期性复购甲方记录。"
            )
            repeat_inner = f'<div class="empty-tip">{_esc(tip)}</div>'
        repeat_panel = (
            '<div class="bv-opp-pane" data-opp-pane="repeat">'
            f'<div class="panel-title" style="margin-top:8px;">定期复购潜在商机池 — 已核查采购记录（{len(valid_pot)} 条）</div>'
            f'{repeat_inner}'
            '</div>'
        )

    # Direct purchase leads (active prominent + expired archived drawer)
    pur_panel = ""
    if pur_on:
        kw_badge = f"（检索词：{_esc('、'.join(derived_kws))}）" if derived_kws else ""
        pur_parts = []
        if active_pur:
            pur_rows = "".join(
                f"<tr><td>{_esc(r['index'])}</td><td><strong>{_esc(r['title'])}</strong></td><td>{_esc(r['products'])}</td>"
                f"<td>{_esc(r['address'])}</td><td>{_esc(r['quantity'])}</td>"
                f"<td><span class='badge' style='background:#dcfce7;color:#166534;'>{_esc(r.get('validity_status', '在期有效'))}</span> {_esc(r['end_date'])}</td></tr>"
                for r in active_pur[:12]
            )
            pur_parts.append(
                f'<div class="panel-title" style="margin-top:10px;">在期有效企业直采线索（{len(active_pur)} 条）{kw_badge}</div>'
                '<div style="overflow-x:auto;"><table><thead><tr><th>#</th><th>直采标题</th><th>采购产品</th><th>地区</th><th>数量</th><th>时效与截止状态</th></tr></thead>'
                f'<tbody>{pur_rows}</tbody></table></div>'
            )
        elif exp_pur:
            pur_parts.append(
                f'<div class="panel-title" style="margin-top:10px;">在期有效企业直采线索（0 条）{kw_badge}</div>'
                f'<div class="empty-tip">检索命中的 {len(exp_pur)} 条直采公告均已超过报名截止时间，已自动隔离至下方历史归档，不计入可执行机会。</div>'
            )
        if exp_pur:
            exp_rows = "".join(
                f"<tr><td>{_esc(r['index'])}</td><td>{_esc(r['title'])}</td><td>{_esc(r['products'])}</td>"
                f"<td>{_esc(r['address'])}</td><td>{_esc(r['quantity'])}</td>"
                f"<td><span class='badge' style='background:#f1f5f9;color:#64748b;'>{_esc(r['end_date'])}</span></td></tr>"
                for r in exp_pur[:15]
            )
            pur_parts.append(
                f'<details class="trap-details"><summary>展开已过期历史直采归档（{len(exp_pur)} 条，已超截止日，仅作历史品目参考）</summary>'
                '<div style="overflow-x:auto;margin-top:8px;"><table><thead><tr><th>#</th><th>历史直采标题</th><th>采购产品</th><th>地区</th><th>数量</th><th>过期状态</th></tr></thead>'
                f'<tbody>{exp_rows}</tbody></table></div></details>'
            )
        pur_panel = f'<div class="bv-opp-pane" data-opp-pane="purchase">{"".join(pur_parts)}</div>'

    trap_panel = (
        '<div class="bv-opp-pane" data-opp-pane="traps">'
        f'<div class="panel-title" style="margin-top:12px;"><span>未纳入估算的异常记录（已拦截 {len(rejected_rows)} 条）</span>'
        '<span class="badge" style="background:#fee2e2;color:#991b1b;">已自动降级 · 防误导</span></div>'
        f'{_render_trap_cards(rejected_rows)}'
        '</div>'
    ) if rejected_rows else ""

    plays_panel = (
        f'<div class="bv-opp-pane" data-opp-pane="plays">{plays_html}</div>'
        if plays_html else ""
    )

    return f'<div class="bv-wrap">{hero_html}{warn_html}{opp_legend_html}{tabs_html}{plays_panel}{repeat_panel}{pur_panel}{trap_panel}</div>'


def render_ai_opportunity_markdown(opp_model: Mapping[str, Any]) -> str:
    """Clean Markdown rendering for AI Opportunity Analysis."""
    if not isinstance(opp_model, Mapping):
        return ""
    ai_opp = opp_model.get("ai_opportunity_analysis") or {}
    if not ai_opp:
        return ""
    lines = []
    if ai_opp.get("executive_judgment"):
        lines.append(f"> **商机综合研判**：{highlight_conclusion_markdown(ai_opp['executive_judgment'])}\n")
    for w in (ai_opp.get("data_distortion_warnings") or []):
        lines.append(f"- **异常记录说明**：{highlight_conclusion_markdown(w)}")
    cards = [c for c in (ai_opp.get("priority_opportunities") or []) if isinstance(c, Mapping)]
    if cards:
        lines.append("\n| 优先级 | 机会主题 | 目标对象 | 可信度 | 需求动因与证据链 | 跟进建议 | 风险提示 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for c in cards:
            vals = [str(c.get(k) or "-").replace("|", "\\|") for k in (
                "优先级", "机会主题", "目标对象", "可信度", "需求动因与证据链", "AI 切入策略与建议", "风险与排雷提示"
            )]
            lines.append("| " + " | ".join(vals) + " |")
    traps = [r for r in (ai_opp.get("rejected_or_downgraded") or []) if isinstance(r, Mapping)]
    if traps:
        lines.append("\n#### 未纳入估算的异常记录\n")
        lines.append("| 目标主体/标题 | 来源 | 原始预测 | 异常与失真原因 | 处理结论 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for t in traps:
            vals = [str(t.get(k) or "-").replace("|", "\\|") for k in (
                "目标主体/标题", "来源", "原始预测", "异常与失真原因", "处理结论"
            )]
            lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines).strip()


# --------------------------------------------------------------------------- #
# 4. 深度取证 Rich Visual Panel (Radar Cockpit)
# --------------------------------------------------------------------------- #

def render_forensic_cards_html(
    forensics: Mapping[str, Any],
    *,
    deep_on: bool,
    network_svg: str,
) -> str:
    """Render upgraded tabbed Forensics panel with visual evidence chains & sticky share bars."""
    f_kpis = forensics.get("summary_kpis") or {}
    f_repeats = list(forensics.get("repeat_winners") or [])
    f_bw_links = list(forensics.get("buyer_winner_links") or [])
    f_collusions = list(forensics.get("collusion_clues") or [])
    f_anomalies = list(forensics.get("structural_anomalies") or [])

    kpi_cards = (
        '<div class="bv-funnel">'
        f'<div class="bv-fcard info"><div class="bv-flbl">多次中标黏性配对</div><div class="bv-fval">{f_kpis.get("repeat_winner_pairs", 0)} 组</div><div class="bv-fsub">最长跨年连中 {f_kpis.get("max_consecutive_years", 0)} 年</div></div>'
        f'<div class="bv-fcard {"warn" if (f_kpis.get("triangle_bindings", 0) or f_kpis.get("structural_anomalies", 0)) else "ok"}"><div class="bv-flbl">铁三角 / 结构异常</div><div class="bv-fval">{f_kpis.get("triangle_bindings", 0)} / {f_kpis.get("structural_anomalies", 0)}</div><div class="bv-fsub">代理共现 / 窗口与门槛提示</div></div>'
        + (
            f'<div class="bv-fcard {"danger" if f_kpis.get("buyer_winner_links", 0) else "ok"}"><div class="bv-flbl">招中标股权/人员关联</div><div class="bv-fval">{f_kpis.get("buyer_winner_links", 0)} 条</div><div class="bv-fsub">跨工商 1–4 级股权与高管比对</div></div>'
            f'<div class="bv-fcard {"warn" if f_kpis.get("collusion_clues", 0) else "ok"}"><div class="bv-flbl">同标疑似串标/合规疑点</div><div class="bv-fval">{f_kpis.get("collusion_clues", 0)} 条</div><div class="bv-fsub">已穿透核查 {f_kpis.get("probed_entities", 0)} 家主体</div></div>'
            if deep_on else ""
        )
        + '</div>'
    )

    tabs = (
        '<div class="bv-subtabs">'
        '<div class="bv-tab-group" id="bvForTabs">'
        '<button type="button" class="bv-tab-btn active" data-for-tab="all">取证全景</button>'
        + (f'<button type="button" class="bv-tab-btn" data-for-tab="links">股权/人员关联 ({len(f_bw_links)})</button>' if deep_on else "")
        + (f'<button type="button" class="bv-tab-btn" data-for-tab="collusion">疑似串标疑点 ({len(f_collusions)})</button>' if deep_on else "")
        + f'<button type="button" class="bv-tab-btn" data-for-tab="repeats">长期中标黏性 ({len(f_repeats)})</button>'
        + f'<button type="button" class="bv-tab-btn" data-for-tab="anomalies">时序与门槛异常 ({len(f_anomalies)})</button>'
        + '</div></div>'
    )

    # L4 Buyer-Winner Links
    links_pane = ""
    if deep_on:
        bw_cards = "".join(
            f'<article class="bv-play-card {"bv-p0" if l.get("severity") == "高关注" else "bv-p1"}">'
            '<div class="bv-play-top">'
            f'<div class="bv-play-meta-row"><span class="bv-pbadge">{_esc(l.get("severity"))}</span>'
            f'<span class="badge">{_esc(l.get("link_type"))}</span></div>'
            f'<div class="bv-play-title">{_esc(l.get("buyer"))} ↔ {_esc(l.get("winner"))}</div>'
            '</div>'
            '<div class="bv-play-body">'
            f'<div><strong style="font-size:11px;color:var(--muted);">穿透证据链：</strong>{_render_chain_nodes(str(l.get("chain") or "-"))}</div>'
            f'<div class="bv-play-ev">{highlight_conclusion_html(l.get("detail"))}</div>'
            '</div></article>'
            for l in f_bw_links[:12]
        ) or '<div class="empty-tip">在已穿透的招中标主体范围内，暂未发现直接或 1–4 级间接股权/人员交叉。</div>'
        links_pane = (
            '<div class="bv-for-pane" data-for-pane="links">'
            '<div style="font-weight:700;font-size:13px;margin:8px 0 6px;">1. 招标方 ↔ 中标方深层股权/实控人/高管关联线索</div>'
            f'<div class="bv-play-grid">{bw_cards}</div></div>'
        )

        col_cards = "".join(
            f'<article class="bv-play-card {"bv-p0" if c.get("severity") == "高关注" else "bv-p1"}">'
            '<div class="bv-play-top">'
            f'<div class="bv-play-meta-row"><span class="bv-pbadge">{_esc(c.get("severity"))}</span>'
            f'<span class="badge">{_esc(c.get("clue_type"))}</span></div>'
            f'<div class="bv-play-title">{_esc(c.get("entity_a"))} ⇄ {_esc(c.get("entity_b"))}</div>'
            '</div>'
            '<div class="bv-play-body">'
            f'<div><strong style="font-size:11px;color:var(--muted);">核查证据链：</strong>{_render_chain_nodes(str(c.get("chain") or "-"))}</div>'
            f'<div class="bv-play-ev">{highlight_conclusion_html(c.get("detail"))}</div>'
            '</div></article>'
            for c in f_collusions[:12]
        ) or '<div class="empty-tip">在已探测的同标/同甲方竞争主体范围内，暂未发现交叉股权、同址同电或突击空壳疑点。</div>'
        links_pane += (
            '<div class="bv-for-pane" data-for-pane="collusion">'
            '<div style="font-weight:700;font-size:13px;margin:8px 0 6px;">2. 同标/同甲方投标主体疑似围串标与合规疑点</div>'
            f'<div class="bv-play-grid">{col_cards}</div></div>'
        )

    # Repeat winners with inline proportional share bar
    rep_rows = []
    for r in f_repeats[:20]:
        pct_raw = str(r.get("buyer_win_share_pct") or "-")
        m_pct = re.search(r"(\d+(?:\.\d+)?)", pct_raw)
        pct_w = min(100.0, max(6.0, float(m_pct.group(1)))) if m_pct else 0.0
        share_cell = (
            f'<div class="bv-share-bar"><div class="bv-share-track"><div class="bv-share-fill" style="width:{pct_w:.1f}%;"></div></div><span>{_esc(pct_raw)}</span></div>'
            if m_pct else _esc(pct_raw)
        )
        rep_rows.append(
            f"<tr><td><strong>{_esc(r.get('buyer'))}</strong></td><td>{_esc(r.get('winner'))}</td>"
            f"<td><strong>{r.get('win_count', 0)} 次</strong></td><td>{share_cell}</td>"
            f"<td>{_esc(r.get('years_span'))}</td><td>{_esc(r.get('total_amount_display'))}</td>"
            f"<td><span class='badge'>{_esc(r.get('tag'))}</span></td></tr>"
        )
    rep_html = "".join(rep_rows) or "<tr><td colspan='7' style='color:var(--muted)'>当前样本暂未聚合到明确的招标方-中标方配对。</td></tr>"
    rep_num = "3" if deep_on else "1"
    anom_num = "4" if deep_on else "2"

    repeats_pane = (
        '<div class="bv-for-pane" data-for-pane="repeats">'
        f'<div style="font-weight:700;font-size:13px;margin:10px 0 6px;">{rep_num}. 长期多次中标与跨年黏性台账（Top 20）</div>'
        '<div class="bv-note"><strong>读表提示：</strong>“占甲方样本比”指在本次采集到的该甲方中标记录中，该乙方中标的次数占比。当某甲方在当前样本中仅出现 1 次时，比例显示为 <strong>100.0%</strong>（标为“单次中标样本”），表示当前样本内仅有 1 条记录；评估长期合作黏性请优先关注“中标次数 ≥ 2”的跨年配对。</div>'
        '<div style="overflow-x:auto;margin-bottom:12px;">'
        '<table><thead><tr><th>采购方（甲方）</th><th>中标方（乙方）</th><th>中标次数</th><th>占甲方样本比</th><th>跨年连中轨迹</th><th>累计披露金额</th><th>特征</th></tr></thead>'
        f'<tbody>{rep_html}</tbody></table></div></div>'
    )

    anom_cards = "".join(
        '<article class="bv-trap-card" style="border-left-color:#d97706;background:rgba(217,119,6,.06);border-color:rgba(217,119,6,.28);">'
        f'<div class="bv-trap-head"><strong>{_esc(a.get("project_title"))}</strong>'
        f'<span class="badge badge-accent">{_esc(a.get("anomaly_type"))} · {_esc(a.get("severity"))}</span></div>'
        f'<div class="bv-trap-fix">{_esc(a.get("detail"))}（{_esc(a.get("publish_date"))}）</div></article>'
        for a in f_anomalies[:8]
    ) or '<div class="empty-tip">暂未触发超短投标窗口、紧贴法定门槛或短期拆单提示。</div>'
    anomalies_pane = (
        '<div class="bv-for-pane" data-for-pane="anomalies">'
        f'<div style="font-weight:700;font-size:13px;margin:10px 0 6px;">{anom_num}. 时序窗口与门槛结构异常提示</div>'
        f'<div class="bv-trap-grid">{anom_cards}</div></div>'
    )

    return f'<div class="bv-wrap">{kpi_cards}{network_svg}<div class="bv-note"><strong>取证层级说明：</strong><strong>标讯域内取证</strong>基于招投标公告本身的多次中标、代理铁三角（甲方×代理×中标方高频共现）、超短截标窗口与金额门槛贴边分析；<strong>工商股权关联核查</strong>联动工商登记、1–4 级股权图谱、董监高及司法风险核查潜在关联。其中“同集团关联单位同标”须对照《中华人民共和国招标投标法实施条例》第34条核验是否参投同一标段或经批准联合体，不得直接等同于外部违法围串标。</div>{tabs}{links_pane}{repeats_pane}{anomalies_pane}</div>'


# --------------------------------------------------------------------------- #
# 5. 活跃采购方 / 业主聚类 (Clickable Ranked Cards in Radar Cockpit)
# --------------------------------------------------------------------------- #

def render_buyer_cluster_html(buyers: Sequence[Mapping[str, Any]]) -> str:
    if not buyers:
        return '<div class="empty-tip">样本未返回明确采购方名称。</div>'
    max_app = max(int(b.get("appearances") or 1) for b in buyers[:12]) or 1
    cards = []
    for idx, b in enumerate(buyers[:12], start=1):
        name = str(b.get("name") or "-")
        app = int(b.get("appearances") or 0)
        pct = max(14.0, round(app / max_app * 100.0, 1))
        rk_cls = "dp-rank dp-rank-1" if idx == 1 else "dp-rank"
        cards.append(
            f'<button type="button" class="bv-buyer-card" data-buyer-filter="{_esc(name)}" title="点击立即在下方台账中筛选该采购方">'
            '<div class="bv-buyer-top">'
            f'<div style="display:flex;align-items:center;gap:7px;min-width:0;"><span class="{rk_cls}">{idx}</span>'
            f'<span class="bv-buyer-name">{_esc(name)}</span></div>'
            f'<span class="badge">{app} 次</span>'
            '</div>'
            f'<div class="dp-track"><div class="dp-fill-w" style="width:{pct:.1f}%;"></div></div>'
            f'<div class="bv-buyer-meta"><span>最近：{_esc(b.get("latest_date") or "-")}</span><span>{_esc(b.get("regions") or "-")}</span></div>'
            '</button>'
        )
    return f'<div class="bv-wrap"><div class="bv-buyer-grid">{"".join(cards)}</div></div>'


def notice_type_badge_html(info_type: Any) -> str:
    cls = _notice_type_badge_class(str(info_type or ""))
    return f'<span class="badge {cls}">{_esc(info_type)}</span>'


# --------------------------------------------------------------------------- #
# 6. Unified Section Header & Comprehensive Bidding Glossary / Annotations
# --------------------------------------------------------------------------- #

BIDDING_GLOSSARY: List[tuple[str, str]] = [
    (
        "CR3 集中度（全量占比 vs 返回项内）",
        "前 3 大标的/区域合计占比。标注“全量占比”时分母为公开登记全部历史标的，大型综合集团业务分散，单一品类占比常低于 5%，CR3 偏低恰恰反映业务多元化；标注“返回项内”时分母仅为当前返回统计项合计，不代表全国全量份额。",
    ),
    (
        "全量历史统计 vs 抽样明细样本",
        "“历史招标/中标总量、标的/金额/区域分布、年度趋势”来自公开登记全量历史统计聚合；“Q1–Q4 季度节奏、合作方/客群结构、展示金额合计与标讯交互台账”来自本次分页采集的近期明细样本。两者统计基数不同，阅读时建议分层对照：总量趋势看全量，单笔特征看样本。",
    ),
    (
        "不完整年度（* 标注）与同比口径",
        "年度趋势图中标注星号 * 且呈浅色虚线的年份（如 2026*）为截至报告生成日的当年不完整年度，系统已自动将其剔除出同比计算，仅对最近两个完整年度比较同比增速，防止将“未满全年”误读为业绩下滑。",
    ),
    (
        "同项目多阶段公告与波次归并",
        "同一采购项目常先后发布招标、更正/变更、中标候选人及中标结果等多条公告。系统保留原始公告供追溯，但在项目计数、金额合计与复购周期推算中自动按唯一项目与 14 天发标波次归组，避免单项目被重复计数。",
    ),
    (
        "P0 / P1 / P2 潜在机会分级",
        "P0（立即跟进/跟踪立项进度）：在期有效直采或领先发标 3–9 个月的拟建前置项目；P1（重点跟进）：有规律采购记录的单位，或由招标和中标记录中识别的核心采购品目与分包机会；P2（后续关注）：中长期客户储备方向。",
    ),
    (
        "可信度分级和异常记录",
        "结合样本历史次数、近 3 次发标间隔均衡度、是否存在同日重复发标及报名时效综合评估。“低可信（疑似异常/重复干扰）”与已超截止日的历史直采会自动移入“未纳入估算的异常记录”，避免基于伪高频或失效线索误判。",
    ),
    (
        "占甲方样本比与“单次中标样本”",
        "在本次抽样采集的该甲方中标记录中，该乙方中标次数所占比例。当某甲方在当前样本内仅出现 1 次时，该比例显示为 100.0%（标为“单次中标样本”），表示当前样本内仅有 1 条记录；评估长期合作黏性请优先关注“中标次数 ≥ 2”的跨年配对。",
    ),
    (
        "标讯域内取证、股权关联核查与条例第34条",
        "域内取证聚焦标讯自身规律（多次中标黏性、甲方×代理×中标方铁三角、截标窗口与门槛贴边）；工商股权关联核查向上追溯 1–4 级股权与高管关系。“同集团关联单位同标”须对照《招标投标法实施条例》第34条区分合规联合体与禁投情形，不作违规定性。",
    ),
    (
        "当前/近期风险 vs 历史风险",
        "司法公开接口返回累计执行与涉诉记录且不含结案移除状态；本报告按立案/发布日期严格区分「当前/近12个月风险」（含当前工商经营异常/非正常存续及近12个月内新增被执行、失信、限高）与「历史风险（12个月前）」，避免将多年前已结案记录误判为当前风险。",
    ),
    (
        "空值符号约定（“-” vs “0”）",
        "“-”代表公开公告未披露或本次未查询该字段，绝不按零处理；“0”代表经核查确认的真实零值（如在期有效直采 0 条、股权关联线索 0 条）。",
    ),
]


def render_section_header_html(
    num: str,
    title: str,
    subtitle: str,
    badge: str = "",
    *,
    badge_accent: bool = False,
    title_suffix_html: str = "",
) -> str:
    b_cls = "badge badge-accent" if badge_accent else "badge"
    b_html = f'<span class="{b_cls}">{_esc(badge)}</span>' if badge else ""
    sub_html = f'<p class="bv-sec-sub">{_esc(subtitle)}</p>' if subtitle else ""
    return (
        '<div class="bv-sec-head">'
        '<div>'
        f'<div class="bv-sec-title-row"><span class="bv-sec-num">{_esc(num)}</span><h2 class="bv-sec-h2">{_esc(title)}{title_suffix_html}</h2></div>'
        f'{sub_html}'
        '</div>'
        f'{b_html}'
        '</div>'
    )


def render_glossary_html() -> str:
    items = "".join(
        f'<div class="bv-gloss-item"><div class="bv-gloss-term">{_esc(term)}</div><div class="bv-gloss-def">{_esc(defn)}</div></div>'
        for term, defn in BIDDING_GLOSSARY
    )
    return f'<div class="bv-wrap"><div class="bv-gloss-grid">{items}</div></div>'


def render_glossary_markdown() -> str:
    lines = ["| 术语 / 指标 | 口径说明与阅读注释 |", "| --- | --- |"]
    for term, defn in BIDDING_GLOSSARY:
        lines.append(f"| **{term}** | {defn} |")
    return "\n".join(lines)
