"""Which of the three ranking stages earns its place: keyword alone, vectors alone, keyword + vectors, keyword + rerank,
vectors + rerank, all three,
on the new question set (research/eval_2026-11-18, 278 questions). The last ablation was 11-11 on the old 33
questions (research/pipeline_2026-11-02/from_lab_pc_1111/diagnosis_1111.md); the search has changed a lot since.

Three steps:
  queries  (on the Mac)  the distinct queries measure.py sends: each answered question as written and its agent queries.
  run      (on the lab PC, in a container like the public service's: same image, same code, same shared model
           service)  every query through the MCP `search` tool, built by server.create_mcp with one HybridConfig per
           setting, limit 50, snippet. Writes one cache per setting in measure.py's own format
           ({"library", "depth", "queries": {query: [hits]}}), so measure.py reports each setting without calling the
           service. Resumes from a half-written cache.
  compare  (on the Mac, after measure.py --name <cache name> for each)  one table of the settings side by side.

Read-only on the library. Uses the GPU through the shared model service, so never run it with a load test."""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import math
import sqlite3
import sys
import time
from pathlib import Path

DEPTH = 50  # measure.DEPTH: the most the search tool returns
SETTINGS = {  # name: (dense, rerank, keyword)
    "kw": (False, False, True),
    "vec": (True, False, False),
    "kwvec": (True, False, True),
    "kwrr": (False, True, True),
    "vecrr": (True, True, False),
    "full": (True, True, True),
}
LABELS = {"kw": "只用关键词", "vec": "只用向量", "kwvec": "关键词＋向量", "kwrr": "关键词＋重排", "vecrr": "向量＋重排",
          "full": "三段都用（正式）"}


_KEYWORD_POOL = None


def no_keyword(keyword_pool):
    """keyword_pool as hybrid calls it, with the matched documents dropped: the query is still parsed (terms, dates,
    tokens), but no document enters the fusion or the reranker by its keywords, so only the vector path ranks.
    HybridConfig has no switch for this; the service never runs without keywords."""
    def pool(*args, **kwargs):
        return dataclasses.replace(keyword_pool(*args, **kwargs), docs={}, ordered=[])
    return pool


def distinct_queries(questions: list[dict], agent: dict[str, list[str]]) -> list[str]:
    """The queries measure.py sends for the answered questions, each once, in question order."""
    seen: dict[str, None] = {}
    for q in questions:
        if q.get("verdict") != "有答案":
            continue
        for text in [q["question"], *agent.get(q["id"], [])]:
            seen.setdefault(text, None)
    return list(seen)


def library(db: Path) -> str:
    """measure.library(): the same words, read from the file instead of Datasette, so its cache check passes."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        built = con.execute("select value from meta where key = 'built_at'").fetchone()
        n = con.execute("select count(*) from docs").fetchone()[0]
    finally:
        con.close()
    return f"aca.db {built[0] if built else '?'}（{n} 份文件）"


def hits(answer: dict) -> list[dict]:
    """measure.results(): what it keeps of each hit."""
    return [{"rank": x["rank"], "id": x["id"], "url": x.get("url", ""), "title": x.get("title", ""),
             "identity": x.get("identity", "")} for x in answer.get("results") or []]


async def run_setting(name: str, db: Path, queries: list[str], out: Path, lib: str) -> None:
    from fastmcp import Client

    from nknu.retrieval import hybrid, server
    from nknu.retrieval.hybrid import HybridConfig

    dense, rerank, keyword = SETTINGS[name]
    global _KEYWORD_POOL  # the one original, kept across the settings run in one process
    _KEYWORD_POOL = _KEYWORD_POOL or hybrid.keyword_pool
    hybrid.keyword_pool = _KEYWORD_POOL if keyword else no_keyword(_KEYWORD_POOL)
    path = out / f"abl1206_{name}.cache.json"
    stored = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if stored.get("library") != lib or stored.get("depth") != DEPTH:
        stored = {"library": lib, "depth": DEPTH, "setting": {"dense": dense, "rerank": rerank, "keyword": keyword}, "queries": {},
                  "ms": {}}
    todo = [q for q in queries if q not in stored["queries"]]
    print(f"{LABELS[name]}：共 {len(queries)} 条，已有 {len(queries) - len(todo)} 条，要搜 {len(todo)} 条", flush=True)
    mcp = server.create_mcp(db, config=HybridConfig(dense=dense, rerank=rerank))
    start = time.monotonic()
    async with Client(mcp) as c:
        for k, q in enumerate(todo, 1):
            t0 = time.monotonic()
            res = await c.call_tool("search", {"query": q, "limit": DEPTH, "detail": "snippet"},
                                    raise_on_error=False)
            ms = round((time.monotonic() - t0) * 1000)
            text = res.content[0].text if res.content else ""
            if res.is_error:  # a failed search is not an empty one: stop, never store it as one
                sys.exit(f"{LABELS[name]}：第 {k} 条搜索失败，停下：{text[:200]}")
            stored["queries"][q], stored["ms"][q] = hits(json.loads(text)), ms
            if k % 25 == 0 or k == len(todo):
                path.write_text(json.dumps(stored, ensure_ascii=False), encoding="utf-8")
                per = (time.monotonic() - start) / k
                print(f"  {k}/{len(todo)}，每条约 {per:.1f} 秒，还要约 {per * (len(todo) - k) / 60:.0f} 分钟", flush=True)
    path.write_text(json.dumps(stored, ensure_ascii=False), encoding="utf-8")


def pct(values: list[int], p: float) -> int:
    """Nearest-rank percentile: the smallest value with at least p % of the values at or below it."""
    s = sorted(values)
    return s[max(0, min(len(s) - 1, math.ceil(len(s) * p / 100) - 1))] if s else 0


def cut(rows: list[dict], key: str) -> str:
    return " / ".join(str(sum(1 for r in rows if r[key] and r[key] <= k)) for k in (1, 3, 10))


def sign_p(wins: int, losses: int) -> float:
    """Two-sided exact sign test: how likely a split this uneven (or more) is when neither side is better."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def paired(base: list[dict], other: list[dict], key: str, k: int) -> tuple[int, int]:
    """Questions that only `base` puts in the top k, and those that only `other` does (same questions, by id)."""
    def hit(r: dict) -> bool:
        return bool(r[key] and r[key] <= k)

    by_id = {r["id"]: hit(r) for r in other}
    only_base = sum(1 for r in base if r["id"] in by_id and hit(r) and not by_id[r["id"]])
    only_other = sum(1 for r in base if r["id"] in by_id and not hit(r) and by_id[r["id"]])
    return only_base, only_other


def compare(runs: Path, names: list[str]) -> str:
    """One table per group: each setting's top 1 / 3 / 10 counts, from measure.py's runs/<name>.json; then each
    setting against the last one question by question (group B, the question as written; totals only, so the sealed
    half's questions are never listed); then each setting's search time from its cache."""
    md = ["| 设定 | 组 | 题数 | 问题原文 | agent 第一条 | agent 两条取好的 | 只认标准出处 |", "|---|---|---|---|---|---|---|"]
    speed = ["| 设定 | 条数 | 中位 | 95% |", "|---|---|---|---|"]
    rows = {n: json.loads((runs / f"abl1206_{n}.json").read_text(encoding="utf-8"))["rows"] for n in names}
    for name in names:
        for group in ("B", "A", "C"):
            g = [r for r in rows[name] if r["path"] == group]
            md.append(f"| {LABELS[name]} | {group} | {len(g)} | {cut(g, 'q')} | {cut(g, 'a1')} | {cut(g, 'a')} | "
                      f"{cut(g, 'q_strict')} |")
        ms = list(json.loads((runs / f"abl1206_{name}.cache.json").read_text(encoding="utf-8"))["ms"].values())
        speed.append(f"| {LABELS[name]} | {len(ms)} | {pct(ms, 50) / 1000:.2f} 秒 | {pct(ms, 95) / 1000:.2f} 秒 |")
    last, pairs = names[-1], []
    if len(names) > 1:
        pairs = [(f"逐题和「{LABELS[last]}」比（B 组，问题原文；只有一边找到的题数，p 是符号检定：两边其实一样好时，"
                  "分得这么不平均的机会）："), "",
                 "| 设定 | 进前 1：只有正式的 ／ 只有这个 | p | 进前 10：只有正式的 ／ 只有这个 | p |", "|---|---|---|---|---|"]
        b_last = [r for r in rows[last] if r["path"] == "B"]
        for name in names[:-1]:
            b = [r for r in rows[name] if r["path"] == "B"]
            w1, l1 = paired(b_last, b, "q", 1)
            w10, l10 = paired(b_last, b, "q", 10)
            pairs.append(f"| {LABELS[name]} | {w1} ／ {l1} | {sign_p(w1, l1):.3f} | {w10} ／ {l10} | "
                         f"{sign_p(w10, l10):.3f} |")
        pairs.append("")
    return "\n".join(md + [""] + pairs + ["每条搜索的时间（limit 50、snippet，一条接一条，没有别的负载）：", ""]
                     + speed) + "\n"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("queries", help="从题库算出要搜的查询（在 Mac 上跑）")
    q.add_argument("--set", type=Path, required=True, help="research/eval_2026-11-18")
    q.add_argument("--out", type=Path, required=True)
    r = sub.add_parser("run", help="每种设定把查询搜一遍（在实验室容器里跑）")
    r.add_argument("--db", type=Path, required=True)
    r.add_argument("--queries", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--settings", default=",".join(SETTINGS))
    c = sub.add_parser("compare", help="把 measure.py 的结果并排（在 Mac 上跑）")
    c.add_argument("--runs", type=Path, required=True)
    c.add_argument("--settings", default=",".join(SETTINGS))
    a = ap.parse_args(argv)
    if a.cmd == "queries":
        data = json.loads((a.set / "questions.json").read_text(encoding="utf-8"))
        agent = json.loads((a.set / "agent_queries.json").read_text(encoding="utf-8"))
        qs = distinct_queries(data["questions"], agent)
        a.out.write_text(json.dumps(qs, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"写了 {len(qs)} 条查询到 {a.out}")
    elif a.cmd == "run":
        queries = json.loads(a.queries.read_text(encoding="utf-8"))
        a.out.mkdir(parents=True, exist_ok=True)
        lib = library(a.db)
        print("资料库：", lib, flush=True)
        for name in a.settings.split(","):
            asyncio.run(run_setting(name, a.db, queries, a.out, lib))
        print("全部做完", flush=True)
    else:
        print(compare(a.runs, a.settings.split(",")), end="")


if __name__ == "__main__":
    main()
