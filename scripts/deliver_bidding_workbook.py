#!/usr/bin/env python3
"""CRM Excel deliverable generator for bidding-skill (7 sheets full; optional modules hidden cleanly)."""
from __future__ import annotations

import pathlib
from typing import Any, Dict, List, Mapping

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from bidding_visuals import BIDDING_GLOSSARY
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


def _add_status_validation(ws, col_idx: int, start_row: int, end_row: int) -> None:
    if end_row < start_row:
        return
    col_letter = get_column_letter(col_idx)
    dv = DataValidation(
        type="list",
        formula1='"待核实,已立项,标书准备,已投标,暂不跟进"',
        allow_blank=True,
    )
    dv.promptTitle = "CRM跟进状态"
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

    ws1["A1"] = f"{model.get('subject_name', '招投标')} · 招投标商机作战台账"
    ws1["A1"].font = TITLE_FONT
    ws1.merge_cells("A1:D1")
    ws1.row_dimensions[1].height = 30

    ws1["A2"] = (
        f"生成时间：{data_source.get('generated_at', '-')} | "
        f"分析模式：{model.get('mode', '-')} | "
        f"数据状态：{'样例演练' if data_source.get('dry_run') else '真实采集'}"
    )
    ws1["A2"].font = MUTED_FONT
    ws1.merge_cells("A2:D2")

    # Formal 口径与边界 3-row block (数据范围 / 参考依据 / 需要注意的点)
    caliber_rows_ws1 = [
        ("数据范围", str(caliber_formal.get("data_scope") or caliber.get("data_scope") or "-")),
        ("参考依据", str(caliber_formal.get("reference_basis") or caliber.get("reference_basis") or "公开招投标与采购公示平台数据。")),
        ("需要注意的点", str(caliber_formal.get("attention_text") or caliber.get("limit") or "-")),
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
    _style_header(ws1, kpi_header_row, ["核心指标", "数值", "口径说明", "数据来源Sheet"])

    notice_end = 4 + len(notices)
    notice_formula = f"=COUNTA('公告与拟建项目明细'!C5:C{notice_end})" if notices else 0
    amt_formula = f"=SUM('公告与拟建项目明细'!G5:G{notice_end})" if notices else 0
    pending_formula = f"=COUNTIF('公告与拟建项目明细'!O5:O{notice_end},\"待核实\")" if notices else 0

    kpi_rows: List[List[Any]] = []
    pot_kpi_idx = None
    if pot_on:
        pot_kpi_idx = len(kpi_rows)
        kpi_rows.append([
            "定期复购潜在商机（有效/总计）",
            0,  # populated with exact formula after Sheet 2 is written
            f"有效 {valid_pot_cnt} 条（已拦截失真预测 {distorted_pot_cnt} 条，含0天/超短异常周期）",
            "定期复购潜在商机池",
        ])
    if pur_on:
        kw_hint = f"（检索词：{'、'.join(derived_kws)}）" if derived_kws else ""
        kpi_rows.append([
            "企业自主直采线索（在期/总计）",
            f"{active_pur_cnt} / {len(purchases)}",
            f"在期有效 {active_pur_cnt} 条，已过期历史参考 {expired_pur_cnt} 条{kw_hint}",
            "定期复购潜在商机池",
        ])

    t_prof = dual_profiles.get("tender_profile") or {}
    w_prof = dual_profiles.get("win_profile") or {}
    if t_prof.get("has_data") or w_prof.get("has_data"):
        kpi_rows.append([
            "招标与中标双视角定位",
            str(dual_profiles.get("dual_role_type") or "-"),
            str(dual_profiles.get("dual_role_summary") or "-"),
            "采购方与标的区域聚合",
        ])

    amt_row_offset = len(kpi_rows) + 1
    buyer_kpi_idx = len(kpi_rows) + 2
    kpi_rows.extend([
        ["展示公告与拟建明细数", notice_formula, "本次展示的招投标、中标、市场检索与拟建项目条数", "公告与拟建项目明细"],
        ["展示含金额项目合计(万元)", amt_formula, "仅合计公告与拟建明细中已披露人民币数值金额的记录（缺失作空）", "公告与拟建项目明细"],
        ["去重采购方/客户数", 0, "本次明细与统计聚合的去重采购方企业数", "采购方与标的区域聚合"],
        ["待核实线索条数", pending_formula, "可在明细表「跟进状态」列切换为已立项/已投标等", "公告与拟建项目明细"],
        ["查询匹配对象", str(caliber.get("match_target") or subject.get("enterprise") or "-"), str(caliber.get("match_type") or "-"), "口径与边界"],
    ])
    if hygiene.get("summary_text"):
        kpi_rows.append([
            "数据问题发现以及处理方式",
            f"去重 {hygiene.get('dedup_removed', 0)} / 排雷 {hygiene.get('distorted_opportunities', 0)} / 异常 {hygiene.get('anomaly_count', 0)}",
            str(hygiene.get("summary_text")),
            "分页覆盖与数据口径",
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

    # Compact 数据问题发现以及处理方式 summary table on Sheet 1
    findings_actions = [r for r in (hygiene.get("findings_and_actions") or []) if isinstance(r, Mapping)]
    if findings_actions:
        ws1.cell(row=next_r + 1, column=1, value="数据问题发现以及处理方式").font = BOLD_FONT
        _style_header(ws1, next_r + 2, ["问题类型", "发现情况", "处理方式", "状态"], fill=SUB_FILL)
        _write_rows(
            ws1,
            next_r + 3,
            [[r.get("问题类型", "-"), r.get("发现情况", "-"), r.get("处理方式", "-"), "已处理"] for r in findings_actions],
            semantic_cols={4},
        )

    # ------------------------------------------------------------------
    # Sheet 2: 定期复购潜在商机池（仅当开启商机/直采模块时生成；关闭直接隐藏）
    # ------------------------------------------------------------------
    pot_start_row = None
    pot_end_row = None
    if opp_on:
        ws2 = wb.create_sheet("定期复购潜在商机池")
        ws2.views.sheetView[0].showGridLines = True
        _set_col_widths(ws2, {
            1: 12, 2: 28, 3: 16, 4: 24, 5: 18, 6: 16, 7: 26,
            8: 12, 9: 16, 10: 16, 11: 30, 12: 14, 13: 24, 14: 14, 15: 18, 16: 26, 17: 26, 18: 20,
        })
        ws2["A1"] = "AI 潜在机会研判、定期复购潜在商机池与企业直采需求"
        ws2["A1"].font = TITLE_FONT
        ws2.merge_cells("A1:R1")
        kw_note = f"｜直采/匹配检索词：{'、'.join(derived_kws)}" if derived_kws else ""
        ws2["A2"] = (
            f"研判结论：{ai_opp.get('executive_judgment') or '融合招标/中标双画像与异常排雷后的商机清单。'}{kw_note} "
            "｜注释：P0=在期直采或拟建前置窗口，P1=稳健周期或画像核心切入点，P2=生态储备；低可信及过期直采已隔离至第四节排雷清单。"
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
            ws2.cell(row=cur2, column=1, value="一、AI 潜在机会综合研判（融合双画像与重复/异常排雷）").font = BOLD_FONT
            _style_header(ws2, cur2 + 1, [
                "优先级", "机会主题", "目标对象", "信号来源", "可信度",
                "需求动因与证据链", "AI 切入策略与建议", "风险与排雷提示",
            ], fill=NAVY_FILL)
            ai_rows = [
                [
                    c.get("优先级", "-"), c.get("机会主题", "-"), c.get("目标对象", "-"),
                    c.get("信号来源", "-"), c.get("可信度", "-"),
                    c.get("需求动因与证据链", "-"), c.get("AI 切入策略与建议", "-"), c.get("风险与排雷提示", "-"),
                ]
                for c in prio_cards
            ]
            cur2 = _write_rows(ws2, cur2 + 2, ai_rows, semantic_cols={1, 5}) + 1

        # Section 2: 定期复购潜在商机池
        if pot_on:
            ws2.cell(row=cur2, column=1, value=f"二、定期复购潜在商机池（有效 {valid_pot_cnt} 条 / 拦截失真 {distorted_pot_cnt} 条）").font = BOLD_FONT
            p_headers = [
                "序号", "采购主体企业", "项目类型", "主要标的物", "历史采购周期",
                "推算下次采购窗口", "近3次公告时间", "历史招标次数", "历史年均规模",
                "最近中标金额", "最近公告标题", "最近公告日期", "联系/主体线索",
                "跟进状态", "可信度评级", "异常/重复排雷说明", "线索来源", "拜访备注",
            ]
            _style_header(ws2, cur2 + 1, p_headers)
            pot_start_row = cur2 + 2
            if potentials:
                p_rows = [
                    [
                        p["index"], p["enterprise"], p["project_type"], p["subject_matter"],
                        p["cycle_label"], p["next_purchase_date"], p["recent_3_dates"],
                        p["bidding_count"], p["avg_total_volume"], p["latest_amount"],
                        p["latest_title"], p["latest_time"], p["contact_hint"],
                        p.get("follow_status", "待核实"),
                        p.get("credibility_level", "中可信"),
                        p.get("anomaly_note", "通过重复与周期合理性核查"),
                        p.get("source_tag", "-"), "",
                    ]
                    for p in potentials
                ]
                cur2 = _write_rows(ws2, pot_start_row, p_rows, num_cols={1, 8}, semantic_cols={15})
                pot_end_row = cur2 - 1
                _add_status_validation(ws2, 14, pot_start_row, pot_end_row)
            else:
                cur2 = _write_rows(ws2, pot_start_row, [[
                    "-", "已检索但当前条件下未命中高度相关的周期性复购甲方记录",
                    "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "待核实", "-", "-", "-", ""
                ]])
                pot_end_row = cur2 - 1
            cur2 += 1

        # Section 3: 企业自主直采线索（区分在期有效与已过期）
        if pur_on:
            ws2.cell(
                row=cur2,
                column=1,
                value=f"三、企业自主直采线索（在期有效 {active_pur_cnt} 条 / 已过期参考 {expired_pur_cnt} 条，检索词：{'、'.join(derived_kws) or '-'}）",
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
                _add_status_validation(ws2, 12, cur2 + 2, end_pur - 1)
                cur2 = end_pur + 1
            else:
                cur2 = _write_rows(ws2, cur2 + 2, [[
                    "-", "已按标的关键词检索但当前未返回公开企业直采线索", "-", "-", "-", "-", "-", "-", "-", "-", "-", "待核实", "-"
                ]]) + 1

        # Section 4: 异常与失真预测排雷清单
        rejected_rows = [x for x in (ai_opp.get("rejected_or_downgraded") or []) if isinstance(x, Mapping)]
        if rejected_rows:
            ws2.cell(row=cur2, column=1, value=f"四、异常与失真预测排雷清单（拦截 {len(rejected_rows)} 条）").font = BOLD_FONT
            _style_header(ws2, cur2 + 1, ["目标主体/标题", "来源", "原始预测", "异常与失真原因", "处理结论"], fill=SUB_FILL)
            _write_rows(
                ws2,
                cur2 + 2,
                [[x.get("目标主体/标题", "-"), x.get("来源", "-"), x.get("原始预测", "-"), x.get("异常与失真原因", "-"), x.get("处理结论", "-")] for x in rejected_rows],
            )

    if pot_kpi_idx is not None:
        cell_pot = ws1.cell(row=kpi_data_start + pot_kpi_idx, column=2)
        if pot_on and potentials and pot_start_row and pot_end_row and pot_end_row >= pot_start_row:
            cell_pot.value = f"=COUNTA('定期复购潜在商机池'!B{pot_start_row}:B{pot_end_row})"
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
    ws3["A1"] = "招投标公告与拟建项目 CRM 明细台账"
    ws3["A1"].font = TITLE_FONT
    ws3.merge_cells("A1:P1")
    ws3["A2"] = "口径提示：项目金额(万元)列仅在公告明确披露人民币数值且未触发量级异常时写入数值以便求和汇总，缺失金额留空并在原始金额列保留口径。"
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
    # Sheet 4: 采购方与标的区域聚合（含招标画像 & 中标画像双视角）
    # ------------------------------------------------------------------
    ws4 = wb.create_sheet("采购方与标的区域聚合")
    ws4.views.sheetView[0].showGridLines = True
    _set_col_widths(ws4, {1: 28, 2: 26, 3: 14, 4: 18, 5: 3, 6: 26, 7: 26, 8: 12, 9: 18})
    ws4["A1"] = "招标画像、中标画像及主要采购方与标的区域聚合"
    ws4["A1"].font = TITLE_FONT
    ws4.merge_cells("A1:I1")
    ws4["A2"] = (
        f"双视角角色定位：{dual_profiles.get('dual_role_type', '-')} — {dual_profiles.get('dual_role_summary', '-')} "
        "｜注释：CR3 为前 3 类合计占比，大型综合集团品目分散时 CR3 偏低属正常特征；趋势总量来自全量历史统计，采购方聚合来自本次展示样本。"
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
        ws4.cell(row=cur4, column=1, value="一、招标画像（甲方/采购方视角）").font = BOLD_FONT
        ws4.cell(row=cur4, column=6, value="二、中标画像（乙方/供应方视角）").font = BOLD_FONT
        _style_header(ws4, cur4 + 1, ["招标画像维度", "画像内容", "", ""], fill=NAVY_FILL)
        ws4.merge_cells(start_row=cur4 + 1, start_column=2, end_row=cur4 + 1, end_column=4)
        for ci, htxt in enumerate(["中标画像维度", "画像内容", "", ""], start=6):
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

    ws4.cell(row=cur4, column=1, value="三、主要采购方 / 客户频次聚合").font = BOLD_FONT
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
        buyer_end_row = _write_rows(ws4, buyer_start_row, [["本次样本未聚合到采购方", 0, "-", "-"]], num_cols={2}) - 1

    cell_buyer = ws1.cell(row=kpi_data_start + buyer_kpi_idx, column=2)
    if buyers:
        cell_buyer.value = f"=COUNTA('采购方与标的区域聚合'!A{buyer_start_row}:A{buyer_end_row})"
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
    ws5["A1"] = "口径与边界、数据问题发现以及处理方式与采集覆盖"
    ws5["A1"].font = TITLE_FONT
    ws5.merge_cells("A1:G1")

    ws5.cell(row=3, column=1, value="一、口径与边界").font = BOLD_FONT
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

    # Section 2: 数据问题发现以及处理方式
    cur5 += 1
    ws5.cell(row=cur5, column=1, value="二、数据问题发现以及处理方式").font = BOLD_FONT
    _style_header(ws5, cur5 + 1, ["问题类型", "发现情况", "", "", "处理方式", "", ""], fill=SUB_FILL)
    ws5.merge_cells(start_row=cur5 + 1, start_column=2, end_row=cur5 + 1, end_column=4)
    ws5.merge_cells(start_row=cur5 + 1, start_column=5, end_row=cur5 + 1, end_column=7)
    cur5 += 2
    for fa in (findings_actions or [{"问题类型": "常规核查", "发现情况": "未发现明显重复或异常周期问题", "处理方式": "全量有效记录纳入分析"}]):
        ws5.cell(row=cur5, column=1, value=str(fa.get("问题类型", "-"))).font = BOLD_FONT
        ws5.cell(row=cur5, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws5.cell(row=cur5, column=1).border = THIN_BORDER
        ws5.cell(row=cur5, column=2, value=str(fa.get("发现情况", "-"))).font = BODY_FONT
        ws5.cell(row=cur5, column=2).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws5.merge_cells(start_row=cur5, start_column=2, end_row=cur5, end_column=4)
        ws5.cell(row=cur5, column=5, value=str(fa.get("处理方式", "-"))).font = BODY_FONT
        ws5.cell(row=cur5, column=5).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws5.merge_cells(start_row=cur5, start_column=5, end_row=cur5, end_column=7)
        for ci in range(2, 8):
            ws5.cell(row=cur5, column=ci).border = THIN_BORDER
        ws5.row_dimensions[cur5].height = max(24, min(60, (max(len(str(fa.get("发现情况", ""))), len(str(fa.get("处理方式", "")))) // 30 + 1) * 16))
        cur5 += 1

    # Section 3: 数据产品范围 & 分页覆盖率
    cur5 += 1
    ws5.cell(row=cur5, column=1, value="三、数据产品范围与分页采集覆盖率").font = BOLD_FONT
    _style_header(ws5, cur5 + 1, ["数据产品名称", "说明", "", "", "", "", ""])
    ws5.merge_cells(start_row=cur5 + 1, start_column=2, end_row=cur5 + 1, end_column=7)
    p_desc_rows = [[str(prod.get("name") or "-"), "已纳入本次报告统计口径", "", "", "", "", ""] for prod in products]
    cur5 = _write_rows(ws5, cur5 + 2, p_desc_rows or [["-", "无记录", "", "", "", "", ""]])

    pag_start = cur5 + 1
    _style_header(ws5, pag_start, ["接口/产品", "上游总量", "请求页数", "取得条数", "未纳入条数", "完整性", "停止原因"], fill=SUB_FILL)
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
                pg.get("coverage_status", "-"),
                pg.get("stop_reason", "-"),
            ])
        cur5_end = _write_rows(ws5, pag_start + 1, pag_rows, num_cols={2, 3, 4, 5})
    else:
        cur5_end = _write_rows(ws5, pag_start + 1, [["统计接口为主 / 本模式无分页列表接口", "-", "-", "-", "-", "-", "-"]])

    # Section 4: 指标口径与专业术语注释
    gloss_start = cur5_end + 1
    ws5.cell(row=gloss_start, column=1, value="四、指标口径与专业术语注释（阅读指南）").font = BOLD_FONT
    _style_header(ws5, gloss_start + 1, ["术语 / 指标", "口径说明与防误读注释", "", "", "", "", ""], fill=NAVY_FILL)
    ws5.merge_cells(start_row=gloss_start + 1, start_column=2, end_row=gloss_start + 1, end_column=7)
    g_cur = gloss_start + 2
    for term, defn in BIDDING_GLOSSARY:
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
    # Sheet 6: 长期中标与铁三角分析
    # ------------------------------------------------------------------
    ws6 = wb.create_sheet("长期中标与铁三角分析")
    ws6.views.sheetView[0].showGridLines = True
    _set_col_widths(ws6, {1: 28, 2: 28, 3: 11, 4: 13, 5: 20, 6: 16, 7: 26, 8: 26})
    ws6["A1"] = "长期多次中标黏性、“甲方×代理×中标方”铁三角及结构异常监测"
    ws6["A1"].font = TITLE_FONT
    ws6.merge_cells("A1:H1")
    ws6["A2"] = (
        f"{forensics.get('methodology') or 'L3 域内招投标深化统计分析。'} "
        "｜读表注释：若某甲方在本次样本中仅出现 1 次，“占该甲方比例”显示为 100.0%（标为“单次中标样本”），评估长期合作黏性请优先关注“中标次数 ≥ 2”的跨年配对。"
    )
    ws6["A2"].font = MUTED_FONT
    ws6["A2"].fill = NOTE_FILL
    ws6["A2"].alignment = Alignment(wrap_text=True, vertical="center")
    ws6.merge_cells("A2:H2")
    ws6.row_dimensions[2].height = 28

    ws6.cell(row=4, column=1, value="一、长期多次中标黏性矩阵（Buyer × Winner）").font = BOLD_FONT
    _style_header(ws6, 5, ["采购方（甲方）", "中标方（乙方）", "中标次数", "占该甲方比例", "中标年份/连中轨迹", "累计披露金额", "合作招标代理", "黏性特征"])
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
        rw_rows or [["当前样本未捕获明确中标主体配对", "-", "-", "-", "-", "-", "-", "-"]],
        num_cols={3},
    )

    tri_start = cur6 + 1
    ws6.cell(row=tri_start, column=1, value="二、采购方 × 招标代理 × 中标方高频绑定（铁三角线索）").font = BOLD_FONT
    _style_header(ws6, tri_start + 1, ["采购方", "招标代理机构", "中标方", "共现次数", "核验提示", "", "", ""], fill=SUB_FILL)
    ws6.merge_cells(start_row=tri_start + 1, start_column=5, end_row=tri_start + 1, end_column=8)
    tri_rows = [
        [t.get("buyer", "-"), t.get("agent", "-"), t.get("winner", "-"), t.get("co_count", 0), t.get("note", "-"), "", "", ""]
        for t in (forensics.get("agent_triangles") or [])
    ]
    cur6b = _write_rows(
        ws6, tri_start + 2,
        tri_rows or [["暂未发现同一“甲方×代理×中标方”重复 >=2 次的高频绑定", "-", "-", "-", "-", "", "", ""]],
        num_cols={4},
    )

    anom_start = cur6b + 1
    ws6.cell(row=anom_start, column=1, value="三、结构与时序异常信号（超短截标窗口 / 紧贴法定门槛 / 短期拆标）").font = BOLD_FONT
    _style_header(ws6, anom_start + 1, ["异常类型", "关注级别", "关联项目公告", "具体数值/时间证据", "公告日期", "", "", ""], fill=SUB_FILL)
    anom_rows = [
        [a.get("anomaly_type", "-"), a.get("severity", "-"), a.get("project_title", "-"), a.get("detail", "-"), a.get("publish_date", "-"), "", "", ""]
        for a in (forensics.get("structural_anomalies") or [])
    ]
    _write_rows(
        ws6, anom_start + 2,
        anom_rows or [["当前展示样本未命中超短窗口、门槛贴边或短期拆单异常阈值", "-", "-", "-", "-", "", "", ""]],
    )
    ws6.freeze_panes = "A6"

    # ------------------------------------------------------------------
    # Sheet 7: 股权关联与疑似串标取证（仅开启 L4 深度穿透时生成；关闭直接隐藏）
    # ------------------------------------------------------------------
    if deep_on:
        ws7 = wb.create_sheet("股权关联与疑似串标取证")
        ws7.views.sheetView[0].showGridLines = True
        _set_col_widths(ws7, {1: 24, 2: 24, 3: 18, 4: 11, 5: 42, 6: 36, 7: 18})
        ws7["A1"] = "招投标主体深层股权穿透（1-4级）与投标人疑似串标关联取证"
        ws7["A1"].font = TITLE_FONT
        ws7.merge_cells("A1:G1")
        ws7["A2"] = "跨企业工商穿透与风控核查证据链仅作合规核验疑似线索，不作违法串标定性。"
        ws7["A2"].font = MUTED_FONT
        ws7.merge_cells("A2:G2")

        ws7.cell(row=4, column=1, value="一、招标方 ↔ 中标方 直接/间接股权及人员关联线索").font = BOLD_FONT
        _style_header(ws7, 5, ["招标方（采购方）", "中标方", "关联类型", "风险等级", "1-4级穿透/人员证据链", "合规核验说明", "中标次数"])
        bw_rows = [
            [
                l.get("buyer", "-"),
                l.get("winner", "-"),
                l.get("link_type", "-"),
                l.get("severity", "-"),
                l.get("chain", "-"),
                l.get("detail", "-"),
                l.get("win_count", "-"),
            ]
            for l in (forensics.get("buyer_winner_links") or [])
        ]
        cur7 = _write_rows(
            ws7, 6,
            bw_rows or [["在已穿透核验的主体范围内，暂未发现招标方与中标方的直接/间接股权或高管交叉", "-", "-", "-", "-", "-", "-"]],
            num_cols={7},
            semantic_cols={4},
        )

        col_start = cur7 + 1
        ws7.cell(row=col_start, column=1, value="二、同标共现及疑似围串标/突击空壳关联线索").font = BOLD_FONT
        _style_header(ws7, col_start + 1, ["主体 A", "主体 B / 提示类别", "疑点类型", "风险等级", "证据链（股权/同址/同电/实缴/风控）", "核验边界与建议动作", "人工核查结论"], fill=SUB_FILL)
        col_rows = [
            [c.get("entity_a", "-"), c.get("entity_b", "-"), c.get("clue_type", "-"), c.get("severity", "-"), c.get("chain", "-"), c.get("detail", "-"), "待核验"]
            for c in (forensics.get("collusion_clues") or [])
        ]
        if col_rows:
            end_col7 = _write_rows(ws7, col_start + 2, col_rows, semantic_cols={4})
            dv7 = DataValidation(type="list", formula1='"待核验,排除嫌疑,疑似关联交易,建议移交合规审计"', allow_blank=True)
            ws7.add_data_validation(dv7)
            dv7.add(f"G{col_start + 2}:G{end_col7 - 1}")
            cur7b = end_col7
        else:
            cur7b = _write_rows(ws7, col_start + 2, [["在已探测的共现与中标主体间暂未发现交叉股权、同址同电或突击空壳疑点", "-", "-", "-", "-", "-", "待核验"]])

        prof_start = cur7b + 1
        ws7.cell(row=prof_start, column=1, value="三、深度穿透的核心招标方/中标方底稿摘要").font = BOLD_FONT
        _style_header(ws7, prof_start + 1, ["企业名称", "法定代表人", "成立日期", "经营状态", "实缴资本口径", "穿透实际控制人", "公开风控/失信提示"], fill=SUB_FILL)
        prof_rows = [
            [p.get("name", "-"), p.get("legal_rep", "-"), p.get("found_time", "-"), p.get("oper_status", "-"), p.get("paid_capital", "-"), p.get("controllers", "-"), p.get("risk_flags", "-")]
            for p in (forensics.get("probed_profiles") or [])
        ]
        _write_rows(
            ws7, prof_start + 2,
            prof_rows or [["当前探测主体暂无可展示的工商底稿记录", "-", "-", "-", "-", "-", "-"]],
        )
        ws7.freeze_panes = "A6"

    wb.save(output_path)
    return output_path
