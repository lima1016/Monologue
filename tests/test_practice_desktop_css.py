"""The practice screens on a wide screen (docs/superpowers/specs/2026-09-19-monologue-desktop-layout-design.md,
Task 4, 시안 static/mock/session.html, shadowing.html, timed.html, leveltest.html):
the conversation beside a 360px panel with the mic under the conversation only,
shadowing's card larger in the same grid, 1분 말하기's question beside its
card and its result in two columns, the level test's card centred and only its
result in two columns -- and the 900px fold back to the phone's one column.
No suite renders CSS, so the rules are read."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS_DIR = ROOT / "static" / "css"


def _read(path):
    # The main tree checks out with autocrlf; compare on \n.
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


COMPONENTS = _read(CSS_DIR / "components.css")
TOKENS = _read(CSS_DIR / "tokens.css")
HTML = _read(ROOT / "static" / "index.html")


def _rule(selector, text=COMPONENTS):
    m = re.search(r"(?:^|\n)\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", text)
    assert m, f"no rule for {selector}"
    return m.group(1)


def _media_blocks(text, width):
    blocks = []
    for m in re.finditer(r"@media \(max-width: " + str(width) + r"px\) \{", text):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        blocks.append(text[m.end():i - 1])
    return blocks


def _block_with(width, selector):
    blocks = [b for b in _media_blocks(COMPONENTS, width) if re.search(r"(?:^|\n)\s*" + re.escape(selector) + r"\s*\{", b)]
    assert len(blocks) == 1, f"one {width}px block owns {selector}"
    return blocks[0]


def _section(sid):
    m = re.search(r'<section id="' + sid + r'".*?\n  </section>', HTML, re.S)
    assert m, sid
    return m.group(0)


def _no_motion_or_literal_colour(selectors, text=COMPONENTS):
    for sel in selectors:
        body = _rule(sel, text)
        for word in ("transform", "animation", "transition"):
            assert word not in body, (sel, word)
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgb|hsl", body), sel


# ---------- the conversation ----------

def test_the_session_fills_the_content_width_with_a_360px_panel():
    assert re.search(r"--session-side-w:\s*360px;", TOKENS)
    assert "max-width: var(--content-w)" in _rule("#session")
    grid = _rule(".session-grid")
    assert "grid-template-columns: minmax(0, 1fr) var(--session-side-w)" in grid
    assert "gap: var(--space-6)" in grid


def test_the_mic_dock_sits_under_the_conversation_only():
    # The dock is #session's own child (so on a phone it stays under the panel
    # too); on a wide screen it stops where the conversation column stops.
    session = _section("session")
    assert session.index('id="mic-dock"') > session.index('id="side-panel"')
    assert "margin-right: calc(var(--session-side-w) + var(--space-6))" in _rule("#mic-dock")


def test_a_session_with_no_panel_leaves_no_empty_track():
    assert "grid-template-columns: minmax(0, 1fr)" in _rule(".session-grid:has(> #side-panel[hidden])")
    assert "margin-right: 0" in _rule("#session:has(#side-panel[hidden]) #mic-dock")


def test_below_900px_the_session_is_the_old_narrow_grid_with_a_full_width_dock():
    fold = _block_with(900, ".session-grid")
    assert "max-width: 900px" in _rule("#session", fold)
    grid = _rule(".session-grid", fold)
    assert "grid-template-columns: 1fr var(--panel-w)" in grid and "gap: var(--space-4)" in grid
    assert "margin-right: 0" in _rule("#mic-dock", fold)


# ---------- shadowing ----------

def test_the_shadowing_line_is_larger_and_still_holds_two_lines():
    text = _rule(".shadow-text")
    assert "font-size: var(--text-2xl)" in text
    # The floor is in em: it grows with the type, so two lines are still held.
    assert "min-height: calc(2 * 1.6em)" in text
    assert "padding: var(--space-6)" in _rule(".shadow-card")


def test_both_button_rows_are_one_row_tall_when_wide_and_two_when_narrower():
    wide = _rule(".session-grid .shadow-actions")
    assert "grid-auto-flow: column" in wide and "grid-auto-columns: minmax(0, 1fr)" in wide
    assert "grid-template-columns: none" in wide
    narrower = _block_with(1100, ".session-grid .shadow-actions")
    back = _rule(".session-grid .shadow-actions", narrower)
    assert "grid-auto-flow: row" in back and "grid-template-columns: repeat(2, minmax(0, 1fr))" in back
    # The larger line goes back with the four-across row: a narrow column at
    # 27px would wrap a long line to a third row.
    assert "font-size: var(--text-xl)" in _rule(".shadow-text", narrower)
    assert "padding: var(--space-4)" in _rule(".shadow-card", narrower)


# ---------- 1분 말하기 ----------

def test_the_timed_screen_fills_the_content_width_with_the_question_beside_the_card():
    assert re.search(r"--timed-side-w:\s*\d+px;", TOKENS)
    assert "max-width: var(--content-w)" in _rule("#timed")
    card = _rule(".timed-card")
    assert "grid-template-columns: minmax(0, 1fr) var(--timed-side-w)" in card
    assert "align-items: start" in card
    head = _rule(".timed-head")
    assert "grid-column: 2" in head and "grid-row: 1" in head
    body = _rule(".timed-body")
    assert "grid-column: 1" in body and "grid-row: 1" in body and "min-width: 0" in body


def test_the_head_comes_first_in_the_markup_so_the_phone_reads_the_question_first():
    card = _section("timed")
    assert card.index('class="timed-head"') < card.index('class="timed-body"')


def test_the_timed_result_is_the_sentences_beside_the_native_answer():
    timed = _section("timed")
    review = timed[timed.index('id="timed-review"'):]
    side = review.index('class="timed-review-side"')
    for part in ('id="timed-native"', 'id="timed-actions"', 'id="timed-end-status"'):
        assert review.index(part) > side, part
    assert review.index('id="timed-lines"') < side
    body = _rule(".timed-review")
    assert "grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr)" in body
    assert "grid-column: 1 / -1" in _rule(".timed-status-row")
    side_rule = _rule(".timed-review-side")
    assert "display: grid" in side_rule and "gap: var(--space-4)" in side_rule


def test_every_timed_stage_keeps_its_floor():
    # Widened, not loosened: the shared floor is still there, at least as tall.
    # The wide floor is tall enough for the result's first frame (measured
    # 337px at 1570px), so grading does not start a step taller.
    assert "min-height: 22rem" in _rule(".timed-slot")
    assert "min-height: 18rem" in _rule(".timed-slot", _block_with(900, ".timed-card"))


def test_below_900px_the_timed_card_is_the_old_one_column():
    fold = _block_with(900, ".timed-card")
    assert "max-width: 640px" in _rule("#timed", fold)
    assert "grid-template-columns: minmax(0, 1fr)" in _rule(".timed-card", fold)
    assert "grid-column: auto" in _rule(".timed-head, .timed-body", fold)
    assert "grid-template-columns: minmax(0, 1fr)" in _rule(".timed-review", fold)


# ---------- 레벨 테스트 ----------

def test_the_test_card_stays_centred_at_720px_and_only_the_result_goes_wide():
    assert re.search(r"--lt-card-w:\s*720px;", TOKENS)
    assert "max-width: var(--content-w)" in _rule("#leveltest")
    card = _rule(".lt-card")
    assert "max-width: var(--lt-card-w)" in card and "margin: 0 auto" in card and "width: 100%" in card
    assert "max-width: none" in _rule(".lt-card:has(> #lt-result:not([hidden]))")


def test_the_result_body_is_two_columns():
    body = _rule(".lt-result-body")
    assert "grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr)" in body
    assert "align-items: start" in body
    cols = _rule(".lt-result-level, .lt-result-detail")
    assert "display: grid" in cols and "min-width: 0" in cols


def test_below_900px_the_result_is_one_column_in_the_old_order():
    fold = _block_with(900, ".lt-result-body")
    assert "max-width: 640px" in _rule("#leveltest", fold)
    assert "max-width: none" in _rule(".lt-card", fold)
    assert "grid-template-columns: minmax(0, 1fr)" in _rule(".lt-result-body", fold)
    assert "display: contents" in _rule(".lt-result-level, .lt-result-detail", fold)
    # The note and the app level came after the answers on a phone.
    assert "order: 1" in _rule(".lt-result-note, .lt-app-level", fold)


def test_the_level_test_slots_hold_no_place_for_the_sentence():
    lt = _section("leveltest")
    item = lt[lt.index('id="lt-item"'):lt.index('id="lt-answer"')]
    assert "lt-sentence" not in item and "lt-text" not in item


# ---------- all four ----------

def test_no_motion_and_no_literal_colours_on_the_new_rules():
    _no_motion_or_literal_colour((
        "#session", ".session-grid", "#mic-dock", ".session-grid:has(> #side-panel[hidden])",
        ".session-grid .shadow-actions", "#timed", ".timed-card", ".timed-head", ".timed-body",
        ".timed-review", ".timed-review-side", "#leveltest", ".lt-card", ".lt-result-body",
        ".lt-result-level, .lt-result-detail",
    ))
