#!/usr/bin/env python3
"""V3 Step 2 — Compile clean data.json (+ optional ai_insights.json) into mode-specific final deliverables.

Mode-specific final deliverable matrix (`DELIVERABLE_MATRIX`):
  - `opportunity` / `enterprise` / `default` : HTML看板 + Word (.docx) + Excel (.xlsx) + data.json
  - `market`                                 : HTML看板 + Word (.docx) + Excel (.xlsx) + data.json
  - `compare`                                : Word (.docx) + Excel (.xlsx) + data.json (NO HTML)
  - `compliance`                             : Word (.docx) + Excel (.xlsx) + data.json (NO HTML)

Retired formats (`.md` IM brief, standalone `.pdf`, `.pptx`, and `.html` on compare/compliance)
are NEVER written to `output_dir`, and any stale copies are purged on compile.
For `emit_html=False` modes, chart HTML/SVG is rendered strictly in memory solely to rasterize
2x Retina PNG figures into the Word deliverable (`docx_images >= 2`).
`--pdf` is accepted as a harmless CLI compatibility no-op.
Automatically executes `verify_gate.py` at the end and returns structured JSON.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Mapping, Optional

from bidding_scenarios import (
    build_compare_data_insights,
    compare_report_metrics,
    get_scenario_meta,
    rebuild_archived_compare_model,
    resolve_scenario_mode,
)
from bidding_visuals import sanitize_scope_copy
from common import json_dumps, print_json
from deliver_bidding_cockpit import render_cockpit_html
from deliver_bidding_docx import build_bidding_docx
from deliver_bidding_scenarios import (
    build_compare_workbook,
    build_market_workbook,
    build_scenario_docx,
    render_compare_cockpit_html,
    render_market_cockpit_html,
)
from deliver_bidding_workbook import build_bidding_workbook
from opportunity_model import (
    build_ai_opportunity_analysis,
    build_bidding_opportunity_model,
    build_formal_caliber_spec,
)
from verify_gate import verify_directory


DELIVERABLE_MATRIX: Dict[str, Dict[str, bool]] = {
    "opportunity": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "enterprise": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "default": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "market": {"emit_html": True, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "compare": {"emit_html": False, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
    "compliance": {"emit_html": False, "emit_docx": True, "emit_xlsx": True, "emit_md": False, "emit_pdf": False},
}


def get_deliverable_spec(mode: str) -> Dict[str, bool]:
    key = str(mode or "opportunity").strip().lower()
    return dict(DELIVERABLE_MATRIX.get(key, DELIVERABLE_MATRIX["opportunity"]))


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "招投标市场")[:40]


def _purge_stale_outputs(out_dir: pathlib.Path, keep_paths: set[pathlib.Path]) -> None:
    resolved_keep = {p.resolve() for p in keep_paths}
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()
    for ext in ("*.html", "*.md", "*.pdf", "*.pptx", "*.xlsx", "*.docx"):
        for f in out_dir.glob(ext):
            if f.is_file() and f.resolve() not in resolved_keep:
                f.unlink()


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    """Blend optional host-AI deep reasoning into the data bundle cleanly without ceremony."""
    out = copy.deepcopy(payload)
    if isinstance(insights, Mapping) and isinstance(insights.get("data_insights"), list) and insights.get("data_insights"):
        out["data_insights"] = list(insights["data_insights"])
        out["data_insights_source"] = "ai_override"
    core = out.setdefault("core_analysis", {})
    opp = core.get("bidding_opportunities")
    ds = out.setdefault("data_source", {})

    # 1. Optional executive highlight cards for top Hero Decision Strip
    exec_hl = insights.get("executive_highlights")
    if isinstance(exec_hl, list) and exec_hl:
        out["executive_highlights"] = [dict(c) for c in exec_hl if isinstance(c, Mapping) and c.get("body")][:4]

    # 2. Optional AI Opportunity Analysis override (executive_judgment, warnings, P0/P1/P2 cards)
    opp_override = insights.get("opportunity_analysis")
    if isinstance(opp_override, Mapping) and isinstance(opp, dict):
        en = opp.get("enabled_modules") or {}
        if en.get("opportunities_enabled", True):
            opp["ai_opportunity_analysis"] = build_ai_opportunity_analysis(
                subject_name=str(opp.get("subject_name") or (out.get("subject") or {}).get("enterprise") or "-"),
                dual_profiles=opp.get("dual_profiles") or core.get("bidding_profiles") or {},
                potentials=opp.get("potential_opportunities") or [],
                purchases=opp.get("purchase_leads") or [],
                planned_projects=opp.get("planned_projects") or [],
                forensics=opp.get("forensics") or {},
                hygiene=opp.get("data_hygiene") or {},
                search_mode=bool(opp.get("search_mode")),
                dry_run=bool(ds.get("dry_run")),
                external_ai_override=opp_override,
            )

    # 3. Optional dual-portrait commentary enrichment
    pc = insights.get("portrait_commentary")
    if isinstance(pc, Mapping):
        bp = core.get("bidding_profiles")
        if isinstance(bp, dict):
            if pc.get("dual_role_summary"):
                bp["dual_role_summary"] = str(pc["dual_role_summary"])
            if pc.get("tender_action") and isinstance(bp.get("tender_profile"), dict):
                bp["tender_profile"]["action_takeaway"] = str(pc["tender_action"])
            if pc.get("win_action") and isinstance(bp.get("win_profile"), dict):
                bp["win_profile"]["action_takeaway"] = str(pc["win_action"])
            if isinstance(opp, dict):
                opp["dual_profiles"] = bp

    ds["ai_insights_applied"] = True
    ds["ai_insights_at"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return out


_REPORT_COPY = (
    ('若属上游器件/分包伙伴，可在其中标公示后 15–30 天内切入项目履约配套采购；若属同业竞对，建议避开其核心大本营正面硬拼，转向其覆盖薄弱区域或新兴细分场景突破。', '如有配套供货需求，可联系中标方核实分包条件和供货时间。同类供应商可按地区和品类比较中标分布。'),
    ('拟建阶段切入竞争壁垒最高、价格战最轻；建议提前对接项目业主技术部门或设计院，开展方案交流并推动核心参数入围技术规格书。', '项目仍处于拟建阶段。先查阅立项与审批文件，再向业主确认建设进度、采购范围和预计招标时间。'),
    ('直采询比价决策链条短，建议 48 小时内核对交付地区与规格参数，快速提交标准化报价单与现货/交期承诺。', '报价前先与采购方确认规格、数量、交货地点及截止时间，再核实库存和交期。'),
    ('先核查拦截失真周期与过期直采，再按 P0/P1/P2 优先级沉淀可执行商务切入线索。', '剔除周期估算依据不足和已经截止的项目，再按采购进度安排联系。'),
    ('当前无通过排雷校验的有效定期复购甲方记录（全部异常或伪周期记录已自动隔离）。', '本次没有足够的采购记录可用于估计复购周期。'),
    ('」客户盘，开展中标项目二次配套分包、联合体协同或同客群竞对突破。', '」客户的采购记录，核查项目是否允许分包或联合投标。'),
    ('周期复购与潜在商机有效性核查与优先级研判', '复购记录核查及跟进顺序'),
    ('市场格局相对分散，具备全国或区域卡位窗口', '中标企业分布较分散，建议分别核对各地区的采购频次和准入要求'),
    ('赛道核心量化基线、景气曲线与价格带图表', '招采规模、月度变化与金额分布'),
    ('招标画像与中标画像（双视角深度解析）', '企业招标与中标情况'),
    ('可信度评级（5 点仪表）与排雷清单', '可信度分级和异常记录'),
    ('经异常与重复数据排雷，本次共拦截', '核查异常和重复记录后，本次排除'),
    ('周期复购与潜在商机综合研判', '复购周期与采购线索'),
    ('融合双画像与重复/异常核查', '区分招标和中标记录，剔除重复及异常公告'),
    ('经排雷有效定期复购甲方池', '可估算复购周期的采购方'),
    ('经排雷可信的周期复购甲方', '可估算复购周期的采购方'),
    ('赛道景气与结构可视化图谱', '招采趋势和项目分布'),
    ('经排雷验证的稳健周期甲方', '有规律采购记录的单位'),
    ('经异常与重复公告排雷后', '剔除异常和重复公告后'),
    ('周期复购与潜在商机研判', '复购周期与采购线索'),
    ('经排雷有效定期复购商机', '有复购记录的采购方'),
    ('异常与失真预测排雷清单', '未纳入估算的异常记录'),
    ('P1（重点推进/切入）', 'P1（重点跟进）'),
    ('」中标交付主战场与「', '」领域的中标记录和「'),
    ('系统已自动去重并拦截', '已剔除重复公告和'),
    ('异常/重复排雷说明', '未纳入估算的原因'),
    ('招/中标双画像拆解', '招标和中标记录中识别'),
    ('赛道头部中标玩家', '主要中标企业'),
    ('核心优势赛道聚焦', '主要中标品类为'),
    ('风险与排雷提示：', '注意事项：'),
    ('潜在商机智能排雷', '采购记录核查'),
    ('P2（生态协同）', 'P2（后续关注）'),
    ('跟进已拦截的失真', '跟进已排除的异常'),
    ('同客群竞对突破', '同类客户的采购情况'),
    ('经排雷有效线索', '已核查采购记录'),
    ('商机排雷确认', '核对采购记录'),
    ('排雷拦截总数', '排除的异常记录'),
    ('异常排雷清单', '异常记录清单'),
    ('异常周期排雷', '采购周期核查'),
    ('失真周期预测', '依据不足的周期估计'),
    ('核心量化基线', '主要统计指标'),
    ('商务机会研判', '采购机会评估'),
    ('行业市场研判', '市场分析'),
    ('实务推进上应', '建议'),
    ('画像综合研判', '情况分析'),
    ('生态分包机会', '分包机会'),
    ('双侧画像拆解', '招标和中标记录中识别'),
    ('提炼核心打法', '整理跟进安排'),
    ('异常周期信号', '异常周期记录'),
    ('可依托其「', '可结合其在「'),
    ('已拦截失真', '已排除异常'),
    ('经排雷可信', '经核查可用'),
    ('核心大本营', '主要市场'),
    ('经排雷验证', '经核查'),
    ('生态切入点', '配套需求'),
    ('研判结论：', '核查结果：'),
    ('量化基线', '统计基准'),
    ('大客户盘', '主要客户'),
    ('当前红线', '当前风险'),
    ('整理研判', '整理'),
    ('排雷警示', '异常记录说明'),
    ('异常排雷', '异常核查'),
    ('排雷清单', '异常清单'),
    ('前置卡位', '跟踪立项进度'),
    ('优势印证', '比较结果'),
    ('研判维度', '分析项目'),
    ('拦截失真', '排除异常'),
    ('全量概览', '汇总'),
    ('严防跟进', '避免跟进'),
    ('经排雷', '经核查'),
    ('赛道', '行业'),
)
_REPORT_FIELDS = frozenset({
    "summary", "abstract", "executive_summary", "headline", "body", "feature", "evidence",
    "interpretation", "topic", "sentence", "conclusion", "tag", "scope_note", "data_scope",
    "attention_points", "attention_text", "reference_basis", "limit", "hint", "label", "match_type",
    "action", "summary_text", "summary_line", "action_takeaway", "methodology_note", "fto_disclaimer",
    "executive_judgment", "source_tag", "pool_tag", "处理方式", "发现情况", "问题类型",
    'AI 切入策略与建议', '风险与排雷提示', '中标画像综合研判', '招标画像综合研判', 'methodology_note',
})


def _refresh_report_copy(bundle: Dict[str, Any]) -> None:
    """Update earlier report prose only. Keep record titles, source text, codes and totals intact."""
    def rewrite(value, field):
        if isinstance(value, str) and field in _REPORT_FIELDS:
            for old, new in _REPORT_COPY:
                value = value.replace(old, new)
            return value
        if isinstance(value, list):
            for index, item in enumerate(value):
                value[index] = rewrite(item, field)
            return value
        if isinstance(value, dict):
            for key, item in value.items():
                value[key] = rewrite(item, key)
            return value
        return value

    # Titles in original records (news, patents, projects) and all identifier fields stay as supplied.
    for key in ("title", "subtitle", "summary", "abstract", "executive_summary", "executive_highlights",
                "insights", "data_insights", "decision_evidence", "metrics", "caliber", "caliber_formal",
                "synthesized_conclusions", "core_analysis"):
        if key in bundle:
            bundle[key] = rewrite(bundle[key], "headline" if key in ("title", "subtitle") else key)
    for item in bundle.get("executive_highlights") or []:
        if isinstance(item, dict) and "title" in item:
            item["title"] = rewrite(item["title"], "headline")
    for key in ("quality_report", "data_hygiene"):
        source = bundle.get("data_source") or {}
        if key in source:
            source[key] = rewrite(source[key], key)


def _scrub_user_copy(obj: Any, *, key: str = "") -> Any:
    if key in (
        "mcp_server", "mcp_servers", "server", "server_name", "server_dir",
        "tool", "tools", "analysis_mode", "keywordType", "schema_version",
        "report_type", "domain", "kind", "path", "url",
    ):
        return obj
    if key == "products" and isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, str):
        return sanitize_scope_copy(obj)
    if isinstance(obj, list):
        return [_scrub_user_copy(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub_user_copy(v, key=str(k)) for k, v in obj.items()}
    return obj


def _refresh_v2_model_fields(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure caliber_formal, forensics methodology, and legacy scope copy are V3-clean."""
    out = _scrub_user_copy(copy.deepcopy(payload))
    out["schema_version"] = "v3"
    out.setdefault("domain", "bidding")
    ds = out.setdefault("data_source", {})
    # Strip legacy V1 draft status so no downstream consumer ever treats output as a draft
    ds.pop("semantic_review", None)
    core = out.setdefault("core_analysis", {})
    scen_mode = resolve_scenario_mode(out)
    if scen_mode in ("compare", "market"):
        ds["scenario_mode"] = scen_mode
        core["scenario_mode"] = scen_mode
        if scen_mode == "compare" and core.get("competitor_compare"):
            model = core["competitor_compare"]
            if not model.get("evidence_version"):
                model = core["competitor_compare"] = rebuild_archived_compare_model(model, ds.get("generated_at"))
                out.pop("data_insights", None)
                out.pop("data_insights_source", None)
            caliber = model["caliber_formal"]
            out.setdefault("caliber", {}).update({
                "data_scope": caliber["data_scope"], "reference_basis": caliber["reference_basis"],
                "limit": caliber["attention_text"],
            })
            out["metrics"] = compare_report_metrics(model)
            cards = model["executive_highlights"]
            out["executive_highlights"] = cards
            out["abstract"] = cards[0]["body"] if cards else caliber["data_scope"]
            out["summary"] = " ".join(c["body"] for c in cards) or caliber["data_scope"]
            ds["data_hygiene"] = model["data_hygiene"]
        return out
    subject = out.get("subject") or {}
    sname = str(subject.get("enterprise") or subject.get("match_raw") or "招投标市场")

    opp = core.get("bidding_opportunities")
    if not isinstance(opp, dict):
        opp = build_bidding_opportunity_model(
            out,
            search_mode=bool(ds.get("search_mode")),
            dry_run=bool(ds.get("dry_run")),
        )
        core["bidding_opportunities"] = opp

    en = opp.get("enabled_modules") or ds.get("enabled_modules") or {
        "opportunities_enabled": bool(opp.get("potential_opportunities") or opp.get("purchase_leads")),
        "potential_enabled": bool(opp.get("potential_opportunities")),
        "purchase_enabled": bool(opp.get("purchase_leads")),
        "deep_probe_enabled": bool((opp.get("forensics") or {}).get("deep_probe_enabled", True)),
    }
    opp["enabled_modules"] = en
    ds["enabled_modules"] = en

    cf = build_formal_caliber_spec(
        out,
        subject_name=sname,
        notices=opp.get("notice_records") or [],
        pagination_list=opp.get("pagination_summary") or [],
        enabled_modules=en,
        search_mode=bool(opp.get("search_mode") or ds.get("search_mode")),
        dry_run=bool(ds.get("dry_run")),
    )
    opp["caliber_formal"] = cf
    out["caliber"] = {
        "match_target": sname,
        "match_type": "招投标市场检索" if (opp.get("search_mode") or ds.get("search_mode")) else "企业主体全维度标讯分析",
        "data_scope": cf["data_scope"],
        "reference_basis": cf["reference_basis"],
        "limit": cf["attention_text"],
        "products": [p.get("name") for p in (ds.get("products") or []) if isinstance(p, Mapping) and p.get("name")],
    }
    if isinstance(opp.get("forensics"), dict):
        opp["forensics"]["methodology"] = (
            "融合标讯明细/正文候选人深度统计与跨企业工商 4 级股权/高管/同址同电/风险核查；"
            "严格区分「集团内关联单位同标（《招投标法实施条例》第34条核查）」与「外部隐蔽关联疑似串标」，"
            "均标注客观证据链与关注等级，用于辅助合规初筛与原件核验。"
        )
    if opp.get("ai_opportunity_analysis") and not ds.get("ai_insights_applied"):
        opp["ai_opportunity_analysis"] = build_ai_opportunity_analysis(
            subject_name=sname,
            dual_profiles=opp.get("dual_profiles") or core.get("bidding_profiles") or {},
            potentials=opp.get("potential_opportunities") or [],
            purchases=opp.get("purchase_leads") or [],
            planned_projects=opp.get("planned_projects") or [],
            forensics=opp.get("forensics") or {},
            hygiene=opp.get("data_hygiene") or {},
            search_mode=bool(opp.get("search_mode") or ds.get("search_mode")),
            dry_run=bool(ds.get("dry_run")),
        )
    # Sanitize any legacy V1 fields if migrating from an older captured JSON
    for k in ("abstract", "summary"):
        if out.get(k):
            out[k] = sanitize_scope_copy(out[k])
    return out


def compile_deliverables(
    payload: Mapping[str, Any],
    output_dir: pathlib.Path,
    *,
    ai_insights: Optional[Mapping[str, Any]] = None,
    emit_pdf: bool = False,
) -> Dict[str, Any]:
    """Compile mode-specific V3 deliverables into `output_dir` and run `verify_gate.py`."""
    _ = emit_pdf  # Accepted as harmless CLI/API compatibility no-op under V3 (standalone .pdf retired)
    _ndg_dir = str(pathlib.Path(__file__).resolve().parent)
    if _ndg_dir not in sys.path:
        sys.path.insert(0, _ndg_dir)
    from no_data_guard import abort_if_no_data as _abort_if_no_data
    _abort_if_no_data(payload, domain_slug="bidding-skill", domain_label="招投标与政企采购")

    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _purge_stale_outputs(out_dir, set())

    bundle = _refresh_v2_model_fields(dict(payload))
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, ai_insights)

    from report_evidence import enrich_report
    enrich_report(bundle, "bidding")
    _refresh_report_copy(bundle)

    scen_mode = resolve_scenario_mode(bundle)
    if bundle.get("data_insights_source") != "ai_override":
        if scen_mode == "compare":
            cards = build_compare_data_insights(bundle)
            bundle["data_insights"] = (bundle.get("decision_evidence", []) + cards)[:6]
            if bundle["data_insights"]:
                bundle["data_insights"][0]["scope_note"] = bundle["data_source"]["quality_report"]["scope_note"]
        else:
            from data_insights_engine import build_data_insights
            bundle["data_insights"] = build_data_insights(bundle)

    subject = bundle.get("subject") or {}
    safe_name = _safe_filename(str(subject.get("enterprise") or subject.get("match_raw") or "招投标市场"))
    spec = get_deliverable_spec(scen_mode)
    meta = get_scenario_meta(scen_mode)

    cockpit_path = out_dir / f"{meta['html_prefix']}_{safe_name}.html"
    xlsx_path = out_dir / f"{meta['xlsx_prefix']}_{safe_name}.xlsx"
    docx_path = out_dir / f"{meta['docx_prefix']}_{safe_name}.docx"
    data_path = out_dir / "data.json"

    from report_layout_flow import (
        apply_institutional_docx_flow as _apply_docx_flow,
        apply_institutional_html_flow as _apply_html_flow,
    )

    if scen_mode == "compare":
        # Render chart HTML strictly in memory solely to rasterize high-DPI PNG charts into Word
        in_memory_html = render_compare_cockpit_html(bundle)
        build_compare_workbook(bundle, xlsx_path)
        build_scenario_docx(bundle, docx_path, cockpit_html=in_memory_html)
    elif scen_mode == "market":
        cockpit_html = _apply_html_flow(render_market_cockpit_html(bundle), bundle)
        if spec["emit_html"]:
            cockpit_path.write_text(cockpit_html, encoding="utf-8")
        build_market_workbook(bundle, xlsx_path)
        build_scenario_docx(bundle, docx_path, cockpit_html=cockpit_html)
    elif scen_mode == "compliance":
        # Render chart HTML strictly in memory solely to rasterize high-DPI PNG charts into Word
        in_memory_html = render_cockpit_html(bundle)
        build_bidding_workbook(bundle, xlsx_path)
        build_bidding_docx(bundle, docx_path, cockpit_html=in_memory_html)
    else:  # opportunity / enterprise / default
        cockpit_html = _apply_html_flow(render_cockpit_html(bundle), bundle)
        if spec["emit_html"]:
            cockpit_path.write_text(cockpit_html, encoding="utf-8")
        build_bidding_workbook(bundle, xlsx_path)
        build_bidding_docx(bundle, docx_path, cockpit_html=cockpit_html)

    _apply_docx_flow(docx_path, bundle)

    deliverables: List[Dict[str, str]] = []
    keep_paths: set[pathlib.Path] = set()
    if spec["emit_html"]:
        deliverables.append({"kind": "cockpit_html", "title": f"{meta['html_prefix']}（交互+打印A4）", "path": str(cockpit_path)})
        keep_paths.add(cockpit_path)
    if spec["emit_docx"]:
        deliverables.append({"kind": "docx", "title": f"{meta['docx_prefix']}（Word可编辑）", "path": str(docx_path)})
        keep_paths.add(docx_path)
    if spec["emit_xlsx"]:
        deliverables.append({"kind": "xlsx", "title": f"{meta['xlsx_prefix']}（Excel）", "path": str(xlsx_path)})
        keep_paths.add(xlsx_path)
    deliverables.append({"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)})

    # Final purge guarantee: zero retired or stale files remain in out_dir
    _purge_stale_outputs(out_dir, keep_paths)

    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    from workbook_metric_sheet import add_workbook_metrics
    add_workbook_metrics(deliverables, bundle, sanitize_scope_copy=sanitize_scope_copy)

    from html_report_style import apply_html_style
    apply_html_style(deliverables, bundle)

    from workbook_style import style_deliverables
    style_deliverables(deliverables, bundle)

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "scenario_mode": scen_mode,
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="V3 Step 2: Compile data.json (+ optional ai_insights.json) into mode-specific final deliverables.")
    parser.add_argument("--input", required=True, help="Input data.json (or raw bidding JSON) path")
    parser.add_argument("--insights", help="Optional ai_insights.json produced by host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory for V3 deliverables")
    parser.add_argument("--pdf", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    in_path = pathlib.Path(args.input).expanduser().resolve()
    payload = json.loads(in_path.read_text(encoding="utf-8"))
    ai_insights = None
    if args.insights:
        ai_insights = json.loads(pathlib.Path(args.insights).expanduser().resolve().read_text(encoding="utf-8"))

    res = compile_deliverables(payload, pathlib.Path(args.output_dir), ai_insights=ai_insights, emit_pdf=args.pdf)
    print_json(res)
    if not res["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
