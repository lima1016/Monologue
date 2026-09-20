"""The practice screens on a wide screen (docs/superpowers/specs/2026-09-19-monologue-desktop-layout-design.md,
Task 4, 시안 static/mock/session.html, shadowing.html, timed.html, leveltest.html):
the conversation beside a 360px panel with the mic under the conversation only,
shadowing's card larger in the same grid, 1분 말하기's question beside its
stages (the result drops it and takes the card), the level test's card centred
and only its result wide -- and the 900px fold back to the phone's one column.

No suite renders CSS, so the rules are read. Two things that reading can still
get wrong are guarded here: a rule is looked up outside the media blocks and
must be the only one of its name there (a later copy could cancel any floor
with every assertion below still green), and the markup is parsed into a tree,
so a `:has(> ...)` or a wrapper is checked by parentage rather than by where a
string happens to fall in the file."""
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS_DIR = ROOT / "static" / "css"


def _read(path):
    # The main tree checks out with autocrlf; compare on \n.
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


COMPONENTS = _read(CSS_DIR / "components.css")
TOKENS = _read(CSS_DIR / "tokens.css")
HTML = _read(ROOT / "static" / "index.html")


def _close(text, start):
    """The index just past the block whose `{` is at `start - 1`."""
    depth, i = 1, start
    while depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return i


def _without_media(text):
    out, i = [], 0
    while True:
        m = re.search(r"@media [^{]*\{", text[i:])
        if not m:
            out.append(text[i:])
            return "".join(out)
        out.append(text[i:i + m.start()])
        i = _close(text, i + m.end())


TOP_LEVEL = _without_media(COMPONENTS)


def _rule(selector, text=None):
    """The body of `selector`'s rule. Outside the media blocks by default, and
    there it has to be the only rule with that selector: a second one further
    down the file would win, and every assertion here would still pass."""
    where = TOP_LEVEL if text is None else text
    found = re.findall(r"(?:^|\n|\})\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", where)
    assert found, f"no rule for {selector}"
    if text is None:
        assert len(found) == 1, f"{len(found)} rules for {selector} outside the media blocks"
    return found[0]


def _media_blocks(text, width):
    blocks = []
    for m in re.finditer(r"@media \(max-width: " + str(width) + r"px\) \{", text):
        blocks.append(text[m.end():_close(text, m.end()) - 1])
    return blocks


def _block_with(width, selector):
    blocks = [b for b in _media_blocks(COMPONENTS, width)
              if re.search(r"(?:^|\n|\})\s*" + re.escape(selector) + r"\s*\{", b)]
    assert len(blocks) == 1, f"one {width}px block owns {selector}"
    return blocks[0]


def _at(selector, text=COMPONENTS):
    m = re.search(r"(?:^|\n|\})\s*" + re.escape(selector) + r"\s*\{", text)
    assert m, selector
    return m.start()


# ---------- the markup, as a tree ----------

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr"}


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = {"tag": "#root", "id": None, "cls": (), "children": [], "parent": None}
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        node = {"tag": tag, "id": a.get("id"), "cls": tuple((a.get("class") or "").split()),
                "children": [], "parent": self.stack[-1]}
        self.stack[-1]["children"].append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                return


_TREE = _Tree()
_TREE.feed(HTML)


def _walk(node=None):
    node = _TREE.root if node is None else node
    yield node
    for child in node["children"]:
        yield from _walk(child)


def _el(el_id):
    found = [n for n in _walk() if n["id"] == el_id]
    assert len(found) == 1, f"one #{el_id} in index.html, found {len(found)}"
    return found[0]


def _one_with_class(cls):
    found = [n for n in _walk() if cls in n["cls"]]
    assert len(found) == 1, f"one .{cls} in index.html, found {len(found)}"
    return found[0]


def _kids(node):
    return [c["id"] for c in node["children"]]


def _no_motion_or_literal_colour(selectors, text=None):
    for sel in selectors:
        body = _rule(sel, text)
        for word in ("transform", "animation", "transition"):
            assert word not in body, (sel, word)
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgb|hsl", body), sel
        assert not re.search(r"\b(?:red|blue|green|white|black|yellow|orange|purple|pink|gr[ae]y)\b",
                             body), sel


# ---------- the conversation ----------

def test_the_session_fills_the_content_width_with_a_360px_panel():
    assert re.search(r"--session-side-w:\s*360px;", TOKENS)
    session = _rule("#session")
    assert "max-width: var(--content-w)" in session
    # The panel narrows towards --panel-w near the fold, so widening the window
    # across 900px does not shrink the conversation column.
    assert "--session-side: clamp(var(--panel-w), 30vw, var(--session-side-w))" in session
    grid = _rule(".session-grid")
    assert "grid-template-columns: minmax(0, 1fr) var(--session-side)" in grid
    assert "gap: var(--space-6)" in grid


def test_the_mic_dock_sits_under_the_conversation_only():
    # The dock is #session's own child, a sibling of the grid -- not inside the
    # conversation column, where its margin would be counted twice. On a wide
    # screen it stops where the conversation column stops.
    assert _el("mic-dock")["parent"]["id"] == "session"
    assert "margin-right: calc(var(--session-side) + var(--space-6))" in _rule("#mic-dock")


def test_a_session_with_no_panel_leaves_no_empty_track():
    # Both rules are `:has(> #side-panel[hidden])` against the grid, so the
    # panel has to stay the grid's own child for either to fire.
    assert _el("side-panel")["parent"] is _one_with_class("session-grid")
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


def test_both_button_rows_are_four_across_when_wide_and_two_by_two_when_narrower():
    # Four fixed columns, not one column per button: three to listen and four
    # after the reveal would resize every button at the reveal. The listen row
    # simply leaves the fourth column empty, as the 시안 does.
    assert "grid-template-columns: repeat(4, minmax(0, 1fr))" in _rule(".session-grid .shadow-actions")
    narrower = _block_with(1200, ".session-grid .shadow-actions")
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in _rule(".session-grid .shadow-actions", narrower)
    # The larger line goes back with the four-across row: a narrow column would
    # wrap a long line to a third row.
    assert "font-size: var(--text-xl)" in _rule(".shadow-text", narrower)
    assert "padding: var(--space-4)" in _rule(".shadow-card", narrower)


def test_the_narrower_shadow_block_comes_after_the_wide_rule_so_it_wins():
    # Same specificity: moved above the base rule, four-across would apply at
    # every width, phones included.
    assert _at(".session-grid .shadow-actions") < _at("@media (max-width: 1200px)")


# ---------- 1분 말하기 ----------

def test_the_timed_screen_fills_the_content_width_with_the_question_beside_the_stages():
    assert re.search(r"--timed-side-w:\s*340px;", TOKENS)
    assert "max-width: var(--content-w)" in _rule("#timed")
    card = _rule(".timed-card")
    assert "grid-template-columns: minmax(0, 1fr) var(--timed-side-w)" in card
    assert "align-items: start" in card
    head = _rule(".timed-head")
    assert "grid-column: 2" in head and "grid-row: 1" in head
    body = _rule(".timed-body")
    assert "grid-column: 1" in body and "grid-row: 1" in body and "min-width: 0" in body


def test_the_head_comes_first_in_the_markup_so_the_phone_reads_the_question_first():
    card = _one_with_class("timed-card")
    classes = [c["cls"][0] for c in card["children"] if c["cls"]]
    assert classes == ["timed-head", "timed-body"]


def test_grading_and_the_result_take_the_card_and_the_question_steps_aside():
    # Held beside a 340px question, the result's second column falls under the
    # 331px two .btn-stable need side by side on any window below ~1240px, and
    # both button rows would wrap the moment grading started.
    shown = ".timed-card:has(> .timed-body > #timed-review:not([hidden]))"
    assert "grid-template-columns: minmax(0, 1fr)" in _rule(shown)
    assert "display: none" in _rule(shown + " .timed-head")
    # The selector is a child chain: the review has to stay the body's own
    # child, and the body the card's, or neither rule fires.
    assert _el("timed-review")["parent"] is _one_with_class("timed-body")
    assert _one_with_class("timed-body")["parent"] is _one_with_class("timed-card")
    # On a phone the card is one column anyway, so the question stays over the
    # result there, as it did before the desktop pass.
    fold = _block_with(900, ".timed-card")
    assert "display: grid" in _rule(shown + " .timed-head", fold)


def test_the_timed_result_is_the_sentences_beside_the_native_answer():
    review = _el("timed-review")
    side = _one_with_class("timed-review-side")
    assert side["parent"] is review
    # An empty wrapper with the three left as the review's own children would
    # auto-place them into the review grid and lose the second column.
    assert _kids(side) == ["timed-native", "timed-actions", "timed-end-status"]
    assert _el("timed-lines")["parent"] is review
    body = _rule(".timed-review")
    assert "grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr)" in body
    assert "grid-column: 1 / -1" in _rule(".timed-status-row")
    side_rule = _rule(".timed-review-side")
    assert "display: grid" in side_rule and "gap: var(--space-4)" in side_rule


def test_every_timed_stage_keeps_its_floor():
    # Widened, not loosened: the shared floor is still there, at least as tall.
    assert "min-height: 22rem" in _rule(".timed-slot")
    assert "min-height: 18rem" in _rule(".timed-slot", _block_with(900, ".timed-card"))
    # The rows inside the result's second column that fill in seconds later
    # each hold their own room, or the buttons under them would slide down.
    assert "min-height: calc(2 * 1.6em)" in _rule(".timed-native-text")
    assert "min-height: 1.55em" in _rule(".timed-native-status")
    assert "flex-wrap: wrap" in _rule(".timed-native-actions, .timed-actions")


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
    # A child combinator again: one more wrapper and the card stays at 720px.
    assert _el("lt-result")["parent"] is _el("lt-card")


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


# ---------- all four ----------

def test_no_motion_and_no_literal_colours_on_the_new_rules():
    _no_motion_or_literal_colour((
        "#session", ".session-grid", "#mic-dock", ".session-grid:has(> #side-panel[hidden])",
        "#session:has(#side-panel[hidden]) #mic-dock",
        ".session-grid .shadow-actions", ".shadow-card", ".shadow-text",
        "#timed", ".timed-card", ".timed-head", ".timed-body",
        ".timed-card:has(> .timed-body > #timed-review:not([hidden]))",
        ".timed-review", ".timed-review-side", ".timed-review-side > .timed-native",
        "#leveltest", ".lt-card", ".lt-card:has(> #lt-result:not([hidden]))",
        ".lt-result-body", ".lt-result-level, .lt-result-detail",
    ))


def test_no_motion_or_literal_colours_in_the_folds_either():
    for width, owner in ((1200, ".session-grid .shadow-actions"), (900, ".timed-card"),
                         (900, ".session-grid"), (900, ".lt-result-body")):
        block = _block_with(width, owner)
        for body in re.findall(r"\{([^}]*)\}", "{" + block + "}"):
            for word in ("transform", "animation", "transition"):
                assert word not in body, (width, owner, word)
