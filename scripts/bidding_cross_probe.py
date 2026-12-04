#!/usr/bin/env python3
"""Cross-MCP deep probing helper for bidding-skill (details + enterprise equity/executives/risk)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import pathlib
import sys
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence


SERVER_REGISTRY: Dict[str, str] = {
    "enterprise": "enterprise-mcp-server",
    "risk": "enterprise-risk-mcp-server",
}

REMOTE_URL_ENV: Dict[str, str] = {
    "enterprise": "ENTERPRISE_MCP_URL",
    "risk": "ENTERPRISE_RISK_MCP_URL",
}


def _env(*names: str) -> Optional[str]:
    for name in names:
        val = os.environ.get(name)
        if val and val.strip():
            return val.strip()
    return None


def _is_placeholder(value: str) -> bool:
    t = (value or "").strip().lower()
    return not t or "your_" in t or "example" in t or t in {"todo", "xxx"}


def _resolve_server_path(server_dir: str) -> Optional[pathlib.Path]:
    candidates: List[pathlib.Path] = []
    root = _env("HANDAAS_MCP_SERVER_ROOT")
    if root:
        candidates.append(pathlib.Path(root).expanduser() / server_dir / "server" / "mcp_server.py")
    here = pathlib.Path(__file__).resolve()
    for parent in [here.parents[2], pathlib.Path.cwd(), pathlib.Path.cwd().parent, pathlib.Path.home() / "Project"]:
        candidates.append(parent / "handaas-mcp-server" / server_dir / "server" / "mcp_server.py")
    for c in candidates:
        if c and c.exists():
            return c.resolve()
    return None


def _get_connection(domain: str) -> Dict[str, Any]:
    url = _env(REMOTE_URL_ENV.get(domain, ""), "HANDAAS_MCP_URL")
    if url and not _is_placeholder(url):
        token_env = REMOTE_URL_ENV.get(domain, "").replace("_MCP_URL", "_MCP_TOKEN")
        token = _env(token_env, "BIDDING_MCP_TOKEN") or ""
        return {"mode": "remote", "url": url, "token": token}
    server_dir = SERVER_REGISTRY.get(domain, "")
    local_path = _resolve_server_path(server_dir) if server_dir else None
    if local_path:
        return {"mode": "local", "server_path": str(local_path)}
    return {}


def _sys_exec() -> str:
    explicit = _env("HANDAAS_MCP_PYTHON")
    if explicit and pathlib.Path(explicit).expanduser().exists():
        return str(pathlib.Path(explicit).expanduser())
    for parent in [pathlib.Path(__file__).resolve().parents[2], pathlib.Path.home() / "Project"]:
        cand = parent / "handaas-mcp-server" / "mcp_env" / "bin" / "python"
        if cand.exists():
            return str(cand)
    return sys.executable


def _plain(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", by_alias=True)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _extract_result(value: Any) -> Any:
    plain = _plain(value)
    if isinstance(plain, dict):
        if plain.get("isError") is True or plain.get("is_error") is True:
            content = plain.get("content")
            msg = "MCP tool returned an error"
            if isinstance(content, list):
                txt = " ".join(str(c.get("text") or "") for c in content if isinstance(c, dict)).strip()
                if txt:
                    msg = txt[:160]
            return {"_error": msg}
        sc = plain.get("structuredContent")
        if sc is not None:
            return sc
        content = plain.get("content")
        if isinstance(content, list):
            texts = [str(c.get("text")) for c in content if isinstance(c, dict) and isinstance(c.get("text"), str)]
            if len(texts) == 1:
                try:
                    return json.loads(texts[0])
                except (ValueError, TypeError):
                    return {"text": texts[0]}
            if texts:
                return {"text": "\n".join(texts)}
    return plain


def _is_err(res: Any) -> bool:
    return not isinstance(res, dict) or "_error" in res


def _as_result(res: Any) -> Any:
    if isinstance(res, dict) and "result" in res and len(res) <= 3:
        return res.get("result")
    return res


def _first_list(payload: Any) -> List[Dict[str, Any]]:
    p = _as_result(payload)
    if isinstance(p, list):
        return [x for x in p if isinstance(x, dict)]
    if isinstance(p, dict):
        for k in ("resultList", "items", "list", "rows", "data"):
            v = p.get(k)
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
    return []


def _text(v: Any, limit: int = 0) -> str:
    if v in (None, "", [], {}):
        return ""
    s = " ".join(str(v).split())
    return s[:limit] if limit and len(s) > limit else s


def _money_val(raw: Any) -> Optional[float]:
    if raw in (None, "", "-", "—", []) or isinstance(raw, bool):
        return None
    if isinstance(raw, dict):
        return _money_val(raw.get("value") if raw.get("value") is not None else raw.get("amount"))
    if isinstance(raw, (int, float)):
        return float(raw)
    try:
        import re
        m = re.search(r"-?\d+(?:\.\d+)?", str(raw).replace(",", ""))
        return float(m.group()) if m else None
    except (ValueError, TypeError):
        return None


def _oper_status(raw: Any) -> str:
    if isinstance(raw, dict):
        return _text(raw.get("value") or raw.get("second") or raw.get("first") or raw.get("name")) or "-"
    return _text(raw) or "-"


def _norm_contact_text(raw: Any) -> List[str]:
    vals: List[str] = []
    items = raw if isinstance(raw, list) else [raw]
    for it in items:
        if isinstance(it, dict):
            val = _text(it.get("contact") or it.get("phone") or it.get("tel") or it.get("value"))
            if val:
                vals.append(val)
        elif it not in (None, "", "-"):
            s = _text(it)
            if s:
                vals.append(s)
    return vals


def enrich_bidding_details(
    raw_items: Sequence[Mapping[str, Any]],
    safe_call_fn: Callable[[str, Dict[str, Any]], Any],
    avail_tools: Optional[Iterable[str]] = None,
    *,
    max_details: int = 10,
) -> List[Dict[str, Any]]:
    """Enrich up to *max_details* bidding announcements with `bid_bigdata_bidding_detail`."""
    out: List[Dict[str, Any]] = [dict(x) for x in raw_items if isinstance(x, Mapping)]
    avail = set(avail_tools or ())
    if max_details <= 0 or (avail and "bid_bigdata_bidding_detail" not in avail):
        return out

    calls = 0
    seen_ids: set[str] = set()
    # Prioritize items missing winners/agents or tagged as win/candidate/tender notices
    ordered_indices = sorted(
        range(len(out)),
        key=lambda i: (
            0 if not out[i].get("biddingWinningInfoList") else 1,
            0 if str(out[i].get("role") or "") in ("中标", "候选") else 1,
            0 if "中标" in str(out[i].get("infoType") or "") else 1,
            i,
        ),
    )
    for idx in ordered_indices:
        if calls >= max_details:
            break
        item = out[idx]
        bid_id = _text(item.get("biddingId"))
        if not bid_id or bid_id in seen_ids:
            continue
        has_winners = bool(item.get("biddingWinningInfoList"))
        has_buyers = bool(item.get("biddingPurchasingInfoList") or item.get("purchasingBidderList"))
        has_agent = bool(item.get("biddingAgentInfoList"))
        if has_winners and has_buyers and has_agent:
            continue
        seen_ids.add(bid_id)
        calls += 1
        det = safe_call_fn("bid_bigdata_bidding_detail", {"matchKeyword": bid_id})
        det = _as_result(det)
        if not isinstance(det, dict) or "_error" in det:
            continue
        for k in (
            "biddingPurchasingInfoList",
            "biddingWinningInfoList",
            "biddingAgentInfoList",
            "biddingProjectID",
            "biddingWinningVolume",
            "biddingEndTime",
            "biddingSubjectMatter",
        ):
            if det.get(k) and not item.get(k):
                item[k] = det[k]
        if det.get("biddingContent") and not item.get("contentExcerpt"):
            item["contentExcerpt"] = _text(det.get("biddingContent"), limit=1500)
        item["detail_enriched"] = True
    return out


class _SiblingClient:
    """Persistent multi-server MCP client scoped strictly to enterprise & enterprise-risk."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
        self._tools: Dict[str, set[str]] = {}
        self._stack = contextlib.AsyncExitStack()

    async def __aenter__(self) -> "_SiblingClient":
        await self._stack.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        try:
            await self._stack.__aexit__(*exc)
        except BaseException:
            pass
        self._sessions.clear()

    async def ensure(self, domain: str) -> Optional[Any]:
        if domain in self._sessions:
            return self._sessions[domain]
        conn = _get_connection(domain)
        if not conn:
            return None
        try:
            from mcp import ClientSession, StdioServerParameters
            if conn["mode"] == "remote":
                import httpx
                from mcp.client.streamable_http import streamable_http_client

                headers: Dict[str, str] = {}
                tok = conn.get("token", "")
                if tok and "token=" not in conn["url"]:
                    headers["Authorization"] = f"Bearer {tok}"
                hc = await self._stack.enter_async_context(
                    httpx.AsyncClient(headers=headers, timeout=httpx.Timeout(60, read=120), follow_redirects=True)
                )
                streams = await self._stack.enter_async_context(streamable_http_client(url=conn["url"], http_client=hc))
                r, w, *_ = streams
            else:
                from mcp.client.stdio import stdio_client

                spath = pathlib.Path(conn["server_path"])
                cwd = str(spath.resolve().parents[1])
                wrapper = str(pathlib.Path(__file__).resolve().parents[2] / "assets" / "mcp_server_wrapper.py")
                params = StdioServerParameters(command=_sys_exec(), args=[wrapper, str(spath)], env=None, cwd=cwd)
                streams = await self._stack.enter_async_context(stdio_client(params))
                r, w, *_ = streams
            session = await self._stack.enter_async_context(ClientSession(r, w))
            await session.initialize()
            tlist = _plain(await session.list_tools())
            self._tools[domain] = {str(t.get("name")) for t in (tlist.get("tools") or []) if isinstance(t, dict) and t.get("name")}
            self._sessions[domain] = session
            return session
        except Exception:
            return None

    async def call(self, domain: str, tool: str, args: Dict[str, Any], *, timeout: int = 45) -> Any:
        sess = await self.ensure(domain)
        if sess is None:
            return {"_error": f"{domain} MCP 不可用"}
        if self._tools.get(domain) and tool not in self._tools[domain]:
            return {"_error": f"{domain}:{tool} 未注册"}
        try:
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{domain}:{tool}] {exc}"}


def _normalize_single_entity(
    name: str,
    base_res: Any,
    g4_res: Any,
    person_res: Any,
    score_res: Any,
    lit_res: Any,
    ac_res: Any = None,
) -> Dict[str, Any]:
    b = _as_result(base_res) if not _is_err(base_res) else {}
    info = b.get("base_info") if isinstance(b, dict) and isinstance(b.get("base_info"), dict) else (b if isinstance(b, dict) else {})
    if not isinstance(info, dict):
        info = {}
    tags = b.get("tag") if isinstance(b, dict) and isinstance(b.get("tag"), dict) else {}

    g4 = _as_result(g4_res) if not _is_err(g4_res) else {}
    raw_holders = g4.get("calHolderList") if isinstance(g4, dict) and isinstance(g4.get("calHolderList"), list) else []
    holders: List[Dict[str, Any]] = []
    controllers: List[str] = []
    zero_paid_holders = 0
    total_paid_from_holders = 0.0
    has_paid_info = False
    for h in raw_holders:
        if not isinstance(h, dict):
            continue
        hname = _text(h.get("name"))
        if not hname:
            continue
        pay_val = _money_val(h.get("payAmount"))
        sub_val = _money_val(h.get("subscriptionAmount"))
        if pay_val is not None:
            has_paid_info = True
            total_paid_from_holders += max(0.0, pay_val)
            if pay_val == 0:
                zero_paid_holders += 1
        lvl = h.get("level")
        try:
            lvl_i = int(lvl) if lvl is not None else 1
        except (ValueError, TypeError):
            lvl_i = 1
        ratio_raw = h.get("ratio")
        ratio_pct_str = "-"
        if ratio_raw not in (None, "", "-"):
            try:
                rv = float(str(ratio_raw).replace("%", "").strip())
                pct = rv * 100.0 if (0 < rv <= 1.0 and "%" not in str(ratio_raw)) else rv
                ratio_pct_str = f"{pct:g}%"
            except (ValueError, TypeError):
                ratio_pct_str = str(ratio_raw)
        is_ctrl = bool(h.get("isController") in (1, "1", True, "true"))
        if is_ctrl:
            controllers.append(hname)
        holders.append({
            "name": hname,
            "holder_id": _text(h.get("holderId")),
            "level": lvl_i,
            "ratio_display": ratio_pct_str,
            "type": _text(h.get("type")) or "-",
            "is_controller": is_ctrl,
            "pay_amount": pay_val,
            "subscription_amount": sub_val,
            "subscription_date": _text(h.get("subscriptionDate")) or "-",
        })

    ac_data = _as_result(ac_res) if ac_res and not _is_err(ac_res) else {}
    if isinstance(ac_data, dict):
        for ac_item in (ac_data.get("controllerList") or ac_data.get("controllers") or ([ac_data] if ac_data.get("name") or ac_data.get("actualControllerName") else [])):
            if isinstance(ac_item, dict):
                ac_n = _text(ac_item.get("name") or ac_item.get("actualControllerName"))
                if ac_n:
                    controllers.append(ac_n)
                    if not any(h["name"] == ac_n for h in holders):
                        holders.append({
                            "name": ac_n,
                            "holder_id": _text(ac_item.get("entityId") or ac_item.get("holderId")),
                            "level": 1,
                            "ratio_display": _text(ac_item.get("totalPercent") or ac_item.get("ratio") or ac_item.get("percent")) or "-",
                            "type": _text(ac_item.get("entityType")) or "实际控制人",
                            "is_controller": True,
                            "pay_amount": None,
                            "subscription_amount": None,
                            "subscription_date": "-",
                        })

    executives: List[Dict[str, str]] = []
    for p in _first_list(person_res):
        pname = _text(p.get("name"))
        if not pname:
            continue
        pos = p.get("position")
        pos_str = "、".join(_text(x) for x in pos if x) if isinstance(pos, list) else (_text(pos) or "-")
        executives.append({"name": pname, "position": pos_str})

    paid_cap = _money_val(info.get("actualCapital") or info.get("paidCapital") or info.get("paidInCapital"))
    if paid_cap is not None and paid_cap >= 100000:
        # Upstream base_info actualCapital/paidCapital occasionally arrives in 元 when large or via holder sums
        raw_str = str(info.get("actualCapital") or info.get("paidCapital") or info.get("paidInCapital") or "")
        if "万" not in raw_str:
            paid_cap = paid_cap / 10000.0
    if paid_cap is None and has_paid_info:
        # four_level_graph payAmount.value is in 元 (RMB); convert to 万元
        paid_cap = total_paid_from_holders / 10000.0
    reg_cap = _money_val(info.get("regCapital") or info.get("regCapitalValue"))

    sc = _as_result(score_res) if not _is_err(score_res) else {}
    risk_score = sc.get("score") if isinstance(sc, dict) else None
    risk_level_upstream = _text(sc.get("riskLevel") or sc.get("grade")) if isinstance(sc, dict) else ""

    lt = _as_result(lit_res) if not _is_err(lit_res) else {}
    lit_profile = lt.get("profile") if isinstance(lt, dict) and isinstance(lt.get("profile"), dict) else (lt if isinstance(lt, dict) else {})
    risk_flags: List[str] = []
    if str(tags.get("isAnomaly")) in ("1", "True", "true"):
        risk_flags.append("经营异常")
    if isinstance(lit_profile, dict):
        for k, label in (
            ("dishonestCount", "失信被执行人"),
            ("sxCount", "失信被执行人"),
            ("limitHighCount", "限制高消费"),
            ("xgCount", "限制高消费"),
            ("executedCount", "被执行人"),
            ("bzxrCount", "被执行人"),
        ):
            v = lit_profile.get(k)
            try:
                if v is not None and int(v) > 0 and label not in risk_flags:
                    risk_flags.append(f"{label}({int(v)})")
            except (ValueError, TypeError):
                pass

    phones = _norm_contact_text(info.get("phoneNumber") or info.get("contactPhone") or info.get("phone"))
    emails = _norm_contact_text(info.get("email") or info.get("emailAddress"))
    address = _text(info.get("address") or info.get("regAddr") or info.get("regLocation"))
    legal_rep = _text(info.get("legalRepresentative") or info.get("legalPerson"))
    found_time = _text(info.get("foundTime") or info.get("esDate"))
    raw_ind = info.get("industry") or info.get("industryName") or info.get("gbIndustry") or info.get("enterpriseIndustry")
    if isinstance(raw_ind, dict):
        industry_str = _text(raw_ind.get("first") or raw_ind.get("industryFirst") or raw_ind.get("name") or raw_ind.get("value"))
    elif isinstance(raw_ind, list):
        industry_str = ",".join(_text(x) for x in raw_ind[:2] if _text(x))
    else:
        industry_str = _text(raw_ind)
    if legal_rep and not any(e["name"] == legal_rep for e in executives):
        executives.insert(0, {"name": legal_rep, "position": "法定代表人"})

    return {
        "name": _text(info.get("name")) or name,
        "query_name": name,
        "industry": industry_str or "",
        "social_credit_code": _text(info.get("socialCreditCode") or info.get("unifiedSocialCreditCode")) or "-",
        "legal_rep": legal_rep or "-",
        "found_time": found_time or "-",
        "oper_status": _oper_status(info.get("operStatus") or info.get("openStatus") or g4.get("operStatus")),
        "address": address or "-",
        "phones": phones,
        "emails": emails,
        "reg_capital_val": reg_cap,
        "paid_capital_val": paid_cap,
        "zero_paid_holders": zero_paid_holders,
        "controllers": list(dict.fromkeys(controllers)),
        "holders": holders,
        "executives": executives,
        "risk_score": risk_score,
        "risk_level_upstream": risk_level_upstream or "-",
        "risk_flags": risk_flags,
        "probed": bool(info or holders or executives or sc),
    }


async def _probe_async(entity_names: Sequence[str], max_entities: int) -> Dict[str, Any]:
    targets = []
    seen = set()
    for n in entity_names:
        s = _text(n)
        if not s or s == "-" or s in seen:
            continue
        seen.add(s)
        targets.append(s)
        if len(targets) >= max_entities:
            break
    if not targets:
        return {"profiles": {}, "errors": [], "probed_count": 0}

    profiles: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    async with _SiblingClient(["enterprise", "risk"]) as client:
        await client.ensure("enterprise")
        await client.ensure("risk")
        for name in targets:
            lookup_name = name
            base_r, g4_r, pers_r, ac_r, sc_r, lit_r = await asyncio.gather(
                client.call("enterprise", "enterprise_get_enterprise_base_info", {"keyword": lookup_name}),
                client.call("enterprise", "enterprise_get_four_level_graph", {"matchKeyword": lookup_name}),
                client.call("enterprise", "enterprise_get_enterprise_main_person_info", {"matchKeyword": lookup_name, "pageIndex": 1, "pageSize": 20}),
                client.call("enterprise", "enterprise_get_actual_controller", {"matchKeyword": lookup_name}),
                client.call("risk", "enterprise_risk_insight_score", {"matchKeyword": lookup_name, "keywordType": "name"}),
                client.call("risk", "risk_insight_litigation_risk_profile", {"matchKeyword": lookup_name, "keywordType": "name"}),
            )
            prof = _normalize_single_entity(name, base_r, g4_r, pers_r, sc_r, lit_r, ac_r)
            if not prof.get("probed"):
                import re
                parent_cand = re.sub(r"(?:采购中心|物资采购部|招标中心|招标办|供应链管理中心)$", "", name).strip()
                if parent_cand and parent_cand != name and len(parent_cand) >= 4:
                    base_r, g4_r, pers_r, ac_r, sc_r, lit_r = await asyncio.gather(
                        client.call("enterprise", "enterprise_get_enterprise_base_info", {"keyword": parent_cand}),
                        client.call("enterprise", "enterprise_get_four_level_graph", {"matchKeyword": parent_cand}),
                        client.call("enterprise", "enterprise_get_enterprise_main_person_info", {"matchKeyword": parent_cand, "pageIndex": 1, "pageSize": 20}),
                        client.call("enterprise", "enterprise_get_actual_controller", {"matchKeyword": parent_cand}),
                        client.call("risk", "enterprise_risk_insight_score", {"matchKeyword": parent_cand, "keywordType": "name"}),
                        client.call("risk", "risk_insight_litigation_risk_profile", {"matchKeyword": parent_cand, "keywordType": "name"}),
                    )
                    prof = _normalize_single_entity(name, base_r, g4_r, pers_r, sc_r, lit_r, ac_r)
            if not prof.get("probed") and _is_err(base_r) and _is_err(g4_r):
                errors.append(f"{name}: 工商与四级图谱探测未返回")
            profiles[name] = prof
            if prof["name"] and prof["name"] != name:
                profiles[prof["name"]] = prof
    return {"profiles": profiles, "errors": errors, "probed_count": len(targets)}


def probe_entities_equity_and_risk(entity_names: Sequence[str], *, max_entities: int = 10) -> Dict[str, Any]:
    """Run synchronous wrapper around persistent cross-MCP entity probing."""
    if max_entities <= 0 or not entity_names:
        return {"profiles": {}, "errors": [], "probed_count": 0}
    try:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop and loop.is_running():
            # Fallback thread if invoked inside an existing event loop
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                return ex.submit(lambda: asyncio.run(_probe_async(entity_names, max_entities))).result(timeout=180)
        return asyncio.run(_probe_async(entity_names, max_entities))
    except Exception as exc:
        return {"profiles": {}, "errors": [f"跨MCP穿透探测异常: {exc}"], "probed_count": 0}
