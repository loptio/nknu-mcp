"""11-30 (pre-presentation tweaks batch 2, the user's design): an older version of a document another of its unit
replaces expires, and docs.newer_doc_id names the newest (nknu.content.versions, build._supersede). The rules and
their texts are made up; no model loads."""

from __future__ import annotations

import sqlite3
from datetime import date

from nknu.content.versions import Version, newer_versions, title_words
from nknu.retrieval import respond
from nknu.retrieval.hybrid import validity
from tests.content import test_copies_1114 as tc
from tests.content import test_multisite_1108 as tm

ARTICLES = [f"第{n}條　學生於校區內停放{kind}，應停放於{place}，違者由駐衛警{act}，領回時繳納處理費{fee}元。"
            for n, (kind, place, act, fee) in enumerate([
                ("腳踏車", "指定車棚", "拖吊", 100), ("機車", "機車停車場", "鎖車", 200), ("汽車", "地下停車場", "開單", 300),
                ("電動車", "充電區", "移置", 150), ("訪客車輛", "訪客車位", "勸導", 50), ("公務車", "公務車位", "登記", 0),
                ("身障車輛", "身障車位", "查核", 0), ("貨車", "卸貨區", "限時", 80)], start=1)]


def text(*, change: dict[int, str] | None = None, drop: int = 0) -> str:
    """The rule's articles; change: article number -> new words; drop: leave out that many last articles."""
    arts = [change.get(n, a) if change else a for n, a in enumerate(ARTICLES, start=1)]
    return "\n".join(arts[: len(arts) - drop])


def v(doc_id: str, title: str, body: str, day: str, *, unit: str = "總務處", may_age: bool = True,
      may_lead: bool = True, cohorts: frozenset = frozenset()) -> Version:
    return Version(doc_id, title, body, unit, date.fromisoformat(day), may_age, may_lead, cohorts)


RULE = "國立高雄師範大學車輛行駛暨停放校區管理辦法"
NEW = {3: "第3條　汽車應停放於地下停車場或戶外停車場，違規者依情節由駐衛警開立違規單並通知車主。"}


def test_an_older_version_points_at_the_newest_and_the_newest_at_nothing():
    got, report = newer_versions([v("d15", "高師大車管辦法1040304行政會議修正公告版", text(drop=1), "2015-03-17"),
                                  v("d19", RULE, text(), "2019-07-31"),
                                  v("d19b", "車管辦法修正草案條文對照表及全文1081015", text(change=NEW), "2019-10-15"),
                                  v("d26", RULE, text(change=NEW), "2026-08-04")])
    assert got == {"d15": "d26", "d19": "d26", "d19b": "d26"}  # the draft and 「公告版」 too, titled otherwise
    assert report["older"] == 3 and report["compared"] == 4


def test_a_chain_is_followed_to_its_newest_end():
    # 2015 and 2026 share too little, but each is a version of 2019's
    far = {n: f"第{n}條　本條於一一五年全文改寫，另定細則辦理，原規定不再適用。" for n in range(1, 6)}
    got, _ = newer_versions([v("a", RULE, text(), "2015-01-01"),
                             v("b", RULE, text(change={n: far[n] for n in (1, 2)}), "2019-01-01"),
                             v("c", RULE, text(change=far), "2026-01-01")])
    assert got == {"a": "c", "b": "c"}


def test_another_unit_s_copy_replaces_nothing():
    got, _ = newer_versions([v("a", RULE, text(), "2019-01-01"), v("b", RULE, text(), "2025-01-01", unit="工業科技教育學系")])
    assert got == {}


def test_two_documents_on_one_template_with_other_titles_stay_apart():
    physics = text().replace("停放", "修習物理")
    biology = text().replace("停放", "修習生物")
    got, _ = newer_versions([v("p", "中等學校自然科學領域物理專長課程架構", physics, "2022-12-15"),
                             v("b", "中等學校自然科學領域生物專長課程架構", biology, "2023-06-06")])
    assert got == {}


def test_what_cannot_age_or_lead_or_is_of_one_day_is_left():
    older, newer = v("a", RULE, text(), "2019-01-01"), v("b", RULE, text(), "2025-01-01")
    assert newer_versions([v("a", RULE, text(), "2019-01-01", may_age=False), newer])[0] == {}  # expires already
    assert newer_versions([older, v("b", RULE, text(), "2025-01-01", may_lead=False)])[0] == {}  # minutes, say
    assert newer_versions([older, v("b", RULE, text(), "2019-01-01")])[0] == {}  # which is newer cannot be told


def test_two_cohorts_stay_apart_and_one_cohort_s_versions_do_not():
    c111, c112 = frozenset({(111, True)}), frozenset({(112, False)})
    assert newer_versions([v("a", RULE, text(), "2024-08-14", cohorts=c111),
                           v("b", RULE, text(), "2026-09-02", cohorts=c112)])[0] == {}
    assert newer_versions([v("a", RULE, text(), "2024-08-14", cohorts=c111),
                           v("b", RULE, text(), "2026-09-02", cohorts=c111)])[0] == {"a": "b"}


def test_a_chapter_is_no_version_of_its_handbook():
    handbook = text() + "\n" + text().replace("停放", "申請").replace("拖吊", "審核") * 2
    got, _ = newer_versions([v("a", RULE, text(drop=4), "2024-06-14"), v("b", RULE, handbook, "2024-06-20")])
    assert got == {}


def test_a_title_that_says_nothing_asks_for_more_alike_texts():
    assert newer_versions([v("a", "114年", text(), "2025-02-07"), v("b", "114年", text(), "2025-02-24")])[0] == {
        "a": "b"}
    half = text(change={n: f"第{n}條　另行公告。" for n in range(1, 4)})
    assert newer_versions([v("a", "公告.pdf", text(), "2025-02-07"), v("b", "公告.pdf", half, "2025-02-24")])[0] == {}
    assert newer_versions([v("a", RULE, text(), "2025-02-07"), v("b", RULE, half, "2025-02-24")])[0] == {"a": "b"}


def test_title_words_keep_what_names_the_document():
    assert title_words("高師大車管辦法1040304行政會議修正公告版") == "車管辦法"
    assert title_words("學生請假規則（113學年度第1學期第2次校務會議修正通過）") == "學生請假規則"
    assert title_words("110_碩專班_附件8低收入戶或中低收入戶報名費減免申請表.pdf") == "碩專班附件低收入戶或中低收入戶報名費減免申請表"


# ---------------------------------------------------------------- through the build

A_OLD, A_NEW = tc.ACA + "newsdetail.aspx?nid=1&gi=2", tc.ACA + "newsdetail.aspx?nid=2&gi=2"
F_OLD, F_NEW = tc.ACA + "f/old/rule.pdf", tc.ACA + "f/new/rule.pdf"


def test_the_build_lets_the_older_version_expire_and_names_the_newest(tmp_path):
    aca = tc.site_input(tmp_path / "aca", tc.ACA_SITE, "教务处", [
        {"kind": "newsdetail", "url": A_OLD, "title": "公告修正車輛管理辦法", "text": "請見附件。", **tc.dated("2019-07-31")},
        {"kind": "newsdetail", "url": A_NEW, "title": "公告修正車輛管理辦法", "text": "請見附件。", **tc.dated("2026-08-04")},
        {"kind": tc.PDF, "url": F_OLD, "title": RULE + ".pdf", "text": text(), "linked": A_OLD},
        {"kind": tc.PDF, "url": F_NEW, "title": RULE + ".pdf", "text": text(change=NEW), "linked": A_NEW}])
    out = tmp_path / "db" / "x.db"
    report = tm.run(tm.tree_files(tmp_path / "tree"), out, inputs=[aca])
    conn = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    try:
        got = {r[0]: r[1:] for r in conn.execute("SELECT doc_id, expires, valid_ay, newer_doc_id FROM docs")}
        old, new = tc.doc_id(F_OLD), tc.doc_id(F_NEW)
        assert got[old] == (1, 107, new)  # a rule (fixed words): it expires for being replaced alone; 107 to 07-31
        assert got[new] == (0, 115, None)
        assert report.validity["superseded"]["older"] == 1 and report.validity["superseded"]["by_kind"] == {
            "attachment": 1}
        assert report.validity["expires"]["attachment"] == 1  # counted with the others that expire
        # hybrid's own discount, nothing new: by its age, the newest untouched
        assert validity(conn, [old, new], date(2026, 11, 30), 0.85) == {old: 0.85 ** ((date(2026, 11, 30)
                                                                                       - date(2019, 7, 31)).days / 365)}
    finally:
        conn.close()


def test_a_read_of_the_older_version_names_the_newest(tmp_path):
    aca = tc.site_input(tmp_path / "aca", tc.ACA_SITE, "教务处", [
        {"kind": "newsdetail", "url": A_OLD, "title": "公告修正車輛管理辦法", "text": "請見附件。", **tc.dated("2019-07-31")},
        {"kind": "newsdetail", "url": A_NEW, "title": "公告修正車輛管理辦法", "text": "請見附件。", **tc.dated("2026-08-04")},
        {"kind": tc.PDF, "url": F_OLD, "title": RULE + ".pdf", "text": text(), "linked": A_OLD},
        {"kind": tc.PDF, "url": F_NEW, "title": RULE + ".pdf", "text": text(change=NEW), "linked": A_NEW}])
    out = tmp_path / "db" / "x.db"
    tm.run(tm.tree_files(tmp_path / "tree"), out, inputs=[aca])
    conn = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        old, new = tc.doc_id(F_OLD), tc.doc_id(F_NEW)
        row = conn.execute("SELECT * FROM docs WHERE doc_id = ?", (old,)).fetchone()
        assert respond._header(conn, row, date(2026, 11, 30))["newer_version"] == {
            "id": new, "title": RULE + ".pdf", "date": "2026-08-04"}
        row = conn.execute("SELECT * FROM docs WHERE doc_id = ?", (new,)).fetchone()
        assert "newer_version" not in respond._header(conn, row, date(2026, 11, 30))
        assert "newer_version" in respond.LEAN_KEYS  # a 片段 row says it too
    finally:
        conn.close()
    bare = sqlite3.connect(":memory:")  # a library built before 11-30
    bare.row_factory = sqlite3.Row
    bare.execute("CREATE TABLE docs (doc_id TEXT)")
    bare.execute("INSERT INTO docs VALUES ('d1')")
    assert respond._newer(bare, bare.execute("SELECT * FROM docs").fetchone()) is None
