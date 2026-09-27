"""카탈로그 조회. 모델도 DB도 부르지 않는 순수 함수만."""
from app import notes


def test_kinds_for_a_real_tag():
    got = notes.kinds("en", "시제")
    assert len(got) >= 2
    assert set(got[0]) == {"name", "rule", "examples"}


def test_kinds_for_something_that_is_not_an_error():
    # "없음" 은 문장이 이미 맞았다는 뜻이라 갈래가 없다.
    # 빈 답은 ()다 -- 리스트가 아니라, process 전체가 공유하는 얼릴 수 없는 튜플.
    assert notes.kinds("en", "없음") == ()
    assert notes.kinds("en", "조사") == ()      # 일본어 태그
    assert notes.kinds("ko", "시제") == ()      # 없는 언어
    assert notes.kinds("en", None) == ()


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
    # bool은 int의 서브클래스라 isinstance(True, int)가 True다 -- 이 검사가
    # 없으면 True가 1로 새어 들어가 조용히 첫 갈래를 골라 버린다.
    assert notes.kind("ja", "조사", True) is None
    assert notes.kind("ja", "조사", 1.0) is None   # float도 정수가 아니다


def test_choices_numbers_every_kind_from_one():
    line = notes.choices("en", "관사")
    names = [k["name"] for k in notes.kinds("en", "관사")]
    assert line.startswith(f"1) {names[0]}")
    for i, name in enumerate(names, start=1):
        assert f"{i}) {name}" in line
    assert "\n" not in line   # "한 줄" -- 줄바꿈으로 갈래를 늘어놓으면 안 된다
    assert notes.choices("en", "없음") == ""


def test_the_file_is_read_once():
    # 리포트마다 디스크를 다시 읽지 않는다.
    assert notes.kinds("en", "시제") is notes.kinds("en", "시제")
