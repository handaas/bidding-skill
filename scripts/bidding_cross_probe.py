#!/usr/bin/env python3
"""Cross-MCP deep probing helper for bidding-skill (details + enterprise equity/executives/risk)."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import threading
import time
import pathlib
import sys
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from mcp_server_wrapper import local_stdio_env


# 单 MCP 闭环配置：生产环境严格仅连接当前 Skill 专属 MCP 服务（bidding-mcp-server）；
# 仅在研发测试阶段显式设置 HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP=1 时才允许跨源实验探查。
OWN_ENV_PREFIX = 'BIDDING'
OWN_SERVER_DIR = 'bidding-mcp-server'
SINGLE_MCP_ONLY = True
OWN_ALLOWED_TOOLS = frozenset(['bid_bigdata_actual_controller', 'bid_bigdata_bid_search', 'bid_bigdata_bid_win_stats', 'bid_bigdata_bidding_detail', 'bid_bigdata_bidding_info', 'bid_bigdata_enterprise_base_info', 'bid_bigdata_enterprise_main_person_info', 'bid_bigdata_four_level_graph', 'bid_bigdata_fuzzy_search', 'bid_bigdata_litigation_risk_profile', 'bid_bigdata_planned_projects', 'bid_bigdata_potential_opportunities', 'bid_bigdata_procurement_stats', 'bid_bigdata_purchase_detail', 'bid_bigdata_purchase_search', 'bid_bigdata_tender_stats'])
PRUNED_TOOLS = frozenset(['enterprise_risk_insight_score'])


def _allow_experimental_cross_mcp() -> bool:
    return os.environ.get("HANDAAS_ALLOW_EXPERIMENTAL_CROSS_MCP", "").strip().lower() in ("1", "true", "yes")


def _is_placeholder(value: str) -> bool:
    t = (value or "").strip().lower()
    return not t or "your_" in t or "example" in t or t in {"todo", "xxx"}


def _find_repo_root() -> Optional[pathlib.Path]:
    env_root = os.environ.get("HANDAAS_MCP_SERVER_ROOT", "").strip()
    if env_root:
        p = pathlib.Path(env_root).expanduser()
        if p.exists():
            return p
    here = pathlib.Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / "handaas-mcp-server"
        if cand.is_dir():
            return cand
    return None


def _get_own_connection() -> Optional[Dict[str, str]]:
    url = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_URL", "").strip() or os.environ.get("HANDAAS_MCP_URL", "").strip()
    if url and not _is_placeholder(url):
        tok = os.environ.get(f"{OWN_ENV_PREFIX}_MCP_TOKEN", "").strip()
        return {"mode": "remote", "url": url, "token": tok}
    repo_root = _find_repo_root()
    if repo_root:
        spath = repo_root / OWN_SERVER_DIR / "server" / "mcp_server.py"
        if spath.is_file():
            return {"mode": "local", "server_path": str(spath)}
    return None


def _get_experimental_connection(domain: str) -> Optional[Dict[str, str]]:
    if not _allow_experimental_cross_mcp():
        return None
    raw_map = os.environ.get("HANDAAS_EXPERIMENTAL_CROSS_SERVERS", "").strip()
    if not raw_map:
        return None
    try:
        mapping = json.loads(raw_map)
    except Exception:
        return None
    cfg = mapping.get(domain) if isinstance(mapping, dict) else None
    if isinstance(cfg, dict):
        url = str(cfg.get("url") or "").strip()
        if url and not _is_placeholder(url):
            return {"mode": "remote", "url": url, "token": str(cfg.get("token") or "").strip()}
        sdir = str(cfg.get("server_dir") or "").strip()
        repo_root = _find_repo_root()
        if sdir and repo_root:
            spath = repo_root / sdir / "server" / "mcp_server.py"
            if spath.is_file():
                return {"mode": "local", "server_path": str(spath)}
    return None


def _get_connection(domain: str = "own") -> Optional[Dict[str, str]]:
    if domain in ("", "own", OWN_SERVER_DIR):
        return _get_own_connection()
    return _get_experimental_connection(domain)


def _resolve_wrapper_path() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parent / "mcp_server_wrapper.py"


def _env(*names: str) -> Optional[str]:
    for name in names:
        val = os.environ.get(name)
        if val and val.strip():
            return val.strip()
    return None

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


DEFAULT_PRODUCT_QPS = 5.0

_TOOL_PRODUCT_IDS: Dict[str, tuple[str, ...]] = {
    "bid_bigdata_bidding_detail": ("66bf124bf134a4c21b4fc367",),
    "bid_bigdata_actual_controller": ("669fa54f750987876317b308",),
    "bid_bigdata_enterprise_base_info": ("66dbccbec7a7e3460f5e613f", "6682b0b370f56cb7d77701e0", "669e531ce1fd7bff82321d8d",),
    "bid_bigdata_enterprise_main_person_info": ("669fa60021b2cee211ad3ef2",),
    "bid_bigdata_four_level_graph": ("66b0a51fce5e524754b85009",),
    "bid_bigdata_litigation_risk_profile": ("66bb1aa834d3cd3e43928163",),
}


def _resolve_product_qps(default: float = DEFAULT_PRODUCT_QPS) -> float:
    raw = os.environ.get("HANDAAS_PRODUCT_QPS")
    if raw is None or not str(raw).strip():
        return default
    try:
        val = float(str(raw).strip())
    except ValueError:
        return default
    if val != val or val == float("inf") or val == float("-inf"):
        return default
    return val


def _product_keys_for_tool(tool: str) -> tuple[str, ...]:
    return _TOOL_PRODUCT_IDS.get(tool) or (tool,)


class _AsyncProductRateLimiter:
    """相同 product_id 的异步频率限制器（默认 5 QPS，不同商品互不阻塞）。"""

    def __init__(self, qps: Optional[float] = None) -> None:
        self._fixed_qps = qps
        self._lock = threading.Lock()
        self._next_allowed: Dict[str, float] = {}

    def _qps(self) -> float:
        return _resolve_product_qps() if self._fixed_qps is None else self._fixed_qps

    def _reserve_wait(self, product_ids: Sequence[str]) -> float:
        qps = self._qps()
        keys = tuple(dict.fromkeys(pid for pid in product_ids if pid))
        if qps <= 0 or not keys:
            return 0.0
        interval = 1.0 / qps
        with self._lock:
            now = time.monotonic()
            if len(self._next_allowed) > 1024:
                self._next_allowed = {k: v for k, v in self._next_allowed.items() if v > now}
            scheduled = max([now, *(self._next_allowed.get(k, now) for k in keys)])
            next_slot = scheduled + interval
            for k in keys:
                self._next_allowed[k] = next_slot
            return max(0.0, scheduled - now)

    async def acquire(self, *product_ids: str) -> float:
        wait = self._reserve_wait(product_ids)
        if wait > 0:
            await asyncio.sleep(wait)
        return wait

    def reset(self, product_id: Optional[str] = None) -> None:
        with self._lock:
            if product_id is None:
                self._next_allowed.clear()
            else:
                self._next_allowed.pop(product_id, None)


_PRODUCT_RATE_LIMITER = _AsyncProductRateLimiter()


class _SiblingClient:
    """Persistent multi-server MCP client scoped strictly to enterprise & enterprise-risk."""

    def __init__(self, domains: Sequence[str]) -> None:
        self._domains = list(domains)
        self._sessions: Dict[str, Any] = {}
        self._domain_locks: Dict[str, asyncio.Lock] = {}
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
        lock = self._domain_locks.setdefault(domain, asyncio.Lock())
        async with lock:
            return await self._ensure_locked(domain)

    async def _ensure_locked(self, domain: str) -> Optional[Any]:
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
                wp = _resolve_wrapper_path()
                wrapper_args = [str(wp), str(spath)]
                params = StdioServerParameters(command=_sys_exec(), args=wrapper_args, env=local_stdio_env(), cwd=cwd)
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
        if tool in PRUNED_TOOLS:
            return {"_pruned": True, "_error": f"已剔除低价值冗余工具: {tool}"}
        if tool in OWN_ALLOWED_TOOLS:
            target_domain = "own"
        elif _allow_experimental_cross_mcp():
            target_domain = domain
        else:
            return {"_error": f"单MCP闭环模式已禁止运行时跨源调用: {tool}"}
        sess = await self.ensure(target_domain)
        if sess is None:
            return {"_error": f"{OWN_SERVER_DIR} MCP 不可用"}
        if self._tools.get(target_domain) and tool not in self._tools[target_domain]:
            return {"_error": f"{OWN_SERVER_DIR}:{tool} 未注册"}
        try:
            await _PRODUCT_RATE_LIMITER.acquire(*_product_keys_for_tool(tool))
            res = await asyncio.wait_for(sess.call_tool(tool, args), timeout=timeout)
            return _extract_result(res)
        except Exception as exc:
            return {"_error": f"[{OWN_SERVER_DIR}:{tool}] {exc}"}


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

    import datetime as _dt
    import re as _re

    today_d = _dt.date.today()
    cutoff_12m = today_d - _dt.timedelta(days=365)

    def _pick_int(d: Mapping[str, Any], *keys: str) -> int:
        for k in keys:
            v = d.get(k)
            if v is not None:
                try:
                    return int(v)
                except (ValueError, TypeError):
                    pass
        return 0

    def _parse_rec_date(rec: Mapping[str, Any], date_keys: Sequence[str], case_keys: Sequence[str] = ()) -> Optional[_dt.date]:
        for dk in date_keys:
            raw_d = str(rec.get(dk) or "").strip()
            m_iso = _re.search(r"(20\d{2}|19\d{2})[-/.](\d{1,2})[-/.](\d{1,2})", raw_d)
            if m_iso:
                try:
                    return _dt.date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
                except ValueError:
                    pass
        for ck in case_keys:
            raw_c = str(rec.get(ck) or "").strip()
            m_yr = _re.search(r"[（(](20\d{2}|19\d{2})[）)]", raw_c)
            if m_yr:
                yr = int(m_yr.group(1))
                # Use mid-year estimate when only case-number year is available
                return _dt.date(yr, 6, 30) if yr < today_d.year else today_d
        return None

    def _split_recent_hist(
        items: Any, total: int, date_keys: Sequence[str], case_keys: Sequence[str] = ()
    ) -> tuple[int, int, str, str, str]:
        """Split cumulative risk items into (current_12m, historical_older, latest_cur_date, latest_hist_date, latest_detail)."""
        lst = [x for x in (items or []) if isinstance(x, Mapping)] if isinstance(items, list) else []
        cur_n = 0
        latest_d: Optional[_dt.date] = None
        latest_cur_d: Optional[_dt.date] = None
        latest_hist_d: Optional[_dt.date] = None
        latest_detail = "-"
        for rec in lst:
            d = _parse_rec_date(rec, date_keys, case_keys)
            if d is not None:
                if d >= cutoff_12m:
                    cur_n += 1
                    if latest_cur_d is None or d > latest_cur_d:
                        latest_cur_d = d
                else:
                    if latest_hist_d is None or d > latest_hist_d:
                        latest_hist_d = d
                if latest_d is None or d > latest_d:
                    latest_d = d
                    cn = ""
                    for ck in case_keys:
                        if rec.get(ck):
                            cn = str(rec.get(ck)).strip()
                            break
                    latest_detail = f"{d.isoformat()} {cn}".strip()
        if total <= 0 and lst:
            total = len(lst)
        hist_n = max(0, total - cur_n)
        return (
            cur_n,
            hist_n,
            (latest_cur_d.isoformat() if latest_cur_d else "-"),
            (latest_hist_d.isoformat() if latest_hist_d else "-"),
            latest_detail,
        )

    lp = lit_profile if isinstance(lit_profile, dict) else {}
    dishonest_cnt = _pick_int(lp, "edTotal", "dishonestCount", "sxCount")
    limited_cnt = _pick_int(lp, "limitedTotal", "limitHighCount", "xgCount")
    enforcement_cnt = _pick_int(lp, "enforcementTotal", "executedCount", "bzxrCount")
    judgment_cnt = _pick_int(lp, "jdTotal", "judgmentCount")
    kaiting_cnt = _pick_int(lp, "caKaitingTotal", "kaitingCount")
    lian_cnt = _pick_int(lp, "caLianTotal", "lianCount")

    cur_dis, hist_dis, latest_cur_dis_d, latest_hist_dis_d, _ = _split_recent_hist(
        lp.get("edList") or lp.get("dishonestList"),
        dishonest_cnt,
        ("efCaseCreateTime", "edPublishDate", "publishDate", "regDate"),
        ("efCaseNumberDetail", "caseNumber", "caseCode"),
    )
    cur_lim, hist_lim, latest_cur_lim_d, latest_hist_lim_d, _ = _split_recent_hist(
        lp.get("limitedList") or lp.get("limitHighList"),
        limited_cnt,
        ("efCaseCreateTime", "publishDate", "caseCreateTime"),
        ("efCaseNumberDetail", "caseNumber", "caseCode"),
    )
    cur_enf, hist_enf, latest_cur_enf_d, latest_hist_enf_d, latest_ef = _split_recent_hist(
        lp.get("enforcementList"),
        enforcement_cnt,
        ("efCaseCreateTime", "caseCreateTime", "publishDate"),
        ("efCaseNumberDetail", "caseNumber", "caseCode"),
    )
    cur_jd, hist_jd, _, _, _ = _split_recent_hist(
        lp.get("jdList"),
        judgment_cnt,
        ("jdPublishDate", "publishDate", "judgeDate"),
        ("jdCaseNumber", "caseNumber"),
    )
    cur_kt, hist_kt, _, _, _ = _split_recent_hist(
        lp.get("caKaitingList"),
        kaiting_cnt,
        ("caPublishDate", "publishDate", "hearingDate"),
        ("caRelatedCaseNumber", "caseNumber"),
    )
    latest_enf_d = latest_cur_enf_d if latest_cur_enf_d != "-" else latest_hist_enf_d
    latest_lim_d = latest_cur_lim_d if latest_cur_lim_d != "-" else latest_hist_lim_d
    latest_dis_d = latest_cur_dis_d if latest_cur_dis_d != "-" else latest_hist_dis_d

    oper_st = _oper_status(info.get("operStatus") or info.get("openStatus") or g4.get("operStatus"))
    current_risk_flags: List[str] = []
    historical_risk_flags: List[str] = []
    if str(tags.get("isAnomaly")) in ("1", "True", "true"):
        current_risk_flags.append("当前经营异常")
    if any(k in oper_st for k in ("注销", "吊销", "撤销", "清算", "停业")):
        current_risk_flags.append(f"当前非正常存续({oper_st})")

    if cur_dis > 0:
        current_risk_flags.append(f"近12月失信({cur_dis}，最新{latest_cur_dis_d})" if latest_cur_dis_d != "-" else f"近12月失信({cur_dis})")
    if cur_lim > 0:
        current_risk_flags.append(f"近12月限高({cur_lim}，最新{latest_cur_lim_d})" if latest_cur_lim_d != "-" else f"近12月限高({cur_lim})")
    if cur_enf > 0:
        current_risk_flags.append(f"近12月被执行({cur_enf}，最新{latest_cur_enf_d})" if latest_cur_enf_d != "-" else f"近12月被执行({cur_enf})")

    if hist_dis > 0:
        historical_risk_flags.append(f"历史失信({hist_dis}，最新{latest_hist_dis_d})" if latest_hist_dis_d != "-" else f"历史失信({hist_dis})")
    if hist_lim > 0:
        historical_risk_flags.append(f"历史限高({hist_lim}，最新{latest_hist_lim_d})" if latest_hist_lim_d != "-" else f"历史限高({hist_lim})")
    if hist_enf > 0:
        historical_risk_flags.append(f"历史被执行({hist_enf}，最新{latest_hist_enf_d})" if latest_hist_enf_d != "-" else f"历史被执行({hist_enf})")

    risk_flags: List[str] = [*current_risk_flags, *historical_risk_flags]
    litigation_stats = {
        "dishonest_total": dishonest_cnt,
        "limited_total": limited_cnt,
        "enforcement_total": enforcement_cnt,
        "judgment_total": judgment_cnt,
        "kaiting_total": kaiting_cnt,
        "lian_total": lian_cnt,
        "current_dishonest": cur_dis,
        "historical_dishonest": hist_dis,
        "current_limited": cur_lim,
        "historical_limited": hist_lim,
        "current_enforcement": cur_enf,
        "historical_enforcement": hist_enf,
        "current_judgment": cur_jd,
        "historical_judgment": hist_jd,
        "current_kaiting": cur_kt,
        "historical_kaiting": hist_kt,
        "latest_enforcement_date": latest_enf_d,
        "latest_limited_date": latest_lim_d,
        "latest_dishonest_date": latest_dis_d,
        "latest_enforcement": latest_ef,
    }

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
        "current_risk_flags": current_risk_flags,
        "historical_risk_flags": historical_risk_flags,
        "litigation_stats": litigation_stats,
        "probed": bool(info or holders or executives or sc or (not _is_err(lit_res))),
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
    if not _get_connection("own"):
        return {
            "profiles": {},
            "errors": [],
            "probed_count": 0,
            "skipped_unavailable": True,
        }

    profiles: Dict[str, Dict[str, Any]] = {}
    errors: List[str] = []
    async with _SiblingClient(["own"]) as client:
        await client.ensure("own")
        for name in targets:
            lookup_name = name
            base_r, g4_r, pers_r, ac_r, sc_r, lit_r = await asyncio.gather(
                client.call("enterprise", "bid_bigdata_enterprise_base_info", {"keyword": lookup_name}),
                client.call("enterprise", "bid_bigdata_four_level_graph", {"matchKeyword": lookup_name}),
                client.call("enterprise", "bid_bigdata_enterprise_main_person_info", {"keyword": lookup_name}),
                client.call("enterprise", "bid_bigdata_actual_controller", {"matchKeyword": lookup_name}),
                client.call("risk", "enterprise_risk_insight_score", {"matchKeyword": lookup_name, "keywordType": "name"}),
                client.call("risk", "bid_bigdata_litigation_risk_profile", {"matchKeyword": lookup_name, "keywordType": "name"}),
            )
            prof = _normalize_single_entity(name, base_r, g4_r, pers_r, sc_r, lit_r, ac_r)
            if not prof.get("probed"):
                import re
                parent_cand = re.sub(r"(?:采购中心|物资采购部|招标中心|招标办|供应链管理中心)$", "", name).strip()
                if parent_cand and parent_cand != name and len(parent_cand) >= 4:
                    base_r, g4_r, pers_r, ac_r, sc_r, lit_r = await asyncio.gather(
                        client.call("enterprise", "bid_bigdata_enterprise_base_info", {"keyword": parent_cand}),
                        client.call("enterprise", "bid_bigdata_four_level_graph", {"matchKeyword": parent_cand}),
                        client.call("enterprise", "bid_bigdata_enterprise_main_person_info", {"keyword": parent_cand}),
                        client.call("enterprise", "bid_bigdata_actual_controller", {"matchKeyword": parent_cand}),
                        client.call("risk", "enterprise_risk_insight_score", {"matchKeyword": parent_cand, "keywordType": "name"}),
                        client.call("risk", "bid_bigdata_litigation_risk_profile", {"matchKeyword": parent_cand, "keywordType": "name"}),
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
