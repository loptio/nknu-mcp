"""The public pages (design 2026-11-21-outward-interfaces-design §四, §六): the home page, the search results page, the
document page and llms.txt, each a pure function from what search and fetch answer (nknu.retrieval.server) to text.

No page calls a model or writes a sentence of its own about a document: a result shows the school's text, its identity
line, its address at the school and the day its site was last read, as the MCP answer does. Every value is escaped.
The pages work without JavaScript (the one script copies the MCP address). A result's text is in the HTML whole (a
passage, about 500 characters) and the stylesheet folds it to a few lines: a person sees the short form, an agent that
opens the address reads the passage.
"""

from __future__ import annotations

import re
from html import escape
from urllib.parse import quote, urlencode

from nknu.retrieval.respond import coverage_words

NAME = "高師大校園資訊（非官方）"
NOT_OFFICIAL = "這不是學校的官方服務。資料整理自高師大各單位的公開網站，請以學校原頁為準。"
SCHOOL_TEXT = "以下都是學校原文，不是 AI 寫的；每筆附出處和資料截至日，請以學校原頁為準。"
NOT_FOUND = "查不到。查不到不代表沒有：請換個說法再查（同義詞、全稱或簡稱、學校公告的寫法）。"
OTHER_UNITS_HEAD = "其他單位也有這些相關資料"
CONVERTED = "文字由程式從學校的網頁或檔案轉出，可能有錯字或版面走樣，請以學校原頁為準。"
LOGGED = ("我們記錄的東西：查了什麼字、什麼時候查、回了哪幾份文件，用來看哪些問題查不到。"
          "不記錄 IP 位址，也不記錄你是誰。")
EXAMPLES = ("停修怎麼申請", "學雜費繳費期限", "交通車時刻表", "畢業門檻")
SORTS = (("relevance", "最相關"), ("date", "最新"))

CSS = """
:root{--bg:#f5f6f8;--fg:#1b1f24;--mut:#5d6672;--line:#e2e5ea;--card:#fff;--acc:#1d5bbf;--acc-bg:#eaf1fc;
--acc-fg:#fff;--warn:#7a4f00;--warn-bg:#fff3d6;--quote:#f4f6f9;--chip:#eef0f3;--ok:#18794e;--ok-bg:#e6f6ee;
--no:#9a3b2f;--no-bg:#fbeceb;--shadow:0 1px 2px rgba(16,24,40,.04),0 1px 3px rgba(16,24,40,.06)}
@media (prefers-color-scheme:dark){:root{--bg:#0e1116;--fg:#e6e9ee;--mut:#9aa4b0;--line:#252b33;--card:#161a21;
--acc:#7eaefc;--acc-bg:#182640;--acc-fg:#0b1220;--warn:#f1c56d;--warn-bg:#2d2410;--quote:#1b2028;--chip:#212731;
--ok:#5fd39a;--ok-bg:#12291e;--no:#f19a8e;--no-bg:#2e1714;--shadow:none}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.7 system-ui,-apple-system,"PingFang TC","Noto Sans TC","Microsoft JhengHei",sans-serif}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:50rem;margin:0 auto;padding:0 1rem}
header.top{background:var(--card);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
header.top .wrap{display:flex;align-items:center;gap:.6rem 1rem;flex-wrap:wrap;padding-top:.6rem;padding-bottom:.6rem}
.brand{display:flex;align-items:center;gap:.55rem;color:var(--fg);font-weight:650;white-space:nowrap}
.brand:hover{text-decoration:none}
.logo{width:2rem;height:2rem;border-radius:.55rem;background:var(--acc);color:var(--acc-fg);display:grid;
place-items:center;font-size:.8rem;font-weight:700;letter-spacing:.02em}
.pill{font-size:.72rem;font-weight:600;padding:.05rem .5rem;border-radius:99px;background:var(--chip);color:var(--mut)}
header.top form.q{flex:1 1 18rem;margin:0}
main{padding-top:1.2rem;padding-bottom:1rem}
h1,h2,h3{line-height:1.35}
h2{font-size:1.15rem;margin:2.2rem 0 .8rem}
.note{color:var(--mut);font-size:.9rem}
.hero{text-align:center;padding:2.2rem 0 .6rem}
.hero h1{font-size:clamp(1.45rem,4.5vw,2rem);margin:0 0 .5rem;letter-spacing:.01em}
.hero .lead{color:var(--mut);margin:0 auto 1.4rem;max-width:34rem}
form.q{margin:0}
.bar{display:flex;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:.8rem;
box-shadow:var(--shadow);padding:.25rem .25rem .25rem .8rem;gap:.4rem}
.bar:focus-within{border-color:var(--acc);box-shadow:0 0 0 3px var(--acc-bg)}
.bar svg{flex:none;color:var(--mut)}
.bar input{flex:1;min-width:0;border:0;outline:0;background:transparent;color:var(--fg);font:inherit;padding:.45rem 0}
.hero .bar{padding:.35rem .35rem .35rem 1rem;border-radius:1rem}.hero .bar input{font-size:1.05rem;padding:.55rem 0}
button{font:inherit;cursor:pointer}
.bar button,.btn.primary,button.copy{border:0;border-radius:.6rem;background:var(--acc);color:var(--acc-fg);
padding:.5rem 1.1rem;font-weight:600}
.opts{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;margin:0 0 1rem;font-size:.85rem;color:var(--mut)}
.opts input,.opts select{font:inherit;font-size:.85rem;padding:.3rem .55rem;border:1px solid var(--line);
border-radius:.5rem;background:var(--card);color:var(--fg)}
.opts input{flex:1 1 8rem;max-width:16rem;min-width:0}
.chips{display:flex;flex-wrap:wrap;gap:.45rem;justify-content:center;margin:1rem 0 0}
.chips a{font-size:.88rem;padding:.3rem .8rem;border-radius:99px;background:var(--card);border:1px solid var(--line);
color:var(--fg)}
.chips a:hover{border-color:var(--acc);color:var(--acc);text-decoration:none}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:.7rem;margin:2rem 0 0}
.stat{background:var(--card);border:1px solid var(--line);border-radius:.8rem;padding:.8rem 1rem;text-align:center}
.stat b{display:block;font-size:1.3rem;font-variant-numeric:tabular-nums}
.stat span{color:var(--mut);font-size:.82rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:.8rem;padding:1rem 1.1rem;box-shadow:var(--shadow)}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.7rem}
.grid .card h3{font-size:1rem;margin:0 0 .3rem}.grid .card p{margin:0;font-size:.92rem;color:var(--mut)}
.grid .card .url{display:block;margin-top:.4rem;background:var(--quote);border-radius:.4rem;padding:.2rem .5rem;color:var(--fg);font-size:.8rem}
.mcp{display:flex;align-items:center;gap:.5rem;background:var(--quote);border:1px solid var(--line);
border-radius:.7rem;padding:.4rem .4rem .4rem .9rem;margin:.6rem 0 .9rem}
.mcp code{flex:1;min-width:0}
code,.url{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.88rem;overflow-wrap:anywhere}
dl.kv{display:grid;grid-template-columns:max-content 1fr;gap:.5rem 1rem;margin:0}
dl.kv dt{font-weight:600}dl.kv dd{margin:0}
dl.kv dt.ok{color:var(--ok)}dl.kv dt.no{color:var(--no)}
details{background:var(--card);border:1px solid var(--line);border-radius:.8rem;margin:.6rem 0}
details summary{cursor:pointer;padding:.75rem 1.1rem;font-weight:600}
details[open] summary{border-bottom:1px solid var(--line)}
details .in{padding:.4rem 1.1rem .8rem;font-size:.92rem}
details .in p{margin:.5rem 0}
.banner{display:flex;gap:.5rem;align-items:flex-start;background:var(--acc-bg);border-radius:.7rem;padding:.55rem .9rem;
font-size:.88rem;margin:0 0 1rem}
.banner.warn{background:var(--warn-bg);color:var(--warn)}
.count{color:var(--mut);font-size:.88rem;margin:0 0 .6rem}
article.res{background:var(--card);border:1px solid var(--line);border-radius:.8rem;padding:1rem 1.1rem;
margin:0 0 .8rem;box-shadow:var(--shadow)}
article.res h3{font-size:1.06rem;margin:0 0 .45rem;overflow-wrap:anywhere}
.meta{display:flex;flex-wrap:wrap;gap:.3rem;margin:0 0 .5rem}
.meta span{font-size:.76rem;padding:.08rem .5rem;border-radius:.35rem;background:var(--chip);color:var(--mut)}
.meta span:first-child{background:var(--acc-bg);color:var(--acc);font-weight:600}
.status{display:inline-block;font-size:.8rem;padding:.12rem .55rem;border-radius:.35rem;background:var(--warn-bg);
color:var(--warn);margin:0 0 .5rem}
.txt{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--quote);border-left:3px solid var(--line);
border-radius:.2rem .5rem .5rem .2rem;padding:.55rem .85rem;margin:0;font-size:.93rem}
.fold{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:5;line-clamp:5;overflow:hidden}
input.more{display:none}
input.more:checked~.txt .fold{display:block;-webkit-line-clamp:unset;line-clamp:unset}
label.more{display:inline-block;color:var(--acc);font-size:.85rem;cursor:pointer;margin-top:.3rem}
input.more:checked~label.more{display:none}
.acts{display:flex;align-items:center;gap:.5rem 1rem;flex-wrap:wrap;margin-top:.7rem;font-size:.9rem}
.btn{display:inline-block;border-radius:.55rem;padding:.3rem .8rem;border:1px solid var(--line);color:var(--fg);
background:var(--card);font-size:.88rem}
.btn:hover{border-color:var(--acc);color:var(--acc);text-decoration:none}
.btn.primary{border:0;color:var(--acc-fg)}.btn.primary:hover{color:var(--acc-fg);opacity:.92}
.asof{color:var(--mut);font-size:.82rem;margin-left:auto}
.doc h1{font-size:1.4rem;margin:0 0 .6rem;overflow-wrap:anywhere}
.rich{margin-top:1rem;line-height:1.85;overflow-wrap:anywhere}.rich p{white-space:pre-wrap;margin:.6rem 0}
.rich h3{font-size:1.08rem;margin:1.5rem 0 .5rem}.rich h4{font-size:1rem;margin:1.2rem 0 .4rem}
.tw{overflow-x:auto;margin:.8rem 0}.rich table{border-collapse:collapse;min-width:100%;font-size:.9rem;line-height:1.6}
.rich th,.rich td{border:1px solid var(--line);padding:.35rem .6rem;vertical-align:top;text-align:left}
.rich th{background:var(--quote);font-weight:600}
.pager{display:flex;gap:.6rem;flex-wrap:wrap;margin:1rem 0 0}
ol.toc{margin:0;padding-left:1.4rem}ol.toc li{margin:.2rem 0}
footer{border-top:1px solid var(--line);margin-top:2.5rem;padding:1.2rem 0 2rem;color:var(--mut);font-size:.82rem}
@media (max-width:560px){header.top{position:static}.stats{gap:.4rem}.stat{padding:.6rem .3rem}
.stat b{font-size:.98rem;white-space:nowrap}.opts input{max-width:none}
.hero{padding-top:1.4rem}.grid{grid-template-columns:1fr}dl.kv{grid-template-columns:1fr;gap:.1rem}dl.kv dd{margin-bottom:.5rem}
.asof{margin-left:0;flex-basis:100%}}
"""

COPY_JS = ("document.querySelectorAll('button.copy').forEach(b=>b.addEventListener('click',()=>{"
           "navigator.clipboard.writeText(b.dataset.text).then(()=>{b.textContent='已複製'})}))")

SEARCH_ICON = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
               'stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>')
INFO_ICON = "ⓘ"
CONNECT = (  # where each AI keeps its connector setting; a person reads these, so plain steps only
    ("Claude", "設定 → 連接器 → 新增自訂連接器，貼上網址。免費版可以加一個。"),
    ("ChatGPT", "設定裡找「應用程式」或「連接器」，新增自訂 MCP 伺服器，貼上網址。能不能加要看你的方案。"),
    ("Gemini", "設定 → Connected Apps → 自訂應用程式，貼上網址。目前不是每個帳號都有這個選項。"),
)


def doc_href(doc_id: str, part: str = "") -> str:
    """The document page's address: the id as one path segment; part in the query."""
    return f"/doc/{quote(doc_id, safe='')}" + (f"?{urlencode({'part': part})}" if part else "")


def search_href(q: str, *, unit: str = "", sort: str = "relevance", limit: int | None = None) -> str:
    """The results page's address; only what is not at its default is written."""
    args = {"q": q, **({"unit": unit} if unit else {}), **({"sort": sort} if sort != "relevance" else {}),
            **({"limit": str(limit)} if limit else {})}
    return f"/search?{urlencode(args)}"


def page(title: str, body: str, *, noindex: bool = False, script: str = "", top: str = "") -> str:
    """One whole HTML page. noindex: a page that shows the school's text is kept out of search engines (design §四), so
    our copy never ranks above the school's own page. top: what sits in the top bar beside the name (the search box
    on every page but the home page)."""
    robots = '<meta name="robots" content="noindex">' if noindex else ""
    brand = (f'<a class="brand" href="/" aria-label="{escape(NAME)}"><span class="logo">高師</span>'
             '<span>高師大校園資訊</span><span class="pill">非官方</span></a>')
    return ("<!doctype html><html lang=\"zh-Hant-TW\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<meta name=\"color-scheme\" content=\"light dark\">"
            f"{robots}<title>{escape(title)}</title><style>{CSS}</style></head><body>"
            f"<header class=\"top\"><div class=\"wrap\">{brand}{top}</div></header>"
            f"<main class=\"wrap\">{body}</main>"
            f"<footer><div class=\"wrap\">{escape(NOT_OFFICIAL)}</div></footer>"
            + (f"<script>{script}</script>" if script else "") + "</body></html>")


def search_form(q: str = "") -> str:
    """The search box: a plain GET form, so a search is an address that can be passed on."""
    return ('<form class="q" id="sq" action="/search" method="get" role="search"><div class="bar">'
            f'{SEARCH_ICON}<input type="search" name="q" required maxlength="300" '
            f'placeholder="想查什麼？例如：停修怎麼申請" value="{escape(q)}" aria-label="搜尋">'
            "<button>搜尋</button></div></form>")


def _filters(unit: str, sort: str) -> str:
    """The unit and sort fields of the results page: in the page under the top bar, part of the top bar's search form
    by its id (form="sq"), so one search sends all three."""
    picks = "".join(f'<option value="{v}"{" selected" if v == sort else ""}>{escape(name)}</option>'
                    for v, name in SORTS)
    return ('<div class="opts">篩選<input form="sq" type="text" name="unit" placeholder="只看某個單位（可不填）" '
            f'value="{escape(unit)}" aria-label="單位"><select form="sq" name="sort" aria-label="排序">{picks}'
            "</select></div>")


def _label(line: str, most: int) -> tuple[str, str]:
    """A line that starts with a short name and 「：」 splits into (name, rest); any other line is ("", line)."""
    head, sep, rest = line.partition("：")
    return (head, rest) if sep and 0 < len(head) <= most else ("", line)


def _about(instructions: str) -> str:
    """The handshake instructions (the text an agent gets), laid out for a person: the first paragraph as name/value
    rows, every later paragraph folded under its own name. Only the layout is ours; the words are the same."""
    blocks = [[ln.strip() for ln in b.splitlines() if ln.strip()] for b in instructions.split("\n\n")]
    blocks = [b for b in blocks if b]
    if not blocks:
        return ""
    rows, notes = [], []
    for line in blocks[0]:
        name, rest = _label(line, 6)
        if name:
            cls = " class=\"no\"" if name.startswith("沒有") else " class=\"ok\""
            rows.append(f"<dt{cls}>{escape(name)}</dt><dd>{escape(rest)}</dd>")
        else:
            notes.append(f'<p class="note">{escape(line)}</p>')
    out = [f'<div class="card">{f"<dl class=kv>{chr(10).join(rows)}</dl>" if rows else ""}{"".join(notes)}</div>']
    for block in blocks[1:]:
        name, _ = _label(block[0], 8)
        summary = "給 AI 的查詢說明" if name == "查詢" else (name or "更多說明")
        lines = block[1:] if name and not _label(block[0], 8)[1] else block
        paras = []
        for line in lines:
            head, rest = _label(line, 14)
            for i, piece in enumerate(rest.split("；")):
                lead = f"<b>{escape(head)}</b>：" if head and i == 0 else ""
                paras.append(f"<p>{lead}{escape(piece)}</p>")
        out.append(f"<details><summary>{escape(summary)}</summary><div class=\"in\">{''.join(paras)}</div></details>")
    return "".join(out)


def home_html(instructions: str, *, mcp_url: str, base: str, docs: int | None, as_of: str | None) -> str:
    """design §四: what this is, the search box, how to connect an AI, what is collected (the handshake instructions,
    the same text an agent gets: server.texts_for), what is logged."""
    examples = "".join(f'<a href="{escape(search_href(e))}">{escape(e)}</a>' for e in EXAMPLES)
    link = f"{base}/search?q=停修"
    stats = [(f"{docs:,}", "份文件") if docs else None, (as_of, "資料截至") if as_of else None, ("每天", "自動更新")]
    tiles = "".join(f'<div class="stat"><b>{escape(v)}</b><span>{escape(k)}</span></div>' for v, k in filter(None, stats))
    cards = "".join(f'<div class="card"><h3>{escape(n)}</h3><p>{escape(t)}</p></div>' for n, t in CONNECT)
    cards += ('<div class="card"><h3>加不上的 AI</h3><p>只要它會上網，直接請它打開這樣的連結來查：'
              f'<span class="url">{escape(link)}</span></p></div>')
    body = (
        '<section class="hero"><h1>查高師大的公告、規定、表單和行事曆</h1>'
        '<p class="lead">回給你的是學校原文，附出處和日期，不含 AI 寫的句子。</p>'
        f'{search_form()}<div class="chips">{examples}</div></section>'
        f'<div class="stats">{tiles}</div>'
        "<h2>接到你的 AI</h2>"
        '<p class="note">把下面這個網址加進你的 AI，它就能自己來查，不用登入。</p>'
        f'<div class="mcp"><code>{escape(mcp_url)}</code>'
        f'<button class="copy" data-text="{escape(mcp_url)}">複製</button></div>'
        f'<div class="grid">{cards}</div>'
        f"<h2>收了什麼</h2>{_about(instructions)}"
        f'<h2>隱私</h2><div class="card"><p class="note" style="margin:0">{escape(LOGGED)}</p></div>')
    return page(NAME, body, script=COPY_JS)


def _meta(identity: object) -> str:
    """The identity line (unit｜kind｜date…) as small tags; the words are the answer's own."""
    tags = [t.strip() for t in str(identity).split("｜") if t.strip()]
    return f'<div class="meta">{"".join(f"<span>{escape(t)}</span>" for t in tags)}</div>' if tags else ""


def _result(row: dict) -> str:
    """One result: title (to the document page), identity line, the school's text, the school's page, the day the
    site was last read. The text is whole in the HTML and folded by the stylesheet."""
    doc_id = str(row.get("id", ""))
    rank = row.get("rank", "")
    title = row.get("title") or doc_id
    parts = [f'<h3><a href="{escape(doc_href(doc_id))}">{escape(str(title))}</a></h3>']
    if identity := row.get("identity"):
        parts.append(_meta(identity))
    if status := row.get("status"):
        parts.append(f'<p class="status">{escape(str(status))}</p>')
    text = "\n".join(str(row[k]) for k in ("header", "content") if row.get(k))
    if text:
        fold = len(text) > 220
        if fold:
            parts.append(f'<input class="more" type="checkbox" id="m{escape(str(rank))}{escape(doc_id)}">')
        inner = f'<div class="fold">{escape(text)}</div>' if fold else escape(text)
        parts.append(f'<div class="txt">{inner}</div>')
        if fold:
            parts.append(f'<label class="more" for="m{escape(str(rank))}{escape(doc_id)}">展開全段</label>')
    acts = [f'<a class="btn" href="{escape(doc_href(doc_id, str(row.get("part") or "")))}">讀全文</a>']
    if url := row.get("url"):
        acts.append(f'<a class="btn" href="{escape(str(url))}" rel="noopener">看學校原頁 ↗</a>')
    if as_of := row.get("data_as_of"):
        acts.append(f'<span class="asof">資料截至 {escape(str(as_of))}</span>')
    parts.append(f'<div class="acts">{"".join(acts)}</div>')
    return f'<article class="res">{"".join(parts)}</article>'


def _applied(resp: dict) -> str:
    """What the answer says of a unit that was asked for: the unit it took, or that it took none and the near names."""
    unit = (resp.get("applied") or {}).get("unit")
    if not isinstance(unit, dict):
        return ""
    if unit.get("applied") is False:
        near = "、".join(str(n) for n in unit.get("near") or [])  # nknu.retrieval.unitfilter: the nearest names
        return ('<p class="banner warn">認不出這個單位，這次查的是全部單位。'
                + (f"相近的名稱：{escape(near)}。" if near else "") + "</p>")
    return f'<p class="count">只看：{escape(str(unit.get("unit", "")))}</p>' if unit.get("unit") else ""


def _others(resp: dict) -> str:
    """A search with a unit: the best documents of the other units (server.OTHER_UNITS, 11-22), after the results."""
    rows = resp.get("other_units") or []
    if not rows:
        return ""
    return f"<h2>{escape(OTHER_UNITS_HEAD)}</h2>" + "".join(_result(r) for r in rows)


def search_html(resp: dict | None, q: str, *, unit: str = "", sort: str = "relevance", message: str = "") -> str:
    """design §四: the results page. resp None with a message: a refused argument or a failure, said in our own
    words (a failure is no proof of 查無資料). A search with a unit shows the other units' best documents after its
    results, and after the not-found line when the unit had none."""
    form, opts = search_form(q), _filters(unit, sort)
    title = f"{q}｜{NAME}" if q else NAME
    if resp is None:
        return page(title, f'{opts}<p class="banner warn">{escape(message)}</p>', noindex=True, top=form)
    if not resp.get("found"):
        body = f'{opts}{_applied(resp)}<p class="banner warn">{escape(NOT_FOUND)}</p>{_others(resp)}'
        return page(title, body, noindex=True, top=form)
    rows = resp.get("results", [])
    results = "".join(_result(r) for r in rows)
    coverage = f"<p class=\"note\">{escape(coverage_words(resp['coverage']))}</p>" if resp.get("coverage") else ""
    body = (f'{opts}<p class="banner"><span aria-hidden="true">{INFO_ICON}</span><span>{escape(SCHOOL_TEXT)}</span></p>'
            f'{_applied(resp)}<p class="count">找到 {len(rows)} 筆</p>{results}{_others(resp)}{coverage}')
    return page(title, body, noindex=True, top=form)


def _toc(doc_id: str, toc: list[dict]) -> str:
    items = "".join(f'<li><a href="{escape(doc_href(doc_id, str(t.get("part", ""))))}">'
                    f'{escape(str(t.get("heading") or "第 " + str(t.get("part", "")) + " 節"))}</a></li>' for t in toc)
    return f'<h2>目錄</h2><div class="card"><ol class="toc">{items}</ol></div>' if items else ""


_HEADING = re.compile(r"^(#{1,6})\s+(.+)$")
_RULE = re.compile(r"^:?-+:?$")


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip()[1:-1].split("|")]


def _table(lines: list[str]) -> str:
    """Markdown table lines (as the converters write them) as an HTML table: the row before a ---- row is the head."""
    rows = [_cells(ln) for ln in lines]
    rule = next((i for i, r in enumerate(rows) if r and all(_RULE.match(c) for c in r if c) and any(r)), None)
    head = rows[rule - 1] if rule else None
    body = [r for i, r in enumerate(rows) if i != rule and (head is None or i != rule - 1)]
    th = "".join(f"<th>{escape(c)}</th>" for c in head) if head else ""
    trs = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in body)
    return f'<div class="tw"><table>{f"<thead><tr>{th}</tr></thead>" if th else ""}<tbody>{trs}</tbody></table></div>'


def _rich(text: str) -> str:
    """A document's text for reading: the converters' Markdown headings and tables drawn as such, every other line as
    it is. Only the layout changes; every word is the text's own and escaped."""
    out: list[str] = []
    para: list[str] = []
    table: list[str] = []

    def flush() -> None:
        if para:
            out.append(f"<p>{escape(chr(10).join(para))}</p>")
            para.clear()
        if table:
            out.append(_table(table))
            table.clear()

    for line in text.split("\n"):
        bare = line.strip()
        if len(bare) > 1 and bare.startswith("|") and bare.endswith("|"):
            if para:
                out.append(f"<p>{escape(chr(10).join(para))}</p>")
                para.clear()
            table.append(bare)
            continue
        if table:
            flush()
        if m := _HEADING.match(bare):
            flush()
            tag = "h3" if len(m[1]) <= 2 else "h4"
            out.append(f"<{tag}>{escape(m[2])}</{tag}>")
        elif not bare:
            flush()
        else:
            para.append(line)
    flush()
    return "".join(out)


def doc_html(resp: dict, doc_id: str, part: str = "") -> str:
    """design §四: fetch for a reader. The school's page first; then the text, the table of contents of a long
    document (each entry a part of this page), the next page of a long section."""
    if not resp.get("found"):
        body = '<p class="banner warn">找不到這份文件。它可能已經從資料裡移除，請重新搜尋。</p>'
        return page(f"找不到文件｜{NAME}", body, noindex=True, top=search_form())
    doc_id = str(resp.get("id") or doc_id)
    title = str(resp.get("title") or doc_id)
    head = [f"<h1>{escape(title)}</h1>"]
    if identity := resp.get("identity"):
        head.append(_meta(identity))
    if status := resp.get("status"):
        head.append(f'<p class="status">{escape(str(status))}</p>')
    acts = []
    if url := resp.get("url"):
        acts.append(f'<a class="btn primary" href="{escape(str(url))}" rel="noopener">看學校原頁 ↗</a>')
    if isinstance(parent := resp.get("parent"), dict) and parent.get("id"):
        acts.append(f'<a class="btn" href="{escape(doc_href(str(parent["id"])))}">'
                    f'所屬公告：{escape(str(parent.get("title") or parent["id"]))}</a>')
    if as_of := resp.get("data_as_of"):
        acts.append(f'<span class="asof">資料截至 {escape(str(as_of))}</span>')
    head.append(f'<div class="acts">{"".join(acts)}</div>')
    text = "\n".join(str(resp[k]) for k in ("header", "content") if resp.get(k))
    inner = [*head]
    if text:
        inner.append(f'<div class="rich">{_rich(text)}</div>')
    pager = []
    if part:
        pager.append(f'<a class="btn" href="{escape(doc_href(doc_id))}">回到這份文件的開頭</a>')
    if nxt := resp.get("next"):
        pager.append(f'<a class="btn primary" href="{escape(doc_href(doc_id, str(nxt)))}">接著讀下一頁 →</a>')
    if pager:
        inner.append(f'<div class="pager">{"".join(pager)}</div>')
    body = (f'<p class="banner warn"><span aria-hidden="true">{INFO_ICON}</span><span>{escape(CONVERTED)}</span></p>'
            f'<article class="res doc">{"".join(inner)}</article>{_toc(doc_id, resp.get("toc") or [])}')
    return page(f"{title}｜{NAME}", body, noindex=True, top=search_form())


def llms_txt(instructions: str, *, base: str) -> str:
    """design §六: for an agent that lands on the site: the handshake instructions, then how to reach the data."""
    return (f"# {NAME}\n\n{instructions}\n\n"
            "## 怎麼查\n\n"
            f"- 有 MCP：連 {base}/mcp（免登入，工具 search 和 fetch）。\n"
            f"- 沒有 MCP：打開 {base}/search?q=關鍵字 （可加 &unit=單位名稱、&sort=date、&limit=1～50）。\n"
            f"- 讀一份文件：打開 {base}/doc/文件編號 （搜尋結果裡每筆「讀全文」的連結）。\n"
            f"- 要 JSON：{base}/api/search?q=關鍵字 、{base}/api/fetch?id=文件編號 。\n\n"
            "## 回答使用者時\n\n"
            "- 引用學校原文，附上出處網址和日期。\n"
            "- 查不到就照實說查無資料，不要推測。\n"
            f"- {NOT_OFFICIAL}\n")
