"""Spec 2026-11-29-mcp-pre-presentation-tweaks §二 (first batch, 11-30): a search answer carries less that repeats.
Copies are counted (the list is in fetch); a Chinese address reads as Chinese and fetch still finds it; coverage is a
short object; the notes are the don't-guess line and only what this answer needs; a written cohort is in the identity
line."""

from __future__ import annotations

import dataclasses
import json

import pytest

from nknu.retrieval import respond, server
from nknu.retrieval.respond import build_response, read_response, shown_url
from tests.retrieval.test_respond import TODAY, Tiny, hit, prose, result

ENCODED = "https://c.nknu.edu.tw/files/%E5%AD%B8%E7%94%9F%E8%AD%89%20%28%E8%A1%A8%29.pdf"
DECODED = "https://c.nknu.edu.tw/files/學生證%20%28表%29.pdf"


@pytest.fixture
def db(tmp_path):
    t = Tiny(tmp_path / "aca.db")
    yield t
    t.conn.close()


def sites(t: Tiny, n: int = 2) -> None:
    t.conn.executemany("INSERT INTO sites(site, name, unit, data_as_of, missing_pages, missing_files)"
                       " VALUES (?, ?, ?, ?, ?, ?)",
                       [(f"site{i}", f"網站{i}", "教務處", f"2026-11-2{i}", 10 + i, 3) for i in range(n)])
    t.conn.execute("UPDATE docs SET site='site0'")


# ---------------------------------------------------------------- addresses

def test_shown_url_decodes_utf8_letters_only():
    assert shown_url(ENCODED) == DECODED  # space and brackets stay escaped: the address stands whole in Markdown
    assert shown_url("https://a.tw/x?p=%2B%3D%26q%3F#%23") == "https://a.tw/x?p=%2B%3D%26q%3F#%23"
    assert shown_url("https://a.tw/%e5%ad%b8.pdf") == "https://a.tw/學.pdf"  # lower-case escapes too
    assert shown_url("https://a.tw/%A4%A4%A4%E5.pdf") == "https://a.tw/%A4%A4%A4%E5.pdf"  # Big5 bytes: not UTF-8
    assert shown_url("https://a.tw/%E3%80%80%E2%80%8B.pdf") == "https://a.tw/%E3%80%80%E2%80%8B.pdf"  # blank marks
    assert shown_url("https://a.tw/%E5%AD.pdf") == "https://a.tw/%E5%AD.pdf"  # a cut letter
    assert shown_url("https://a.tw/plain#按钮=宿舍") == "https://a.tw/plain#按钮=宿舍"


def test_answers_show_decoded_addresses_and_fetch_takes_them_back(db):
    db.doc("dP", prose(200), kind_class="page", url="https://c.nknu.edu.tw/%E5%85%AC%E5%91%8A/1")
    db.doc("dF", prose(300), kind_class="attachment", kind_raw="附件:pdf", url=ENCODED, parent_id="dP")
    db.conn.execute("INSERT INTO meta VALUES ('copies:dF', ?)",
                    (json.dumps([{"id": "dc", "url": "https://d.nknu.edu.tw/%E8%A1%A8.pdf"}]),))
    [row] = build_response(db.conn, result(hit("dF", [2])), today=TODAY)["results"]
    assert row["url"] == DECODED and row["parent"]["url"] == "https://c.nknu.edu.tw/公告/1"
    read = read_response(db.conn, DECODED, "", today=TODAY)
    assert read["id"] == "dF" and read["url"] == DECODED
    assert read["copies"][0]["url"] == "https://d.nknu.edu.tw/表.pdf"
    assert read_response(db.conn, ENCODED, "", today=TODAY)["id"] == "dF"  # the stored form still works
    assert read_response(db.conn, DECODED.replace("https", "http", 1), "", today=TODAY)["id"] == "dF"


def test_fetch_finds_a_decoded_address_whose_fragment_was_stored_raw(db):
    db.doc("dB", prose(200), url="https://c.nknu.edu.tw/%E5%AE%BF/menu#按钮=宿舍作業流程")
    assert read_response(db.conn, "https://c.nknu.edu.tw/宿/menu#按钮=宿舍作業流程", "", today=TODAY)["id"] == "dB"


# ---------------------------------------------------------------- copies

def test_search_counts_copies_and_fetch_lists_them(db):
    db.doc("dF", prose(300), kind_class="attachment", kind_raw="附件:pdf", url="https://c.nknu.edu.tw/a.pdf")
    copies = [{"id": "c1", "url": "https://x.nknu.edu.tw/a.pdf", "date": "2026-10-01", "date_kind": "published"},
              {"id": "c2", "url": "https://y.nknu.edu.tw/a.pdf"},
              {"id": "c3", "url": "https://c.nknu.edu.tw/a.doc", "format": "doc"},
              {"id": "c4", "url": "https://c.nknu.edu.tw/a.odt", "format": "odt"}]
    db.conn.execute("INSERT INTO meta VALUES ('copies:dF', ?)", (json.dumps(copies),))
    resp = build_response(db.conn, result(hit("dF", [1])), today=TODAY)
    [row] = resp["results"]
    assert "copies" not in row and row["copies_count"] == 2 and row["other_formats"] == ["DOC", "ODT"]
    assert not any("copies" in n for n in resp["notes"])  # what copies are is said by fetch, which lists them
    read = read_response(db.conn, "dF", "", today=TODAY)
    assert [c["id"] for c in read["copies"]] == ["c1", "c2", "c3", "c4"]
    assert respond.NOTE_COPIES in read["notes"] and respond.NOTE_FORMATS in read["notes"]


def test_a_document_without_copies_has_no_copy_fields(db):
    db.doc("dA", prose(300))
    [row] = build_response(db.conn, result(hit("dA", [1])), today=TODAY)["results"]
    assert "copies_count" not in row and "other_formats" not in row


# ---------------------------------------------------------------- coverage and notes

def test_coverage_is_a_short_object(db):
    db.doc("dA", prose(300))
    sites(db)
    resp = build_response(db.conn, result(hit("dA", [1]), ranking="hybrid"), today=TODAY)
    assert resp["coverage"] == {"sites": 2, "data_as_of": "2026-11-20～2026-11-21",
                                "not_fetched": {"pages": 21, "files": 6}}
    assert respond.coverage_words(resp["coverage"]) == (
        "收錄高師大 2 個網站的公開資料，資料截至 2026-11-20～2026-11-21；另有 21 個網頁、6 個附件沒抓到。")
    assert respond.coverage_words("舊的一句話") == "舊的一句話"


def test_an_everyday_answer_has_the_one_dont_guess_note(db):
    db.doc("dA", prose(300), ident=("2026-10-01", "published"))
    db.date("dA", "published", "2026-10-01")
    sites(db)
    resp = build_response(db.conn, result(hit("dA", [1]), ranking="hybrid"), today=TODAY)
    assert resp["notes"] == [respond.NOTE_RANKING_HYBRID_SITES]
    assert "不要推測" in respond.NOTE_RANKING_HYBRID_SITES and "換幾個說法" in respond.NOTE_RANKING_HYBRID_SITES
    assert respond.NOTE_DATES in read_response(db.conn, "dA", "", today=TODAY)["notes"]  # dates explained in fetch


def test_keyword_only_ranking_still_says_so(db):
    db.doc("dA", prose(300))
    sites(db)
    resp = build_response(db.conn, result(hit("dA", [1]), ranking="keyword"), today=TODAY)
    assert resp["notes"][0] == respond.NOTE_RANKING_SITES and "關鍵字" in resp["notes"][0]


def test_special_notes_come_only_when_their_case_arises(db):
    db.doc("dA", prose(300))
    db.doc("dB", prose(300), unit="總務處", grp="")
    sites(db)
    plain = build_response(db.conn, result(hit("dA", [1]), ranking="hybrid"), today=TODAY)
    assert respond.NOTE_BACKGROUND not in plain["notes"] and respond.NOTE_DOWNGRADED not in plain["notes"]
    bg = dataclasses.replace(hit("dA", [1]), background=True)
    assert respond.NOTE_BACKGROUND in build_response(db.conn, result(bg, ranking="hybrid"), today=TODAY)["notes"]
    other = build_response(db.conn, result(hit("dA", [1]), ranking="hybrid"), today=TODAY,
                           applied={"unit": {"unit": "教務處"}}, others=result(hit("dB", [2])))
    assert any("other_units" in n for n in other["notes"])


# ---------------------------------------------------------------- cohort in the identity line

def test_a_written_cohort_is_in_the_identity_line(db):
    db.doc("dR", prose(300), ident=("2024-09-01", "published"))
    db.date("dR", "published", "2024-09-01")
    db.applies("dR", cohort_from=113, raw="自113學年度起入學")
    db.doc("dE", prose(300))
    db.applies("dE", cohort_exact=112)
    db.applies("dE", cohort_exact=111)
    db.doc("dU", prose(300))
    db.applies("dU", unit="總務處")  # a unit only: nothing to add
    rows = build_response(db.conn, result(hit("dR", [1]), hit("dE", [2]), hit("dU", [3])), today=TODAY,
                          detail="snippet")["results"]
    assert rows[0]["identity"] == "教務處｜註冊組｜公告｜適用 113 學年度起入學｜發布 2024-09-01（公告頁日期欄）"
    assert "適用 111、112 學年度入學" in rows[1]["identity"]
    assert "適用" not in rows[2]["identity"]


# ---------------------------------------------------------------- what an agent is told before its first call

def test_the_texts_say_what_the_short_fields_mean_and_not_to_patch_answers():
    for text in (server.SEARCH_DESCRIPTION, server.SEARCH_HOW):
        assert "copies_count" in text and "fetch" in text
    for text in (server.INSTRUCTIONS, server.ORIENT_HOW):
        assert "過時" in text and "即時" in text and "不要推測" in text
