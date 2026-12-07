#!/usr/bin/env python3
"""V2 Step 2 — Compile clean data.json (+ optional ai_insights.json) into all flagship deliverables.

Zero draft banners, zero legacy A4 report.html / report.md duplication.
Produces one cohesive V2 delivery bundle in `--output-dir`:
  1. 标讯机会决策看板_<主体>.html      — Single Flagship Dual-Mode HTML (Interactive + A4 Print/PDF)
  2. 招投标商机作战台账_<主体>.xlsx     — 5–7 Sheet CRM Workbook
  3. 招投标商机与合规取证专报_<主体>.docx — Editable Bid-Decision & Compliance Review Word Memo
  4. 标讯机会速报_<主体>.md             — Executive IM Brief
  5. data.json                          — Structured dataset (with AI insights merged if provided)
  6. 标讯机会决策看板_<主体>.pdf       — Optional A4 PDF compiled from the same Flagship HTML (`--pdf`)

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

from bidding_visuals import sanitize_scope_copy
from common import json_dumps, print_json
from deliver_bidding_brief import render_brief_markdown
from deliver_bidding_cockpit import cockpit_html_to_pdf, render_cockpit_html
from deliver_bidding_docx import build_bidding_docx
from deliver_bidding_workbook import build_bidding_workbook
from opportunity_model import (
    build_ai_opportunity_analysis,
    build_bidding_opportunity_model,
    build_formal_caliber_spec,
)
from verify_gate import verify_directory


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", str(name or "").strip()).strip("_")
    return (cleaned or "招投标市场")[:40]


def _merge_ai_insights(payload: Dict[str, Any], insights: Mapping[str, Any]) -> Dict[str, Any]:
    """Blend optional host-AI deep reasoning into the data bundle cleanly without ceremony."""
    out = copy.deepcopy(payload)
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
    """Ensure caliber_formal, forensics methodology, and legacy scope copy are V2-clean."""
    out = _scrub_user_copy(copy.deepcopy(payload))
    out.setdefault("schema_version", "v2")
    out.setdefault("domain", "bidding")
    ds = out.setdefault("data_source", {})
    # Strip legacy V1 draft status so no downstream consumer ever treats V2 output as a draft
    ds.pop("semantic_review", None)
    core = out.setdefault("core_analysis", {})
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
            "融合 L3 标讯明细/正文候选人深度统计与 L4 跨企业工商 4 级穿透/高管/同址同电/风险核查；"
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
    """Compile all V2 deliverables into `output_dir` and run `verify_gate.py`."""
    out_dir = pathlib.Path(output_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # Remove any accidental legacy V1 files if reusing an existing directory
    for legacy_name in ("report.html", "report.md"):
        leg = out_dir / legacy_name
        if leg.is_file():
            leg.unlink()

    bundle = _refresh_v2_model_fields(dict(payload))
    if isinstance(ai_insights, Mapping) and ai_insights:
        bundle = _merge_ai_insights(bundle, ai_insights)

    subject = bundle.get("subject") or {}
    safe_name = _safe_filename(str(subject.get("enterprise") or subject.get("match_raw") or "招投标市场"))

    cockpit_path = out_dir / f"标讯机会决策看板_{safe_name}.html"
    xlsx_path = out_dir / f"招投标商机作战台账_{safe_name}.xlsx"
    docx_path = out_dir / f"招投标商机与合规取证专报_{safe_name}.docx"
    brief_path = out_dir / f"标讯机会速报_{safe_name}.md"
    data_path = out_dir / "data.json"
    pdf_path = out_dir / f"标讯机会决策看板_{safe_name}.pdf"

    cockpit_html = render_cockpit_html(bundle)
    cockpit_path.write_text(cockpit_html, encoding="utf-8")
    build_bidding_workbook(bundle, xlsx_path)
    build_bidding_docx(bundle, docx_path, cockpit_html=cockpit_html)
    brief_path.write_text(render_brief_markdown(bundle), encoding="utf-8")

    deliverables: List[Dict[str, str]] = [
        {"kind": "cockpit_html", "title": "标讯机会决策看板（交互+打印A4）", "path": str(cockpit_path)},
        {"kind": "xlsx", "title": "招投标商机作战台账（CRM）", "path": str(xlsx_path)},
        {"kind": "docx", "title": "招投标商机与合规取证专报（Word可编辑）", "path": str(docx_path)},
        {"kind": "brief_md", "title": "标讯机会速报（IM直发）", "path": str(brief_path)},
        {"kind": "data_json", "title": "结构化分析数据包", "path": str(data_path)},
    ]
    if emit_pdf:
        cockpit_html_to_pdf(cockpit_html, pdf_path)
        deliverables.append({"kind": "pdf", "title": "标讯机会决策报告（出版级A4 PDF）", "path": str(pdf_path)})

    bundle["deliverables"] = deliverables
    data_path.write_text(json_dumps(bundle, pretty=True), encoding="utf-8")

    gate = verify_directory(out_dir)
    return {
        "ok": gate["ok"],
        "output_dir": str(out_dir),
        "ai_insights_applied": bool((bundle.get("data_source") or {}).get("ai_insights_applied")),
        "deliverables": deliverables,
        "verify_gate": gate,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="V2 Step 2: Compile data.json (+ optional ai_insights.json) into all flagship deliverables.")
    parser.add_argument("--input", required=True, help="Input data.json (or raw bidding JSON) path")
    parser.add_argument("--insights", help="Optional ai_insights.json produced by host AI agent")
    parser.add_argument("--output-dir", required=True, help="Output directory for V2 deliverables")
    parser.add_argument("--pdf", action="store_true", help="Also export publication-grade A4 PDF from the Flagship HTML")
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
