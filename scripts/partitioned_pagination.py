"""Collect disjoint or overlapping filter groups with a shared page budget."""
from __future__ import annotations

from typing import Any, Callable

from common import billing_unconfirmed, collect_detail_pages


def collect_partitioned_pages(
    call: Callable, tool: str, arguments: dict[str, Any],
    partitions: list[tuple[str, dict[str, Any]]], *,
    max_pages: int, get_rows: Callable, get_total: Callable, is_error: Callable,
    collection_mode: str, disjoint: bool, identity: Callable,
    in_scope: Callable | None = None,
) -> dict[str, Any]:
    if not 1 <= len(partitions) <= max_pages:
        raise ValueError("分组数量须处于分页额度内")
    rows = []
    details = []
    seen = set()
    discarded = duplicates = 0
    remaining = max_pages
    pending = None
    for index, (label, scope) in enumerate(partitions):
        # Each remaining group is guaranteed one request. Give unused requests
        # from completed groups to subsequent groups.
        budget = remaining // (len(partitions) - index)
        result = collect_detail_pages(
            call, tool, {**arguments, **scope},
            get_rows=get_rows, get_total=get_total, is_error=is_error,
            max_pages=budget,
        )
        info = result["_pagination"]
        remaining -= info["pages_fetched"]
        rejected = repeated = 0
        for row in result["resultList"]:
            if in_scope is not None and not in_scope(row, scope):
                rejected += 1
                continue
            key = identity(row)
            if key is not None:
                if key in seen:
                    repeated += 1
                    continue
                seen.add(key)
            rows.append(row)
        discarded += rejected
        duplicates += repeated
        details.append({"label": label, "rows_out_of_scope": rejected, "duplicate_rows": repeated, **info})
        if info["stop_reason"] == "billing_unconfirmed":
            pending = billing_unconfirmed({"code": "BILLING_UNKNOWN"})
            break

    def sum_field(name: str) -> int:
        return sum(part[name] for part in details)

    reasons = {part["stop_reason"] for part in details}
    scopes_credible = (
        disjoint and not discarded and not duplicates
        and not {"billing_unconfirmed", "error", "total_changed", "count_mismatch"} & reasons
        and all(part["upstream_total"] is not None for part in details)
    )
    total = sum_field("upstream_total") if scopes_credible else None
    exhausted = scopes_credible and all(part["source_exhausted"] for part in details)
    if pending:
        stop = "billing_unconfirmed"
    elif discarded or (disjoint and duplicates):
        stop = "partition_scope_mismatch"
    elif exhausted:
        stop = "total_exhausted"
    elif "error" in reasons:
        stop = "partition_error"
    elif "total_changed" in reasons or "count_mismatch" in reasons:
        stop = "partition_count_inconsistent"
    elif any(part["upstream_total"] is None for part in details):
        stop = "partition_total_missing"
    else:
        stop = "stratified_budget" if disjoint else "overlapping_partitions"
    result = {
        "resultList": rows,
        "_pagination": {
            "collection_mode": collection_mode,
            "page_size": arguments["pageSize"],
            "max_pages": max_pages, "call_budget": max_pages,
            "upstream_total": total,
            "total_pages": sum_field("total_pages") if total is not None else None,
            "pages_fetched": sum_field("pages_fetched"),
            "pages_succeeded": sum_field("pages_succeeded"),
            "rows_fetched": sum_field("rows_fetched"),
            "rows_accepted": len(rows), "rows_scanned": len(rows), "sample_count": len(rows),
            "remaining_rows": max(0, total - len(rows)) if total is not None else None,
            "source_exhausted": exhausted, "stop_reason": stop,
            "rows_out_of_scope": discarded, "duplicate_rows": duplicates,
            "partitions": details,
        },
    }
    if total is not None:
        result["total"] = total
    if pending:
        result["billing_status"] = pending["billing_status"]
        result["_pagination"]["billing_status"] = pending["billing_status"]
        result["_pagination"]["unattempted_partitions"] = [label for label, _ in partitions[len(details):]]
        if not rows:
            result.update(pending)
    elif not rows and not result["_pagination"]["pages_succeeded"]:
        result["_error"] = "分组查询失败"
    return result
