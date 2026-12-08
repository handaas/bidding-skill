#!/usr/bin/env python3
"""V2 Step 3 — Deliverable Quality Gate for bidding-skill.

Enforces the V2 deliverable-first contract across ANY host agent
(Antigravity, WorkBuddy, Claude Code, Codex, Cursor):
  - Single Flagship Dual-Mode HTML (`标讯机会决策看板_*.html`) with embedded SVG,
    semantic conclusion highlights, dual portraits, Bento caliber, 01-09 headers,
    9-term glossary, and native `@media print` A4/PDF styling.
  - Zero legacy V1 artifacts (`report.html` / `report.md`) and zero legacy/buck-passing
    phrases (`不能据此推断总体`, `明细含未完整采集的来源`, `MCP 回数质检与清洗`,
    `数据草稿（待AI语义审校）`, `严禁将样本金额`).
  - Domain-native Excel (`招投标商机跟进台账_*.xlsx`) & Brief (`标讯机会速报_*.md`)
    plus structured `data.json`.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
from typing import Any, Dict, List

_VISIBLE_MCP_RE = re.compile(r"(?:\bMCP\b|[a-z]+(?:-[a-z]+)*-mcp-server)", re.I)


def _find_visible_mcp_leaks(text: str) -> List[str]:
    if not text or "mcp" not in text.lower():
        return []
    hits: List[str] = []
    for m in _VISIBLE_MCP_RE.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


_VISIBLE_SKILL_META_RE = re.compile(
    r"(?:智能模式识别|当前自动启用|自动路由依据|识别依据：自动识别"
    r"|\b[a-z]+(?:-[a-z]+)+-skill\b|本\s*Skill|专项\s*Skill"
    r"|--max-pages|--deep-probe|--sweep-top|china-geo\.json|无外链\s*CDN|回归审查工具)",
    re.I,
)


def _find_visible_skill_meta_leaks(text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in _VISIBLE_SKILL_META_RE.finditer(text):
        s = max(0, m.start() - 10)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _strip_html_for_text(html_txt: str) -> str:
    cleaned = re.sub(r"<script\b[^>]*>.*?</script>", " ", html_txt, flags=re.S | re.I)
    cleaned = re.sub(r"<style\b[^>]*>.*?</style>", " ", cleaned, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", cleaned)

FORBIDDEN_PHRASES = (
    "MCP 回数质检与清洗",
    "回数质检与清洗",
    "MCP回数质检与清洗",
    "不能据此推断总体",
    "明细含未完整采集的来源",
    "数据草稿（待AI语义审校）",
    "严禁将样本金额",
    "V2 旗舰",
    "旗舰出版级",
    "出版级",
    "作战驾驶舱",
    "按需模块直隐",
    "未选即直隐",
    "零空壳",
    "严禁甩锅",
    "草稿黄条",
    "宿主 AI",
    "跨源核验",
    "跨源穿透",
    "上游开放标记",
    "-公开数据源",
    "AI 潜在机会",
    "AI 机会排雷",
    "多因子智能研判",
    "客户心智占位",
    "商业落地抓手",
)

_VISIBLE_TIER_LEAK_RE = re.compile(r"(?:(?:穿透|核验|核查|投资|股东|关联|风控|传导|取证)\s*[（(]L[1-4][)）]|(?<![A-Za-z0-9/-])L[34](?![店层楼号铺室区座馆期门])(?=[\u4e00-\u9fff]{2}))")

def _find_visible_tier_leaks(text: str) -> List[str]:
    if not text:
        return []
    hits: List[str] = []
    for m in _VISIBLE_TIER_LEAK_RE.finditer(text):
        s = max(0, m.start() - 8)
        e = min(len(text), m.end() + 12)
        frag = " ".join(text[s:e].split())
        if frag not in hits:
            hits.append(frag)
        if len(hits) >= 4:
            break
    return hits


def _check_cross_file_consistency(
    data: Dict[str, Any],
    *,
    md_text: str,
    html_text: str,
    errors: List[str],
    checks: Dict[str, Any],
) -> None:
    """Verify data.json metrics and dry_run flag match rendered Markdown & HTML deliverables."""
    ds = data.get("data_source") or {}
    is_dry = bool(ds.get("dry_run"))
    if not is_dry:
        if md_text and "样例演练" in md_text:
            errors.append("速报 Markdown 残留演练占位文本（样例演练），与实采 data.json 不一致")
        if html_text and "样例演练" in html_text:
            errors.append("HTML 报告残留演练占位文本（样例演练），与实采 data.json 不一致")

    metrics = [m for m in (data.get("metrics") or []) if isinstance(m, dict)]
    checked = 0
    mismatches: List[str] = []
    if md_text and metrics:
        for m in metrics:
            lbl = str(m.get("label") or "").strip()
            val = str(m.get("value") or "").strip()
            if not lbl or not val or val in ("-", "0", "0 条", "0 家"):
                continue
            checked += 1
            # Check raw value or comma-formatted/stripped number presence in md
            val_compact = val.replace(",", "")
            md_compact = md_text.replace(",", "")
            if val not in md_text and val_compact not in md_compact:
                mismatches.append(f"{lbl}={val}")
            if checked >= 3:
                break
    checks["cross_file_metrics_checked"] = checked
    if mismatches and checked > 0 and len(mismatches) == checked:
        errors.append(
            f"速报 Markdown 与 data.json 核心指标不一致（疑似未重新生成旧速报）：{'、'.join(mismatches)}"
        )


FORBIDDEN_LEGACY_FILES = (
    "report.html",
    "report.md",
)


def _find_first(directory: pathlib.Path, pattern: str) -> pathlib.Path | None:
    matches = sorted(directory.glob(pattern))
    return matches[0] if matches else None


def verify_directory(
    out_dir: pathlib.Path,
    *,
    require_ai_insights: bool = False,
) -> Dict[str, Any]:
    out_dir = out_dir.expanduser().resolve()
    errors: List[str] = []
    warnings: List[str] = []
    checks: Dict[str, Any] = {}

    for leg in FORBIDDEN_LEGACY_FILES:
        if (out_dir / leg).is_file():
            errors.append(f"存在已废除的 V1 历史模板文件：{leg}（V2 规范禁止产出旧 report.html / report.md）")

    data_json = _find_first(out_dir, "data.json") or _find_first(out_dir, "*.json")
    cockpit_html = _find_first(out_dir, "标讯机会决策看板_*.html")
    brief_md = _find_first(out_dir, "标讯机会速报_*.md")
    xlsx_file = _find_first(out_dir, "招投标商机跟进台账_*.xlsx")
    docx_file = _find_first(out_dir, "招投标商机与合规取证专报_*.docx") or _find_first(out_dir, "*.docx")
    pdf_file = _find_first(out_dir, "标讯机会决策看板_*.pdf")

    files_found = {
        "data_json": str(data_json) if data_json else None,
        "cockpit_html": str(cockpit_html) if cockpit_html else None,
        "brief_md": str(brief_md) if brief_md else None,
        "xlsx": str(xlsx_file) if xlsx_file else None,
        "docx": str(docx_file) if docx_file else None,
        "pdf": str(pdf_file) if pdf_file else None,
    }
    for key in ("data_json", "cockpit_html", "brief_md", "xlsx", "docx"):
        if not files_found[key]:
            errors.append(f"缺少 V2 必需交付物：{key}")

    opp_enabled = True
    deep_enabled = True
    has_portraits = True
    if data_json and data_json.is_file():
        data = json.loads(data_json.read_text(encoding="utf-8"))
        ds = data.get("data_source") or {}
        core = data.get("core_analysis") or {}
        caliber = data.get("caliber") or {}
        enabled = ds.get("enabled_modules") or (core.get("bidding_opportunities") or {}).get("enabled_modules") or {}
        opp_enabled = bool(enabled.get("opportunities_enabled", True))
        deep_enabled = bool(enabled.get("deep_probe_enabled", True))
        bp = core.get("bidding_profiles") or {}
        has_portraits = bool((bp.get("tender_profile") or {}).get("has_data") or (bp.get("win_profile") or {}).get("has_data"))

        ai_applied = bool(ds.get("ai_insights_applied"))
        checks["schema_version"] = data.get("schema_version") or "v2"
        checks["ai_insights_applied"] = ai_applied
        checks["has_dual_profiles"] = has_portraits
        checks["opportunities_enabled"] = opp_enabled
        checks["deep_probe_enabled"] = deep_enabled
        if require_ai_insights and not ai_applied:
            errors.append("未检测到宿主 AI 深度研判注入（ai_insights_applied=false）")
        if not caliber.get("data_scope") or not caliber.get("reference_basis") or not caliber.get("limit"):
            errors.append("data.json caliber 缺少正式三段口径（data_scope / reference_basis / limit）")

    def _check_text(label: str, path: pathlib.Path | None, *, is_html: bool) -> None:
        if not path or not path.is_file():
            return
        txt = path.read_text(encoding="utf-8")
        for bad in FORBIDDEN_PHRASES:
            if bad in txt:
                errors.append(f"{label} 残留禁用旧文案：{bad}")
        visible_txt = _strip_html_for_text(txt) if is_html else txt
        mcp_leaks = _find_visible_mcp_leaks(visible_txt)
        if mcp_leaks:
            errors.append(f"{label} 残留底层术语 MCP：{'；'.join(mcp_leaks)}")
        meta_leaks = _find_visible_skill_meta_leaks(visible_txt)
        if meta_leaks:
            errors.append(f"{label} 残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
        tier_leaks = _find_visible_tier_leaks(visible_txt)
        if tier_leaks:
            errors.append(f"{label} 残留内部层级标签：{'；'.join(tier_leaks)}")
        for req in ("口径与边界", "数据范围", "参考依据", "需要注意的点"):
            if req not in txt:
                errors.append(f"{label} 缺少正式口径项：{req}")
        if has_portraits:
            for req in ("招标画像", "中标画像"):
                if req not in txt:
                    errors.append(f"{label} 缺少双视角画像：{req}")
        if opp_enabled and "周期复购与潜在商机" not in txt:
            errors.append(f"{label} 缺少周期复购与潜在商机分析板块")
        if not opp_enabled and is_html and "定期复购潜在商机池" in txt:
            errors.append(f"{label} 已关闭商机模块但仍渲染了商机池空壳")
        if "术语注释" not in txt and "名词解释" not in txt:
            errors.append(f"{label} 缺少指标口径与术语注释")
        if is_html:
            svg_cnt = txt.count("<svg")
            hl_cnt = txt.count('class="hl-')
            checks["cockpit_svg_count"] = svg_cnt
            checks["cockpit_highlight_count"] = hl_cnt
            if svg_cnt < 1:
                errors.append(f"{label} 未检测到离线内嵌静态 SVG 图表")
            if hl_cnt < 5:
                errors.append(f"{label} 结论性关键词语义高亮数量过少（{hl_cnt}）")
            for marker, desc in (
                ("exec-strip", "顶部核心决策研判摘要条"),
                ("bv-bento-caliber", "统一 Bento 口径组件"),
                ("bv-sec-num", "统一 01–09 编号章节头"),
                ("@media print", "原生 A4 打印/PDF 排版样式"),
            ):
                if marker not in txt:
                    errors.append(f"{label} 缺少 {desc}（{marker}）")

    _check_text("cockpit_html", cockpit_html, is_html=True)
    _check_text("brief_md", brief_md, is_html=False)
    if data_json and data_json.is_file():
        _check_cross_file_consistency(
            data,
            md_text=brief_md.read_text(encoding="utf-8") if (brief_md and brief_md.is_file()) else "",
            html_text=_strip_html_for_text(cockpit_html.read_text(encoding="utf-8")) if (cockpit_html and cockpit_html.is_file()) else "",
            errors=errors,
            checks=checks,
        )

    if xlsx_file and xlsx_file.is_file():
        try:
            import openpyxl
            wb = openpyxl.load_workbook(xlsx_file)
            expected_sheets = 5 + (1 if opp_enabled else 0) + (1 if deep_enabled else 0)
            checks["excel_sheets"] = len(wb.sheetnames)
            checks["excel_sheetnames"] = list(wb.sheetnames)
            if len(wb.sheetnames) != expected_sheets:
                errors.append(f"Excel 工作表数不符：期望 {expected_sheets}，实际 {len(wb.sheetnames)}")
            if "分页覆盖与数据口径" not in wb.sheetnames:
                errors.append("Excel 缺少「分页覆盖与数据口径」Sheet")
            else:
                s5_txt = "\n".join(str(c) for r in wb["分页覆盖与数据口径"].iter_rows(values_only=True) for c in r if c)
                for req in ("数据范围", "参考依据", "需要注意的点", "数据问题发现以及处理方式", "指标口径与专业术语注释"):
                    if req not in s5_txt:
                        errors.append(f"Excel Sheet5 缺少：{req}")
                for bad in FORBIDDEN_PHRASES:
                    if bad in s5_txt:
                        errors.append(f"Excel 残留禁用旧文案：{bad}")
            x_parts = list(wb.sheetnames)
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        if isinstance(cell, str):
                            x_parts.append(cell)
            x_joined = "\n".join(x_parts)
            mcp_leaks = _find_visible_mcp_leaks(x_joined)
            if mcp_leaks:
                errors.append(f"Excel 台账残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(x_joined)
            if meta_leaks:
                errors.append(f"Excel 台账残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(x_joined)
            if tier_leaks:
                errors.append(f"Excel 台账残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in x_joined:
                    errors.append(f"Excel 台账残留禁用文案：{bad}")
        except Exception as exc:
            errors.append(f"Excel 校验失败：{exc}")

    if docx_file and docx_file.is_file():
        try:
            import docx as _docx
            doc_obj = _docx.Document(str(docx_file))
            d_parts: List[str] = [p.text for p in doc_obj.paragraphs if p.text]
            for tbl in doc_obj.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        if cell.text:
                            d_parts.append(cell.text)
            for s in doc_obj.sections:
                for p in list(s.header.paragraphs) + list(s.footer.paragraphs):
                    if p.text:
                        d_parts.append(p.text)
            d_joined = "\n".join(d_parts)
            checks["docx_paragraphs"] = len(doc_obj.paragraphs)
            checks["docx_tables"] = len(doc_obj.tables)
            checks["docx_images"] = len(doc_obj.inline_shapes)
            if len(doc_obj.tables) < 4:
                errors.append(f"Word 专报表格数过少（{len(doc_obj.tables)} < 4）")
            if int(checks.get("cockpit_svg_count") or 0) >= 1 and len(doc_obj.inline_shapes) < 1:
                errors.append("Word 专报未嵌入可视化图表图片（docx_images=0）")
            if "专项决策报告" not in d_joined:
                errors.append("Word 专报缺少首页封面标识（专项决策报告）")
            for bad in FORBIDDEN_PHRASES:
                if bad in d_joined:
                    errors.append(f"Word 专报残留禁用旧文案：{bad}")
            mcp_leaks = _find_visible_mcp_leaks(d_joined)
            if mcp_leaks:
                errors.append(f"Word 专报残留底层术语 MCP：{'；'.join(mcp_leaks)}")
            meta_leaks = _find_visible_skill_meta_leaks(d_joined)
            if meta_leaks:
                errors.append(f"Word 专报残留 Skill 自述/工程元描述：{'；'.join(meta_leaks)}")
            tier_leaks = _find_visible_tier_leaks(d_joined)
            if tier_leaks:
                errors.append(f"Word 专报残留内部层级标签：{'；'.join(tier_leaks)}")
            for bad in FORBIDDEN_PHRASES:
                if bad in d_joined:
                    errors.append(f"Word 专报残留禁用文案：{bad}")
            for req in ("口径与边界", "数据范围", "参考依据", "需要注意的点", "数据问题发现以及处理方式", "术语注释"):
                if req not in d_joined:
                    errors.append(f"Word 专报缺少必需板块或口径项：{req}")
            if has_portraits:
                for req in ("招标画像", "中标画像"):
                    if req not in d_joined:
                        errors.append(f"Word 专报缺少双视角画像：{req}")
            if opp_enabled and "周期复购与潜在商机" not in d_joined:
                errors.append("Word 专报缺少周期复购与潜在商机板块")
            if not opp_enabled and "经排雷有效定期复购甲方池" in d_joined:
                errors.append("Word 专报已关闭商机模块但仍渲染了复购商机空壳")
        except Exception as exc:
            errors.append(f"Word 校验失败：{exc}")

    return {
        "ok": len(errors) == 0,
        "dir": str(out_dir),
        "files": files_found,
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, help="包含 V2 招投标交付物的目录（如 output/v2/case）")
    parser.add_argument("--require-ai-insights", action="store_true", help="要求已注入宿主 AI 深度研判（ai_insights.json）")
    args = parser.parse_args()
    res = verify_directory(pathlib.Path(args.dir), require_ai_insights=args.require_ai_insights)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
