"""화면 테마(기본/숲/바다/보라/먹/하양) x 밝기(밝게/어둡게)를 tokens.css에서
직접 풀어 보고, 기본 팔레트가 지키는 대비 규칙을 12가지 조합 모두에 적용한다.
레트로 테마 7개(static/css/themes/<id>.css)는 밝기가 하나로 정해져 있어
그 한 벌만 같은 규칙으로 잰다.

브라우저 없이 확인할 수 있는 것은 여기까지다: 각 조합에서 어떤 값이 이기는지
(선택자와 순서), 그 값들의 WCAG 대비. 눈으로 보는 확인은 이 테스트가 대신하지
못한다.
"""
import math
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ROOT / "static" / "css" / "tokens.css"
INDEX = ROOT / "static" / "index.html"
SETTINGS_JS = ROOT / "static" / "js" / "settings.js"

COMPONENTS = ROOT / "static" / "css" / "components.css"
THEME_DIR = ROOT / "static" / "css" / "themes"

THEMES = ["forest", "sea", "lavender", "ink", "white"]
ALL_THEMES = ["default", *THEMES]
# Retro themes and the one brightness each is fixed at (spec §1/§3). They have
# no dark copy, so they sit outside the light/dark matrix below.
RETRO = {
    "hardware": "light", "terminal": "dark", "pixel": "dark", "brutal": "light",
    "retro-os": "light", "y2k": "light", "riso": "light",
}
MEDIA_DARK = "(prefers-color-scheme: dark)"


def _read(path):
    # Windows autocrlf 체크아웃이 \r\n 을 줄 수 있다.
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _rules(css):
    """[(media or None, selector, {name: value})] in source order."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, i = [], 0

    def parse(body, media):
        j = 0
        while True:
            open_ = body.find("{", j)
            if open_ < 0:
                return
            head = body[j:open_].strip()
            depth, k = 1, open_ + 1
            while depth:
                depth += {"{": 1, "}": -1}.get(body[k], 0)
                k += 1
            inner = body[open_ + 1:k - 1]
            if head.startswith("@media"):
                parse(inner, head[len("@media"):].strip())
            else:
                decls = {}
                for d in inner.split(";"):
                    if ":" in d:
                        name, value = d.split(":", 1)
                        decls[name.strip()] = " ".join(value.split())
                out.append((media, head, decls))
            j = k

    parse(css, None)
    return out


RULES = _rules(_read(TOKENS))
RETRO_RULES = {t: _rules(_read(THEME_DIR / f"{t}.css")) if (THEME_DIR / f"{t}.css").exists() else [] for t in RETRO}


def _block(selector, media=None, rules=None):
    """Every declaration made under exactly this selector, later ones winning
    -- `:root[data-mode="dark"]` is written as two rules (color-scheme, and
    the forced-dark palette)."""
    found = [d for m, s, d in (RULES if rules is None else rules) if s == selector and m == media]
    assert found, f"no `{selector}` block (media={media})"
    merged = {}
    for d in found:
        merged.update(d)
    return merged


def _tokens(decls):
    return {k: v for k, v in decls.items() if k.startswith("--")}


def _has_block(selector, media=None):
    return any(s == selector and m == media for m, s, _ in RULES)


ROOT_LIGHT = _block(":root")
COLOUR_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\(")
# 기본 팔레트가 색으로 정의하는 모든 토큰 -- 그림자도 색이 들어 있으니 포함한다.
COLOUR_TOKENS = sorted(k for k, v in ROOT_LIGHT.items() if k.startswith("--") and COLOUR_RE.search(v))


def _dark_selectors(theme):
    """(media 안의 선택자, media 밖의 선택자) -- 자동+OS 다크 / 어둡게."""
    base = ":root" if theme == "default" else f':root[data-theme="{theme}"]'
    return f'{base}:not([data-mode="light"])', f'{base}[data-mode="dark"]'


def _retro_block(theme):
    return _block(f':root[data-theme="{theme}"]', rules=RETRO_RULES[theme])


def resolve(theme, mode):
    """Cascade the way the browser does for these selectors: each later/more
    specific block only ever adds to the one before, so source-order layering
    is exact here (the default dark blocks sit after every theme's light block,
    and each theme's dark block is more specific than the default's).

    A retro theme only has its fixed brightness: its file loads after
    tokens.css and its `:root[data-theme="<id>"]` ties the default dark
    blocks on specificity, so it wins on order over whatever they set."""
    tokens = dict(ROOT_LIGHT)
    if theme in RETRO:
        assert mode == RETRO[theme], f"{theme} is fixed at {RETRO[theme]}"
        if mode == "dark":
            tokens.update(_block(_dark_selectors("default")[0], MEDIA_DARK))
            tokens.update(_block(_dark_selectors("default")[1]))
        tokens.update(_retro_block(theme))
        return tokens
    if theme != "default":
        tokens.update(_block(f':root[data-theme="{theme}"]'))
    if mode == "dark":
        tokens.update(_block(_dark_selectors("default")[0], MEDIA_DARK))
        if theme != "default":
            tokens.update(_block(_dark_selectors(theme)[0], MEDIA_DARK))
    return tokens


# ---------- colour maths ----------

def _hex(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _rgb(value, over=None):
    value = value.strip()
    if value.startswith("#"):
        return _hex(value)
    m = re.fullmatch(r"rgba\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\)", value)
    assert m, f"can't read colour {value!r}"
    assert over is not None, f"{value!r} is translucent and needs a backdrop"
    r, g, b, a = (float(x) for x in m.groups())
    return tuple(a * c / 255 + (1 - a) * o for c, o in zip((r, g, b), over))


def _lum(c):
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _lab(c):
    lin = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    r, g, b = lin
    x = (r * .4124 + g * .3576 + b * .1805) / .95047
    y = r * .2126 + g * .7152 + b * .0722
    z = (r * .0193 + g * .1192 + b * .9505) / 1.08883
    f = lambda t: t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def delta_e(a, b):
    return math.dist(_lab(a), _lab(b))


def _c(tokens, name):
    return _rgb(tokens[name], over=_rgb(tokens["--bg"]))


# The six themes in both brightnesses, then each retro theme in its one.
COMBOS = [(t, m) for t in ALL_THEMES for m in ("light", "dark")] + list(RETRO.items())
ids = [f"{t}-{m}" for t, m in COMBOS]

# (foreground, background, minimum). The default palette's own rules -- see
# the comments beside its values in tokens.css.
CONTRAST_RULES = [
    ("--text", "--bg", 7),
    ("--text", "--surface", 7),
    ("--text-dim", "--bg", 4.5),
    ("--accent-ink", "--accent-soft", 4.5),
    ("--on-accent", "--accent", 4.5),
    ("--correct-ink", "--correct-bg", 4.5),
    ("--suggest-ink", "--suggest-bg", 4.5),
    ("--warn-ink", "--warn-bg", 4.5),
]


@pytest.mark.parametrize("theme,mode", COMBOS, ids=ids)
@pytest.mark.parametrize("fg,bg,minimum", CONTRAST_RULES, ids=[f"{f}-on-{b}" for f, b, _ in CONTRAST_RULES])
def test_contrast(theme, mode, fg, bg, minimum):
    t = resolve(theme, mode)
    ratio = contrast(_c(t, fg), _c(t, bg))
    assert ratio >= minimum, f"{theme}/{mode}: {fg} on {bg} is {ratio:.2f}:1, needs {minimum}:1"


@pytest.mark.parametrize("theme,mode", COMBOS, ids=ids)
def test_surface_is_visibly_distinct_from_bg(theme, mode):
    """The file's own history: 1.04:1 left .msg.bot as bare text on the page.
    New themes clear 1.08:1; the default light pair, measured the same way,
    is 1.068:1 and is held there rather than silently changed."""
    t = resolve(theme, mode)
    ratio = contrast(_c(t, "--surface"), _c(t, "--bg"))
    minimum = 1.065 if (theme, mode) == ("default", "light") else 1.08
    assert ratio >= minimum, f"{theme}/{mode}: --surface on --bg is {ratio:.3f}:1"


@pytest.mark.parametrize("theme,mode", COMBOS, ids=ids)
def test_correction_suggestion_and_accent_stay_apart(theme, mode):
    """Rose (fix this), green (another way to say it) and the accent (press
    this) must not blur into each other. Light compares the hues themselves;
    dark compares the inks, which are what the dark palette shows. CIE76
    delta-E >= 15 -- the default palette's accent/rose pair, the closest one it
    has, is 16."""
    t = resolve(theme, mode)
    names = ("--accent", "--correct", "--suggest") if mode == "light" else ("--accent", "--correct-ink", "--suggest-ink")
    cols = {n: _c(t, n) for n in names}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            d = delta_e(cols[a], cols[b])
            assert d >= 15, f"{theme}/{mode}: {a} and {b} are only delta-E {d:.1f} apart"


@pytest.mark.parametrize("theme", THEMES)
def test_every_theme_defines_every_colour_token_itself(theme):
    """No colour inherited from 기본: a theme that forgets one shows a stray
    terracotta instead of failing anywhere visible."""
    assert COLOUR_TOKENS, "found no colour tokens in :root"
    light = _block(f':root[data-theme="{theme}"]')
    dark = _block(_dark_selectors(theme)[0], MEDIA_DARK)
    for label, block in (("light", light), ("dark", dark)):
        missing = [n for n in COLOUR_TOKENS if n not in block]
        assert not missing, f"{theme} {label} block lacks {missing}"


@pytest.mark.parametrize("theme", ALL_THEMES)
def test_dark_applies_on_os_dark_unless_light_is_chosen(theme):
    """자동 + OS 다크 → dark; 밝게 must win over an OS in dark mode, so the
    media-query copy is guarded by :not([data-mode="light"])."""
    inside, _ = _dark_selectors(theme)
    assert _has_block(inside, MEDIA_DARK), (
        f"no `{inside}` inside @media {MEDIA_DARK} -- 밝게 would lose to a dark OS"
    )
    bare = ":root" if theme == "default" else f':root[data-theme="{theme}"]'
    assert not _has_block(bare, MEDIA_DARK), (
        f"`{bare}` inside the dark media query ignores data-mode=\"light\""
    )


@pytest.mark.parametrize("theme", ALL_THEMES)
def test_dark_chosen_outright_matches_the_os_dark_copy(theme):
    """어둡게 applies the same values with no media query; the two copies are
    written out twice, so they are held equal here."""
    inside, outside = _dark_selectors(theme)
    assert _tokens(_block(outside)) == _tokens(_block(inside, MEDIA_DARK))


def test_color_scheme_follows_the_chosen_brightness():
    assert ROOT_LIGHT.get("color-scheme") == "light dark"
    assert _block(':root[data-mode="light"]').get("color-scheme") == "light"
    assert _block(':root[data-mode="dark"]').get("color-scheme") == "dark"


def test_no_colour_is_defined_only_in_a_dark_block():
    light_names = set(ROOT_LIGHT)
    for media, selector, decls in RULES:
        if media == MEDIA_DARK or '[data-mode="dark"]' in selector:
            extra = {n for n in decls if n.startswith("--")} - light_names
            assert not extra, f"`{selector}` defines {extra}, which no light block does"


def test_theme_ids_agree_across_css_html_and_js():
    """The CSS, the pre-paint script in index.html, the swatches and
    settings.js must name the same themes."""
    html = _read(INDEX)
    js = _read(SETTINGS_JS)
    css_themes = sorted({m for m in re.findall(r'data-theme="([\w-]+)"', _read(TOKENS))})
    assert css_themes == sorted(THEMES)
    assert sorted(p.stem for p in THEME_DIR.glob("*.css")) == sorted(RETRO)
    for theme in [*ALL_THEMES, *RETRO]:
        assert f'data-theme-choice="{theme}"' in html, f"no swatch for {theme}"
        assert f"'{theme}'" in js, f"settings.js doesn't know {theme}"
    head = html[:html.index("</head>")]
    script = head.split("<script>", 1)[1].split("</script>", 1)[0]
    for theme in [*ALL_THEMES, *RETRO]:
        assert theme in script, f"pre-paint script doesn't accept {theme}"
    for theme, mode in RETRO.items():
        fixed = rf"'?{theme}'?\s*:\s*'{mode}'"
        assert re.search(fixed, script), f"pre-paint script doesn't fix {theme} at {mode}"
        assert re.search(fixed, js), f"settings.js doesn't fix {theme} at {mode}"


def test_pre_paint_script_runs_before_the_stylesheets():
    """No flash of 기본: the attributes must be on <html> before tokens.css
    applies, so the inline script sits above the first stylesheet link."""
    html = _read(INDEX)
    script = html.find("<script>")
    css = html.find('<link rel="stylesheet"')
    assert 0 <= script < css < html.index("</head>")


@pytest.mark.parametrize("theme", ALL_THEMES)
def test_swatch_shows_the_themes_own_light_colours(theme):
    html = _read(INDEX)
    m = re.search(rf'data-theme-choice="{theme}"[^>]*style="--sw-bg: (#[0-9a-f]+); --sw-accent: (#[0-9a-f]+);"', html)
    assert m, f"no swatch colours for {theme}"
    t = resolve(theme, "light")
    assert (m.group(1), m.group(2)) == (t["--bg"], t["--accent"])


# ---------- retro themes: one fixed brightness each ----------

RETRO_IDS = list(RETRO)


@pytest.mark.parametrize("theme", RETRO_IDS)
def test_retro_theme_defines_every_colour_token_and_its_scheme(theme):
    """Same rule as the six: no colour inherited from 기본 (or, for a dark
    one, from 기본's dark palette). color-scheme is the theme's own, so
    native widgets follow the fixed brightness."""
    block = _retro_block(theme)
    missing = [n for n in COLOUR_TOKENS if n not in block]
    assert not missing, f"{theme} lacks {missing}"
    assert block.get("color-scheme") == RETRO[theme]


@pytest.mark.parametrize("theme", RETRO_IDS)
def test_retro_theme_has_no_brightness_variants(theme):
    """Fixed brightness means one palette: nothing keyed on data-mode or the
    OS scheme."""
    css = re.sub(r"/\*.*?\*/", "", _read(THEME_DIR / f"{theme}.css"), flags=re.S)
    assert "data-mode" not in css
    assert "prefers-color-scheme" not in css


INKS = ["--correct-ink", "--suggest-ink", "--accent-ink"]


@pytest.mark.parametrize("theme", RETRO_IDS)
@pytest.mark.parametrize("ink", INKS)
def test_retro_inks_read_as_text_on_the_page_and_cards(theme, ink):
    """The inks are also plain text colours (the re-speak verdicts, the fixed
    sentence, the weak-point count), on the page and on cards -- so a retro
    palette can't keep them readable on their tinted backgrounds only."""
    t = resolve(theme, RETRO[theme])
    for bg in ("--bg", "--surface"):
        ratio = contrast(_c(t, ink), _c(t, bg))
        assert ratio >= 4.5, f"{theme}: {ink} on {bg} is {ratio:.2f}:1"


# 터미널 writes its prompts, labels and hints in the dim/faint greens, and
# they land on cards as well as on the page -- the mockup's #4F8A4A was
# 4.23:1 on its card colour. 픽셀's hints and faint text sit on the panel
# blue and the slate as well (its first faint grey was 2.94:1 there).
# 브루탈's placeholders and faint hints sit on the yellow page and the pale
# yellow as well as on white (its first faint grey was 3.99:1 on the yellow).
# 옛 맥's hints sit on the grey desktop as well as in its white windows (its
# first faint grey was 2.9:1 on the desktop).
# 에어로's hints sit on glass and on the sky itself (its first faint blue
# was 1.56:1 on the sky's top).
# 리소's faint blue labels the paper and the sunken paper (its first faint
# blue was 2.56:1 on the paper).
DIM_ON_CARDS = ["terminal", "pixel", "brutal", "retro-os", "y2k", "riso"]


@pytest.mark.parametrize("theme", DIM_ON_CARDS)
@pytest.mark.parametrize("fg", ["--text-dim", "--text-faint"])
@pytest.mark.parametrize("bg", ["--bg", "--surface", "--surface-sunken"])
def test_retro_dim_text_reads_on_page_and_cards(theme, fg, bg):
    t = resolve(theme, RETRO[theme])
    ratio = contrast(_c(t, fg), _c(t, bg))
    assert ratio >= 4.5, f"{theme}: {fg} on {bg} is {ratio:.2f}:1"


# 픽셀's mic is its own green key, not --accent, with the A printed on it.
def test_pixel_mic_label_reads_on_the_key():
    t = resolve("pixel", RETRO["pixel"])
    ratio = contrast(_c(t, "--on-mic"), _c(t, "--px-go"))
    assert ratio >= 4.5, f"pixel: mic A is {ratio:.2f}:1"


# 브루탈 prints two marks in page colours on its black: the BETTER tag
# (lime on ink) and the logo block (the yellow ground on ink); while the mic
# listens its glyph is the ink on the pink.
@pytest.mark.parametrize("fg,bg", [("--correct-bg", "--text"), ("--bg", "--text"),
                                   ("--accent-ink", "--accent-soft")])
def test_brutal_marks_read_on_their_blocks(fg, bg):
    t = resolve("brutal", RETRO["brutal"])
    ratio = contrast(_c(t, fg), _c(t, bg))
    assert ratio >= 4.5, f"brutal: {fg} on {bg} is {ratio:.2f}:1"


# 옛 맥's desktop is a 4px checker of two greys, and --bg is only their
# average: text that lands on the desktop has to read on the darker cell too.
@pytest.mark.parametrize("fg", ["--text", "--text-dim", "--text-faint"])
def test_retro_os_text_reads_on_both_checker_cells(fg):
    t = resolve("retro-os", RETRO["retro-os"])
    body = _block(':root[data-theme="retro-os"] body', rules=RETRO_RULES["retro-os"])
    cells = re.findall(r"#[0-9a-fA-F]{6}", body["background-image"])
    assert len(cells) == 2, body["background-image"]
    for cell in cells:
        ratio = contrast(_c(t, fg), _hex(cell))
        assert ratio >= 4.5, f"retro-os: {fg} on the checker's {cell} is {ratio:.2f}:1"


# 에어로's page is a sky gradient (a fixed layer), and --bg is only its
# middle: text that lands on the page has to read on every stop, the
# darkest #3FB6F5 at the top included.
@pytest.mark.parametrize("fg", ["--text", "--text-dim", "--text-faint"])
def test_y2k_text_reads_on_every_stop_of_the_sky(fg):
    t = resolve("y2k", RETRO["y2k"])
    sky = _block(':root[data-theme="y2k"] body::before', rules=RETRO_RULES["y2k"])["background"]
    stops = re.findall(r"#[0-9a-fA-F]{6}", sky.split("linear-gradient", 1)[1])
    assert len(stops) == 4, sky
    for stop in stops:
        ratio = contrast(_c(t, fg), _hex(stop))
        assert ratio >= 4.5, f"y2k: {fg} on the sky's {stop} is {ratio:.2f}:1"


# Its glass is white at 50-75% over that sky: text on it is measured over
# the worst case, the glass over #3FB6F5 -- the lime correction glass (its
# bottom stop, 85%) with the correction's ink.
@pytest.mark.parametrize("fg", ["--text", "--text-dim", "--text-faint", "--accent-ink"])
def test_y2k_text_reads_on_glass_over_the_darkest_sky(fg):
    t = resolve("y2k", RETRO["y2k"])
    glass = _rgb(t["--y2k-glass"], over=_hex("#3fb6f5"))
    ratio = contrast(_c(t, fg), glass)
    assert ratio >= 4.5, f"y2k: {fg} on glass is {ratio:.2f}:1"


def test_y2k_correction_reads_on_the_lime_glass():
    t = resolve("y2k", RETRO["y2k"])
    lime = _rgb("rgba(190, 245, 160, .85)", over=_hex("#3fb6f5"))
    ratio = contrast(_c(t, "--correct-ink"), lime)
    assert ratio >= 4.5, f"y2k: correction on the lime glass is {ratio:.2f}:1"


# The aqua capsule (primary, 보내기, the chosen tab) and your bubble print
# white over a gradient, not over --accent: every body stop must hold it.
@pytest.mark.parametrize("stop", ["--y2k-aqua-hi", "--y2k-aqua-lo", "--y2k-aqua-deep", "--y2k-aqua-press"])
def test_y2k_white_print_reads_on_every_aqua_stop(stop):
    t = resolve("y2k", RETRO["y2k"])
    ratio = contrast(_c(t, "--on-accent"), _c(t, stop))
    assert ratio >= 4.5, f"y2k: white on {stop} is {ratio:.2f}:1"


# 리소 prints in two inks on paper. Your line is the full pink overprinted
# on the paper (multiply) with the navy on it; HOST and the correction's
# labels are the pink as small print (the full ink is 2.74:1 on the paper);
# the FIXED! stamp and the listening mic are the paper out of the blue.
def _multiply(a, b):
    return tuple(x * y for x, y in zip(a, b))


def test_riso_navy_reads_on_the_pink_overprinted_on_the_paper():
    t = resolve("riso", RETRO["riso"])
    pink = _multiply(_c(t, "--rs-pink"), _c(t, "--bg"))
    ratio = contrast(_c(t, "--accent-ink"), pink)
    assert ratio >= 4.5, f"riso: your line is {ratio:.2f}:1"


@pytest.mark.parametrize("fg,bg", [("--rs-pink-ink", "--bg"), ("--on-accent", "--accent")])
def test_riso_marks_read_on_the_paper_and_the_blue(fg, bg):
    t = resolve("riso", RETRO["riso"])
    ratio = contrast(_c(t, fg), _c(t, bg))
    assert ratio >= 4.5, f"riso: {fg} on {bg} is {ratio:.2f}:1"


# The primary button in each of its states. components.css paints it
# --on-accent on --accent, and on hover --on-accent on --accent-ink -- a pair
# no palette rule measures, and 2.46:1 in 녹음기's colours. A retro theme that
# restyles the button is measured on what it actually sets. The cascade is
# modelled for these selectors only: the theme file loads after
# components.css, so its plain `:root[data-theme] button.primary` rule (0,3,1)
# ties components.css's hover (0,3,1) and wins on order -- whatever the theme
# sets on the idle button carries into hover unless the theme writes its own
# `:hover:not(:disabled)` rule. Themes join the list as their decoration
# lands.
PRIMARY_CHECKED = ["hardware", "terminal", "pixel", "brutal", "retro-os", "y2k", "riso"]
PRIMARY_STATES = {"idle": "", "hover": ":hover:not(:disabled)", "active": ":active:not(:disabled)"}


def _primary_rule(theme, state):
    want = f':root[data-theme="{theme}"] button.primary{PRIMARY_STATES[state]}'
    merged = {}
    for media, head, decls in RETRO_RULES[theme]:
        if media is None and want in [part.strip() for part in head.split(",")]:
            merged.update(decls)
    return merged


def _paint(tokens, value):
    m = re.fullmatch(r"var\((--[\w-]+)\)", value)
    return _c(tokens, m.group(1)) if m else _rgb(value)


def _primary_states(theme):
    idle = {"background": "var(--accent)", "color": "var(--on-accent)"}
    idle.update({k: v for k, v in _primary_rule(theme, "idle").items() if k in idle})
    hover = {"background": "var(--accent-ink)", "color": idle["color"]}
    hover.update({k: v for k, v in _primary_rule(theme, "idle").items() if k in hover})
    hover.update({k: v for k, v in _primary_rule(theme, "hover").items() if k in hover})
    active = dict(hover)  # a press happens under the pointer: hover still applies
    active.update({k: v for k, v in _primary_rule(theme, "active").items() if k in active})
    return {"idle": idle, "hover": hover, "active": active}


@pytest.mark.parametrize("theme", PRIMARY_CHECKED)
@pytest.mark.parametrize("state", list(PRIMARY_STATES))
def test_retro_primary_button_reads_in_every_state(theme, state):
    t = resolve(theme, RETRO[theme])
    paint = _primary_states(theme)[state]
    ratio = contrast(_paint(t, paint["color"]), _paint(t, paint["background"]))
    assert ratio >= 4.5, f"{theme}: primary {state} is {ratio:.2f}:1 ({paint})"


def test_primary_state_model_sees_the_default_hover():
    """The model above, on a theme that does not recolour the button (리소
    gives it only a rule and an offset), must come out as components.css's
    own colours -- else the test can't fail."""
    assert _primary_states("riso")["hover"] == {"background": "var(--accent-ink)", "color": "var(--on-accent)"}


# The keyboard focus ring: components.css draws `:focus-visible` in --accent
# (and #btn-resume's in --accent again, on an id). A theme may recolour the
# ring with its own `:root[data-theme="<id>"] :focus-visible` rule and, for
# the id, its own `#btn-resume:focus-visible`; otherwise the accent it is.

def _ring(theme, selector=":focus-visible"):
    want = f':root[data-theme="{theme}"] {selector}'
    colour = "var(--accent)"
    for media, head, decls in RETRO_RULES[theme]:
        if media is None and want in [part.strip() for part in head.split(",")] and "outline-color" in decls:
            colour = decls["outline-color"]
    return colour


@pytest.mark.parametrize("theme", RETRO_IDS)
@pytest.mark.parametrize("selector", [":focus-visible", "#btn-resume:focus-visible"])
@pytest.mark.parametrize("bg", ["--bg", "--surface"])
def test_retro_focus_ring_reads_on_the_page_and_cards(theme, selector, bg):
    t = resolve(theme, RETRO[theme])
    # For #btn-resume a theme's plain :focus-visible rule loses to
    # components.css's id rule, so only the theme's own id rule counts.
    ring = _ring(theme, selector)
    ratio = contrast(_paint(t, ring), _c(t, bg))
    assert ratio >= 3, f"{theme}: {selector} ring {ring} is {ratio:.2f}:1 on {bg}"


def test_focus_ring_model_sees_a_theme_that_recolours_it():
    assert _ring("hardware") == "var(--text)"
    assert _ring("pixel") == "var(--accent)"


# The leak check: every selector in a theme file sits under that theme.

def _selectors(css):
    """[(kind, text)] for every rule head: ("sel", selector) for style rules
    (recursing into @media/@supports), ("at", head) for any other at-rule."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []

    def walk(body):
        j = 0
        while True:
            open_ = body.find("{", j)
            if open_ < 0:
                return
            head = " ".join(body[j:open_].split())
            depth, k = 1, open_ + 1
            while depth:
                depth += {"{": 1, "}": -1}.get(body[k], 0)
                k += 1
            if head.startswith(("@media", "@supports")):
                walk(body[open_ + 1:k - 1])
            elif head.startswith("@"):
                out.append(("at", head))
            else:
                out.extend(("sel", part.strip()) for part in head.split(","))
            j = k

    walk(css)
    return out


def _leaks(theme, css):
    # Only the :root form: a bare [data-theme="<id>"] would also match the
    # scenario buttons, which carry a data-theme of their own.
    ok = f':root[data-theme="{theme}"]'
    bad = []
    for kind, text in _selectors(css):
        if kind == "sel" and not text.startswith(ok):
            bad.append(text)
        elif kind == "at" and not text.startswith(f"@keyframes {theme}-"):
            bad.append(text)
    return bad


def test_leak_check_catches_a_stray_rule():
    css = """:root[data-theme="pixel"] { --bg: #000; }
    /* .comment { } */
    :root[data-theme="pixel"] .msg, .msg.user, [data-theme="pixel"] .card { color: red; }
    @media (max-width: 600px) { .mic { width: 1px; } [data-theme="pixel"] .ok { x: y; } }
    @keyframes blink { from { opacity: 0; } }
    @keyframes pixel-blink { from { opacity: 0; } }"""
    assert _leaks("pixel", css) == [".msg.user", '[data-theme="pixel"] .card', ".mic",
                                   '[data-theme="pixel"] .ok', "@keyframes blink"]


@pytest.mark.parametrize("theme", RETRO_IDS)
def test_retro_theme_rules_stay_under_their_theme(theme):
    """A theme's decoration must not reach any other theme: every selector
    starts at `:root[data-theme="<id>"]`, and a
    keyframes name carries the theme id so two themes can't collide."""
    assert _leaks(theme, _read(THEME_DIR / f"{theme}.css")) == []


def test_theme_files_load_after_components():
    """Last of all: after tokens.css (a theme file's :root[data-theme] ties
    tokens.css's dark blocks on specificity, so it has to win on order) and
    after components.css, so a theme's decoration beats the component rule
    it restyles on order rather than by piling on specificity."""
    head = _read(INDEX).split("</head>", 1)[0]
    links = re.findall(r'<link rel="stylesheet" href="([^"]+)">', head)
    tokens, components = links.index("/css/tokens.css"), links.index("/css/components.css")
    assert tokens < components
    for theme in RETRO:
        href = f"/css/themes/{theme}.css"
        assert href in links, f"{href} is not linked"
        assert components < links.index(href), f"{href} is out of order"


@pytest.mark.parametrize("theme", RETRO_IDS)
def test_retro_swatch_shows_the_themes_own_colours(theme):
    html = _read(INDEX)
    m = re.search(
        rf'<button[^>]*class="swatch swatch-retro"[^>]*data-theme-choice="{theme}"[^>]*'
        rf'style="--sw-bg: (#[0-9a-f]+); --sw-fg: (#[0-9a-f]+); --sw-accent: (#[0-9a-f]+); --sw-font: [^"]+;"',
        html,
    )
    assert m, f"no retro swatch colours for {theme}"
    t = resolve(theme, RETRO[theme])
    assert m.groups() == (t["--bg"], t["--text"], t["--accent"])


RETRO_NAMES = {"hardware": "녹음기", "terminal": "터미널", "pixel": "픽셀", "brutal": "브루탈",
               "retro-os": "옛 맥", "y2k": "에어로", "riso": "리소"}


def test_retro_swatches_are_their_own_labelled_group():
    html = _read(INDEX)
    group = re.search(
        r'<div class="swatches swatches-retro" role="group" aria-label="레트로 테마">(.*?)</div>\s*<span class="seg"',
        html, flags=re.S)
    assert group, "no 레트로 테마 group just before the brightness buttons"
    for theme, name in RETRO_NAMES.items():
        assert re.search(rf'id="theme-{theme}"[^>]*>.*?{name}</span>\s*</button>', group.group(1), flags=re.S), theme


def test_fixed_brightness_note_always_holds_its_line():
    """The note's words come and go with the theme; its line doesn't, so
    choosing a retro theme never pushes the rest of the dialog down."""
    html = _read(INDEX)
    assert re.search(r'<p id="mode-fixed-note"[^>]*aria-live="polite"', html)
    rules = [d for _, s, d in _rules(_read(COMPONENTS)) if s == "#mode-fixed-note"]
    assert rules and "min-height" in rules[0], "#mode-fixed-note reserves no height"


# Decorative pseudo-content: the words and marks a theme prints itself (HOST,
# TAPE LOG, "//", a counter...) are ornament, and a screen reader should not
# read them into the message. Each one is written twice: plain, for engines
# without CSS alt text, then with an empty alt (`content: "X" / "";`), which
# a newer engine takes instead and keeps silent.

_CONTENT_DECL = re.compile(r'(?<![-\w])content\s*:\s*([^;{}]+?)\s*(?:;|\})')


def _unvoiced_content(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    bad = []
    for body in re.findall(r"\{([^{}]*)\}", css):
        values = _CONTENT_DECL.findall(body)
        silent = {v.rsplit("/", 1)[0].strip() for v in values if re.search(r'/\s*""$', v)}
        for v in values:
            if v in ('""', "none") or re.search(r'/\s*""$', v):
                continue
            if v not in silent:
                bad.append(v)
    return bad


def test_unvoiced_content_check_catches_a_spoken_label():
    css = """.a::before { content: "HOST"; content: "HOST" / ""; }
    .b::before { content: "YOU"; } .c::before { content: ""; } .d::after { content: none; }
    .e::before { content: counter(x, decimal-leading-zero); }"""
    assert _unvoiced_content(css) == ['"YOU"', "counter(x, decimal-leading-zero)"]


@pytest.mark.parametrize("theme", RETRO_IDS)
def test_retro_decorative_content_is_silent(theme):
    assert _unvoiced_content(_read(THEME_DIR / f"{theme}.css")) == []
