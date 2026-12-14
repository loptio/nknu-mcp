"""Load test of the public service: scenarios S0, S1 and S2 of docs/se/05-performance-test-plan.md (§3.2 the virtual
user, §3.3 the scenarios, §4.1 the measures, §5.3 the stop conditions). The plan names Locust; this is the same
virtual user in plain asyncio with the MCP client the project already has (fastmcp), so nothing new is installed.

Runs on the lab PC in a container that joins the public service's network (docker run --network
container:nknu-public-public-1): it calls 127.0.0.1:8770 as the machine itself does, with no network between (§5.1).
Every call is one JSON line in --out: when it started, its kind (search, fetch, web, health, list), its arguments, how
long it took, how many bytes came back, how it failed if it did, and a search's first ten ids. A sampler adds the
card's memory and load every second (nvidia-smi) when the container can run it.

  pool    (Mac)   the question set's questions, agent queries and units, and 50 fixed probe queries
  run     (lab)   one scenario: s0 (one user, no waiting), s1 (5 users), s2 (20 users)
  report  (Mac)   one Markdown report from the scenarios' JSON lines, against the plan's targets

Every load-test call also lands in the service's own query log (queries.jsonl); the report gives the time windows,
so those lines can be told from students'."""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import shutil
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

URL = "http://127.0.0.1:8770"
TAIPEI = timezone(timedelta(hours=8))
MSG_BUSY = "現在查詢的人比較多"  # the start of nknu.retrieval.public.MSG_BUSY: a search that waited too long for a slot
CALLS = ("search", "fetch", "web")  # what a student's AI sends; health and list are the background
SCENARIOS = {  # name: (users, minutes); s0 runs a fixed list instead of a clock
    "s0": (1, 0),
    "s1": (5, 30),
    "s2": (20, 30),
}
TARGETS = {  # §4.1: search p95 in seconds per scenario (s0: passage only), fetch p95 (s0)
    "s0": 2.0, "s1": 3.0, "s2": 8.0,
}
FETCH_P95_S0 = 0.5
BUSY_MAX = {"s1": 0.0, "s2": 0.01}  # share of searches that may come back busy
BYTES_MAX = 50 * 1024
STOP_ERROR_SHARE, STOP_GPU_MB = 0.20, 18 * 1024  # §5.3
QUIET = ((0, 45), (4, 0))  # §5.3: nothing runs from 00:45 to 04:00, the nightly update's window


# ---------- what a virtual user sends (§3.2) ----------

def draw_search(rng: random.Random, item: dict, units: list[str]) -> dict:
    """One search's arguments, drawn as §3.2's table says: query (the question 40 %, an agent query 60 %), detail
    (passage 60 %, snippet 25 %, full 15 %), limit (10: 60 %, 15-20: 35 %, 50: 5 %), unit (25 % filled, a fifth of
    those wrong on purpose), sort (relevance 90 %, date 10 %)."""
    agent = item.get("agent") or []
    query = rng.choice(agent) if agent and rng.random() < 0.6 else item["q"]
    r = rng.random()
    detail = "passage" if r < 0.60 else "snippet" if r < 0.85 else "full"
    r = rng.random()
    limit = 10 if r < 0.60 else rng.randint(15, 20) if r < 0.95 else 50
    args: dict[str, Any] = {"query": query, "detail": detail, "limit": limit}
    if rng.random() < 0.25:
        right = item.get("unit") or ""
        others = [u for u in units if u != right]
        args["unit"] = right if right and rng.random() >= 0.2 else rng.choice(others)
    if rng.random() < 0.10:
        args["sort"] = "date"
    return args


def draw_fetches(rng: random.Random) -> int:
    """How many fetches end a question: 1 for half of them, 2 for a tenth, none for the rest."""
    r = rng.random()
    return 2 if r < 0.10 else 1 if r < 0.60 else 0


def failure(text: str) -> str | None:
    """Why a tool result is an error, as the service's query log names it (nknu.retrieval.server._error writes
    「錯誤 <code>：<message>」; a busy search is code unavailable with MSG_BUSY)."""
    if MSG_BUSY in text:
        return "busy"
    for code, name in (("bad_argument", "bad_args"), ("unavailable", "unavailable"), ("internal", "internal")):
        if text.startswith(f"錯誤 {code}"):
            return name
    return "error"


def pct(values: list[float], p: float) -> float:
    """Nearest-rank percentile: the smallest value with at least p % of the values at or below it."""
    s = sorted(values)
    return s[max(0, min(len(s) - 1, math.ceil(len(s) * p / 100) - 1))] if s else float("nan")


def in_quiet_hours(now: datetime) -> bool:
    (h0, m0), (h1, m1) = QUIET
    return (h0, m0) <= (now.hour, now.minute) < (h1, m1)


def stop_reason(recent: list[dict], gpu_mb: float | None, health_ok: bool, now: datetime) -> str | None:
    """§5.3: why the test must stop now, or None. recent: the calls that started in the last minute."""
    calls = [r for r in recent if r["kind"] in CALLS]
    if len(calls) >= 10 and sum(1 for r in calls if r.get("error")) / len(calls) > STOP_ERROR_SHARE:
        return "最近 1 分钟错误率超过 20%"
    if gpu_mb is not None and gpu_mb > STOP_GPU_MB:
        return f"显卡记忆体 {gpu_mb / 1024:.1f} GB，超过 18 GB"
    if not health_ok:
        return "/health 不正常"
    if in_quiet_hours(now):
        return "到了每晚更新的时间（00:45～04:00）"
    return None


# ---------- one scenario ----------

@dataclass
class Run:
    """One scenario's shared state: where calls go, where lines are written, and the stop flag."""
    scenario: str
    pool: list[dict]
    units: list[str]
    probes: list[str]
    out: Any                      # a text file open for writing
    mcp_client: Callable[[], Any]  # a fresh fastmcp Client (an async context manager)
    http: Any                     # an httpx.AsyncClient on the service's address
    deadline: float = 0.0         # time.monotonic() after which no new question starts
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    reason: str = ""
    recent: list[dict] = field(default_factory=list)
    gpu_mb: float | None = None
    health_ok: bool = True
    clock: Callable[[], float] = time.monotonic

    def write(self, rec: dict) -> None:
        self.out.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.out.flush()
        if rec.get("kind") in CALLS:
            self.recent.append(rec)

    def over(self) -> bool:
        return self.stop.is_set() or bool(self.deadline and self.clock() >= self.deadline)

    async def pause(self, seconds: float) -> None:
        """Wait, but wake at once when the test is stopped or its time is up."""
        if self.deadline:
            seconds = min(seconds, max(0.0, self.deadline - self.clock()))
        try:
            await asyncio.wait_for(self.stop.wait(), timeout=seconds)
        except TimeoutError:
            pass

    def halt(self, reason: str) -> None:
        if not self.stop.is_set():
            self.reason = reason
            self.stop.set()


async def timed(run: Run, user: str, kind: str, args: dict, call: Callable[[], Awaitable[tuple[str, str | None]]],
                probe: bool = False) -> dict:
    """Make one call and write its line. call returns (the answer's text, why it failed or None)."""
    t, m0 = time.time(), time.monotonic()
    try:
        text, err = await call()
    except Exception as exc:  # noqa: BLE001 - any failure of the transport or a timeout is a call with no answer
        text, err = "", f"transport: {type(exc).__name__}"
    rec = {"t": round(t, 3), "scenario": run.scenario, "user": user, "kind": kind, "args": args,
           "ms": round((time.monotonic() - m0) * 1000), "bytes": len(text.encode("utf-8")), "error": err}
    if probe:
        rec["probe"] = True
    if kind == "search" and not err:
        try:
            rec["ids"] = [x["id"] for x in json.loads(text).get("results") or []][:10]
        except (ValueError, AttributeError):
            rec["error"] = "unreadable"
    run.write(rec)
    return rec


async def tool(client, name: str, args: dict) -> tuple[str, str | None]:
    res = await client.call_tool(name, args, raise_on_error=False, timeout=120)
    text = res.content[0].text if res.content else ""
    return text, (failure(text) if res.is_error else None)


async def web(http, path: str, params: dict) -> tuple[str, str | None]:
    r = await http.get(path, params=params, timeout=120)
    text = r.text
    if r.status_code == 200:
        return text, None
    return text, "busy" if MSG_BUSY in text else f"http {r.status_code}"


async def search(run: Run, client, user: str, args: dict, rng: random.Random | None = None,
                 probe: bool = False) -> dict:
    """A search through MCP; 5 % of a virtual user's go to the web page /search instead (§3.2's background)."""
    if rng is not None and rng.random() < 0.05:
        params = {"q": args["query"], **{k: v for k, v in args.items() if k != "query"}}
        return await timed(run, user, "web", args, lambda: web(run.http, "/search", params))
    return await timed(run, user, "search", args, lambda: tool(client, "search", args), probe=probe)


async def virtual_user(run: Run, k: int, seed: int, ramp: float) -> None:
    """§3.2: one AI helping students: a question, 2-4 rounds of 1-2 searches with 10-60 s between rounds, then 0-2
    fetches, then 30-120 s before the next question."""
    rng, user = random.Random(seed * 1000 + k), f"u{k}"
    await run.pause(rng.uniform(0, ramp))  # users do not all start in the same second
    if run.over():
        return
    async with run.mcp_client() as client:
        await timed(run, user, "list", {}, lambda: _list(client))
        while not run.over():
            item, ids = rng.choice(run.pool), []
            for rnd in range(rng.randint(2, 4)):
                if rnd:
                    await run.pause(rng.uniform(10, 60))
                if run.over():  # the time is up: no call starts after the deadline, so the window is clean
                    return
                for _ in range(rng.randint(1, 2)):
                    rec = await search(run, client, user, draw_search(rng, item, run.units), rng)
                    ids = rec.get("ids") or ids
            for _ in range(draw_fetches(rng)):
                if ids and not run.over():
                    doc = rng.choice(ids[:5])
                    await timed(run, user, "fetch", {"id": doc}, lambda d=doc: tool(client, "fetch", {"id": d}))
            await run.pause(rng.uniform(30, 120))


async def _list(client) -> tuple[str, str | None]:
    tools = await client.list_tools()
    return json.dumps([t.name for t in tools]), None


async def prober(run: Run, every: float) -> None:
    """The 50 fixed probe queries, spread over the scenario: compared with s0's answers to see whether load changes
    what a search returns (§4.1 負載下的正確性)."""
    async with run.mcp_client() as client:
        for q in run.probes:
            if run.over():
                return
            await search(run, client, "probe", {"query": q, "detail": "snippet", "limit": 10}, probe=True)
            await run.pause(every)


async def baseline(run: Run, rng: random.Random, searches: int = 250, fetches: int = 30) -> None:
    """S0: one user, no waiting: the probes, then `searches` drawn searches, then `fetches` fetches of ids seen."""
    async with run.mcp_client() as client:
        await timed(run, "u0", "list", {}, lambda: _list(client))
        seen: list[str] = []
        for q in run.probes:
            if run.stop.is_set():
                return
            rec = await search(run, client, "u0", {"query": q, "detail": "snippet", "limit": 10}, probe=True)
            seen += rec.get("ids", [])[:3]
        for _ in range(searches):
            if run.stop.is_set():
                return
            rec = await search(run, client, "u0", draw_search(rng, rng.choice(run.pool), run.units))
            seen += rec.get("ids", [])[:3]
        for doc in rng.sample(seen, min(fetches, len(seen))):
            if run.stop.is_set():
                return
            await timed(run, "u0", "fetch", {"id": doc}, lambda d=doc: tool(client, "fetch", {"id": d}))


async def health(run: Run, every: float) -> None:
    """/health once a minute (the plan's background asks every 5 minutes; once a minute also serves §5.3)."""
    while not run.stop.is_set():
        got: dict[str, str] = {}

        async def call(got: dict[str, str] = got) -> tuple[str, str | None]:
            got["text"], err = await web(run.http, "/health", {})
            return got["text"], err

        rec = await timed(run, "bg", "health", {}, call)
        try:
            run.health_ok = not rec["error"] and json.loads(got.get("text", "")).get("status") == "ok"
        except ValueError:
            run.health_ok = False
        await _sleep(run, every)


async def _sleep(run: Run, seconds: float) -> None:
    """Background tasks wait their full period (pause() would cut it at the deadline and spin)."""
    try:
        await asyncio.wait_for(run.stop.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def gpu_sampler(run: Run) -> None:
    """The card's memory and load every second, while nvidia-smi can be run here."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        print("这里没有 nvidia-smi，不记显卡", flush=True)
        return
    proc = await asyncio.create_subprocess_exec(
        exe, "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits", "-l", "1",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    try:
        while not run.stop.is_set():
            line = await proc.stdout.readline()
            if not line:
                return
            try:
                mem, util = (float(x) for x in line.decode().split(","))
            except ValueError:
                continue
            run.gpu_mb = mem
            run.write({"t": round(time.time(), 3), "scenario": run.scenario, "kind": "gpu", "mem_mb": mem,
                       "util": util})
    finally:
        proc.terminate()


async def watchdog(run: Run, every: float = 5.0, now: Callable[[], datetime] = lambda: datetime.now(TAIPEI)) -> None:
    while not run.stop.is_set():
        cutoff = time.time() - 60
        run.recent = [r for r in run.recent if r["t"] >= cutoff]
        if reason := stop_reason(run.recent, run.gpu_mb, run.health_ok, now()):
            run.halt(reason)
            print("停下：", reason, flush=True)
            return
        await _sleep(run, every)


async def scenario(run: Run, seed: int, users: int, minutes: float, *, ramp: float = 60.0,
                   health_every: float = 60.0, watch_every: float = 5.0,
                   s0_counts: tuple[int, int] = (250, 30)) -> None:
    """Run one scenario to its end (or a stop condition) with the health check, the GPU sampler and the watchdog."""
    background = [asyncio.create_task(t)
                  for t in (health(run, health_every), gpu_sampler(run), watchdog(run, watch_every))]
    try:
        if run.scenario == "s0":
            await baseline(run, random.Random(seed), *s0_counts)
        else:
            run.deadline = run.clock() + minutes * 60
            every = minutes * 60 / max(1, len(run.probes))
            await asyncio.gather(prober(run, every), *(virtual_user(run, k, seed, ramp) for k in range(users)))
        run.halt(run.reason or "做完")
    finally:
        run.stop.set()
        for t in background:
            t.cancel()
        await asyncio.gather(*background, return_exceptions=True)


def run_main(a: argparse.Namespace) -> None:
    import httpx
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    pool = json.loads(a.pool.read_text(encoding="utf-8"))
    users, minutes = SCENARIOS[a.scenario]
    users, minutes = a.users or users, a.minutes if a.minutes is not None else minutes

    def client():
        return Client(StreamableHttpTransport(a.url + "/mcp"), timeout=120)

    async def go() -> Run:
        async with httpx.AsyncClient(base_url=a.url) as http:
            meta = (await http.get("/health", timeout=30)).json()
            with a.out.open("a", encoding="utf-8") as out:
                run = Run(a.scenario, pool["items"], pool["units"], pool["probes"], out, client, http)
                run.write({"t": round(time.time(), 3), "scenario": a.scenario, "kind": "meta", "users": users,
                           "minutes": minutes, "seed": a.seed, "url": a.url, "library": meta})
                plan = "依序 300 次搜索、30 次 fetch" if a.scenario == "s0" else f"{minutes:g} 分钟"
                print(f"{a.scenario}：{users} 个虚拟使用者，{plan}；库 {meta.get('built_at')}", flush=True)
                await scenario(run, a.seed, users, minutes)
                run.write({"t": round(time.time(), 3), "scenario": a.scenario, "kind": "end", "reason": run.reason})
                return run

    run = asyncio.run(go())
    recs = [json.loads(x) for x in a.out.read_text(encoding="utf-8").splitlines()]
    s = [r["ms"] for r in recs if r.get("scenario") == a.scenario and r["kind"] == "search" and not r.get("error")]
    errs = sum(1 for r in recs if r.get("scenario") == a.scenario and r["kind"] in CALLS and r.get("error"))
    print(f"结束（{run.reason}）：搜索 {len(s)} 次成功，中位 {pct(s, 50) / 1000:.2f} 秒，95% {pct(s, 95) / 1000:.2f} 秒；"
          f"出错 {errs} 次", flush=True)
    if run.reason != "做完":
        sys.exit(3)  # a stop condition ended it: the next scenario must not start


# ---------- the pool (Mac) ----------

def make_pool(questions: list[dict], agent: dict[str, list[str]], seed: int = 1206, n_probes: int = 50) -> dict:
    """Every question with its agent queries and its standard source's unit; the units seen; 50 probe questions."""
    items = [{"q": q["question"], "agent": agent.get(q["id"], []),
              "unit": (q.get("sources") or [{}])[0].get("unit", "")} for q in questions]
    units = sorted({i["unit"] for i in items if i["unit"]})
    probes = [i["q"] for i in random.Random(seed).sample(items, min(n_probes, len(items)))]
    return {"items": items, "units": units, "probes": probes}


# ---------- the report (Mac) ----------

def _s(ms: float) -> str:
    """Milliseconds as seconds: two decimals, three under 0.1 s."""
    return "—" if math.isnan(ms) else f"{ms / 1000:.3f}" if ms < 100 else f"{ms / 1000:.2f}"


def _when(t: float) -> str:
    return datetime.fromtimestamp(t, TAIPEI).strftime("%m-%d %H:%M:%S")


def summarize(recs: list[dict]) -> dict:
    """One scenario's numbers (§4.1, §4.2)."""
    meta = next((r for r in recs if r["kind"] == "meta"), {})
    end = next((r for r in recs if r["kind"] == "end"), {})
    calls = [r for r in recs if r["kind"] in CALLS]
    t0, t1 = (min(r["t"] for r in calls), max(r["t"] + r["ms"] / 1000 for r in calls)) if calls else (0, 0)
    minutes = max((t1 - t0) / 60, 1e-9)

    def lat(rows: list[dict]) -> dict:
        ms = [r["ms"] for r in rows if not r.get("error")]
        return {"n": len(rows), "ok": len(ms), "p50": pct(ms, 50), "p95": pct(ms, 95), "p99": pct(ms, 99),
                "max": max(ms) if ms else float("nan")}

    searches = [r for r in calls if r["kind"] in ("search", "web")]
    mcp = [r for r in calls if r["kind"] == "search"]
    errors: dict[str, int] = {}
    for r in calls:
        if r.get("error"):
            key = r["error"].split(":")[0]
            errors[key] = errors.get(key, 0) + 1
    gpu = [r for r in recs if r["kind"] == "gpu"]
    by_detail = {d: lat([r for r in mcp if r["args"].get("detail") == d]) for d in ("snippet", "passage", "full")}
    size = {d: [r["bytes"] for r in mcp if r["args"].get("detail") == d and not r.get("error")]
            for d in ("snippet", "passage", "full")}
    return {
        "scenario": meta.get("scenario") or (recs[0]["scenario"] if recs else "?"), "users": meta.get("users"),
        "library": meta.get("library", {}), "start": t0, "end": t1, "minutes": minutes,
        "reason": end.get("reason", "（没有结束纪录）"),
        "search": lat(searches), "mcp_search": lat(mcp), "by_detail": by_detail,
        "unit": lat([r for r in mcp if r["args"].get("unit")]), "no_unit": lat([r for r in mcp if not r["args"].get("unit")]),
        "fetch": lat([r for r in calls if r["kind"] == "fetch"]), "web": lat([r for r in calls if r["kind"] == "web"]),
        "per_minute": sum(1 for r in searches if not r.get("error")) / minutes,
        "calls": len(calls), "errors": errors,
        "busy_share": sum(1 for r in searches if r.get("error") == "busy") / len(searches) if searches else 0.0,
        "bytes_mean": {d: (sum(v) / len(v) if v else float("nan")) for d, v in size.items()},
        # the 50 KB bound is for what lands in an AI's context (MCP answers); a web page is reported on its own
        "bytes_max": max((r["bytes"] for r in calls if r["kind"] != "web" and not r.get("error")), default=0),
        "over_50k": sum(1 for r in calls if r["kind"] != "web" and r["bytes"] > BYTES_MAX and not r.get("error")),
        "web_bytes_max": max((r["bytes"] for r in calls if r["kind"] == "web" and not r.get("error")), default=0),
        "gpu_max_mb": max((r["mem_mb"] for r in gpu), default=float("nan")),
        "gpu_util_mean": sum(r["util"] for r in gpu) / len(gpu) if gpu else float("nan"),
        "gpu_util_p95": pct([r["util"] for r in gpu], 95),
        "probes": {r["args"]["query"]: r.get("ids") for r in mcp if r.get("probe") and not r.get("error")},
    }


def same_answers(base: dict[str, list[str]], other: dict[str, list[str]]) -> tuple[int, int, list[str]]:
    """How many probes both runs answered, how many of those came back with the same first ten, and the differing."""
    both = [q for q in other if q in base]
    differ = [q for q in both if base[q] != other[q]]
    return len(both), len(both) - len(differ), differ


def verdicts(s: dict, base: dict | None) -> list[tuple[str, str, str, bool]]:
    """(measure, target, measured, passed) for §4.1's targets that apply to this scenario."""
    name, out = s["scenario"], []
    if name == "s0":
        p95 = s["by_detail"]["passage"]["p95"]
        out.append(("search（passage）p95", "≤ 2 秒", f"{_s(p95)} 秒", p95 <= 2000))
        p95 = s["fetch"]["p95"]
        out.append(("fetch p95", "≤ 0.5 秒", f"{_s(p95)} 秒", p95 <= FETCH_P95_S0 * 1000))
    elif name in TARGETS:
        p95 = s["search"]["p95"]
        out.append(("search p95", f"≤ {TARGETS[name]:g} 秒", f"{_s(p95)} 秒", p95 <= TARGETS[name] * 1000))
    internal = s["errors"].get("internal", 0)
    out.append(("程式錯誤（internal）", "0", str(internal), internal == 0))
    if name in BUSY_MAX:
        out.append(("忙碌（busy）比例", f"≤ {BUSY_MAX[name]:.0%}", f"{s['busy_share']:.1%}",
                    s["busy_share"] <= BUSY_MAX[name]))
    out.append(("MCP 回应大小", "一律 ≤ 50 KB", f"最大 {s['bytes_max'] / 1024:.1f} KB，超过的 {s['over_50k']} 次",
                s["over_50k"] == 0))
    if base is not None and name != "s0":
        n, same, _ = same_answers(base["probes"], s["probes"])
        out.append(("负载下的正确性（固定 50 条和 S0 比前 10 名）", "完全一样", f"{same}/{n} 条一样", n > 0 and same == n))
    return out


def server_side(log: list[dict], start: float, end: float) -> dict:
    """The service's own query log (ms from arrival to answer, the wait for a slot included) for this window."""
    t0, t1 = datetime.fromtimestamp(start - 1, TAIPEI), datetime.fromtimestamp(end + 1, TAIPEI)
    rows = [r for r in log if r.get("tool") == "search" and not r.get("error")
            and t0 <= datetime.fromisoformat(r["t"]) <= t1]
    ms = [r["ms"] for r in rows]
    return {"n": len(rows), "p50": pct(ms, 50), "p95": pct(ms, 95), "p99": pct(ms, 99)}


def report(runs: list[list[dict]], log: list[dict] | None = None) -> str:
    sums = [summarize(r) for r in runs]
    base = next((s for s in sums if s["scenario"] == "s0"), None)
    md = []
    for s in sums:
        lib = s["library"]
        md += [f"## {s['scenario'].upper()}：{s['users']} 个虚拟使用者，{s['minutes']:.1f} 分钟", "",
               f"- 时间：{_when(s['start'])} ～ {_when(s['end'])}（台北）；结束原因：{s['reason']}",
               f"- 正式库：{lib.get('built_at', '?')}，{lib.get('docs', '?')} 份文件",
               f"- 请求 {s['calls']} 个；每分钟成功的搜索 {s['per_minute']:.1f} 次；出错："
               + ("、".join(f"{k} {v}" for k, v in sorted(s['errors'].items())) or "没有"), "",
               "| 达标项 | 目标 | 实测 | 过 |", "|---|---|---|---|"]
        md += [f"| {m} | {t} | {v} | {'✅' if ok else '❌'} |" for m, t, v, ok in verdicts(s, base)]
        md += ["", "| 请求 | 次数 | 成功 | 中位 | 95% | 99% | 最慢 |", "|---|---|---|---|---|---|---|"]
        rows = [("search 全部（MCP＋网页）", s["search"]), ("　MCP search", s["mcp_search"])]
        rows += [(f"　　detail={d}", s["by_detail"][d]) for d in ("snippet", "passage", "full")]
        rows += [("　　填了 unit", s["unit"]), ("　　没填 unit", s["no_unit"]), ("网页 /search", s["web"]),
                 ("fetch", s["fetch"])]
        md += [f"| {name} | {x['n']} | {x['ok']} | {_s(x['p50'])} | {_s(x['p95'])} | {_s(x['p99'])} | {_s(x['max'])} |"
               for name, x in rows if x["n"]]
        md += ["", "时间单位：秒，从送出到收到完整回应（负载产生器在实验室本机量，没有网络）。", "",
               (f"- 网页 /search 最大 {s['web_bytes_max'] / 1024:.1f} KB（HTML，不进 AI 的上下文，不算 50 KB 的限制）"
                if s["web_bytes_max"] else "- 这个情境没有网页请求"),
               "- MCP 回应大小平均：" + "、".join(f"{d} {s['bytes_mean'][d] / 1024:.1f} KB"
                                       for d in ("snippet", "passage", "full") if not math.isnan(s['bytes_mean'][d])),
               "- 显卡：没记到（容器里没有 nvidia-smi）" if math.isnan(s["gpu_max_mb"]) else
               f"- 显卡：记忆体最高 {s['gpu_max_mb'] / 1024:.1f} GB；使用率平均 {s['gpu_util_mean']:.0f}%、"
               f"95% {s['gpu_util_p95']:.0f}%"]
        if log is not None:
            sv = server_side(log, s["start"], s["end"])
            md.append(f"- 服务自己的查询纪录（同一时段 {sv['n']} 次成功搜索，含排队）：中位 {_s(sv['p50'])}、95% {_s(sv['p95'])}、"
                      f"99% {_s(sv['p99'])} 秒")
        if base is not None and s is not base:
            _n, _same, differ = same_answers(base["probes"], s["probes"])
            if differ:
                md.append(f"- 前 10 名和 S0 不一样的固定查询（{len(differ)} 条）：" + "；".join(q[:30] for q in differ[:10]))
        md.append("")
    return "\n".join(md)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pool", help="从题库做出查询池（在 Mac 上跑）")
    p.add_argument("--set", type=Path, required=True, help="research/eval_2026-11-18")
    p.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("run", help="跑一个情境（在实验室容器里跑）")
    r.add_argument("--scenario", choices=sorted(SCENARIOS), required=True)
    r.add_argument("--pool", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True, help="每个请求一行 JSON（接着写）")
    r.add_argument("--url", default=URL)
    r.add_argument("--seed", type=int, default=1206)
    r.add_argument("--users", type=int, default=0, help="改虚拟使用者人数（默认照情境）")
    r.add_argument("--minutes", type=float, default=None, help="改时长（默认照情境）")
    g = sub.add_parser("report", help="把几个情境的纪录写成一份报告（Markdown）")
    g.add_argument("files", type=Path, nargs="+")
    g.add_argument("--server-log", type=Path, default=None, help="服务的 queries.jsonl，对照服务自己量的时间")
    a = ap.parse_args(argv)
    if a.cmd == "pool":
        data = json.loads((a.set / "questions.json").read_text(encoding="utf-8"))
        agent = json.loads((a.set / "agent_queries.json").read_text(encoding="utf-8"))
        pool = make_pool(data["questions"], agent)
        a.out.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
        print(f"查询池：{len(pool['items'])} 题、{len(pool['units'])} 个单位、{len(pool['probes'])} 条固定查询 → {a.out}")
    elif a.cmd == "run":
        run_main(a)
    else:
        runs = [[json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] for f in a.files]
        log = None
        if a.server_log:
            log = [json.loads(x) for x in a.server_log.read_text(encoding="utf-8").splitlines() if x.strip()]
        sys.stdout.write(report(runs, log))


if __name__ == "__main__":
    main()
