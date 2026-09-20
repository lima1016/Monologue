"""오류 설명 카탈로그 조회. 모델도 DB도 부르지 않는 순수 함수만.

되풀이되는 설명 -- 시제란 무엇이고 관사를 언제 붙이는가 -- 은 학습자마다 다르지
않다. 매번 모델에게 쓰게 하면 느리고(초당 25~30토큰), 길어질수록 한국어에서
이탈한다. 한 번 써서 검수한 글을 꺼내 오면 0초이고 절대 흔들리지 않는다.
모델은 '이 문장이 그중 어느 갈래인가'만 고른다 -- 번호 하나라 샐 수가 없다.
"""
import json
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent / "data" / "feedback_notes.json"
_NOTES = json.loads(_PATH.read_text(encoding="utf-8"))
_EMPTY: list = []


def kinds(language, tag) -> list:
    """`tag` 가 틀어지는 갈래들. 없는 언어·태그·`없음` 이면 빈 목록.

    반환한 목록은 읽기 전용으로 다룬다 -- 파일을 한 번만 읽고 그대로 돌려준다."""
    return _NOTES.get(language, {}).get(tag) or _EMPTY


def kind(language, tag, number):
    """1-기반 번호로 갈래 하나. 범위 밖이거나 정수가 아니면 None.

    모델이 고르는 값이라 무엇이든 올 수 있다고 보고 거른다."""
    if not isinstance(number, int) or isinstance(number, bool):
        return None
    got = kinds(language, tag)
    if not 1 <= number <= len(got):
        return None
    return got[number - 1]


def choices(language, tag) -> str:
    """모델에게 보여줄 한 줄: `1) ... 2) ...`. 갈래가 없으면 빈 문자열."""
    got = kinds(language, tag)
    return " ".join(f"{i}) {k['name']}" for i, k in enumerate(got, start=1))
