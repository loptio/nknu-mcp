"""The load test of the public service (deploy/lab-perf/loadtest.py; plan docs/se/05-performance-test-plan.md): what a
virtual user sends, how a failed call is named, the stop conditions, the targets, and a whole scenario against a
stand-in service (in-memory MCP tools and a mock /health)."""
from __future__ import annotations

import asyncio
import dataclasses
import importlib.util
import io
import json
import math
import random
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastmcp import Client, FastMCP
from fastmcp.tools import ToolResult
from mcp.types import TextContent

PERF = Path(__file__).resolve().parents[2] / "deploy" / "lab-perf"


def _load(name: str, path: Path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


lt = _load("loadtest", PERF / "loadtest.py")
abl = _load("ablation", PERF / "ablation.py")

BUSY_TEXT = "錯誤 unavailable：現在查詢的人比較多，請稍後再試。這次失敗不代表查無資料。"
ITEM = {"q": "停修怎麼申請", "agent": ["停修 申請 期限", "停修單"], "unit": "教務處"}
UNITS = ["教務處", "學生事務處", "總務處", "數學系"]


def share(values, pred) -> float:
    return sum(1 for v in values if pred(v)) / len(values)


# ---------- what a virtual user sends ----------

def test_a_drawn_search_follows_the_plans_table():
    rng = random.Random(1)
    draws = [lt.draw_search(rng, ITEM, UNITS) for _ in range(20000)]
    assert share(draws, lambda a: a["query"] == ITEM["q"]) == pytest.approx(0.40, abs=0.02)
    assert share(draws, lambda a: a["detail"] == "passage") == pytest.approx(0.60, abs=0.02)
    assert share(draws, lambda a: a["detail"] == "snippet") == pytest.approx(0.25, abs=0.02)
    assert share(draws, lambda a: a["detail"] == "full") == pytest.approx(0.15, abs=0.02)
    assert share(draws, lambda a: a["limit"] == 10) == pytest.approx(0.60, abs=0.02)
    assert share(draws, lambda a: 15 <= a["limit"] <= 20) == pytest.approx(0.35, abs=0.02)
    assert share(draws, lambda a: a["limit"] == 50) == pytest.approx(0.05, abs=0.01)
    assert share(draws, lambda a: "unit" in a) == pytest.approx(0.25, abs=0.02)
    assert share(draws, lambda a: a.get("sort") == "date") == pytest.approx(0.10, abs=0.01)
    with_unit = [a for a in draws if "unit" in a]
    assert share(with_unit, lambda a: a["unit"] != ITEM["unit"]) == pytest.approx(0.20, abs=0.03)
    assert all(a["unit"] in UNITS for a in with_unit)


def test_a_question_without_agent_queries_or_unit_still_draws():
    rng = random.Random(2)
    item = {"q": "宿舍", "agent": [], "unit": ""}
    draws = [lt.draw_search(rng, item, UNITS) for _ in range(2000)]
    assert {a["query"] for a in draws} == {"宿舍"}
    assert all(a["unit"] in UNITS for a in draws if "unit" in a)  # no right unit: a filled one is some other unit


def test_fetches_end_half_the_questions_once_and_a_tenth_twice():
    rng = random.Random(3)
    n = [lt.draw_fetches(rng) for _ in range(20000)]
    assert share(n, lambda k: k == 1) == pytest.approx(0.50, abs=0.02)
    assert share(n, lambda k: k == 2) == pytest.approx(0.10, abs=0.01)
    assert share(n, lambda k: k == 0) == pytest.approx(0.40, abs=0.02)


@pytest.mark.parametrize(("text", "why"), [
    (BUSY_TEXT, "busy"),
    ("錯誤 unavailable：資料庫暫時讀不到", "unavailable"),
    ("錯誤 internal：查詢失敗", "internal"),
    ("錯誤 bad_argument：limit 應為 1～50 的整數", "bad_args"),
    ("something else", "error"),
])
def test_a_failed_tool_result_is_named_as_the_query_log_names_it(text, why):
    assert lt.failure(text) == why


def test_percentiles_are_nearest_rank():
    v = list(range(1, 101))
    assert (lt.pct(v, 50), lt.pct(v, 95), lt.pct(v, 99), lt.pct(v, 100)) == (50, 95, 99, 100)
    assert lt.pct([7], 95) == 7
    assert math.isnan(lt.pct([], 50))
    assert abl.pct([3, 1, 2], 50) == 2


# ---------- stop conditions (§5.3) ----------

NOON = datetime(2026, 12, 6, 12, 0, tzinfo=lt.TAIPEI)


def calls(n: int, bad: int) -> list[dict]:
    return [{"kind": "search", "t": 0, "error": "internal" if k < bad else None} for k in range(n)]


def test_the_test_stops_when_a_fifth_of_the_last_minute_failed():
    assert lt.stop_reason(calls(10, 3), 6000, True, NOON) == "最近 1 分钟错误率超过 20%"
    assert lt.stop_reason(calls(10, 2), 6000, True, NOON) is None  # 20 % is not over 20 %
    assert lt.stop_reason(calls(9, 9), 6000, True, NOON) is None   # too few calls to judge


def test_the_test_stops_on_a_full_card_a_bad_health_or_the_nights_window():
    assert "18 GB" in lt.stop_reason([], 18 * 1024 + 1, True, NOON)
    assert lt.stop_reason([], None, True, NOON) is None  # no sampler: the card is not judged
    assert lt.stop_reason([], 6000, False, NOON) == "/health 不正常"
    assert "每晚更新" in lt.stop_reason([], 6000, True, NOON.replace(hour=0, minute=45))
    assert "每晚更新" in lt.stop_reason([], 6000, True, NOON.replace(hour=3, minute=59))
    assert lt.stop_reason([], 6000, True, NOON.replace(hour=0, minute=44)) is None
    assert lt.stop_reason([], 6000, True, NOON.replace(hour=4, minute=0)) is None


# ---------- targets (§4.1) ----------

def rec(scenario, kind="search", ms=1000, error=None, detail="passage", bytes_=2000, ids=None, probe=False, t=0.0,
        query="q"):
    r = {"t": t, "scenario": scenario, "user": "u0", "kind": kind, "args": {"query": query, "detail": detail},
         "ms": ms, "bytes": bytes_, "error": error}
    if ids is not None:
        r["ids"] = ids
    if probe:
        r["probe"] = True
    return r


def meta(scenario, users=1):
    return {"t": 0, "scenario": scenario, "kind": "meta", "users": users, "library": {"built_at": "x", "docs": 1}}


def test_s0_passes_on_fast_passages_and_fetches_and_fails_on_a_slow_fetch():
    recs = [meta("s0")] + [rec("s0", ms=1500) for _ in range(20)] + [rec("s0", "fetch", ms=300) for _ in range(5)]
    v = {m: ok for m, _, _, ok in lt.verdicts(lt.summarize(recs), None)}
    assert v["search（passage）p95"] and v["fetch p95"] and v["程式錯誤（internal）"] and v["MCP 回应大小"]
    recs.append(rec("s0", "fetch", ms=900))
    v = {m: ok for m, _, _, ok in lt.verdicts(lt.summarize(recs), None)}
    assert not v["fetch p95"]


def test_s2_fails_on_two_percent_busy_and_on_a_probe_that_changed():
    base = lt.summarize([meta("s0")] + [rec("s0", ids=["a", "b"], probe=True, query=f"p{k}") for k in range(3)])
    recs = [meta("s2", 20)] + [rec("s2") for _ in range(96)] + [rec("s2", error="busy") for _ in range(2)]
    recs += [rec("s2", ids=["a", "b"], probe=True, query="p0"), rec("s2", ids=["b", "a"], probe=True, query="p1")]
    v = {m: ok for m, _, _, ok in lt.verdicts(lt.summarize(recs), base)}
    assert not v["忙碌（busy）比例"]
    assert not v["负载下的正确性（固定 50 条和 S0 比前 10 名）"]
    assert lt.same_answers(base["probes"], lt.summarize(recs)["probes"]) == (2, 1, ["p1"])


def test_an_mcp_answer_over_50_kb_fails_the_size_target_and_a_web_page_does_not():
    page = [meta("s1", 5), rec("s1", "web", bytes_=lt.BYTES_MAX * 2)]
    v = {m: ok for m, _, _, ok in lt.verdicts(lt.summarize(page), None)}
    assert v["MCP 回应大小"]  # a page is HTML for a person, never in an AI's context
    recs = [*page, rec("s1", bytes_=lt.BYTES_MAX + 1)]
    v = {m: ok for m, _, _, ok in lt.verdicts(lt.summarize(recs), None)}
    assert not v["MCP 回应大小"]


def test_the_report_names_each_scenarios_window_and_the_services_own_times():
    t = time.time()
    recs = [meta("s1", 5), rec("s1", t=t, ms=2000), rec("s1", t=t + 1, ms=4000), {"kind": "end", "scenario": "s1",
                                                                                   "t": t + 5, "reason": "做完"}]
    log = [{"t": datetime.fromtimestamp(t + 1, lt.TAIPEI).isoformat(), "tool": "search", "ms": 1900},
           {"t": datetime.fromtimestamp(t + 3600, lt.TAIPEI).isoformat(), "tool": "search", "ms": 99999}]
    md = lt.report([recs], log)
    assert "## S1：5 个虚拟使用者" in md and "结束原因：做完" in md
    assert "同一时段 1 次成功搜索" in md  # the hour-later line is someone else's


def test_the_pool_keeps_every_question_its_unit_and_fifty_fixed_probes():
    qs = [{"id": f"B{k:03d}", "question": f"問題{k}", "sources": [{"unit": "教務處" if k % 2 else "數學系"}]}
          for k in range(80)] + [{"id": "D001", "question": "沒有出處", "sources": []}]
    pool = lt.make_pool(qs, {"B001": ["查詢一", "查詢二"]})
    assert len(pool["items"]) == 81 and pool["units"] == ["教務處", "數學系"]
    assert pool["items"][1] == {"q": "問題1", "agent": ["查詢一", "查詢二"], "unit": "教務處"}
    assert pool["items"][-1]["unit"] == ""
    assert len(pool["probes"]) == 50 and pool["probes"] == lt.make_pool(qs, {})["probes"]


# ---------- a whole scenario against a stand-in service ----------

def stand_in(fail: str | None = None) -> FastMCP:
    mcp = FastMCP("stand-in")

    @mcp.tool(name="search")
    def search(query: str, detail: str = "passage", limit: int = 10, unit: str = "", sort: str = "relevance"):
        if fail:
            return ToolResult(content=[TextContent(type="text", text=fail)], is_error=True)
        results = [{"rank": k + 1, "id": f"d{abs(hash(query)) % 97}-{k}"} for k in range(min(limit, 12))]
        return ToolResult(content=[TextContent(type="text", text=json.dumps({"results": results}))])

    @mcp.tool(name="fetch")
    def fetch(id: str, part: str = ""):
        return ToolResult(content=[TextContent(type="text", text=json.dumps({"id": id, "found": True}))])

    return mcp


def http_stand_in() -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok", "built_at": "2026-12-06T02:56:19+08:00", "docs": 3})
        return httpx.Response(200, text="<html>結果</html>")

    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://stand-in")


def make_run(scenario: str, out: io.StringIO, mcp: FastMCP, http: httpx.AsyncClient, n_probes: int = 3):
    pool = [ITEM, {"q": "宿舍申請", "agent": [], "unit": "學生事務處"}]
    return lt.Run(scenario, pool, UNITS, [f"固定{k}" for k in range(n_probes)], out, lambda: Client(mcp), http)


def lines(out: io.StringIO) -> list[dict]:
    return [json.loads(x) for x in out.getvalue().splitlines()]


async def test_s0_sends_the_probes_the_drawn_searches_and_the_fetches_in_order(monkeypatch):
    monkeypatch.setattr(lt.shutil, "which", lambda _: None)  # no card here
    out = io.StringIO()
    async with http_stand_in() as http:
        run = make_run("s0", out, stand_in(), http)
        await lt.scenario(run, 1206, 1, 0, s0_counts=(5, 2), health_every=0.05, watch_every=0.05)
    got = lines(out)
    kinds = [r["kind"] for r in got if r["kind"] in ("list", "search", "fetch")]
    assert kinds == ["list"] + ["search"] * 8 + ["fetch"] * 2
    searches = [r for r in got if r["kind"] == "search"]
    assert [r["args"]["query"] for r in searches[:3]] == ["固定0", "固定1", "固定2"]
    assert all(r["probe"] for r in searches[:3]) and not any(r.get("probe") for r in searches[3:])
    assert all(r["error"] is None and len(r["ids"]) == 10 for r in searches[:3])
    assert all(r["error"] is None for r in got if r["kind"] in lt.CALLS)
    assert run.reason == "做完" and any(r["kind"] == "health" for r in got)


async def test_a_timed_scenario_starts_no_call_after_its_deadline(monkeypatch):
    monkeypatch.setattr(lt.shutil, "which", lambda _: None)
    out = io.StringIO()
    async with http_stand_in() as http:
        run = make_run("s1", out, stand_in(), http)
        start = time.time()
        await lt.scenario(run, 7, 3, 1.5 / 60, ramp=0.2, health_every=0.05, watch_every=0.05)
    got = lines(out)
    user_calls = [r for r in got if r["kind"] in lt.CALLS and r["user"].startswith("u")]
    assert user_calls, "the users searched"
    assert all(r["t"] <= start + 1.5 + 0.2 for r in got if r["kind"] in lt.CALLS)
    assert {r["user"] for r in user_calls} <= {"u0", "u1", "u2"}
    assert any(r.get("probe") for r in got) and run.reason == "做完"


async def test_busy_answers_are_counted_as_busy_not_as_failures_of_the_program(monkeypatch):
    monkeypatch.setattr(lt.shutil, "which", lambda _: None)
    out = io.StringIO()
    async with http_stand_in() as http:
        run = make_run("s0", out, stand_in(fail=BUSY_TEXT), http, n_probes=1)
        await lt.scenario(run, 1, 1, 0, s0_counts=(3, 0), health_every=0.05, watch_every=10)
    s = lt.summarize(lines(out))
    assert s["errors"] == {"busy": 4} and s["busy_share"] == 1.0


async def test_the_watchdog_stops_a_run_whose_calls_keep_failing(monkeypatch):
    monkeypatch.setattr(lt.shutil, "which", lambda _: None)
    out = io.StringIO()

    async with http_stand_in() as http:
        run = make_run("s0", out, stand_in(fail="錯誤 internal：查詢失敗"), http, n_probes=0)
        real = lt.search

        async def slow(*a, **k):  # give the watchdog time to look between calls
            await asyncio.sleep(0.01)
            return await real(*a, **k)

        monkeypatch.setattr(lt, "search", slow)
        await lt.scenario(run, 1, 1, 0, s0_counts=(10000, 0), health_every=0.05, watch_every=0.02)
    assert run.reason == "最近 1 分钟错误率超过 20%"
    assert sum(1 for r in lines(out) if r["kind"] == "search") < 10000


# ---------- the ablation's own pieces ----------

def test_the_ablation_sends_each_query_of_the_answered_questions_once():
    qs = [{"id": "B1", "question": "甲", "verdict": "有答案"}, {"id": "B2", "question": "乙", "verdict": "库里没有"},
          {"id": "B3", "question": "甲", "verdict": "有答案"}]
    assert abl.distinct_queries(qs, {"B1": ["甲 一", "甲"], "B2": ["乙 一"], "B3": ["丙"]}) == ["甲", "甲 一", "丙"]


def test_the_ablations_library_words_match_measure_py(tmp_path):
    import sqlite3

    db = tmp_path / "aca.db"
    con = sqlite3.connect(db)
    con.executescript("create table meta(key, value); create table docs(doc_id);"
                      "insert into meta values ('built_at', '2026-12-06T02:56:19+08:00');"
                      "insert into docs values ('a'), ('b');")
    con.commit()
    con.close()
    assert abl.library(db) == "aca.db 2026-12-06T02:56:19+08:00（2 份文件）"


def test_the_sign_test_and_the_question_by_question_counts():
    assert abl.sign_p(0, 0) == 1.0
    assert abl.sign_p(5, 0) == pytest.approx(2 / 32)
    assert abl.sign_p(3, 3) == 1.0  # an even split is no evidence either way
    assert abl.sign_p(18, 6) == pytest.approx(abl.sign_p(6, 18)) == pytest.approx(0.0227, abs=1e-4)
    base = [{"id": "B1", "q": 1}, {"id": "B2", "q": 12}, {"id": "B3", "q": None}, {"id": "B4", "q": 3}]
    other = [{"id": "B1", "q": 30}, {"id": "B2", "q": 2}, {"id": "B3", "q": None}]  # B4 not measured there
    assert abl.paired(base, other, "q", 10) == (1, 1)
    assert abl.paired(base, other, "q", 1) == (1, 0)


def test_ablation_no_keyword_drops_only_the_matched_documents():
    @dataclasses.dataclass
    class Pool:
        tokens: list
        docs: dict
        ordered: list

    calls = []

    def keyword_pool(conn, query, **kwargs):
        calls.append((conn, query, kwargs))
        return Pool(tokens=["宿舍"], docs={"d1": object()}, ordered=["d1"])

    pool = abl.no_keyword(keyword_pool)("conn", "宿舍", today="t")
    assert pool.tokens == ["宿舍"] and pool.docs == {} and pool.ordered == []
    assert calls == [("conn", "宿舍", {"today": "t"})]
    assert set(abl.SETTINGS) == set(abl.LABELS)
    assert abl.SETTINGS["vec"] == (True, False, False) and abl.SETTINGS["full"] == (True, True, True)
