#!/usr/bin/env python3
"""5-Sheet CRM Excel deliverable generator for bidding-skill."""
from __future__ import annotations

import pathlib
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

TITLE_FONT = Font(name="Microsoft YaHei", size=14, bold=True, color="0F3A6E")
SECTION_FONT = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
HEADER_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
BOLD_FONT = Font(name="Microsoft YaHei", size=10, bold=True, color="0F3A6E")
MUTED_FONT = Font(name="Microsoft YaHei", size=9, color="64748B")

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


def _write_rows(
    ws,
    start_row: int,
    rows: List[List[Any]],
    *,
    num_cols: set[int] | None = None,
    right_cols: set[int] | None = None,
) -> int:
    num_cols = num_cols or set()
    right_cols = right_cols or set()
    cur = start_row
    for r_i, values in enumerate(rows):
        max_lines = 1
        for c_i, val in enumerate(values, start=1):
            cell = ws.cell(row=cur, column=c_i, value=val)
            cell.font = BODY_FONT
            if r_i % 2 == 1:
                cell.fill = ZEBRA_FILL
            cell.border = THIN_BORDER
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
    """Create the 5-Sheet Bidding Opportunity CRM Excel Workbook."""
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

    wb = Workbook()

    # ------------------------------------------------------------------
    # Sheet 1: 总览与口径
    # ------------------------------------------------------------------
    ws1 = wb.active
    ws1.title = "总览与口径"
    ws1.views.sheetView[0].showGridLines = True
    _set_col_widths(ws1, {1: 22, 2: 26, 3: 48, 4: 26})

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

    ws1["A3"] = f"口径说明：{model.get('methodology_note', '-')}"
    ws1["A3"].font = BODY_FONT
    ws1["A3"].fill = NOTE_FILL
    ws1["A3"].alignment = Alignment(wrap_text=True, vertical="center")
    ws1.merge_cells("A3:D3")
    ws1.row_dimensions[3].height = 36

    _style_header(ws1, 5, ["核心指标", "数值", "口径说明", "数据来源Sheet"])

    pot_end = 4 + len(potentials)
    notice_end = 4 + len(notices)
    buyer_end = 4 + len(buyers)

    pot_formula = f"=COUNTA('定期复购潜在商机池'!B5:B{pot_end})" if (pot_on and potentials) else 0
    notice_formula = f"=COUNTA('公告与拟建项目明细'!C5:C{notice_end})" if notices else 0
    amt_formula = f"=SUM('公告与拟建项目明细'!G5:G{notice_end})" if notices else 0
    buyer_formula = f"=COUNTA('采购方与标的区域聚合'!A5:A{buyer_end})" if buyers else 0
    pending_formula = (
        f"=COUNTIF('公告与拟建项目明细'!O5:O{notice_end},\"待核实\")" if notices else 0
    )

    kpi_rows: List[List[Any]] = []
    if pot_on:
        kpi_rows.append(["定期复购潜在商机数", pot_formula, "L3本企历史周期复购推算 + 同品类周期甲方线索条目数", "定期复购潜在商机池"])
    if pur_on:
        kw_hint = f"（派生检索词：{'、'.join(derived_kws)}）" if derived_kws else ""
        kpi_rows.append(["企业自主直采线索数", len(purchases), f"按核心标的/产品词检索命中的企业自主采购询比价记录数{kw_hint}", "定期复购潜在商机池"])
    amt_row_offset = len(kpi_rows) + 1  # index of 展示含金额项目合计(万元) inside kpi_rows
    kpi_rows.extend([
        ["展示公告与拟建明细数", notice_formula, "本次展示的招投标、中标、市场检索与拟建项目条数", "公告与拟建项目明细"],
        ["展示含金额项目合计(万元)", amt_formula, "仅合计公告与拟建明细中已披露人民币数值金额的记录（缺失作空）", "公告与拟建项目明细"],
        ["去重采购方/客户数", buyer_formula, "本次明细与统计聚合的去重采购方企业数", "采购方与标的区域聚合"],
        ["待核实线索条数", pending_formula, "可在明细表「跟进状态」列切换为已立项/已投标等", "公告与拟建项目明细"],
        ["查询匹配对象", str(caliber.get("match_target") or subject.get("enterprise") or "-"), str(caliber.get("match_type") or "-"), "原始口径"],
    ])
    if hygiene.get("summary_text"):
        kpi_rows.append(["MCP回数质检与清洗", f"去重 {hygiene.get('dedup_removed', 0)} / 异常 {hygiene.get('anomaly_count', 0)}", str(hygiene.get("summary_text")), "数据质检审计"])
    next_r = _write_rows(ws1, 6, kpi_rows, num_cols={2})
    amt_excel_row = 6 + amt_row_offset
    ws1.cell(row=amt_excel_row, column=2).number_format = "#,##0.00"
    for r_idx in range(6, 6 + len(kpi_rows)):
        if r_idx == amt_excel_row:
            continue
        v = ws1.cell(row=r_idx, column=2).value
        if isinstance(v, (int, str)) and str(v).startswith("="):
            ws1.cell(row=r_idx, column=2).number_format = "#,##0"

    ws1.cell(row=next_r + 1, column=1, value="合规与防误导边界").font = BOLD_FONT
    ws1.cell(row=next_r + 2, column=1, value="1. 本台账仅基于公开招投标与统计口径整理，“-”代表上游未披露或未查询字段，“0”代表真实为零；已关闭的可选模块已从台账中彻底隐藏。").font = BODY_FONT
    ws1.cell(row=next_r + 3, column=1, value="2. 跟进状态下拉菜单仅供销售/商务团队CRM协同，不构成中标率预测或客户主观采购承诺。").font = BODY_FONT

    # ------------------------------------------------------------------
    # Sheet 2: 定期复购潜在商机池（仅当开启商机/直采模块时生成；关闭直接隐藏）
    # ------------------------------------------------------------------
    if opp_on:
        ws2 = wb.create_sheet("定期复购潜在商机池")
        ws2.views.sheetView[0].showGridLines = True
        _set_col_widths(ws2, {
            1: 8, 2: 30, 3: 14, 4: 26, 5: 18, 6: 16, 7: 26,
            8: 12, 9: 16, 10: 16, 11: 30, 12: 14, 13: 24, 14: 14, 15: 14, 16: 22
        })
        ws2["A1"] = "定期复购潜在商机池与企业直采需求（基于采购周期特征与标的词检索）"
        ws2["A1"].font = TITLE_FONT
        ws2.merge_cells("A1:P1")
        kw_note = f"｜直采/匹配检索词：{'、'.join(derived_kws)}" if derived_kws else ""
        ws2["A2"] = f"口径说明：融合本企历史周期复购推算与上游同品类周期甲方/自主直采线索，缺失金额标注“-”，已过滤全市场非相关噪音{kw_note}。"
        ws2["A2"].font = MUTED_FONT
        ws2.merge_cells("A2:P2")

        cur2 = 4
        if pot_on:
            p_headers = [
                "序号", "采购主体企业", "项目类型", "主要标的物", "历史采购周期",
                "推算下次采购窗口", "近3次公告时间", "历史招标次数", "历史年均规模",
                "最近中标金额", "最近公告标题", "最近公告日期", "联系/主体线索",
                "跟进状态", "线索来源", "拜访备注",
            ]
            _style_header(ws2, cur2, p_headers)
            if potentials:
                p_rows = [
                    [
                        p["index"], p["enterprise"], p["project_type"], p["subject_matter"],
                        p["cycle_label"], p["next_purchase_date"], p["recent_3_dates"],
                        p["bidding_count"], p["avg_total_volume"], p["latest_amount"],
                        p["latest_title"], p["latest_time"], p["contact_hint"],
                        p.get("follow_status", "待核实"), p.get("source_tag", "-"), "",
                    ]
                    for p in potentials
                ]
                cur2 = _write_rows(ws2, cur2 + 1, p_rows, num_cols={1, 8})
                _add_status_validation(ws2, 14, 5, cur2 - 1)
                ws2.auto_filter.ref = f"A4:P{cur2 - 1}"
            else:
                cur2 = _write_rows(ws2, cur2 + 1, [[
                    "-", "已检索但当前条件下未命中高度相关的周期性复购甲方记录",
                    "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "待核实", "-", ""
                ]])

        if pur_on:
            sub_start = (cur2 + 2) if pot_on else 4
            ws2.cell(row=sub_start, column=1, value=f"企业自主直采线索（{len(purchases)} 条，检索词：{'、'.join(derived_kws) or '-'}）").font = BOLD_FONT
            _style_header(ws2, sub_start + 1, [
                "序号", "采购公告标题", "采购产品清单", "采购地区", "采购数量",
                "发布日期", "截止/剩余状态", "采购单位", "交付地区", "正文摘要", "跟进状态", "来源"
            ], fill=SUB_FILL)
            if purchases:
                pur_rows = [
                    [
                        r["index"], r["title"], r["products"], r["address"], r["quantity"],
                        r["publish_date"], r["end_date"], r["purchaser"], r["delivery_region"],
                        r["page_summary"], r.get("follow_status", "待核实"), r.get("source_tag", "-")
                    ]
                    for r in purchases
                ]
                end_pur = _write_rows(ws2, sub_start + 2, pur_rows, num_cols={1})
                _add_status_validation(ws2, 11, sub_start + 2, end_pur - 1)
            else:
                _write_rows(ws2, sub_start + 2, [[
                    "-", "已按标的关键词检索但当前未返回公开企业直采线索", "-", "-", "-", "-", "-", "-", "-", "-", "待核实", "-"
                ]])

    # ------------------------------------------------------------------
    # Sheet 3: 公告与拟建项目明细
    # ------------------------------------------------------------------
    ws3 = wb.create_sheet("公告与拟建项目明细")
    ws3.views.sheetView[0].showGridLines = True
    _set_col_widths(ws3, {
        1: 7, 2: 14, 3: 38, 4: 13, 5: 14, 6: 20, 7: 15,
        8: 10, 9: 13, 10: 13, 11: 24, 12: 24, 13: 24, 14: 14, 15: 14, 16: 22
    })
    ws3["A1"] = "招投标公告与拟建项目 CRM 明细台账"
    ws3["A1"].font = TITLE_FONT
    ws3.merge_cells("A1:P1")
    ws3["A2"] = "口径提示：项目金额(万元)列仅在公告明确披露人民币数值时写入数值以便求和汇总，缺失金额留空并在币种/原始说明保留口径。"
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
                n.get("follow_status", "待核实"), "",
            ]
            for n in notices
        ]
        cur3 = _write_rows(ws3, 5, n_rows, num_cols={1, 7}, right_cols={8})
        _add_status_validation(ws3, 15, 5, cur3 - 1)
        ws3.auto_filter.ref = f"A4:P{cur3 - 1}"
        ws3.cell(row=cur3, column=3, value="合计（已披露数值金额记录）").font = BOLD_FONT
        amt_sum = ws3.cell(row=cur3, column=7, value=f"=SUM(G5:G{cur3 - 1})")
        amt_sum.font = BOLD_FONT
        amt_sum.number_format = "#,##0.00"
        amt_sum.fill = ACCENT_FILL
        amt_sum.border = THIN_BORDER
    else:
        _write_rows(ws3, 5, [["-", "-", "当前查询条件下无展示明细", "-", "-", "-", None, "-", "-", "-", "-", "-", "-", "-", "待核实", ""]])

    # ------------------------------------------------------------------
    # Sheet 4: 采购方与标的区域聚合
    # ------------------------------------------------------------------
    ws4 = wb.create_sheet("采购方与标的区域聚合")
    ws4.views.sheetView[0].showGridLines = True
    _set_col_widths(ws4, {1: 30, 2: 12, 3: 14, 4: 18, 5: 3, 6: 22, 7: 12, 8: 12, 9: 18})
    ws4["A1"] = "主要采购方、标的物与地区分布聚合"
    ws4["A1"].font = TITLE_FONT
    ws4.merge_cells("A1:I1")

    _style_header(ws4, 4, ["主要采购方/客户", "出现次数", "最近公告日", "覆盖区域"])
    if buyers:
        _write_rows(
            ws4,
            5,
            [[b["name"], b["appearances"], b["latest_date"], b["regions"]] for b in buyers],
            num_cols={2},
        )
    else:
        _write_rows(ws4, 5, [["本次样本未聚合到采购方", 0, "-", "-"]], num_cols={2})

    for idx_h, title in enumerate(["维度名称", "数量", "占比", "分类"], start=6):
        c = ws4.cell(row=4, column=idx_h, value=title)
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
        for r_off, row_vals in enumerate(dim_rows, start=5):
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
    _set_col_widths(ws5, {1: 24, 2: 14, 3: 14, 4: 14, 5: 14, 6: 16, 7: 34})
    ws5["A1"] = "数据产品范围与分页采集口径"
    ws5["A1"].font = TITLE_FONT
    ws5.merge_cells("A1:G1")

    _style_header(ws5, 4, ["数据产品名称", "说明", "", "", "", "", ""])
    ws5.merge_cells("B4:G4")
    p_desc_rows = []
    for prod in products:
        p_desc_rows.append([str(prod.get("name") or "-"), "已纳入本次报告统计口径", "", "", "", "", ""])
    cur5 = _write_rows(ws5, 5, p_desc_rows or [["-", "无记录", "", "", "", "", ""]])

    pag_start = cur5 + 2
    ws5.cell(row=pag_start, column=1, value="分页明细预算与采集覆盖率").font = BOLD_FONT
    _style_header(ws5, pag_start + 1, ["接口/产品", "上游总量", "请求页数", "取得条数", "未纳入条数", "完整性", "停止原因"], fill=SUB_FILL)
    if pagination:
        pag_rows = []
        for pg in pagination:
            if not isinstance(pg, Mapping):
                pag_rows.append([str(pg), "-", "-", "-", "-", "-", "-"])
                continue
            pag_rows.append(
                [
                    pg.get("product", "-"),
                    pg.get("total", "-"),
                    pg.get("pages_fetched", "-"),
                    pg.get("fetched", "-"),
                    pg.get("omitted", "-"),
                    pg.get("coverage_status", "-"),
                    pg.get("stop_reason", "-"),
                ]
            )
        _write_rows(
            ws5,
            pag_start + 2,
            pag_rows,
            num_cols={2, 3, 4, 5},
        )
    else:
        _write_rows(ws5, pag_start + 2, [["统计接口为主 / 本模式无分页列表接口", "-", "-", "-", "-", "-", "-"]])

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
    ws6["A2"] = str(forensics.get("methodology") or "L3 域内招投标深化统计分析。")
    ws6["A2"].font = MUTED_FONT
    ws6.merge_cells("A2:H2")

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
        )

        col_start = cur7 + 1
        ws7.cell(row=col_start, column=1, value="二、同标共现及疑似围串标/突击空壳关联线索").font = BOLD_FONT
        _style_header(ws7, col_start + 1, ["主体 A", "主体 B / 提示类别", "疑点类型", "风险等级", "证据链（股权/同址/同电/实缴/风控）", "核验边界与建议动作", "人工核查结论"], fill=SUB_FILL)
        col_rows = [
            [c.get("entity_a", "-"), c.get("entity_b", "-"), c.get("clue_type", "-"), c.get("severity", "-"), c.get("chain", "-"), c.get("detail", "-"), "待核验"]
            for c in (forensics.get("collusion_clues") or [])
        ]
        if col_rows:
            end_col7 = _write_rows(ws7, col_start + 2, col_rows)
            dv7 = DataValidation(type="list", formula1='"待核验,排除嫌疑,疑似关联交易,建议移交合规审计"', allow_blank=True)
            ws7.add_data_validation(dv7)
            dv7.add(f"G{col_start + 2}:G{end_col7 - 1}")
            cur7b = end_col7
        else:
            cur7b = _write_rows(ws7, col_start + 2, [["在已探测的共现与中标主体间暂未发现交叉股权、同址同电或突击空壳疑点", "-", "-", "-", "-", "-", "待核验"]])

        prof_start = cur7b + 1
        ws7.cell(row=prof_start, column=1, value="三、已跨 MCP 穿透的核心招标方/中标方底稿摘要").font = BOLD_FONT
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
