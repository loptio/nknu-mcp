"""Older versions of one document, found when the library is built (11-30, pre-presentation tweaks batch 2: the
user's design, 「建库期静态识别：在同单位内部识别出全文高度重合的多版本链后，直接把被新版取代的旧版标进现有的过期机制」).

Why: 總務處 keeps eight versions of its 車輛行駛暨停放校區管理辦法 (2015 to 2026, a draft of 2019 among them). Rules and
forms do not expire (build._expires_alone), so every version kept its full weight; the reranker liked the older
wordings, and the 2026 version ranked ninth for 「腳踏車 違規停放 拖吊 領回」 with the 2019 draft first. A document
another of the same unit replaces now expires: hybrid.validity discounts it by its age as it does a notice, the
newest keeps its weight and its own scores, and the search itself does nothing new.

What counts as an older version of b (newer_versions; measured on the library of 11-30,
research/mcp_tweaks_2026-11-30/batch2/README.md):
- the same unit (docs.unit): a department's copy of a school form is no newer version of 教務處's own (離校同意單);
- both dated, b on a later day, a not expiring yet (an expiring document is discounted already), b in the primary
  tier (meeting minutes quoting a rule replace nothing), and not stating two different entry cohorts (one table per
  cohort; two versions of a rule 「111學年度起入學」 state the same);
- their whole texts alike: the share of their 5-character pieces they have in common (Jaccard, the first
  READ_CHARS characters, spaces dropped) at least MIN_OVERLAP, and the shorter at least MIN_SIZE_RATIO of the longer
  (a chapter is no version of the handbook that holds it). Versions of the rule share 0.43 to 0.94, a draft and the
  version before it 0.62; the same-titled minutes of three meetings 0.11 to 0.39. Neither the title alone (a draft
  and 「公告版」 are titled otherwise) nor the best-matching passage tells them apart;
- titles that agree once years, dates, numbers, version words (修正, 草案, 公告版, …) and the meeting that passed it
  (行政會議, 通過, 備查, …) are taken out: the characters
  of one are all in the other. One form for two purposes on one template (成績單代理申請委託書, 代辦離校手續委託書;
  the 物理 and 生物 programmes' course tables, 0.93 alike) differs there. A title that says nothing once so trimmed
  (「114年」, a file name, 「下載」) leaves it to the texts, at UNTITLED_OVERLAP.

Each older document points at the newest version of its chain (docs.newer_doc_id): its latest-dated direct match,
followed on while that one is older still. On the library of 11-30 about 1,100 of 55,500 dated documents."""

from __future__ import annotations

import re
import time
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np

from nknu.content.links import GENERIC

GRAM = 5  # characters in a piece
READ_CHARS = 20_000  # of each text, spaces dropped (a handbook's first 20,000 say whether it is one)
MIN_GRAMS = 60  # distinct pieces: anything shorter is too short to call a version
SAMPLE = 8  # the pieces whose hash is a multiple of this find the candidate pairs
BOILERPLATE_DOCS = 40  # a sampled piece in more documents than this is a site's template, never evidence
CANDIDATE_SHARE = 0.3  # of the sampled pieces of the smaller, shared: a pair worth comparing whole
MIN_OVERLAP = 0.5  # Jaccard of the whole pieces
MIN_SIZE_RATIO = 0.6  # distinct pieces of the smaller over the larger
UNTITLED_OVERLAP = 0.8  # when a title says nothing
_P = np.uint64(1099511628211)
_SPACE = re.compile(r"\s+")
_EXT = re.compile(r"(?i)\.(?:pdf|docx?|odt|ods|odp|xlsx?|pptx?|jpe?g|png|zip|rar)\b|\b(?:pdf|docx?|odt|xlsx?)\s*[\d.]+\s*"
                  r"[kmg]b\b")
# what one version's title says and another's need not: the school's name, version words, years and dates, numbers,
# and anything not a Chinese character (file names, codes, brackets)
_NOT_THE_DOCUMENT = re.compile(
    r"國立高雄師範大學|高雄師範大學|高師大|本校|修正草案|草案|修正後條文|修正|修訂|條文對照表|對照表|及全文|全文|公告版|公告|定稿|"
    r"最新|新版|舊版|版本|版|"
    r"(?:行政|校務|教務|學務|總務|院務|系務|所務)?會議|通過|備查|核定|次|學年度|年度|學年|學期|年|月|日|第|[〇零一二三四五六七八九十]+|[^㐀-鿿豈-﫿]")


@dataclass(frozen=True)
class Version:
    """A kept document as newer_versions reads it."""

    doc_id: str
    title: str
    text: str
    unit: str
    day: date  # the date it ranks by (docs.rank_date, else its identity date)
    may_age: bool  # it may be found older: it does not expire yet
    may_lead: bool  # it may be the newer one: the primary tier
    cohorts: frozenset[tuple[int, bool]] = frozenset()  # the entry cohorts it states: (學年度, onwards)


def title_words(title: str) -> str:
    """A title's characters that name the document (_NOT_THE_DOCUMENT taken out)."""
    return _NOT_THE_DOCUMENT.sub("", _EXT.sub("", unicodedata.normalize("NFKC", title)))


def _says_nothing(title: str, words: str) -> bool:
    return len(words) < 2 or bool(GENERIC.fullmatch(title.strip()))


def _pieces(text: str) -> np.ndarray | None:
    """The distinct 5-character pieces of a text (spaces dropped, its first READ_CHARS), hashed; None when fewer than
    MIN_GRAMS. A polynomial hash over the code points: the same on every run and machine."""
    s = _SPACE.sub("", text)[:READ_CHARS]
    if len(s) < GRAM + MIN_GRAMS - 1:
        return None
    codes = np.frombuffer(s.encode("utf-32-le"), dtype=np.uint32).astype(np.uint64)
    n = len(codes) - GRAM + 1
    h = np.zeros(n, dtype=np.uint64)
    for k in range(GRAM):
        h = h * _P + codes[k : k + n]
    h = np.unique(h)
    return h if len(h) >= MIN_GRAMS else None


def _candidates(items: Sequence[Version], sampled: list[np.ndarray]) -> tuple[dict[tuple[int, int], int], list[int]]:
    """(i, j) -> sampled pieces they share, for the pairs of one unit of which one may be found older and one may lead
    (each sampled piece of at most BOILERPLATE_DOCS documents pairs the documents holding it); and per document its
    sampled pieces that are no template."""
    if not sampled:
        return {}, []
    hashes = np.concatenate(sampled)
    owners = np.concatenate([np.full(len(s), i, dtype=np.int64) for i, s in enumerate(sampled)])
    order = np.argsort(hashes, kind="stable")
    hashes, owners = hashes[order], owners[order]
    starts = np.flatnonzero(np.r_[True, hashes[1:] != hashes[:-1]])
    ends = np.r_[starts[1:], len(hashes)]
    sizes = ends - starts
    own = np.bincount(owners[np.repeat(sizes, sizes) <= BOILERPLATE_DOCS], minlength=len(sampled)).tolist()
    unit = [it.unit for it in items]
    age = [it.may_age for it in items]
    lead = [it.may_lead for it in items]
    shared: Counter[tuple[int, int]] = Counter()
    for st, en in zip(starts[(sizes >= 2) & (sizes <= BOILERPLATE_DOCS)].tolist(),
                      ends[(sizes >= 2) & (sizes <= BOILERPLATE_DOCS)].tolist(), strict=True):
        group = sorted(set(owners[st:en].tolist()))
        for x, a in enumerate(group):
            for b in group[x + 1:]:
                if unit[a] == unit[b] and (age[a] or age[b]) and (lead[a] or lead[b]):
                    shared[(a, b)] += 1
    return shared, own


def newer_versions(items: Sequence[Version]) -> tuple[dict[str, str], dict]:
    """older doc_id -> the doc_id of the newest version of it (module docstring), and a report: the documents compared
    (compared), the pairs compared whole (candidates), those found versions (pairs), the documents found older
    (older), the seconds taken."""
    began = time.monotonic()
    kept: list[Version] = []
    whole: list[np.ndarray] = []
    for it in items:
        if (it.may_age or it.may_lead) and (got := _pieces(it.text)) is not None:
            kept.append(it)
            whole.append(got)
    sampled = [h[h % np.uint64(SAMPLE) == 0] for h in whole]
    shared, own = _candidates(kept, sampled)
    words = [title_words(it.title) for it in kept]
    direct: dict[int, int] = {}  # older -> its latest-dated direct match
    compared = found = 0
    for (a, b), n in shared.items():
        if n < CANDIDATE_SHARE * max(min(own[a], own[b]), 1):
            continue
        if kept[a].day == kept[b].day:
            continue
        old, new = (a, b) if kept[a].day < kept[b].day else (b, a)
        if not (kept[old].may_age and kept[new].may_lead):
            continue
        if kept[old].cohorts and kept[new].cohorts and kept[old].cohorts != kept[new].cohorts:
            continue
        untitled = _says_nothing(kept[old].title, words[old]) or _says_nothing(kept[new].title, words[new])
        if not untitled and not (set(words[old]) <= set(words[new]) or set(words[new]) <= set(words[old])):
            continue
        compared += 1
        small, large = sorted((len(whole[old]), len(whole[new])))
        if small < MIN_SIZE_RATIO * large:
            continue
        common = len(np.intersect1d(whole[old], whole[new], assume_unique=True))
        if common / (small + large - common) < (UNTITLED_OVERLAP if untitled else MIN_OVERLAP):
            continue
        found += 1
        if old not in direct or (kept[new].day, kept[new].doc_id) > (kept[direct[old]].day, kept[direct[old]].doc_id):
            direct[old] = new
    out: dict[str, str] = {}
    for old, new in direct.items():
        while new in direct:  # the newer one is older than another still: the days only rise, so this ends
            new = direct[new]
        out[kept[old].doc_id] = kept[new].doc_id
    return out, {"compared": len(kept), "candidates": compared, "pairs": found, "older": len(out),
                 "seconds": round(time.monotonic() - began, 1)}
