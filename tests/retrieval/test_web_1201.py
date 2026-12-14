"""The 12-01 page layout (nknu.retrieval.web): Markdown tables and headings drawn on the document page, the filters
tied to the top bar's form, the identity line as tags, the coverage text folded by paragraph."""

from nknu.retrieval import web


def test_rich_draws_headings_and_tables_and_escapes():
    html = web._rich("前言\n第二行\n\n## 獎助<b>\n| 名稱 | 金額 |\n|---|:-:|\n| A<x> | 1 |\n後記")
    assert "<p>前言\n第二行</p>" in html
    assert "<h3>獎助&lt;b&gt;</h3>" in html
    assert "<thead><tr><th>名稱</th><th>金額</th></tr></thead>" in html
    assert "<td>A&lt;x&gt;</td><td>1</td>" in html and "---" not in html
    assert html.endswith("<p>後記</p>")


def test_rich_table_without_rule_has_no_head():
    html = web._rich("| 一 | 二 |")
    assert "<thead>" not in html and "<td>一</td><td>二</td>" in html


def test_results_filters_belong_to_the_top_form():
    page = web.search_html({"found": False}, "停修", unit="教務處", sort="date")
    assert 'id="sq"' in page and 'form="sq" type="text" name="unit"' in page and 'value="教務處"' in page
    assert '<option value="date" selected>' in page and web.NOT_FOUND in page


def test_identity_line_becomes_tags_and_text_folds_inside_its_box():
    row = {"id": "d1", "rank": 1, "title": "T", "identity": "教務處｜公告｜發布 2026-10-01", "content": "字" * 300}
    html = web._result(row)
    assert "<span>教務處</span><span>公告</span><span>發布 2026-10-01</span>" in html
    assert '<div class="txt"><div class="fold">' in html and 'for="m1d1"' in html


def test_about_folds_later_paragraphs_under_their_names():
    html = web._about("收錄：網頁\n沒有收錄：登入系統\n\n收錄的單位：\n中心：甲、乙\n\n查詢：請用繁體")
    assert '<dt class="ok">收錄</dt>' in html and '<dt class="no">沒有收錄</dt>' in html
    assert "<summary>收錄的單位</summary>" in html and "<b>中心</b>：甲、乙" in html
    assert "<summary>給 AI 的查詢說明</summary>" in html
