"""카탈로그 조회. 모델도 DB도 부르지 않는 순수 함수만."""
from app import notes


def test_kinds_for_a_real_tag():
    got = notes.kinds("en", "시제")
    assert len(got) >= 2
    assert set(got[0]) == {"name", "rule", "examples"}


def test_kinds_for_something_that_is_not_an_error():
    # "없음" 은 문장이 이미 맞았다는 뜻이라 갈래가 없다.
    assert notes.kinds("en", "없음") == []
    assert notes.kinds("en", "조사") == []      # 일본어 태그
    assert notes.kinds("ko", "시제") == []      # 없는 언어
    assert notes.kinds("en", None) == []


def test_kind_is_one_based():
    first = notes.kinds("ja", "조사")[0]
    assert notes.kind("ja", "조사", 1) == first


def test_kind_out_of_range_is_none():
    n = len(notes.kinds("ja", "조사"))
    assert notes.kind("ja", "조사", 0) is None
    assert notes.kind("ja", "조사", n + 1) is None
    assert notes.kind("ja", "조사", -1) is None
    assert notes.kind("ja", "없음", 1) is None
    assert notes.kind("ja", "조사", "1") is None   # 숫자가 아니면 안 받는다


def test_choices_numbers_every_kind_from_one():
    line = notes.choices("en", "관사")
    names = [k["name"] for k in notes.kinds("en", "관사")]
    assert line.startswith(f"1) {names[0]}")
    for i, name in enumerate(names, start=1):
        assert f"{i}) {name}" in line
    assert notes.choices("en", "없음") == ""


def test_the_file_is_read_once():
    # 리포트마다 디스크를 다시 읽지 않는다.
    assert notes.kinds("en", "시제") is notes.kinds("en", "시제")
