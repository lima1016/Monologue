import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "static" / "css")


def _all_css():
    # rglob: the retro themes in css/themes/ load with the rest, so a stray
    # animation or transform there has to meet the same rules. Sorted paths
    # put components.css ahead of themes/, so a rule looked up by its bare
    # selector below still finds the components.css original first.
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(CSS.rglob("*.css")))


def test_notice_floats_instead_of_pushing_the_page():
    css = _all_css()
    assert ".toast" in css and "position: fixed" in css.split(".toast", 1)[1].split("}", 1)[0]


def test_stability_utilities_exist():
    css = _all_css()
    for rule in (".is-invisible", ".skeleton", ".is-refreshing", ".screen-enter", "scrollbar-gutter: stable"):
        assert rule in css, rule


def _reduced_motion_blocks(css):
    """The declaration body of every `@media (prefers-reduced-motion: reduce)
    { ... }` block, found by brace counting so a nested rule's own `}`
    doesn't end a match early (the loose version of this test split on the
    first `}` and could match past the block's own close). There can be more
    than one such block in the combined CSS -- e.g. an existing one for
    `.thinking`/`.mic.listening` alongside the one this task adds -- so every
    occurrence of the marker is collected, not just the first."""
    marker = "prefers-reduced-motion: reduce"
    blocks = []
    pos = 0
    while True:
        idx = css.find(marker, pos)
        if idx == -1:
            break
        start = css.index("{", idx + len(marker)) + 1
        depth, i = 1, start
        while depth:
            if css[i] == "{":
                depth += 1
            elif css[i] == "}":
                depth -= 1
            i += 1
        blocks.append(css[start:i - 1])
        pos = i
    return blocks


def test_motion_is_switched_off_for_reduced_motion():
    css = _all_css()
    block = "\n".join(_reduced_motion_blocks(css))
    for selector in (".screen-enter", ".skeleton"):
        # The selector must appear in a rule inside the block, and that rule's
        # declarations must turn its animation off -- not merely mention the
        # selector's name somewhere in the block.
        assert selector in block, f"{selector} must be disabled under reduced motion"
        rule_start = block.index(selector)
        body_start = block.index("{", rule_start) + 1
        body_end = block.index("}", body_start)
        body = block[body_start:body_end]
        assert "animation: none" in body, f"{selector}'s reduced-motion rule must set animation: none"


def _rule_body(css, selector_with_brace):
    """The declaration body of the first rule whose selector text is exactly
    `selector_with_brace` (e.g. `.screen-enter {`), found by brace counting."""
    idx = css.index(selector_with_brace)
    body_start = idx + len(selector_with_brace)
    depth, i = 1, body_start
    while depth:
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
        i += 1
    return css[body_start:i - 1]


def _keyframes_body(css, name):
    marker = f"@keyframes {name}"
    idx = css.index(marker)
    body_start = css.index("{", idx + len(marker)) + 1
    depth, i = 1, body_start
    while depth:
        if css[i] == "{":
            depth += 1
        elif css[i] == "}":
            depth -= 1
        i += 1
    return css[body_start:i - 1]


def _animation_name(rule_body):
    m = re.search(r"animation(?:-name)?:\s*([\w-]+)", rule_body)
    assert m, f"no animation-name found in rule: {rule_body!r}"
    return m.group(1)


def test_screen_enter_keyframes_animate_opacity_only_not_transform():
    """A transform on `.screen-enter` (the screen element itself) makes it the
    containing block for any `position: fixed` descendant -- #report-wait
    lives inside #session -- and breaks `position: sticky` on any descendant
    too -- #mic-dock also lives inside #session. Both are dormant today (the
    session screen isn't wired to router.show() yet) but real in a browser
    and invisible to node tests, so screens fade with opacity only.

    `.toast` has no fixed/sticky descendants of its own, so it may still
    translate -- this test only constrains `.screen-enter`'s keyframes."""
    css = _all_css()
    screen_enter_name = _animation_name(_rule_body(css, ".screen-enter {"))
    screen_enter_body = _keyframes_body(css, screen_enter_name)
    assert "transform" not in screen_enter_body, (
        ".screen-enter's keyframes must not animate transform -- it would break "
        "fixed/sticky descendants of the screen it's applied to"
    )

    toast_name = _animation_name(_rule_body(css, ".toast {"))
    toast_body = _keyframes_body(css, toast_name)
    assert "transform" in toast_body, ".toast has no fixed/sticky descendants and may still translate"


def test_mic_hint_is_two_lines_tall_and_clamped():
    """#mic-hint never changes the dock's height (spec R6): two lines held
    open, two lines at most."""
    body = _rule_body(_all_css(), "#mic-hint {")
    assert "-webkit-line-clamp: 2" in body
    assert "display: -webkit-box" in body
    assert "overflow: hidden" in body
    assert "min-height: calc(2 * 1.55em)" in body


def test_chip_detail_opens_by_grid_rows_not_hidden():
    """The correction chip's detail eases open (spec R8): a grid row from 0fr
    to 1fr, its inner wrapper clipped, and its content fading in with it."""
    css = _all_css()
    detail = _rule_body(css, ".chip-detail {")
    assert "display: grid" in detail and "grid-template-rows: 1fr" in detail
    assert "transition: grid-template-rows" in detail
    assert "grid-template-rows: 0fr" in _rule_body(css, ".chip-detail.is-collapsed {")
    inner = _rule_body(css, ".chip-detail-inner {")
    assert "overflow: hidden" in inner and "opacity" in inner


def test_report_wait_fades_in_with_opacity_only():
    """#report-wait is itself position: fixed; its fade is opacity alone."""
    css = _all_css()
    name = _animation_name(_rule_body(css, ".report-wait {"))
    frames = _keyframes_body(css, name)
    assert "opacity" in frames and "transform" not in frames


REFRESHED_CARDS = ("#today-card", "#today-alt", "#review-home", "#leveltest-home", "#recommend", "#resume-card",
                   "#week-card", "#recent-themes-wrap", "#library-progress")


def test_refreshed_cards_ease_both_ways_and_only_dim_on_a_slow_reload():
    """The opacity transition sits on the cards themselves, so un-dimming eases
    back as well as dimming; the dim side waits 200ms so a fast local reload
    never visibly dims at all. The base rule is `:where(...)` (no specificity)
    so `.is-refreshing`'s transition-delay is not overruled by an id rule."""
    css = _all_css()
    marker = ":where(" + ", ".join(REFRESHED_CARDS) + ") {"
    assert "transition: opacity var(--dur-fast) ease" in _rule_body(css, marker)
    dim = _rule_body(css, ".is-refreshing {")
    assert "opacity: .55" in dim
    assert "transition-delay: 200ms" in dim
    assert "transition:" not in dim, "a shorthand here would reset the base rule's easing"


def test_dimmed_cards_do_not_take_clicks():
    """home.js sets `inert` on the dimmed cards; this is the belt."""
    assert "pointer-events: none" in _rule_body(_all_css(), ".is-refreshing {")


def test_refreshed_cards_do_not_transition_under_reduced_motion():
    block = "\n".join(_reduced_motion_blocks(_all_css()))
    marker = ".is-refreshing, :where(" + ", ".join(REFRESHED_CARDS) + ") {"
    body = _rule_body(block, marker)
    assert "transition: none" in body and "transition-delay: 0s" in body


def test_toast_sits_below_the_header_not_over_its_controls():
    """At the top of the page a toast at `top: var(--space-4)` covered the
    header's 설정 button. It is anchored just under the header's height,
    written in the same tokens the header is built from."""
    body = _rule_body(_all_css(), ".toast {")
    top = re.search(r"\btop:\s*([^;]+);", body)
    assert top, "the toast must be anchored by top"
    value = top.group(1)
    assert value.startswith("calc(") and "--space-4" in value and "--text-base" in value, value


def test_toast_close_button_is_at_least_24px():
    body = _rule_body(_all_css(), "#notice-close {")
    assert "min-width: 24px" in body and "min-height: 24px" in body


def test_toast_fades_out_when_leaving():
    """notify('') adds .is-leaving and hides the toast 150ms later (api.js)."""
    css = _all_css()
    assert "opacity: 0" in _rule_body(css, ".toast.is-leaving {")
    assert "transition: opacity var(--dur-fast)" in _rule_body(css, ".toast {")
    block = "\n".join(_reduced_motion_blocks(css))
    assert re.search(r"\.toast\s*\{[^}]*transition: none", block)


def test_resume_status_takes_the_subtitles_place_in_one_line():
    """#resume-status and #resume-sub are the two children of one line
    container, stacked in the same grid cell, so the loading line replaces the
    subtitle instead of adding a line to the card."""
    html = (CSS.parent / "index.html").read_text(encoding="utf-8")
    m = re.search(r'<div class="resume-line">\s*(<p id="resume-sub"[^>]*>[^<]*</p>)\s*'
                  r'(<p id="resume-status"[^>]*>[^<]*</p>)\s*</div>', html)
    assert m, "#resume-sub and #resume-status must share one .resume-line"
    assert "is-invisible" in m.group(2) and " hidden" not in m.group(2)
    css = _all_css()
    assert "display: grid" in _rule_body(css, ".resume-line {")
    assert "grid-area: 1 / 1" in _rule_body(css, ".resume-line > p {")


def test_resume_card_collapses_by_grid_rows_with_opacity():
    css = _all_css()
    card = _rule_body(css, "#resume-card {")
    assert "display: grid" in card and "grid-template-rows: 1fr" in card
    moving = _rule_body(css, ":where(#resume-card) {")
    for prop in ("grid-template-rows var(--dur-fast)", "opacity var(--dur-fast)", "margin-bottom var(--dur-fast)"):
        assert prop in moving, prop
    collapsed = _rule_body(css, "#resume-card.is-collapsed {")
    assert "grid-template-rows: 0fr" in collapsed and "opacity: 0" in collapsed
    assert "margin-bottom: calc(-1 * var(--space-4))" in collapsed, "the aside's gap must collapse too"
    clip = _rule_body(css, ".resume-clip {")
    assert "overflow: hidden" in clip and "min-height: 0" in clip
    block = "\n".join(_reduced_motion_blocks(css))
    assert re.search(r"#resume-card\s*\{[^}]*transition: none", block)


def test_replayed_bubbles_do_not_animate():
    """resumeSession marks the bubbles it replays; they appear at once."""
    body = _rule_body(_all_css(), ".msg.replayed {")
    assert "animation: none" in body


def test_resume_card_first_reveal_can_skip_the_slide():
    """home.js puts .no-motion on for the first paint's reveal only."""
    assert "transition: none" in _rule_body(_all_css(), "#resume-card.no-motion {")


def test_review_home_collapses_by_grid_rows_with_opacity_like_the_resume_card():
    """Task 4 addendum: #review-home must not pop -- it mirrors #resume-card's
    own collapse pattern (grid-rows 1fr <-> 0fr, clip, opacity), not `hidden`."""
    css = _all_css()
    card = _rule_body(css, "#review-home {")
    assert "display: grid" in card and "grid-template-rows: 1fr" in card
    moving = _rule_body(css, ":where(#review-home) {")
    for prop in ("grid-template-rows var(--dur-fast)", "opacity var(--dur-fast)", "margin-bottom var(--dur-fast)"):
        assert prop in moving, prop
    collapsed = _rule_body(css, "#review-home.is-collapsed {")
    assert "grid-template-rows: 0fr" in collapsed and "opacity: 0" in collapsed
    assert "margin-bottom: calc(-1 * var(--space-4))" in collapsed, "the column's gap must collapse too"
    clip = _rule_body(css, ".review-home-clip {")
    assert "overflow: hidden" in clip and "min-height: 0" in clip
    block = "\n".join(_reduced_motion_blocks(css))
    assert re.search(r"#review-home\s*\{[^}]*transition: none", block)


def test_review_home_first_reveal_can_skip_the_slide():
    """home.js's renderReviewHome passes `instant` through to setCollapsedShown,
    which puts .no-motion on for the first paint's reveal only."""
    assert "transition: none" in _rule_body(_all_css(), "#review-home.no-motion {")


def test_review_home_play_button_keeps_a_stable_width():
    """R7: ▶ 듣기 -> 음성 준비 중... on the home review card, same as the review
    card's own 듣기 button on my page."""
    body = _rule_body(_all_css(), ".review-home-actions .btn-stable {")
    assert "min-width: calc(" in body


def test_review_home_sits_right_after_today_alt_in_the_phone_order():
    """Task 4 addendum: on the <=880px phone layout #review-home slots in
    right after #today-alt, ahead of #resume-card and everything below it.
    (Two `@media (max-width: 880px)` blocks exist -- #report's own and
    #home's order fix-up -- so this searches the whole file for each
    selector's own `order:` declaration rather than picking one block.)"""
    css = _all_css()
    order = {}
    for selector in ("#today-alt", "#review-home", "#resume-card", "#week-card", "#recommend"):
        m = re.search(re.escape(selector) + r"\s*\{\s*order:\s*(\d+);", css)
        assert m, f"{selector} has no order in the phone breakpoint"
        order[selector] = int(m.group(1))
    assert order["#today-alt"] < order["#review-home"] < order["#resume-card"] \
        < order["#week-card"] < order["#recommend"]


def test_the_shadowing_card_holds_its_height_and_never_transforms():
    """Shadowing's line card changes stage in place: every row that changes
    holds a floor (the text two lines -- for Japanese at a line-height its ruby
    fits inside, plus the pronunciation line -- and the said block its rows),
    both button rows on one grid of a fixed number of columns (so the listen
    row and the reveal row are the same height and their buttons the same
    width), and no transform -- the dock under it must not move.

    The desktop pass gave the card a second, wider rule, so the columns are
    checked on every rule that sets them, not only on the first one."""
    css = _all_css()
    card = _rule_body(css, ".shadow-card {")
    assert "transform" not in card
    assert "min-height: calc(2 * 1.6em)" in _rule_body(css, ".shadow-text {")
    ja = _rule_body(css, '.shadow-text[data-lang="ja"] {')
    assert "line-height: 2.1" in ja
    assert "min-height: calc(2 * 2.1em" in ja
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in _rule_body(css, ".shadow-actions {")
    # A fixed count of columns, never auto-flow over however many buttons the
    # stage has: that would be three columns to listen and four after the
    # reveal, and every button would change width at the reveal.
    laying_out = [b for b in re.findall(r"\.shadow-actions\s*\{([^}]*)\}", css)
                  if "grid-template-columns" in b or "grid-auto-flow" in b or "grid-auto-columns" in b]
    assert len(laying_out) >= 2, "the phone rule and the wide one"
    for body in laying_out:
        assert re.search(r"grid-template-columns:\s*repeat\((?:2|4), minmax\(0, 1fr\)\)", body), body
        assert "grid-auto-flow" not in body, body
    assert "min-height:" in _rule_body(css, ".shadow-said {")


def test_the_listen_stages_guidance_borrows_the_answers_room():
    """The instruction shown before the learner speaks sits in the very cell
    the answer will fill, so the card is the same height in both stages. A row
    of its own would make the listen stage taller than the reveal and move the
    dock at every line."""
    css = _all_css()
    answer = _rule_body(css, ".shadow-answer {")
    assert "display: grid" in answer
    assert "grid-area: 1 / 1" in _rule_body(css, ".shadow-answer > * {")


def test_four_modes_go_two_by_two_on_a_phone():
    css = _all_css()
    phone = re.findall(r"@media \(max-width: 480px\)\s*\{(.*?)\n\}", css, re.S)
    assert any(re.search(r"\.modes\s*\{[^}]*grid-template-columns:\s*1fr 1fr", b) for b in phone)


def test_the_fifth_mode_takes_a_whole_row_on_a_phone():
    """1분 말하기 is the fifth card: in the phone's two-column grid it spans the
    last row instead of sitting in half of it beside a hole."""
    css = _all_css()
    phone = re.findall(r"@media \(max-width: 480px\)\s*\{(.*?)\n\}", css, re.S)
    assert any(re.search(r"\.modes \.mode:nth-child\(5\)\s*\{[^}]*grid-column:\s*1 / -1", b) for b in phone)


def test_the_question_list_holds_three_cards_and_never_transforms():
    """#pick-questions changes from words to placeholders to cards in place:
    the list keeps a floor of three cards and nothing in it moves by transform."""
    css = _all_css()
    assert "min-height: calc(3 *" in _rule_body(css, ".question-list {")
    for sel in (".question-list {", ".question-card {", "#pick-questions {", ".question-head {"):
        assert "transform" not in _rule_body(css, sel), sel
    assert "min-height:" in _rule_body(css, ".question-head {")


def test_header_buttons_do_not_wrap():
    assert re.search(r"\.status button\s*\{[^}]*white-space:\s*nowrap", _all_css())


def test_lang_sections_share_one_grid_cell():
    """Switching 언어 (settings.js: syncLanguageSections) must never resize the
    dialog -- both languages' sections sit in the same grid cell so it is
    always the taller one's height, and only .is-inactive changes which one
    is reachable."""
    css = _all_css()
    assert "display: grid" in _rule_body(css, ".lang-sections {")
    assert "grid-area: 1 / 1" in _rule_body(css, ".lang-sections > .lang-section {")
    inactive = _rule_body(css, ".lang-section.is-inactive {")
    assert "visibility: hidden" in inactive
    assert "display: none" not in inactive


def test_health_notice_fades_without_transform():
    """#health-notice (session.js: refreshHealth) replaces the old status
    dots. It overlays the header rather than pushing the page below it, and
    fades by opacity alone -- a transform here would read as the bar sliding
    in rather than the plain appear/disappear the header calls for.

    The fade is driven by a class (.is-shown), not the `hidden` attribute:
    base.css's `[hidden] { display: none !important }` always wins over a
    `.health-notice[hidden] { opacity: 0 }` rule, so that never actually
    faded -- it just snapped. It also carries no controls of its own, so
    pointer-events stays off in both states, or a shown-but-borderline bar
    could eat a click meant for the header underneath it."""
    css = _all_css()
    body = _rule_body(css, ".health-notice {")
    assert "position: absolute" in body or "position: sticky" in body
    assert "opacity" in body
    assert "transition" in body
    assert "transform" not in body
    assert "pointer-events: none" in body
    shown = _rule_body(css, ".health-notice.is-shown {")
    assert "opacity: 1" in shown
    assert "transform" not in shown
    assert ".health-notice[hidden] {" not in css


def test_stable_button_widths_budget_the_themes_own_border():
    """A .btn-stable width (and the skeleton that stands in for one) counts
    the button's two borders as 2 * var(--border-w), never a literal 2px: a
    retro theme's 3-4px border would otherwise eat into the label's room, and
    the key would grow a few pixels when its longer label arrives."""
    css = re.sub(r"/\*.*?\*/", "", _all_css(), flags=re.S)
    found = 0
    for head, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if not re.search(r"btn-stable|skel-btn", head):
            continue
        for prop, value in re.findall(r"(?:^|;)\s*((?:min-)?(?:width|height))\s*:\s*(calc\([^;]*)", body):
            found += 1
            assert not re.search(r"\+\s*2px\s*\)", value), f"{head.strip()} {prop}: {value}"
            assert "2 * var(--border-w)" in value, f"{head.strip()} {prop}: {value}"
    assert found >= 8


def test_level_line_reserves_room_for_the_themes_own_border():
    """Every .level-line reservation holds the small buttons' row, and that
    row's height counts the buttons' two borders as 2 * var(--border-w): with
    a literal 2px, a retro theme's 3-4px border made the loaded line taller
    than its skeleton and the page jumped when the level arrived."""
    css = re.sub(r"/\*.*?\*/", "", _all_css(), flags=re.S)
    found = 0
    for head, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        if not any(part.strip() == ".level-line" for part in head.split(",")):
            continue
        for value in re.findall(r"(?:^|;)\s*min-height\s*:\s*(calc\([^;]*)", body):
            found += 1
            assert not re.search(r"\+\s*2px\b", value), f"{head.strip()}: {value}"
            assert "2 * var(--border-w)" in value, f"{head.strip()}: {value}"
    assert found >= 3
