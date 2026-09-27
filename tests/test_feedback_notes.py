"""오류 설명 카탈로그의 내용 검증.

규칙과 예문은 사람이 한 번 써서 검수한 글이다. 모델이 매번 쓰는 것보다 정확하고,
안 쓰는 글은 중국어로 샐 수 없다 -- 그 대신 여기서 모양을 못박는다."""
import json
import re
from pathlib import Path

from app import prompts

NOTES = json.loads((Path(__file__).resolve().parent.parent / "data" / "feedback_notes.json")
                   .read_text(encoding="utf-8"))

HANGUL = re.compile(r"[가-힣]")
KANA = re.compile(r"[ぁ-んァ-ヴ]")
LATIN = re.compile(r"[A-Za-z]")


def _tags(language):
    return [t for t in prompts.FEEDBACK_TAGS[language] if t != "없음"]


def test_every_tag_has_kinds():
    for language in ("en", "ja"):
        assert set(NOTES[language]) == set(_tags(language)), language
        for tag, kinds in NOTES[language].items():
            assert 2 <= len(kinds) <= 5, (language, tag, len(kinds))


def test_every_kind_has_a_name_a_rule_and_two_examples():
    for language, tags in NOTES.items():
        for tag, kinds in tags.items():
            for i, k in enumerate(kinds):
                where = (language, tag, i)
                assert set(k) == {"name", "rule", "examples"}, where
                assert k["name"].strip() and len(k["name"]) <= 40, where
                assert k["rule"].strip() and len(k["rule"]) <= 80, where
                assert len(k["examples"]) == 2, where
                assert all(e.strip() for e in k["examples"]), where


def test_the_name_and_the_rule_are_korean():
    for language, tags in NOTES.items():
        for tag, kinds in tags.items():
            for i, k in enumerate(kinds):
                for field in ("name", "rule"):
                    assert HANGUL.search(k[field]), (language, tag, i, field)


def test_the_examples_are_in_the_language_being_learnt():
    for language, tags in NOTES.items():
        want = LATIN if language == "en" else KANA
        for tag, kinds in tags.items():
            for i, e in enumerate(sum((k["examples"] for k in kinds), [])):
                assert want.search(e), (language, tag, i, e)
                # 예문에 한국어 설명을 섞지 않는다 -- 읽는 자리가 다르다.
                assert not HANGUL.search(e), (language, tag, i, e)


def test_no_markdown_and_no_emoji():
    blob = json.dumps(NOTES, ensure_ascii=False)
    for bad in ("**", "##", "`", "- [", "\\n-"):
        assert bad not in blob, bad
    assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿\U0001F1E6-\U0001F1FF]", blob)


def test_the_names_within_one_tag_are_distinct():
    for language, tags in NOTES.items():
        for tag, kinds in tags.items():
            names = [k["name"] for k in kinds]
            assert len(names) == len(set(names)), (language, tag, names)
