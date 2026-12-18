#!/usr/bin/env python3
"""CRM Excel deliverable generator for bidding-skill (7 sheets full; optional modules hidden cleanly)."""
from __future__ import annotations

import pathlib
import re
from typing import Any, Dict, List, Mapping

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from opportunity_model import build_bidding_opportunity_model

NAVY_FILL = PatternFill("solid", fgColor="0F3A6E")
SUB_FILL = PatternFill("solid", fgColor="1E5A9C")
ZEBRA_FILL = PatternFill("solid", fgColor="F4F8FD")
ACCENT_FILL = PatternFill("solid", fgColor="E8F1FC")
NOTE_FILL = PatternFill("solid", fgColor="FFFBEB")
P0_FILL = PatternFill("solid", fgColor="FEE2E2")
P1_FILL = PatternFill("solid", fgColor="DBEAFE")
P2_FILL = PatternFill("solid", fgColor="CCFBF1")
OK_FILL = PatternFill("solid", fgColor="DCFCE7")
WARN_FILL = PatternFill("solid", fgColor="FEF3C7")

TITLE_FONT = Font(name="Microsoft YaHei", size=14, bold=True, color="0F3A6E")
SECTION_FONT = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
BOLD_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="0F3A6E")
MUTED_FONT = Font(name="Microsoft YaHei", size=9, color="64748B")
P0_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="991B1B")
P1_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="1E40AF")
P2_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="115E59")
OK_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="166534")
WARN_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="92400E")

THIN_BORDER = Border(
    left=Side(style="thin", color="CBD5E1"),
    right=Side(style="thin", color="CBD5E1"),
    top=Side(style="thin", color="CBD5E1"),
    bottom=Side(style="thin", color="CBD5E1"),
)


_WORKBOOK_GLOSSARY = (
    ("前 3 类合计占比（CR3）", "占比最高的 3 类之和。公开历史统计以记录总数为分母，当前统计项以列表中的项目数之和为分母。"),
    ("历史统计与公告样本", "历史数据用于查看年度总量及标的、金额和地区分布。本次公告明细用于查看季度发布情况、合作方及披露金额。"),
    ("年度同比", "同比采用最近两个完整年度。当年只列出截至报告编制日的已披露记录。"),
    ("同一项目的多份公告", "招标、更正、候选人公示等公告可能属于同一项目。计算项目数、披露金额及采购周期时按项目及 14 天内的发标记录归组。"),
    ("跟进顺序（P0 / P1 / P2）", "P0 为未截止直采或拟建项目；P1 为定期采购及配套机会；P2 供后续跟踪。"),
    ("采购周期估算", "根据历史采购次数、最近三次公告间隔及同日重复记录评估。依据不足的周期和已截止的直采公告另行标注。"),
    ("占该采购方比例", "某中标方在该采购方样本中的中标次数，除以该采购方的样本中标总次数。采购方仅有一条样本时，该比例为 100.0%。"),
    ("股权和共同投标记录", "按公开登记核对 1–4 级股权及高管关系。如涉及关联单位共同投标，结合原始公告、投标文件和《中华人民共和国招标投标法实施条例》第 34 条核查。"),
    ("当前与历史司法记录", "当前有效或近 12 个月新增事项单列，12 个月前记录列为历史。公开记录可能缺少结案或移除状态。"),
    ("缺失值与零值", "“－”表示未披露或本次未查询，“0”表示统计结果为零。"),
)

_PAGE_STOP_NOTES = {
    "billing_unconfirmed": "查询计费状态待确认",
    "capped_total": "来源已达展示上限",
    "checkpoint_interrupted": "查询中断，保留已取得的记录",
    "confirmed_empty": "已确认查无记录",
    "count_mismatch": "取得条数与来源公布的总数不一致",
    "duplicate_rows": "后续页出现重复记录",
    "empty_page": "后续页无记录",
    "error": "查询中断",
    "max_pages": "已查至本次设定的页数上限",
    "missing_total": "来源未提供可核对的总数",
    "missing_total_short_page": "来源未提供总数，且后续页记录不足",
    "overlapping_partitions": "部分查询范围重合",
    "partition_count_inconsistent": "各查询范围的明细与公布总数无法核对",
    "partition_error": "部分查询中断",
    "partition_scope_mismatch": "部分记录不符合查询范围或重复列出",
    "partition_total_missing": "部分查询缺少可核对的总数",
    "repeated_page": "后续页重复出现",
    "short_tail_page": "后续页记录不足",
    "stratified_budget": "按不同区段选取部分记录",
    "target_reached": "已取得本次计划的样本数",
    "total_changed": "查询期间来源记录总数发生变化",
    "total_exhausted": "已查完该条件下公开的记录",
}
_COVERAGE_NOTES = {
    "已完整采集": "已列示查询范围内的记录",
    "未完整采集": "本次列示部分记录",
}
_CYCLE_REVIEW_STATUS = "疑似异常-待复核"
_EXPIRED_PURCHASE_STATUS = "已过期-历史参考"


def _bidding_excel_copy(value: Any) -> str:
    text = str(value if value is not None else "-")
    for old, new in (
        ("企业主体全维度标讯分析", "按企业查询公开公告"),
        ("覆盖模块包括", "查阅内容包括"),
        ("公开招投标统计聚合维度", "公开招投标统计"),
        ("股权穿透（1–4级）", "1–4 级股权"),
        ("公开性边界：", ""),
        ("金额与空值口径：", ""),
        ("，用于刻画单笔体量分布与披露规模", ""),
        ("适用场景：报告结论服务于采购机会评估、供应链评估与合规风险初筛；", ""),
        ("招标画像（甲方需求拆解）", "招标公告统计"),
        ("中标画像（乙方业务版图拆解）", "中标公告统计"),
        ("拟建审批前置采购窗口", "拟建项目"),
        ("拟建项目审批前置信号（领先招标 3–9 个月）", "拟建项目审批信息"),
        ("监测到「", "公开记录列有「"),
        ("，处于招标技术规格书编制前的关键前置期", ""),
        ("招标画像显示", "招标公告显示，"),
        ("存在持续采购需求", "有采购记录"),
        ("中标画像显示企业在", "中标公告显示，企业在"),
        ("具备显著交付优势，大额中标后通常会衍生子系统采购、本地化施工/维保及二期扩容需求", "有中标记录。可向中标方核实是否有配套采购、施工或维保需求"),
        ("，存量绑定较紧，建议以备选二供或降本替代方案切入。", "。可向采购方了解补充供应商的条件和采购安排。"),
        ("围绕中标主力标段的配套分包与联合体协同", "中标项目的配套和分包线索"),
        ("面向甲方核心采购品目的供应链切入", "主要采购品目"),
        (" 及其核心客户生态", "及其主要采购方"),
        ("招中标双向均衡活跃型主体", "同时有招标和中标记录"),
        ("对外招标主导型甲方", "以对外招标为主"),
        ("高频规模化采购甲方", "公开招标记录较多"),
        ("全国/区域领军型高频中标方", "公开中标记录较多"),
        ("双重高频记录，既可作为核心甲方开展供应链配套切入，也可作为大型总包/解决方案伙伴探索联合体与生态协同", "记录"),
        ("采购节奏与拟建前置信号", "招标时间及拟建项目"),
        ("核心采购需求聚焦于", "公告数量靠前的标的为"),
        ("中标区域版图", "中标地区"),
        ("核心优势标的（Top 3）", "中标标的前三类"),
        ("核心采购品目（Top 3）", "采购品目前三类"),
        ("全量趋势统计累计", "已公开的历年记录共"),
        ("按公开全量占比口径", "以已公开记录总数为分母"),
        ("基于全量招标统计", "依据公开招标统计"),
        ("基于全量中标统计", "依据公开中标统计"),
        ("移出活跃线索池，仅作历史需求参考", "报名已截止，保留作历次采购参考。"),
        ("P1 生态/配套", "P1 配套供货"),
        ("P1 供应切入", "P1 供应商准入"),
        ("直接股权穿透", "直接持股"),
        ("核心大客户甲方与客群特征", "主要采购单位及机构类型"),
        ("（态势：阶段回落）", ""),
        ("拟建审批项目前置信号", "拟建审批项目"),
        ("，可作为未来 3–9 个月配套采购切入窗口", ""),
        ("当前供应商格局相对开放，适合围绕其年度框架集采直接开展技术与商务准入。", "可参考年度框架采购公告，向采购方核实入围条件。"),
        ("穿透图谱中任 L", "的股权关系中为第 "),
        ("4级股权图谱共同上溯至", "查询的 4 级股权关系共同指向"),
    ):
        text = text.replace(old, new)
    return re.sub(r"第 (\d+) 股东", r"第 \1 级股东", text)


def _sanitize_contact_hint(raw: Any) -> str:
    """Strip internal hex hashes, attachment HTML paths, URLs, and stray trailing digits from contact hints."""
    s = str(raw or "").strip()
    if not s or s == "-":
        return "-"
    # Remove URLs (stop before closing parenthesis or whitespace)
    s = re.sub(r"https?://[^\s)）]+", "", s)
    # Remove internal attachment / html file paths
    s = re.sub(r"(?:data/)?attachment/[^\s)）]+", "", s, flags=re.I)
    s = re.sub(r"[^\s(（)）]+\.html?\b", "", s, flags=re.I)
    # Remove 16-64 char hex hashes and UUID-like tokens
    s = re.sub(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F-]{12,}\b", "", s)
    s = re.sub(r"\b[0-9a-fA-F]{16,64}\b", "", s)
    # Remove isolated stray trailing small digits before closing paren or end
    s = re.sub(r"(?:\s+\d{1,3})+(?=\s*[)）]|$)", "", s)
    # Normalize whitespace and tidy parens
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s+([)）])", r"\1", s)
    s = re.sub(r"([(（])\s+", r"\1", s)
    s = re.sub(r"[(（]\s*[)）]", "", s)
    s = s.strip(" ；;,-")
    return s or "-"


def _style_header(ws, row_idx: int, headers: List[str], fill: PatternFill = NAVY_FILL) -> None:
    ws.row_dimensions[row_idx].height = 26
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=text)
        cell.font = HEADER_FONT
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


def _apply_semantic_style(cell, val: Any) -> None:
    """Apply consistent semantic badge fills matching the HTML dashboard palette."""
    s = str(val or "")
    if s.startswith("P0") or "低可信" in s or s == "高关注":
        cell.fill = P0_FILL
        cell.font = P0_FONT
    elif s.startswith("P1") or "合规核查" in s:
        cell.fill = P1_FILL
        cell.font = P1_FONT
    elif s.startswith("P2"):
        cell.fill = P2_FILL
        cell.font = P2_FONT
    elif "高可信" in s or "在期" in s or s == "已处理":
        cell.fill = OK_FILL
        cell.font = OK_FONT
    elif "中可信" in s or "已过期" in s or s == "中关注":
        cell.fill = WARN_FILL
        cell.font = WARN_FONT


def _write_rows(
    ws,
    start_row: int,
    rows: List[List[Any]],
    *,
    num_cols: set[int] | None = None,
    right_cols: set[int] | None = None,
    semantic_cols: set[int] | None = None,
) -> int:
    num_cols = num_cols or set()
    right_cols = right_cols or set()
    semantic_cols = semantic_cols or set()
    cur = start_row
    for r_i, values in enumerate(rows):
        max_lines = 1
        for c_i, val in enumerate(values, start=1):
            cell = ws.cell(row=cur, column=c_i, value=val)
            cell.font = BODY_FONT
            if r_i % 2 == 1:
                cell.fill = ZEBRA_FILL
            cell.border = THIN_BORDER
            if c_i in semantic_cols:
                _apply_semantic_style(cell, val)
            if c_i in num_cols:
                if isinstance(val, (int, float)):
                    cell.number_format = "#,##0.00" if isinstance(val, float) else "#,##0"
                cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
            elif c_i in right_cols:
                cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            s = str(val or "")
            max_lines = max(max_lines, min(4, max(1, (len(s) // 26) + 1)))
        ws.row_dimensions[cur].height = max(20, max_lines * 16)
        cur += 1
    return cur


def _set_col_widths(ws, widths: Dict[int, float]) -> None:
    for col_idx, width in widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def _add_status_validation(
    ws, col_idx: int, start_row: int, end_row: int, *, extra_status: str = "",
) -> None:
    if end_row < start_row:
        return
    col_letter = get_column_letter(col_idx)
    choices = ["待核实", "已立项", "标书准备", "已投标", "暂不跟进"]
    if extra_status:
        choices.append(extra_status)
    dv = DataValidation(
        type="list",
        formula1=f'"{",".join(choices)}"',
        allow_blank=True,
    )
    dv.promptTitle = "跟进状态"
    dv.prompt = "请选择跟进状态"
    ws.add_data_validation(dv)
    dv.add(f"{col_letter}{start_row}:{col_letter}{end_row}")


def build_bidding_workbook(payload: Mapping[str, Any], output_path: pathlib.Path) -> pathlib.Path:
    """Create the Bidding Opportunity CRM Excel Workbook (7 sheets full; 5 sheets when opp & deep off)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    core = payload.get("core_analysis") or {}
    model = core.get("bidding_opportunities") or build_bidding_opportunity_model(
        payload, dry_run=bool((payload.get("data_source") or {}).get("dry_run"))
    )
    subject = payload.get("subject") or {}
    caliber = payload.get("caliber") or {}
    data_source = payload.get("data_source") or {}

    potentials: List[Dict[str, Any]] = list(model.get("potential_opportunities") or [])
    purchases: List[Dict[str, Any]] = list(model.get("purchase_leads") or [])
    notices: List[Dict[str, Any]] = list(model.get("notice_records") or [])
    buyers: List[Dict[str, Any]] = list(model.get("buyer_summary") or [])
    subj_dist: List[Dict[str, Any]] = list(model.get("subject_distribution") or [])
    reg_dist: List[Dict[str, Any]] = list(model.get("region_distribution") or [])
    amt_dist: List[Dict[str, Any]] = list(model.get("amount_or_type_distribution") or [])
    pagination: List[Dict[str, Any]] = list(model.get("pagination_caliber") or [])
    products: List[Dict[str, Any]] = list(data_source.get("products") or [])
    enabled: Mapping[str, Any] = model.get("enabled_modules") or {}
    pot_on = bool(enabled.get("potential_enabled", bool(potentials)))
    pur_on = bool(enabled.get("purchase_enabled", bool(purchases)))
    opp_on = pot_on or pur_on
    deep_on = bool(enabled.get("deep_probe_enabled", True))
    hygiene: Mapping[str, Any] = model.get("data_hygiene") or data_source.get("data_hygiene") or {}
    derived_kws: List[str] = list(model.get("derived_product_keywords") or subject.get("derived_product_keywords") or [])
    caliber_formal: Mapping[str, Any] = model.get("caliber_formal") or {}
    dual_profiles: Mapping[str, Any] = model.get("dual_profiles") or core.get("bidding_profiles") or {}
    ai_opp: Mapping[str, Any] = model.get("ai_opportunity_analysis") or {}

    valid_pot_cnt = sum(1 for p in potentials if not p.get("is_distorted"))
    distorted_pot_cnt = len(potentials) - valid_pot_cnt
    active_pur_cnt = sum(1 for r in purchases if not r.get("is_expired"))
    expired_pur_cnt = len(purchases) - active_pur_cnt

    wb = Workbook()

    # ------------------------------------------------------------------
    # Sheet 1: 总览与口径
    # ------------------------------------------------------------------
    ws1 = wb.active
    ws1.title = "总览与口径"
    ws1.views.sheetView[0].showGridLines = True
    _set_col_widths(ws1, {1: 24, 2: 28, 3: 54, 4: 24})

    ws1["A1"] = f"{model.get('subject_name', '招投标')} · 招投标商机跟进台账"
    ws1["A1"].font = TITLE_FONT
    ws1.merge_cells("A1:D1")
    ws1.row_dimensions[1].height = 30

    ws1["A2"] = (
        f"生成时间：{data_source.get('generated_at', '-')} | "
        f"来源：{'演示样例' if data_source.get('dry_run') else '公开记录'}"
    )
    ws1["A2"].font = MUTED_FONT
    ws1.merge_cells("A2:D2")

    # Formal 口径与边界 3-row block (数据范围 / 参考依据 / 需要注意的点)
    caliber_rows_ws1 = [
        ("数据范围", _bidding_excel_copy(caliber_formal.get("data_scope") or caliber.get("data_scope") or "-")),
        ("参考依据", _bidding_excel_copy(caliber_formal.get("reference_basis") or caliber.get("reference_basis") or "公开招投标与采购公示平台数据。")),
        ("需要注意的点", _bidding_excel_copy(caliber_formal.get("attention_text") or caliber.get("limit") or "-")),
    ]
    for offset, (lbl, val) in enumerate(caliber_rows_ws1, start=3):
        c_lbl = ws1.cell(row=offset, column=1, value=lbl)
        c_lbl.font = BOLD_FONT
        c_lbl.fill = ACCENT_FILL
        c_lbl.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        c_lbl.border = THIN_BORDER
        c_val = ws1.cell(row=offset, column=2, value=val)
        c_val.font = BODY_FONT
        c_val.fill = NOTE_FILL
        c_val.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws1.merge_cells(start_row=offset, start_column=2, end_row=offset, end_column=4)
        for ci in (2, 3, 4):
            ws1.cell(row=offset, column=ci).border = THIN_BORDER
        ws1.row_dimensions[offset].height = max(24, min(72, (len(val) // 55 + 1) * 16))

    kpi_header_row = 7
    _style_header(ws1, kpi_header_row, ["核心指标", "数值", "口径说明", "对应工作表"])

    notice_end = 4 + len(notices)
    notice_formula = f"=COUNTA('公告与拟建项目明细'!C5:C{notice_end})" if notices else 0
    amt_formula = f"=SUM('公告与拟建项目明细'!G5:G{notice_end})" if notices else 0
    pending_formula = f"=COUNTIF('公告与拟建项目明细'!O5:O{notice_end},\"待核实\")" if notices else 0

    kpi_rows: List[List[Any]] = []
    pot_kpi_idx = None
    if pot_on:
        pot_kpi_idx = len(kpi_rows)
        kpi_rows.append([
            "已列示的采购周期线索",
            0,  # populated with exact formula after Sheet 2 is written
            f"可估算 {valid_pot_cnt} 条，排除 {distorted_pot_cnt} 条（含同日发布或间隔过短的记录）",
            "采购周期与直采线索",
        ])
    if pur_on:
        kw_hint = f"（检索词：{'、'.join(derived_kws)}）" if derived_kws else ""
        kpi_rows.append([
            "企业直采公告（未截止/总数）",
            f"{active_pur_cnt} / {len(purchases)}",
            f"在期有效 {active_pur_cnt} 条，已过期历史参考 {expired_pur_cnt} 条{kw_hint}",
            "采购周期与直采线索",
        ])

    t_prof = dual_profiles.get("tender_profile") or {}
    w_prof = dual_profiles.get("win_profile") or {}
    if t_prof.get("has_data") or w_prof.get("has_data"):
        kpi_rows.append([
            "企业招标及中标情况",
            _bidding_excel_copy(dual_profiles.get("dual_role_type") or "-"),
            _bidding_excel_copy(dual_profiles.get("dual_role_summary") or "-"),
            "采购方、标的及地区",
        ])

    amt_row_offset = len(kpi_rows) + 1
    buyer_kpi_idx = len(kpi_rows) + 2
    kpi_rows.extend([
        ["展示公告与拟建明细数", notice_formula, "本次展示的招投标、中标、市场检索与拟建项目条数", "公告与拟建项目明细"],
        ["展示含金额项目合计(万元)", amt_formula, "仅合计公告与拟建明细中已披露人民币数值金额的记录（缺失作空）", "公告与拟建项目明细"],
        ["去重采购方/客户数", 0, "本次明细与统计聚合的去重采购方企业数", "采购方、标的及地区"],
        ["待核实线索条数", pending_formula, "可在明细表「跟进状态」列切换为已立项/已投标等", "公告与拟建项目明细"],
        ["查询匹配对象", str(caliber.get("match_target") or subject.get("enterprise") or "-"), _bidding_excel_copy(caliber.get("match_type") or "-"), "口径与边界"],
    ])

    kpi_data_start = kpi_header_row + 1
    next_r = _write_rows(ws1, kpi_data_start, kpi_rows, num_cols={2})
    amt_excel_row = kpi_data_start + amt_row_offset
    ws1.cell(row=amt_excel_row, column=2).number_format = "#,##0.00"
    for r_idx in range(kpi_data_start, kpi_data_start + len(kpi_rows)):
        if r_idx == amt_excel_row:
            continue
        v = ws1.cell(row=r_idx, column=2).value
        if isinstance(v, (int, str)) and str(v).startswith("="):
            ws1.cell(row=r_idx, column=2).number_format = "#,##0"

    # ------------------------------------------------------------------
    # Sheet 2: 采购周期与直采线索（仅当开启商机/直采模块时生成；关闭直接隐藏）
    # ------------------------------------------------------------------
    pot_start_row = None
    pot_end_row = None
    if opp_on:
        ws2 = wb.create_sheet("采购周期与直采线索")
        ws2.views.sheetView[0].showGridLines = True
        _set_col_widths(ws2, {
            1: 12, 2: 28, 3: 16, 4: 24, 5: 18, 6: 16, 7: 26,
            8: 12, 9: 16, 10: 16, 11: 30, 12: 14, 13: 24, 14: 14, 15: 18, 16: 26, 17: 26, 18: 20,
        })
        ws2["A1"] = "拟建项目、采购周期与企业直采"
        ws2["A1"].font = TITLE_FONT
        ws2.merge_cells("A1:R1")
        kw_note = f"｜直采检索词：{'、'.join(derived_kws)}" if derived_kws else ""
        ws2["A2"] = (
            f"采购周期可估算 {valid_pot_cnt} 条，未截止的直采公告 {active_pur_cnt} 条，已截止 {expired_pur_cnt} 条。{kw_note} "
            "｜P0 为未截止直采或拟建项目，P1 为定期采购及配套线索，P2 供后续跟踪。"
        )
        ws2["A2"].font = MUTED_FONT
        ws2["A2"].fill = NOTE_FILL
        ws2["A2"].alignment = Alignment(wrap_text=True, vertical="center")
        ws2.merge_cells("A2:R2")
        ws2.row_dimensions[2].height = 30

        cur2 = 4
        # Section 1: AI 潜在机会综合研判
        prio_cards = [c for c in (ai_opp.get("priority_opportunities") or []) if isinstance(c, Mapping)]
        if prio_cards:
            ws2.cell(row=cur2, column=1, value="一、采购与拟建项目线索").font = BOLD_FONT
            _style_header(ws2, cur2 + 1, [
                "优先级", "机会主题", "目标对象", "线索来源", "可信度",
                "具体依据", "跟进建议", "风险提示",
            ], fill=NAVY_FILL)
            ai_rows = [
                [
                    _bidding_excel_copy(c.get("优先级", "-")), _bidding_excel_copy(c.get("机会主题", "-")), _bidding_excel_copy(c.get("目标对象", "-")),
                    _bidding_excel_copy(c.get("信号来源", "-")), _bidding_excel_copy(c.get("可信度", "-")),
                    _bidding_excel_copy(c.get("需求动因与证据链", "-")), _bidding_excel_copy(c.get("AI 切入策略与建议", "-")), _bidding_excel_copy(c.get("风险与排雷提示", "-")),
                ]
                for c in prio_cards
            ]
            cur2 = _write_rows(ws2, cur2 + 2, ai_rows, semantic_cols={1, 5}) + 1

        # Section 2: 采购周期与直采线索
        if pot_on:
            ws2.cell(row=cur2, column=1, value=f"二、采购周期估算（纳入 {valid_pot_cnt} 条，排除 {distorted_pot_cnt} 条）").font = BOLD_FONT
            p_headers = [
                "序号", "采购主体企业", "项目类型", "主要标的物", "历史采购周期",
                "预计下次采购时间", "近3次公告时间", "历史招标次数", "历史年均规模",
                "最近中标金额", "最近公告标题", "最近公告日期", "联系/主体线索",
                "跟进状态", "可信度评级", "未纳入估算的原因", "线索来源", "拜访备注",
            ]
            _style_header(ws2, cur2 + 1, p_headers)
            pot_start_row = cur2 + 2
            if potentials:
                p_rows = [
                    [
                        p["index"], p["enterprise"], p["project_type"], p["subject_matter"],
                        p["cycle_label"], p["next_purchase_date"], p["recent_3_dates"],
                        p["bidding_count"], p["avg_total_volume"], p["latest_amount"],
                        p["latest_title"], p["latest_time"], _sanitize_contact_hint(p.get("contact_hint")),
                        p.get("follow_status", "待核实"),
                        p.get("credibility_level", "中可信"),
                        p.get("anomaly_note", "已核对重复公告和采购间隔"),
                        p.get("source_tag", "-"), "",
                    ]
                    for p in potentials
                ]
                cur2 = _write_rows(ws2, pot_start_row, p_rows, num_cols={1, 8}, semantic_cols={15})
                pot_end_row = cur2 - 1
                _add_status_validation(ws2, 14, pot_start_row, pot_end_row, extra_status=_CYCLE_REVIEW_STATUS)
            else:
                cur2 = _write_rows(ws2, pot_start_row, [[
                    "-", "本次未查得可估算采购周期的记录",
                    "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "待核实", "-", "-", "-", ""
                ]])
                pot_end_row = cur2 - 1
            cur2 += 1

        # Section 3: 企业自主直采线索（区分在期有效与已过期）
        if pur_on:
            ws2.cell(
                row=cur2,
                column=1,
                value=f"三、企业直采公告（未截止 {active_pur_cnt} 条，已截止 {expired_pur_cnt} 条，检索词：{'、'.join(derived_kws) or '-'}）",
            ).font = BOLD_FONT
            _style_header(ws2, cur2 + 1, [
                "序号", "采购公告标题", "采购产品清单", "采购地区", "采购数量",
                "发布日期", "截止/剩余状态", "时效状态", "采购单位", "交付地区", "正文摘要", "跟进状态", "来源",
            ], fill=SUB_FILL)
            if purchases:
                sorted_purchases = sorted(purchases, key=lambda x: (1 if x.get("is_expired") else 0, int(x.get("index") or 0)))
                pur_rows = [
                    [
                        r["index"], r["title"], r["products"], r["address"], r["quantity"],
                        r["publish_date"], r["end_date"],
                        r.get("validity_status", "已过期（历史参考）" if r.get("is_expired") else "在期有效"),
                        r["purchaser"], r["delivery_region"], r["page_summary"],
                        r.get("follow_status", "待核实"), r.get("source_tag", "-"),
                    ]
                    for r in sorted_purchases
                ]
                end_pur = _write_rows(ws2, cur2 + 2, pur_rows, num_cols={1}, semantic_cols={8})
                _add_status_validation(ws2, 12, cur2 + 2, end_pur - 1, extra_status=_EXPIRED_PURCHASE_STATUS)
                cur2 = end_pur + 1
            else:
                cur2 = _write_rows(ws2, cur2 + 2, [[
                    "-", "本次未查得相关企业直采公告", "-", "-", "-", "-", "-", "-", "-", "-", "-", "待核实", "-"
                ]]) + 1

        # Section 4: 未纳入估算的异常记录
        rejected_rows = [x for x in (ai_opp.get("rejected_or_downgraded") or []) if isinstance(x, Mapping)]
        if rejected_rows:
            ws2.cell(row=cur2, column=1, value=f"四、未纳入估算的异常记录（{len(rejected_rows)} 条）").font = BOLD_FONT
            _style_header(ws2, cur2 + 1, ["目标主体/标题", "来源", "原始预测", "异常与失真原因", "处理结论"], fill=SUB_FILL)
            _write_rows(
                ws2,
                cur2 + 2,
                [
                    [x.get("目标主体/标题", "-"), x.get("来源", "-"), x.get("原始预测", "-"),
                     x.get("异常与失真原因", "-"), _bidding_excel_copy(x.get("处理结论", "-"))]
                    for x in rejected_rows
                ],
            )

    if pot_kpi_idx is not None:
        cell_pot = ws1.cell(row=kpi_data_start + pot_kpi_idx, column=2)
        if pot_on and potentials and pot_start_row and pot_end_row and pot_end_row >= pot_start_row:
            cell_pot.value = f"=COUNTA('采购周期与直采线索'!B{pot_start_row}:B{pot_end_row})"
            cell_pot.number_format = "#,##0"
        else:
            cell_pot.value = 0

    # ------------------------------------------------------------------
    # Sheet 3: 公告与拟建项目明细
    # ------------------------------------------------------------------
    ws3 = wb.create_sheet("公告与拟建项目明细")
    ws3.views.sheetView[0].showGridLines = True
    _set_col_widths(ws3, {
        1: 7, 2: 14, 3: 38, 4: 13, 5: 14, 6: 20, 7: 15,
        8: 14, 9: 13, 10: 13, 11: 24, 12: 24, 13: 24, 14: 14, 15: 14, 16: 22
    })
    ws3["A1"] = "招投标公告与拟建项目明细"
    ws3["A1"].font = TITLE_FONT
    ws3.merge_cells("A1:P1")
    ws3["A2"] = "金额合计只计入公告中明确披露且通过核查的人民币金额。未披露金额的项目留空，另见原始金额列。"
    ws3["A2"].font = MUTED_FONT
    ws3.merge_cells("A2:P2")

    n_headers = [
        "序号", "来源类别", "公告/项目标题", "公告类型", "角色/项目类型", "项目地区",
        "项目金额(万元)", "原始金额展示", "发布时间", "截止/评审时间", "采购单位",
        "中标单位", "标的物/待采设备", "相关性/编码", "跟进状态", "推进备注"
    ]
    _style_header(ws3, 4, n_headers)
    ws3.freeze_panes = "A5"
    if notices:
        n_rows = [
            [
                n["index"], n["record_kind"], n["title"], n["info_type"],
                n["role_or_project_type"], n["region"],
                n["amount_wan"] if n["amount_wan"] is not None else None,
                n["amount_display"], n["publish_date"], n["end_date"],
                n["buyer"], n["winner"], n["subject_matter"],
                n["relevance"] if n["relevance"] != "-" else n["project_code"],
                n.get("follow_status", "待核实"),
                n.get("amount_anomaly") or ("同项目多阶段公告" if n.get("lifecycle_duplicate") else ""),
            ]
            for n in notices
        ]
        cur3 = _write_rows(ws3, 5, n_rows, num_cols={1, 7}, right_cols={8})
        _add_status_validation(ws3, 15, 5, cur3 - 1)
        ws3.auto_filter.ref = f"A4:P{cur3 - 1}"
        ws3.cell(row=cur3, column=3, value="合计（已披露有效数值金额记录）").font = BOLD_FONT
        amt_sum = ws3.cell(row=cur3, column=7, value=f"=SUM(G5:G{cur3 - 1})")
        amt_sum.font = BOLD_FONT
        amt_sum.number_format = "#,##0.00"
        amt_sum.fill = ACCENT_FILL
        amt_sum.border = THIN_BORDER
    else:
        _write_rows(ws3, 5, [["-", "-", "当前查询条件下无展示明细", "-", "-", "-", None, "-", "-", "-", "-", "-", "-", "-", "待核实", ""]])

    # ------------------------------------------------------------------
    # Sheet 4: 采购方、标的及地区（含招标画像 & 中标画像双视角）
    # ------------------------------------------------------------------
    ws4 = wb.create_sheet("采购方、标的及地区")
    ws4.views.sheetView[0].showGridLines = True
    _set_col_widths(ws4, {1: 28, 2: 26, 3: 14, 4: 18, 5: 3, 6: 26, 7: 26, 8: 12, 9: 18})
    ws4["A1"] = "招标、中标及采购方分布"
    ws4["A1"].font = TITLE_FONT
    ws4.merge_cells("A1:I1")
    ws4["A2"] = (
        "历史公告统计用于观察年度趋势；采购方和季度发布情况来自本次明细。CR3 为占比最高的前 3 类之和。"
    )
    ws4["A2"].font = MUTED_FONT
    ws4["A2"].fill = NOTE_FILL
    ws4["A2"].alignment = Alignment(wrap_text=True, vertical="center")
    ws4.merge_cells("A2:I2")
    ws4.row_dimensions[2].height = 30

    cur4 = 4
    t_kv = list((t_prof.get("kv") or {}).items())
    w_kv = list((w_prof.get("kv") or {}).items())
    if t_kv or w_kv:
        ws4.cell(row=cur4, column=1, value="一、采购方招标情况").font = BOLD_FONT
        ws4.cell(row=cur4, column=6, value="二、供应方中标情况").font = BOLD_FONT
        _style_header(ws4, cur4 + 1, ["招标项目", "统计结果", "", ""], fill=NAVY_FILL)
        ws4.merge_cells(start_row=cur4 + 1, start_column=2, end_row=cur4 + 1, end_column=4)
        for ci, htxt in enumerate(["中标项目", "统计结果", "", ""], start=6):
            c = ws4.cell(row=cur4 + 1, column=ci, value=htxt)
            c.font = HEADER_FONT
            c.fill = SUB_FILL
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = THIN_BORDER
        ws4.merge_cells(start_row=cur4 + 1, start_column=7, end_row=cur4 + 1, end_column=9)

        t_list = t_kv or [("状态", "本次公开统计与明细样本暂未检索到招标发包记录")]
        w_list = w_kv or [("状态", "本次公开统计与明细样本暂未检索到中标记录")]
        max_kv = max(len(t_list), len(w_list))
        for idx_kv in range(max_kv):
            r_no = cur4 + 2 + idx_kv
            max_h = 20
            if idx_kv < len(t_list):
                tk, tv = t_list[idx_kv]
                tk = _bidding_excel_copy(tk).replace("画像综合研判", "情况分析")
                tv = _bidding_excel_copy(tv)
                ws4.cell(row=r_no, column=1, value=tk).font = BOLD_FONT
                ws4.cell(row=r_no, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                ws4.cell(row=r_no, column=1).border = THIN_BORDER
                ws4.cell(row=r_no, column=2, value=str(tv)).font = BODY_FONT
                ws4.cell(row=r_no, column=2).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                ws4.merge_cells(start_row=r_no, start_column=2, end_row=r_no, end_column=4)
                for ci in (2, 3, 4):
                    ws4.cell(row=r_no, column=ci).border = THIN_BORDER
                    if idx_kv % 2 == 1:
                        ws4.cell(row=r_no, column=ci).fill = ZEBRA_FILL
                max_h = max(max_h, min(68, (len(str(tv)) // 32 + 1) * 16))
            if idx_kv < len(w_list):
                wk, wv = w_list[idx_kv]
                wk = _bidding_excel_copy(wk).replace("画像综合研判", "情况分析")
                wv = _bidding_excel_copy(wv)
                ws4.cell(row=r_no, column=6, value=wk).font = BOLD_FONT
                ws4.cell(row=r_no, column=6).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                ws4.cell(row=r_no, column=6).border = THIN_BORDER
                ws4.cell(row=r_no, column=7, value=str(wv)).font = BODY_FONT
                ws4.cell(row=r_no, column=7).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                ws4.merge_cells(start_row=r_no, start_column=7, end_row=r_no, end_column=9)
                for ci in (7, 8, 9):
                    ws4.cell(row=r_no, column=ci).border = THIN_BORDER
                    if idx_kv % 2 == 1:
                        ws4.cell(row=r_no, column=ci).fill = ZEBRA_FILL
                max_h = max(max_h, min(68, (len(str(wv)) // 32 + 1) * 16))
            ws4.row_dimensions[r_no].height = max_h
        cur4 = cur4 + 2 + max_kv + 1

    ws4.cell(row=cur4, column=1, value="三、主要采购方及公告次数").font = BOLD_FONT
    ws4.cell(row=cur4, column=6, value="四、标的物 / 区域 / 金额分布").font = BOLD_FONT
    hdr4_row = cur4 + 1
    _style_header(ws4, hdr4_row, ["主要采购方/客户", "出现次数", "最近公告日", "覆盖区域"])
    buyer_start_row = hdr4_row + 1
    if buyers:
        buyer_end_row = _write_rows(
            ws4,
            buyer_start_row,
            [[b["name"], b["appearances"], b["latest_date"], b["regions"]] for b in buyers],
            num_cols={2},
        ) - 1
    else:
        buyer_end_row = _write_rows(ws4, buyer_start_row, [["本次公告样本未列明采购方", 0, "-", "-"]], num_cols={2}) - 1

    cell_buyer = ws1.cell(row=kpi_data_start + buyer_kpi_idx, column=2)
    if buyers:
        cell_buyer.value = f"=COUNTA('采购方、标的及地区'!A{buyer_start_row}:A{buyer_end_row})"
        cell_buyer.number_format = "#,##0"
    else:
        cell_buyer.value = 0

    for idx_h, title in enumerate(["维度名称", "数量", "占比", "分类"], start=6):
        c = ws4.cell(row=hdr4_row, column=idx_h, value=title)
        c.font = HEADER_FONT
        c.fill = SUB_FILL
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = THIN_BORDER

    dim_rows: List[List[Any]] = []
    for x in subj_dist:
        dim_rows.append([x["name"], x["value"], x.get("share", "-"), "标的物/项目类型"])
    for x in reg_dist:
        dim_rows.append([x["name"], x["value"], x.get("share", "-"), "项目地区"])
    for x in amt_dist:
        dim_rows.append([x["name"], x["value"], x.get("share", "-"), "金额/公告类型"])
    if dim_rows:
        for r_off, row_vals in enumerate(dim_rows, start=buyer_start_row):
            for c_off, val in enumerate(row_vals, start=6):
                cell = ws4.cell(row=r_off, column=c_off, value=val)
                cell.font = BODY_FONT
                cell.border = THIN_BORDER
                if r_off % 2 == 0:
                    cell.fill = ZEBRA_FILL
                cell.alignment = Alignment(horizontal="right" if c_off in (7, 8) else "left", vertical="center", wrap_text=True)

    # ------------------------------------------------------------------
    # Sheet 5: 分页覆盖与数据口径
    # ------------------------------------------------------------------
    ws5 = wb.create_sheet("分页覆盖与数据口径")
    ws5.views.sheetView[0].showGridLines = True
    _set_col_widths(ws5, {1: 24, 2: 20, 3: 16, 4: 16, 5: 16, 6: 16, 7: 38})
    ws5["A1"] = "公告来源、查询范围与统计说明"
    ws5["A1"].font = TITLE_FONT
    ws5.merge_cells("A1:G1")

    ws5.cell(row=3, column=1, value="一、数据范围与注意事项").font = BOLD_FONT
    _style_header(ws5, 4, ["口径项", "说明", "", "", "", "", ""])
    ws5.merge_cells("B4:G4")
    cur5 = 5
    for lbl, val in caliber_rows_ws1:
        ws5.cell(row=cur5, column=1, value=lbl).font = BOLD_FONT
        ws5.cell(row=cur5, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws5.cell(row=cur5, column=1).border = THIN_BORDER
        ws5.cell(row=cur5, column=2, value=val).font = BODY_FONT
        ws5.cell(row=cur5, column=2).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws5.merge_cells(start_row=cur5, start_column=2, end_row=cur5, end_column=7)
        for ci in range(2, 8):
            ws5.cell(row=cur5, column=ci).border = THIN_BORDER
        ws5.row_dimensions[cur5].height = max(24, min(72, (len(val) // 65 + 1) * 16))
        cur5 += 1

    # Section 2: 数据产品范围 & 分页覆盖率
    cur5 += 1
    ws5.cell(row=cur5, column=1, value="二、查询来源与记录数").font = BOLD_FONT
    _style_header(ws5, cur5 + 1, ["查询来源", "说明", "", "", "", "", ""])
    ws5.merge_cells(start_row=cur5 + 1, start_column=2, end_row=cur5 + 1, end_column=7)
    p_desc_rows = [[str(prod.get("name") or "-"), "用于本次统计", "", "", "", "", ""] for prod in products]
    cur5 = _write_rows(ws5, cur5 + 2, p_desc_rows or [["-", "无记录", "", "", "", "", ""]])

    pag_start = cur5 + 1
    _style_header(ws5, pag_start, ["查询来源", "来源记录总数", "已查页数", "取得条数", "未纳入条数", "完整性", "停止原因"], fill=SUB_FILL)
    if pagination:
        pag_rows = []
        for pg in pagination:
            if not isinstance(pg, Mapping):
                pag_rows.append([str(pg), "-", "-", "-", "-", "-", "-"])
                continue
            pag_rows.append([
                pg.get("product", "-"),
                pg.get("total", "-"),
                pg.get("pages_fetched", "-"),
                pg.get("fetched", "-"),
                pg.get("omitted", "-"),
                _COVERAGE_NOTES.get(str(pg.get("coverage_status")), pg.get("coverage_status", "-")),
                _PAGE_STOP_NOTES.get(str(pg.get("stop_reason")), "—"),
            ])
        cur5_end = _write_rows(ws5, pag_start + 1, pag_rows, num_cols={2, 3, 4, 5})
    else:
        cur5_end = _write_rows(ws5, pag_start + 1, [["此处列示汇总统计来源", "-", "-", "-", "-", "-", "-"]])

    # Section 3: 指标口径与专业术语注释
    gloss_start = cur5_end + 1
    ws5.cell(row=gloss_start, column=1, value="三、指标口径与专业术语注释").font = BOLD_FONT
    _style_header(ws5, gloss_start + 1, ["术语 / 指标", "说明", "", "", "", "", ""], fill=NAVY_FILL)
    ws5.merge_cells(start_row=gloss_start + 1, start_column=2, end_row=gloss_start + 1, end_column=7)
    g_cur = gloss_start + 2
    for term, defn in _WORKBOOK_GLOSSARY:
        ws5.cell(row=g_cur, column=1, value=term).font = BOLD_FONT
        ws5.cell(row=g_cur, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws5.cell(row=g_cur, column=1).border = THIN_BORDER
        ws5.cell(row=g_cur, column=2, value=defn).font = BODY_FONT
        ws5.cell(row=g_cur, column=2).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws5.merge_cells(start_row=g_cur, start_column=2, end_row=g_cur, end_column=7)
        for ci in range(2, 8):
            ws5.cell(row=g_cur, column=ci).border = THIN_BORDER
            if (g_cur - gloss_start) % 2 == 1:
                ws5.cell(row=g_cur, column=ci).fill = ZEBRA_FILL
        ws5.row_dimensions[g_cur].height = max(24, min(60, (len(defn) // 58 + 1) * 16))
        g_cur += 1

    forensics: Mapping[str, Any] = model.get("forensics") or {}

    # ------------------------------------------------------------------
    # Sheet 6: 重复中标与公告核查
    # ------------------------------------------------------------------
    ws6 = wb.create_sheet("重复中标与公告核查")
    ws6.views.sheetView[0].showGridLines = True
    _set_col_widths(ws6, {1: 28, 2: 28, 3: 11, 4: 13, 5: 20, 6: 16, 7: 26, 8: 26})
    ws6["A1"] = "重复中标、代理机构与公告异常线索"
    ws6["A1"].font = TITLE_FONT
    ws6.merge_cells("A1:H1")
    ws6["A2"] = (
        "按采购方、中标方和代理机构统计公告。单个采购方只有一条中标记录时，占该采购方比例为 100.0%。可按年份查阅多次合作记录。"
    )
    ws6["A2"].font = MUTED_FONT
    ws6["A2"].fill = NOTE_FILL
    ws6["A2"].alignment = Alignment(wrap_text=True, vertical="center")
    ws6.merge_cells("A2:H2")
    ws6.row_dimensions[2].height = 28

    ws6.cell(row=4, column=1, value="一、按采购方和中标方统计").font = BOLD_FONT
    _style_header(ws6, 5, ["采购方（甲方）", "中标方（乙方）", "中标次数", "占该甲方比例", "中标年份", "累计披露金额", "合作招标代理", "中标次数及年份说明"])
    rw_rows = [
        [
            r.get("buyer", "-"),
            r.get("winner", "-"),
            r.get("win_count", 0),
            r.get("buyer_win_share_pct", "-"),
            r.get("years_span", "-"),
            r.get("total_amount_display", "-"),
            r.get("agents", "-"),
            r.get("tag", "-"),
        ]
        for r in (forensics.get("repeat_winners") or [])
    ]
    cur6 = _write_rows(
        ws6, 6,
        rw_rows or [["本次公告样本无可配对的采购方和中标方", "-", "-", "-", "-", "-", "-", "-"]],
        num_cols={3},
    )

    tri_start = cur6 + 1
    ws6.cell(row=tri_start, column=1, value="二、重复出现的采购方、代理机构和中标方").font = BOLD_FONT
    _style_header(ws6, tri_start + 1, ["采购方", "招标代理机构", "中标方", "共现次数", "核验提示", "", "", ""], fill=SUB_FILL)
    ws6.merge_cells(start_row=tri_start + 1, start_column=5, end_row=tri_start + 1, end_column=8)
    tri_rows = [
        [t.get("buyer", "-"), t.get("agent", "-"), t.get("winner", "-"), t.get("co_count", 0), t.get("note", "-"), "", "", ""]
        for t in (forensics.get("agent_triangles") or [])
    ]
    cur6b = _write_rows(
        ws6, tri_start + 2,
        tri_rows or [["本次样本中，同一采购方、代理机构和中标方未共同出现两次或以上", "-", "-", "-", "-", "", "", ""]],
        num_cols={4},
    )

    anom_start = cur6b + 1
    ws6.cell(row=anom_start, column=1, value="三、公告截止时间、金额及标段安排待核查事项").font = BOLD_FONT
    _style_header(ws6, anom_start + 1, ["异常类型", "关注级别", "关联项目公告", "具体数值/时间证据", "公告日期", "", "", ""], fill=SUB_FILL)
    anom_rows = [
        [a.get("anomaly_type", "-"), a.get("severity", "-"), a.get("project_title", "-"), a.get("detail", "-"), a.get("publish_date", "-"), "", "", ""]
        for a in (forensics.get("structural_anomalies") or [])
    ]
    _write_rows(
        ws6, anom_start + 2,
        anom_rows or [["本次样本未发现截止时间、金额或标段安排需要核查的公告", "-", "-", "-", "-", "", "", ""]],
    )
    ws6.freeze_panes = "A6"

    # ------------------------------------------------------------------
    # Sheet 7: 股权及共同投标记录（仅开启 L4 深度穿透时生成；关闭直接隐藏）
    # ------------------------------------------------------------------
    if deep_on:
        ws7 = wb.create_sheet("股权及共同投标记录")
        ws7.views.sheetView[0].showGridLines = True
        _set_col_widths(ws7, {1: 24, 2: 24, 3: 18, 4: 11, 5: 42, 6: 36, 7: 18})
        ws7["A1"] = "招标方与中标方的股权、人员及同标记录"
        ws7["A1"].font = TITLE_FONT
        ws7.merge_cells("A1:G1")
        ws7["A2"] = "表内列示公开记录供合规核查。具体情况请对照原始公告、投标文件和工商登记。"
        ws7["A2"].font = MUTED_FONT
        ws7.merge_cells("A2:G2")

        ws7.cell(row=4, column=1, value="一、招标方与中标方的股权和人员关系").font = BOLD_FONT
        _style_header(ws7, 5, ["招标方（采购方）", "中标方", "关联类型", "风险等级", "1–4 级股权及人员关系", "合规核验说明", "中标次数"])
        bw_rows = [
            [
                l.get("buyer", "-"),
                l.get("winner", "-"),
                _bidding_excel_copy(l.get("link_type", "-")),
                l.get("severity", "-"),
                l.get("chain", "-"),
                _bidding_excel_copy(l.get("detail", "-")),
                l.get("win_count", "-"),
            ]
            for l in (forensics.get("buyer_winner_links") or [])
        ]
        cur7 = _write_rows(
            ws7, 6,
            bw_rows or [["已查询的企业中，未见招标方与中标方有股权或高管关联", "-", "-", "-", "-", "-", "-"]],
            num_cols={7},
            semantic_cols={4},
        )

        col_start = cur7 + 1
        ws7.cell(row=col_start, column=1, value="二、共同投标企业及待核查的关联事项").font = BOLD_FONT
        _style_header(ws7, col_start + 1, ["主体 A", "主体 B / 提示类别", "疑点类型", "风险等级", "股权、地址、电话、实缴或司法记录", "核查事项", "人工核查结论"], fill=SUB_FILL)
        col_rows = [
            [c.get("entity_a", "-"), c.get("entity_b", "-"), c.get("clue_type", "-"), c.get("severity", "-"), c.get("chain", "-"), _bidding_excel_copy(c.get("detail", "-")), "待核验"]
            for c in (forensics.get("collusion_clues") or [])
        ]
        if col_rows:
            end_col7 = _write_rows(ws7, col_start + 2, col_rows, semantic_cols={4})
            dv7 = DataValidation(type="list", formula1='"待核验,排除嫌疑,疑似关联交易,建议移交合规审计"', allow_blank=True)
            ws7.add_data_validation(dv7)
            dv7.add(f"G{col_start + 2}:G{end_col7 - 1}")
            cur7b = end_col7
        else:
            cur7b = _write_rows(ws7, col_start + 2, [["已查询的同标及中标企业中，未发现股权交叉、地址或电话相同等线索", "-", "-", "-", "-", "-", "待核验"]])

        prof_start = cur7b + 1
        ws7.cell(row=prof_start, column=1, value="三、主要招标方与中标方的工商及司法记录").font = BOLD_FONT
        _style_header(ws7, prof_start + 1, ["企业名称", "法定代表人 / 角色", "成立日期与状态", "实际控制人", "当前 / 近12个月风险", "历史风险（12个月前）", "合规评级与涉诉"], fill=SUB_FILL)
        prof_rows = [
            [
                p.get("name", "-"),
                f"{p.get('legal_rep', '-')} ({p.get('role_tag', '核查企业')})",
                f"{p.get('found_time', '-')} / {p.get('oper_status', '-')}",
                p.get("controllers", "-"),
                p.get("current_risk_flags") or "无",
                p.get("historical_risk_flags") or "无",
                f"[{p.get('compliance_grade', '常规')}] 近12月文书{p.get('current_judgment', 0)}/累计{p.get('judgment_total', 0)}",
            ]
            for p in (forensics.get("probed_profiles") or [])
        ]
        _write_rows(
            ws7, prof_start + 2,
            prof_rows or [["本次未取得可列示的工商登记记录", "-", "-", "-", "-", "-", "-"]],
            semantic_cols={7},
        )
        ws7.freeze_panes = "A6"

    wb.save(output_path)
    return output_path
