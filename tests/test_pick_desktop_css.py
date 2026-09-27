"""Theme picking on a wide screen (docs/superpowers/specs/2026-09-19-monologue-desktop-layout-design.md,
Task 3, 시안 static/mock/pick.html): the tabs and cards on the left, a panel on
the right that stays in view and names the choice over 시작, and the 900px fold
back to the phone's one column. No suite renders CSS, so the rules are read."""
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


def _fold():
    blocks = [b for b in _media_blocks(COMPONENTS, 900) if ".pick-body {" in b]
    assert len(blocks) == 1, "one 900px block owns the pick screen's fold"
    return blocks[0]


def _pick_section():
    m = re.search(r'<section id="pick".*?</section>', HTML, re.S)
    assert m
    return m.group(0)


def test_the_panel_holds_the_choice_and_everything_down_to_the_step_line_in_order():
    pick = _pick_section()
    order = ['id="pick-body"', 'id="pick-themes"', 'id="pick-side"', 'id="pick-choice"',
             'id="pick-questions"', 'id="wish-box"', 'id="btn-start"', 'id="start-status"']
    at = [pick.index(x) for x in order]
    assert at == sorted(at), "the phone's order is the markup's order"
    side = pick[pick.index('id="pick-side"'):]
    assert side.index('id="start-status"') < side.index("</div>\n    </div>\n  </section>")


def test_the_screen_fills_the_content_width_with_a_360px_panel():
    assert re.search(r"--pick-side-w:\s*360px;", TOKENS)
    assert "max-width: var(--content-w)" in _rule("#pick")
    body = _rule(".pick-body")
    assert "grid-template-columns: minmax(0, 1fr) var(--pick-side-w)" in body
    assert "align-items: start" in body, "a stretched panel could not stick"


def test_the_panel_stays_in_view_while_the_cards_scroll():
    side = _rule(".pick-side")
    assert "position: sticky" in side and "top: var(--space-4)" in side


def test_four_cards_a_row_beside_the_panel_three_when_narrower():
    assert "repeat(4, minmax(0, 1fr))" in _rule(".pick-body .theme-grid")
    narrower = [b for b in _media_blocks(COMPONENTS, 1100) if ".pick-body .theme-grid" in b]
    assert narrower and "repeat(3, minmax(0, 1fr))" in _rule(".pick-body .theme-grid", narrower[0])


def test_the_choice_rows_hold_their_height_whatever_they_say():
    title = _rule(".pick-choice-title")
    # height, not min-height: a floor would still let a long name grow the row.
    assert re.search(r"(?<![-\w])height: calc\(var\(--text-xl\) \* 1\.3\)", title) and "line-height: 1.3" in title
    assert "white-space: nowrap" in title and "text-overflow: ellipsis" in title
    desc = _rule(".pick-choice-desc")
    assert re.search(r"(?<![-\w])height: calc\(var\(--text-sm\) \* 1\.5 \* 2\)", desc) and "line-height: 1.5" in desc
    assert "-webkit-line-clamp: 2" in desc and "overflow: hidden" in desc
    # The guide line only changes colour, never size.
    assert _rule(".pick-choice.is-empty .pick-choice-title").strip() == "color: var(--text-dim);"


def test_the_questions_floor_is_two_lines_a_question_in_the_panel_and_one_on_a_phone():
    assert "var(--text-base) * 1.5 * var(--question-lines, 1)" in _rule(".question-list")
    assert "min-height: calc(var(--text-base) * 1.5 * var(--question-lines, 1))" in _rule(".question-card.skeleton .q")
    assert "--question-lines: 2" in _rule(".pick-side")
    assert "--question-lines: 1" in _rule(".pick-side", _fold())


def test_lesson_is_one_narrow_column():
    assert "max-width: 640px" in _rule("#pick.is-lesson")
    assert "grid-template-columns: minmax(0, 1fr)" in _rule("#pick.is-lesson .pick-body")


def test_below_900px_it_is_the_phones_one_column():
    fold = _fold()
    assert "max-width: 640px" in _rule("#pick", fold)
    body = _rule(".pick-body", fold)
    assert "flex-direction: column" in body and "align-items: stretch" in body
    assert "position: static" in _rule(".pick-side", fold)
    assert "display: none" in _rule(".pick-choice", fold)
    assert "repeat(auto-fill, minmax(200px, 1fr))" in _rule(".pick-body .theme-grid", fold)


def test_no_motion_and_no_literal_colours_on_the_new_rules():
    for sel in ("#pick", ".pick-body", ".pick-side", ".pick-choice", ".pick-choice-title",
                ".pick-choice-desc", ".pick-choice.is-empty .pick-choice-title"):
        body = _rule(sel)
        for word in ("transform", "animation", "transition"):
            assert word not in body, (sel, word)
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgb|hsl", body), sel


def test_in_1_minute_speaking_the_choice_keeps_to_its_name_so_start_stays_above_the_fold():
    # 1570x820: with the label and situations too, #start-status ended at 871px.
    m = re.search(r"#pick\.is-timed \.pick-choice > \.label,\s*#pick\.is-timed \.pick-choice-desc \{([^}]*)\}", COMPONENTS)
    assert m and "display: none" in m.group(1)
