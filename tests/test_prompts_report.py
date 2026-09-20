"""리포트 프롬프트가 모델에게 무엇을 보여주는가.

모델이 실제로 무엇을 답하는지는 tests/test_report_quality.py (-m engine) 가 본다.
여기서는 요청이 담고 있어야 할 것만 못박는다."""
from app import prompts

STATS = {
    "turns": 4, "wrong": 2, "ungraded": 0,
    "tags": {"시제": 1, "어휘": 1},
    "sentences": [
        {"said": "Last weekend I go to Busan.", "fixed": "Last weekend, I went to Busan.",
         "tag": "시제", "correction": "지난 주말 일이니 went 를 씁니다.", "suggestion": "I took the KTX."},
        {"said": "I felt very relax.", "fixed": "I felt really relaxed.",
         "tag": "어휘", "correction": "사람이 느끼는 상태는 relaxed 입니다.", "suggestion": ""},
    ],
    "good": [{"said": "The weather was really good."},
             {"said": "We ate a lot of seafood."}],
}


def _text(language="en", stats=STATS):
    return "\n".join(m["content"] for m in prompts.build_report_notes_messages(language, stats))


def test_the_system_turn_is_written_in_korean():
    system = prompts.build_report_notes_messages("en", STATS)[0]
    assert system["role"] == "system"
    assert "한국어" in system["content"]
    assert "마크다운" in system["content"]


def test_the_system_turn_is_actually_korean_not_just_mentions_the_word():
    """fix round 1, finding 7: the substring test above passes on an
    otherwise all-English prompt that happens to contain the word 한국어, and
    only ever checked "en". The exact twin for the feedback prompt
    (tests/test_prompts.py::test_feedback_system_prompt_is_written_in_korean)
    measures hangul density over the whole system prompt for BOTH languages --
    copied here rather than replacing the substring test above, which stays."""
    for language in ("en", "ja"):
        system = prompts.build_report_notes_messages(language, STATS)[0]["content"]
        hangul = sum(1 for ch in system if "가" <= ch <= "힣")
        assert hangul > 100, f"{language} report notes prompt is not Korean"


def test_each_wrong_sentence_is_numbered_with_its_kinds_to_choose_from():
    text = _text()
    # 번호와 문장이 같은 줄에서 짝지어져야 한다 -- 다음 태스크가 모델이 낸
    # kinds 배열을 stats["sentences"] 에 자리로 대응시키므로, 번호가 어긋나면
    # 엉뚱한 문장에 엉뚱한 설명이 붙어도 아무것도 터지지 않는다.
    assert "[1] 학생: Last weekend I go to Busan." in text
    assert "Last weekend, I went to Busan." in text
    # 갈래는 카탈로그에서 오고, 번호가 붙어 있어야 모델이 숫자로 답할 수 있다.
    assert "1) 지난 일을 현재형으로 말함" in text
    assert "[2] 학생: I felt very relax." in text


def test_the_right_sentences_are_numbered_too_so_good_can_be_picked_by_number():
    text = _text()
    # good 의 no 는 이 번호를 그대로 가리킨다 -- 어긋나면 학생이 하지 않은
    # 문장을 칭찬하게 된다.
    assert "[1] The weather was really good." in text
    assert "[2] We ate a lot of seafood." in text


def test_the_wrong_and_good_blocks_number_independently_from_one():
    # 하나의 카운터를 두 블록에 나눠 쓰면 good 쪽 번호가 밀린다 -- 이 기획에서
    # 조용히 잘못된 번호를 참조하게 되는 자리라 따로 못박는다.
    text = _text()
    assert "[1] 학생: Last weekend I go to Busan." in text
    assert "[1] The weather was really good." in text


def test_the_stored_explanation_is_not_re_asked_for():
    # correction 은 이미 있다. 모델에게 다시 쓰게 하면 느려지고 겹친다.
    text = _text()
    assert "지난 주말 일이니 went 를 씁니다." not in text


def test_a_session_with_nothing_wrong_still_asks_for_a_summary():
    stats = {**STATS, "wrong": 0, "tags": {}, "sentences": []}
    text = _text(stats=stats)
    assert "The weather was really good." in text


def test_japanese_gets_the_japanese_kinds():
    stats = {**STATS, "sentences": [
        {"said": "部屋で います。", "fixed": "部屋に います。", "tag": "조사",
         "correction": "", "suggestion": ""}]}
    text = _text("ja", stats)
    assert "1) は와 が를 잘못 고름" in text
    assert "관사" not in text


def test_the_system_turn_asks_for_the_learners_level():
    system = prompts.build_report_notes_messages("en", STATS)[0]
    assert "레벨" in system["content"]


def test_the_notes_prompt_hands_the_model_counts_rather_than_asking_it_to_count():
    # fix round 1, finding 6: ported from
    # tests/test_prompts.py::test_report_prompt_hands_the_model_counts_rather_than_asking_it_to_count
    # (removed as "no longer applies" when it was really a rewrite case --
    # build_report_notes_messages still emits the "{tag} {n}회" line).
    text = _text()
    assert "시제 1회" in text
    assert "어휘 1회" in text


def test_the_notes_prompt_says_no_tags_were_fixed_when_there_were_none():
    stats = {**STATS, "tags": {}, "sentences": []}
    text = _text(stats=stats)
    assert "이번 대화에서 고친 곳: 없음" in text


def test_the_notes_prompt_warns_against_reading_ungraded_turns_as_flawless():
    """The bug this guards: `wrong == 0` alone reads as a flawless session even
    when every grading call actually failed. The ungraded count and the
    caution against that reading must both reach the model.

    fix round 1, finding 2: ported unchanged (assertions and docstring) from
    tests/test_prompts.py::test_report_prompt_warns_against_reading_ungraded_turns_as_flawless,
    which was deleted as "no longer applies" -- circularly, since it no
    longer applied only because build_report_notes_messages had stopped
    sending the count at all. session_stats still computes `ungraded`,
    /report still ships it, and session.js still special-cases it, so the
    prompt needs it back."""
    stats = {"turns": 3, "wrong": 0, "ungraded": 2, "tags": {}, "sentences": []}
    joined = _text(stats=stats)
    assert "채점하지 못한 횟수: 2" in joined
    assert "완벽한 세션" in joined


def test_the_notes_prompt_omits_the_ungraded_warning_when_nothing_went_ungraded():
    """fix round 1, finding 2: ported unchanged from
    tests/test_prompts.py::test_report_prompt_omits_the_ungraded_warning_when_nothing_went_ungraded."""
    stats = {"turns": 3, "wrong": 1, "ungraded": 0, "tags": {}, "sentences": []}
    joined = _text(stats=stats)
    assert "채점하지 못한" not in joined


def test_the_schema_asks_for_five_things():
    props = prompts.REPORT_NOTES_SCHEMA["properties"]
    assert set(props) == {"kinds", "summary", "good", "next", "level"}
    assert props["kinds"]["items"]["type"] == "integer"
    assert set(props["good"]["items"]["properties"]) == {"no", "why"}
    from app import config
    assert props["level"]["enum"] == list(config.LEVELS)
    assert set(prompts.REPORT_NOTES_SCHEMA["required"]) == set(props)


def test_the_old_report_prompt_is_gone():
    # 한 자리에서만 리포트를 묻는다. 옛 것이 남아 있으면 둘이 갈라진다.
    for name in ("REPORT_SYSTEM", "REPORT_SCHEMA", "build_report_messages"):
        assert not hasattr(prompts, name), name
