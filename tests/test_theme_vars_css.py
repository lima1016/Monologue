"""Task 1(레트로 테마의 기반): tokens.css의 :root에 새로 추가한 6개 변수
(--font-display, --font-mono, --border-w, --shadow-hard, --label-case,
--label-spacing)가 기존 모습과 같은 기본값으로 들어 있는지, 그리고
components.css/base.css의 대표 선언이 실제로 그 변수를 쓰는지 확인한다.

기존 6개 테마의 계산된 스타일이 한 픽셀도 바뀌면 안 된다는 제약은 "기본값이
지금 값과 같다"는 사실 하나로 보장된다 -- 이 파일은 그 전제만 지킨다. 값 자체의
시각적 결과(대비 등)는 tests/test_themes_css.py가 이미 맡고 있다.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ROOT / "static" / "css" / "tokens.css"
BASE = ROOT / "static" / "css" / "base.css"
COMPONENTS = ROOT / "static" / "css" / "components.css"


def _read(path):
    # Windows autocrlf 체크아웃이 \r\n 을 줄 수 있다.
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def _find_rule_body(css, selector):
    """selector가 (다른 선택자의 일부가 아니라) 그 자체로 한 규칙을 여는 자리의
    '{ ... }' 블록 내용을 돌려준다 (여러 번 있으면 첫 번째). 앞이 규칙의 끝(`}`)
    이거나 파일 시작이어야 매치되므로, `.status button {` 같은 자손 선택자는
    `button` 단독 규칙과 헷갈리지 않는다. 중첩 블록이 없는 평범한 CSS라 가정하고
    중괄호 깊이만 센다."""
    m = re.search(r"(?:\A|\})\s*" + re.escape(selector) + r"\s*\{", css)
    assert m, f"no standalone `{selector}` rule found"
    open_ = m.end() - 1
    depth, i = 1, open_ + 1
    while depth:
        depth += {"{": 1, "}": -1}.get(css[i], 0)
        i += 1
    return css[open_ + 1:i - 1]


def _decls(body):
    out = {}
    for d in body.split(";"):
        if ":" in d:
            name, value = d.split(":", 1)
            out[name.strip()] = " ".join(value.split())
    return out


def _root_vars():
    css = _strip_comments(_read(TOKENS))
    return _decls(_find_rule_body(css, ":root"))


ROOT_VARS = _root_vars()

# spec §2 표의 기본값 -- 기존 6개 테마가 지금 보이는 값과 같아야 한다.
NEW_DEFAULTS = {
    "--font-display": "var(--font-sans)",
    "--font-mono": 'ui-monospace, "D2Coding", monospace',
    "--border-w": "1px",
    "--shadow-hard": "none",
    "--label-case": "none",
    "--label-spacing": "normal",
}


@pytest.mark.parametrize("name,value", NEW_DEFAULTS.items(), ids=list(NEW_DEFAULTS))
def test_new_var_is_in_root_with_its_default_value(name, value):
    assert name in ROOT_VARS, f"{name} missing from tokens.css :root"
    assert ROOT_VARS[name] == value, (
        f"{name} is {ROOT_VARS[name]!r}, expected {value!r} (must match the current look)"
    )


# 대표 3곳: 헤더 로고/h1이 쓰는 제목 글꼴, 카드 하나의 테두리 두께, 버튼(기본
# 부품, .mic를 포함한 모든 <button>이 여기서 물려받는다)의 테두리 두께.
REPRESENTATIVE_SWAPS = [
    ("h1 font-family", BASE, "h1", "font-family", "var(--font-display)"),
    (".report-card border", COMPONENTS, ".report-card", "border", "1px solid var(--line)".replace("1px", "var(--border-w)")),
    ("button border", COMPONENTS, "button", "border", "var(--border-w) solid var(--line)"),
]


@pytest.mark.parametrize(
    "label,path,selector,prop,expected",
    REPRESENTATIVE_SWAPS,
    ids=[s[0] for s in REPRESENTATIVE_SWAPS],
)
def test_representative_declaration_uses_the_new_variable(label, path, selector, prop, expected):
    css = _strip_comments(_read(path))
    body = _find_rule_body(css, selector)
    decls = _decls(body)
    assert prop in decls, f"`{selector}` has no {prop} declaration in {path.name}"
    assert decls[prop] == expected, f"`{selector}` {prop} is {decls[prop]!r}, expected {expected!r}"
