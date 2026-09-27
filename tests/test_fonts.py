"""폰트를 자체 호스팅한다는 결정을 지키는 계기.

CDN 링크로 되돌아가면 이 앱은 인터넷이 끊긴 날 멀쩡히 돌면서 글꼴만 맑은 고딕으로
떨어진다 -- 고치려던 문제가 조용히 되살아나는 실패 방식이고, 화면을 열어보지
않으면 아무도 모른다.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONTS_CSS = ROOT / "static" / "css" / "fonts.css"
FONT_FILE = ROOT / "static" / "fonts" / "PretendardVariable.woff2"
FONTS_DIR = ROOT / "static" / "fonts"
LICENSES_DIR = FONTS_DIR / "LICENSES"


def test_font_file_is_committed_and_real():
    assert FONT_FILE.exists(), "Pretendard woff2 가 static/fonts 에 없다"
    size = FONT_FILE.stat().st_size
    assert size > 100_000, f"폰트 파일이 너무 작다({size}B) -- 받다 만 것 아닌가"
    assert size < 2_500_000, f"폰트 파일이 {size}B -- 비정상적으로 크다. 받은 파일이 맞는지 확인할 것"


def test_fonts_css_is_self_hosted():
    text = FONTS_CSS.read_text(encoding="utf-8")
    assert "@font-face" in text
    assert "/fonts/PretendardVariable.woff2" in text
    assert "font-display: swap" in text
    for host in ("http://", "https://", "//cdn."):
        assert host not in text, f"폰트를 원격에서 받고 있다: {host}"


def _font_face_blocks(text):
    return re.findall(r"@font-face\s*\{([^}]*)\}", text)


def test_every_font_css_url_points_to_an_existing_file():
    """레트로 테마 7개가 쓰는 글꼴들(spec §5) -- fonts.css가 가리키는 파일이 실제로 있는지.

    링크만 있고 파일을 안 받았거나 경로를 잘못 적으면, 그 글꼴만 조용히 폴백으로
    떨어진다. 개발 중엔 캐시 때문에 눈치채기 어렵다.
    """
    text = FONTS_CSS.read_text(encoding="utf-8")
    urls = re.findall(r'url\("([^"]+)"\)', text)
    assert len(urls) >= 15, f"글꼴 파일 수가 예상보다 적다({len(urls)}) -- spec §5 전부 받았는지 확인"
    for url in urls:
        assert url.startswith("/fonts/"), f"static/fonts 밖을 가리킨다: {url}"
        path = ROOT / "static" / url.lstrip("/")
        assert path.is_file(), f"fonts.css가 가리키는 파일이 없다: {url}"


def test_every_font_file_is_referenced_by_fonts_css():
    """반대 방향 검사 -- static/fonts 에 받아놓고 fonts.css에 안 걸어둔 파일이 없는지."""
    text = FONTS_CSS.read_text(encoding="utf-8")
    referenced = {Path(u).name for u in re.findall(r'url\("([^"]+)"\)', text)}
    on_disk = {p.name for p in FONTS_DIR.glob("*.woff2")}
    orphans = on_disk - referenced
    assert not orphans, f"fonts.css가 쓰지 않는 글꼴 파일이 있다: {orphans}"


def test_every_font_family_has_a_licence_file():
    """OFL 폰트는 라이선스 텍스트를 같이 배포해야 한다 -- family 이름마다 텍스트 하나."""
    text = FONTS_CSS.read_text(encoding="utf-8")
    families = set()
    for block in _font_face_blocks(text):
        match = re.search(r'font-family:\s*"?([^;"\n]+?)"?\s*;', block)
        assert match, f"font-family가 없는 @font-face 블록: {block[:80]!r}"
        families.add(match.group(1).strip())
    assert len(families) >= 12, f"family 수가 예상보다 적다({len(families)})"
    for family in sorted(families):
        licence = LICENSES_DIR / f"{family}.txt"
        assert licence.is_file(), f"{family} 라이선스 파일이 없다: {licence}"
        assert licence.stat().st_size > 500, f"{family} 라이선스 텍스트가 너무 짧다(요약이 아니라 전문이어야 함)"
        assert "Open Font License" in licence.read_text(encoding="utf-8"), \
            f"{family} 라이선스 파일이 OFL 전문처럼 보이지 않는다"
