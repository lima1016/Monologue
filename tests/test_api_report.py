import json

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(config, "TTS_CACHE_DIR", tmp_path / "cache")
    db.init_db()
    return TestClient(app)


@pytest.fixture()
def session(client):
    """A gradeable turn (ok=0, fixed, tag set), not merely a stored
    correction: /report/notes now skips the model entirely when
    stats["sentences"]/["good"] are both empty (finding 3a), and an ungraded
    (ok=None) turn contributes to neither -- so this fixture must be a real
    wrong turn for the level/notes tests that use it to actually exercise the
    model-calling path they're testing, not the content-free skip."""
    sid = db.create_session("en", "free", scenario_id="airport-checkin-en")
    db.add_message(sid, "bot", "Hello there!")
    db.add_message(sid, "user", "I go there yesterday", correction="Use past tense.",
                   ok=0, fixed="I went there yesterday.", tag="시제")
    return sid


# A full, well-formed model response for the second request
# (GET .../report/notes). "kinds"/"good" empty by default so tests that don't
# care about them don't have to build sentences/good lists to match.
NOTES_RESULT = {
    "kinds": [],
    "summary": "좋았습니다.",
    "good": [],
    "next": "과거형을 더 연습하세요.",
    "level": "intermediate",
}


def test_ending_a_session_saves_report_and_level(client, session, monkeypatch):
    """옛 테스트는 /end 한 번으로 리포트와 레벨이 저장되는지를 지켰다. 그 속성은
    이제 두 단계에 걸쳐 있다: 끝내기는 모델 없이 즉시 돌아오고(stats 는 이미
    있다), 레벨과 요약은 노트 요청이 채운 뒤에야 저장·조회된다."""
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: dict(NOTES_RESULT))
    end_body = client.post(f"/api/sessions/{session}/end").json()
    assert end_body["notes_pending"] is True
    # The counts computed in db.session_stats ride along in the /end response
    # so the frontend can render them without a second round trip.
    assert end_body["stats"]["turns"] == 1

    notes_body = client.get(f"/api/sessions/{session}/report/notes").json()
    assert notes_body["summary"] == "좋았습니다."
    assert notes_body["next"] == "과거형을 더 연습하세요."

    row = db.get_session(session)
    assert row["level"] == "intermediate"
    assert row["ended_at"] is not None

    report_body = client.get(f"/api/sessions/{session}/report").json()
    assert report_body["level"] == "intermediate"
    assert report_body["notes_pending"] is False
    assert report_body["notes"]["summary"] == "좋았습니다."


def test_the_learners_words_reach_the_notes_prompt(client, monkeypatch):
    """옛 테스트(test_the_transcript_reaches_the_report_prompt)는 /end 가 대화록과
    저장된 correction 을 모델에 보내는지를 지켰다. 모델 호출은 이제 /report/notes
    에서만 일어나고, prompts.build_report_notes_messages 는 저장된 correction 을
    다시 보내지 않도록 이미 설계돼 있다(Task 4) -- 학습자가 한 말은 여전히
    프롬프트에 닿아야 하고, 이미 있는 correction 은 다시 보내지 않아야 한다는
    두 속성을 새 자리에서 함께 확인한다."""
    seen = {}

    def capture(messages, schema, **kw):
        seen["text"] = " ".join(m["content"] for m in messages)
        return dict(NOTES_RESULT)

    monkeypatch.setattr("app.api.llm.chat_json", capture)
    session_id = _a_session_with_turns([
        {"text": "I go there yesterday", "ok": 0, "fixed": "I went there yesterday",
         "tag": "시제", "correction": "Use past tense.", "suggestion": ""},
    ])
    client.post(f"/api/sessions/{session_id}/end")
    client.get(f"/api/sessions/{session_id}/report/notes")
    assert "I go there yesterday" in seen["text"]
    assert "Use past tense." not in seen["text"]


# test_script_mode_report_gets_the_original_script_for_comparison and
# test_free_mode_report_does_not_include_a_script_section are removed, not
# adapted: both asserted on _transcript()/build_report_messages(), which this
# task deletes outright (Ruling 2). The property they protected -- the report
# prompt sees the scripted line next to what the learner actually said -- was
# a feature of the one-shot REPORT_SYSTEM prompt that read the whole
# transcript. Task 4's replacement (build_report_notes_messages) deliberately
# stopped sending the transcript at all (see its module comment and
# tests/test_prompts_report.py::test_the_stored_explanation_is_not_re_asked_for)
# in favour of the exact said/fixed/tag facts already stored per turn. There
# is nothing left in the new design that reads scenario["lines"] for the
# report, so there is nothing here to keep testing.


def test_the_level_the_model_reported_is_stored_on_the_session(client, session, monkeypatch):
    """Stored, not shown: db.stable_level reads these rows back over a window
    of recent sessions to pitch the next one. The write moved from /end to
    /report/notes (Ruling 1), so this now calls both."""
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: {**NOTES_RESULT, "level": "advanced"})
    client.post(f"/api/sessions/{session}/end")
    client.get(f"/api/sessions/{session}/report/notes")
    assert db.get_session(session)["level"] == "advanced"


def test_an_invalid_level_from_the_model_is_not_stored(client, session, monkeypatch):
    """옛 테스트 이름은 test_an_invalid_level_from_the_model_falls_back_to_beginner
    였고, 잘못된 레벨이 'beginner'로 저장되는 것을 지켰다. Ruling 1 은 정확히 그
    저장을 금지한다 -- 세션 하나가 'beginner' 로 db.stable_level 의 최빈값 계산에
    투표하면, 레벨 테스트를 안 한 학습자가 영영 beginner 에 머문다. 그래서 이제는
    잘못된 값이면 아예 저장하지 않는 것이 맞는 동작이고, 이 테스트는 그것을 지킨다."""
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: {**NOTES_RESULT, "level": "wizard"})
    client.post(f"/api/sessions/{session}/end")
    client.get(f"/api/sessions/{session}/report/notes")
    assert db.get_session(session)["level"] is None


def test_a_capitalized_level_is_normalised(client, session, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: {**NOTES_RESULT, "level": "Advanced"})
    client.post(f"/api/sessions/{session}/end")
    client.get(f"/api/sessions/{session}/report/notes")
    assert db.get_session(session)["level"] == "advanced"


def test_a_level_with_whitespace_is_normalised(client, session, monkeypatch):
    monkeypatch.setattr(
        "app.api.llm.chat_json",
        lambda messages, schema, **kw: {**NOTES_RESULT, "level": " intermediate "})
    client.post(f"/api/sessions/{session}/end")
    client.get(f"/api/sessions/{session}/report/notes")
    assert db.get_session(session)["level"] == "intermediate"


def test_a_none_level_is_not_stored(client, session, monkeypatch):
    """옛 이름은 test_a_none_level_falls_back_to_beginner. Ruling 1 아래에서는
    무효 레벨과 같은 취급: 저장하지 않는다."""
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: {**NOTES_RESULT, "level": None})
    client.post(f"/api/sessions/{session}/end")
    client.get(f"/api/sessions/{session}/report/notes")
    assert db.get_session(session)["level"] is None


def test_ending_twice_is_rejected(client, session, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: dict(NOTES_RESULT))
    client.post(f"/api/sessions/{session}/end")
    assert client.post(f"/api/sessions/{session}/end").status_code == 409


def test_ending_an_empty_session_still_closes_it(client, monkeypatch):
    sid = db.create_session("en", "free", scenario_id="airport-checkin-en")
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: dict(NOTES_RESULT))
    assert client.post(f"/api/sessions/{sid}/end").status_code == 200
    assert db.get_session(sid)["ended_at"] is not None


# test_a_report_failure_still_closes_the_session is removed, not adapted: it
# protected a model failure *inside /end* still leaving a well-formed report.
# /end no longer calls the model at all, so it cannot fail there any more --
# the property it guarded now belongs entirely to
# test_a_failed_note_leaves_the_report_standing below, which asserts the same
# thing (the session and its sentences survive a dead model) at the endpoint
# that can actually fail.


def test_report_stats_include_ungraded_count(client, monkeypatch):
    """The report screen's only cue that a turn was never actually graded --
    without it, a session where every grading call failed reads as flawless
    (wrong == 0) instead of as ungraded."""
    sid = db.create_session("en", "free", scenario_id="airport-checkin-en")
    db.add_message(sid, "bot", "Hello there!")
    db.add_message(sid, "user", "no feedback was obtained")  # ok left NULL
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: dict(NOTES_RESULT))
    body = client.post(f"/api/sessions/{sid}/end").json()
    assert body["stats"]["wrong"] == 0
    assert body["stats"]["ungraded"] == 1


def test_finish_session_reports_minutes_as_an_int(client, session, monkeypatch):
    """The report's right-hand panel shows active minutes -- an int, always
    present, even for the tiny `session` fixture whose two messages land
    within the same second."""
    monkeypatch.setattr("app.api.llm.chat_json",
                        lambda messages, schema, **kw: dict(NOTES_RESULT))
    body = client.post(f"/api/sessions/{session}/end").json()
    assert isinstance(body["stats"]["minutes"], int)


def test_history_lists_sessions_newest_first(client, session):
    later = db.create_session("ja", "lesson", topic="て form")
    ids = [s["id"] for s in client.get("/api/sessions").json()["sessions"]]
    assert ids[0] == later


def test_session_detail_returns_transcript(client, session):
    body = client.get(f"/api/sessions/{session}").json()
    assert body["session"]["id"] == session
    assert [m["speaker"] for m in body["messages"]] == ["bot", "user"]


def test_session_detail_404s_when_missing(client):
    assert client.get("/api/sessions/999").status_code == 404


def test_session_detail_returns_a_cached_audio_key_for_a_bot_message(client, session, monkeypatch):
    """이어서 하기가 다시 재생할 수 있는 것은 실제로 디스크에 있는 클립뿐이다.
    이 라우트가 합성을 시도하면 긴 대화를 다시 열 때마다 재생성 대기가
    생긴다 -- synthesize를 부르면 실패하도록 막아 그것을 증명한다."""
    from app import api, tts
    from app.text_cleanup import clean_for_tts

    def boom(*a, **kw):
        raise AssertionError("resume must never synthesize")
    monkeypatch.setattr(tts, "synthesize", boom)

    voice = api.selected_voice("en")
    key = tts.cache_key(clean_for_tts("Hello there!"), "en", voice)
    path = tts.cached_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFFfake")

    body = client.get(f"/api/sessions/{session}").json()
    bot = next(m for m in body["messages"] if m["speaker"] == "bot")
    assert bot["audio_key"] == key


def test_session_detail_gives_no_audio_key_when_nothing_is_cached(client, session, monkeypatch):
    from app import api, tts

    def boom(*a, **kw):
        raise AssertionError("resume must never synthesize")
    monkeypatch.setattr(tts, "synthesize", boom)

    body = client.get(f"/api/sessions/{session}").json()
    bot = next(m for m in body["messages"] if m["speaker"] == "bot")
    assert bot["audio_key"] is None


def test_session_detail_never_gives_a_user_message_an_audio_key(client, session):
    body = client.get(f"/api/sessions/{session}").json()
    user = next(m for m in body["messages"] if m["speaker"] == "user")
    assert user["audio_key"] is None


def _a_session_with_turns(turns, language="en"):
    """학습자 발화만 있는 세션 하나. `client` 픽스처가 DB를 이미 깔아 둔 뒤에 부른다."""
    from app import db
    sid = db.create_session(language, "free", scenario_id="airport-checkin-en")
    for t in turns:
        db.add_message(sid, "user", t["text"],
                       correction=t.get("correction"), suggestion=t.get("suggestion"),
                       ok=t["ok"], fixed=t.get("fixed"), tag=t.get("tag"))
    return sid


def test_the_stats_carry_the_explanation_that_was_already_stored(client):
    """대화 중 만들어 저장해 둔 correction·suggestion 이 리포트까지 온다.

    이 둘은 messages 행에 이미 있었는데 session_stats 가 text/fixed/tag 만 읽어
    버려지고 있었다 -- 리포트의 '왜'와 '이렇게도'가 여기서 온다."""
    from app import db
    session_id = _a_session_with_turns([
        {"text": "Last weekend I go to Busan.", "ok": 0,
         "fixed": "Last weekend, I went to Busan.", "tag": "시제",
         "correction": "지난 주말 일이니 과거형 went 를 씁니다.",
         "suggestion": "I took the KTX down to Busan last weekend."},
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None},
    ])
    stats = db.session_stats(session_id)
    assert stats["sentences"] == [{
        "said": "Last weekend I go to Busan.",
        "fixed": "Last weekend, I went to Busan.",
        "tag": "시제",
        "correction": "지난 주말 일이니 과거형 went 를 씁니다.",
        "suggestion": "I took the KTX down to Busan last weekend.",
    }]
    # 잘한 것을 고르게 하려면 맞은 문장의 목록이 있어야 한다.
    assert stats["good"] == [{"said": "The weather was really good."}]


def test_a_missing_explanation_is_an_empty_string_not_none(client):
    """옛 세션에는 correction 이 없을 수 있다. 화면이 'null' 을 그리면 안 된다."""
    from app import db
    session_id = _a_session_with_turns([
        {"text": "She like coffee.", "ok": 0, "fixed": "She likes coffee.",
         "tag": "단복수", "correction": None, "suggestion": None},
    ])
    s = db.session_stats(session_id)["sentences"][0]
    assert s["correction"] == "" and s["suggestion"] == ""


def test_ending_a_session_does_not_call_the_model(client, monkeypatch):
    """끝내기는 즉시 돌아온다. 리포트가 뜬 뒤에 설명을 붙인다."""
    called = []
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: called.append(1) or {})
    session_id = _a_session_with_turns([
        {"text": "Last weekend I go to Busan.", "ok": 0,
         "fixed": "Last weekend, I went to Busan.", "tag": "시제",
         "correction": "지난 주말 일이니 went 를 씁니다.", "suggestion": "I took the KTX."},
    ])
    r = client.post(f"/api/sessions/{session_id}/end")
    assert r.status_code == 200
    assert called == []
    body = r.json()
    assert body["notes_pending"] is True
    s = body["stats"]["sentences"][0]
    assert s["correction"] == "지난 주말 일이니 went 를 씁니다."
    assert s["suggestion"] == "I took the KTX."


def test_the_notes_come_from_a_second_request(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [1], "summary": "잘 이어 갔어요.",
        "good": [{"no": 1, "why": "날씨를 자연스럽게 말했어요."}], "next": "과거형을 연습해요."})
    session_id = _a_session_with_turns([
        {"text": "Last weekend I go to Busan.", "ok": 0,
         "fixed": "Last weekend, I went to Busan.", "tag": "시제",
         "correction": "c", "suggestion": "s"},
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None},
    ])
    client.post(f"/api/sessions/{session_id}/end")
    body = client.get(f"/api/sessions/{session_id}/report/notes").json()
    assert body["summary"] == "잘 이어 갔어요."
    assert body["next"] == "과거형을 연습해요."
    assert body["good"] == [{"said": "The weather was really good.",
                             "why": "날씨를 자연스럽게 말했어요."}]
    # 갈래는 번호가 아니라 카탈로그에서 꺼낸 내용으로 온다.
    assert body["kinds"][0]["name"] == "지난 일을 현재형으로 말함"
    assert len(body["kinds"][0]["examples"]) == 2


def test_the_notes_are_made_once_and_stored(client, monkeypatch):
    calls = []
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: calls.append(1) or {
        "kinds": [1], "summary": "s", "good": [], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제", "correction": "c", "suggestion": ""}])
    client.post(f"/api/sessions/{session_id}/end")
    client.get(f"/api/sessions/{session_id}/report/notes")
    client.get(f"/api/sessions/{session_id}/report/notes")
    assert len(calls) == 1


def test_a_failed_note_leaves_the_report_standing(client, monkeypatch):
    """모델이 죽어도 내 말·고친 문장·왜·이렇게도는 그대로 남는다."""
    def boom(messages, schema, **kw):
        raise RuntimeError("ollama is down")
    monkeypatch.setattr("app.api.llm.chat_json", boom)
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제",
         "correction": "왜 틀렸는지", "suggestion": "이렇게도"}])
    client.post(f"/api/sessions/{session_id}/end")
    assert client.get(f"/api/sessions/{session_id}/report/notes").status_code == 503
    body = client.get(f"/api/sessions/{session_id}/report").json()
    assert body["stats"]["sentences"][0]["correction"] == "왜 틀렸는지"
    assert body["notes_pending"] is True


def test_a_kind_number_out_of_range_empties_only_that_rule(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [99, 1], "summary": "s", "good": [], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제", "correction": "", "suggestion": ""},
        {"text": "c", "ok": 0, "fixed": "d", "tag": "어휘", "correction": "", "suggestion": ""}])
    client.post(f"/api/sessions/{session_id}/end")
    body = client.get(f"/api/sessions/{session_id}/report/notes").json()
    assert body["kinds"][0] is None
    assert body["kinds"][1]["name"]
    # 시제와 어휘 모두 한 번씩만 나왔다 -- count < 2 문턱이 없다면 이 fixture는
    # 그 사실을 아무도 못 잡는다(finding 4). 하나도 되풀이되지 않았으니 비어
    # 있어야 한다.
    assert body["repeated"] == []


def test_a_short_kinds_array_leaves_the_rest_empty(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [1], "summary": "s", "good": [], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제", "correction": "", "suggestion": ""},
        {"text": "c", "ok": 0, "fixed": "d", "tag": "어휘", "correction": "", "suggestion": ""}])
    client.post(f"/api/sessions/{session_id}/end")
    kinds = client.get(f"/api/sessions/{session_id}/report/notes").json()["kinds"]
    assert len(kinds) == 2 and kinds[1] is None


def test_a_good_number_the_learner_never_said_is_dropped(client, monkeypatch):
    """코치 한마디와 같은 규칙: 번호로만 고르게 하고 범위 밖은 버린다."""
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [], "summary": "s",
        "good": [{"no": 7, "why": "지어낸 것"}, {"no": 1, "why": "진짜"}], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None}])
    client.post(f"/api/sessions/{session_id}/end")
    good = client.get(f"/api/sessions/{session_id}/report/notes").json()["good"]
    assert good == [{"said": "The weather was really good.", "why": "진짜"}]


def test_a_tag_seen_twice_is_reported_with_its_rule(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [1, 1], "summary": "s", "good": [], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제", "correction": "", "suggestion": ""},
        {"text": "c", "ok": 0, "fixed": "d", "tag": "시제", "correction": "", "suggestion": ""}])
    client.post(f"/api/sessions/{session_id}/end")
    repeated = client.get(f"/api/sessions/{session_id}/report/notes").json()["repeated"]
    assert repeated == [{"tag": "시제", "count": 2,
                         "rule": "지난 일은 동사를 과거형으로. go → went, eat → ate"}]


def test_the_end_response_carries_the_session_id(client, monkeypatch):
    """Ruling 3: 화면이 노트 요청을 어느 세션에 보낼지 알려면 /end 응답에
    session_id 가 있어야 한다."""
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {})
    session_id = _a_session_with_turns([{"text": "a", "ok": 1}])
    body = client.post(f"/api/sessions/{session_id}/end").json()
    assert body["session_id"] == session_id


def test_the_report_response_carries_the_session_id(client, monkeypatch):
    """Ruling 3: my page 에서 다시 연 리포트는 '현재 세션' 이 없으므로, 프런트가
    session_id 를 다른 데서 추론할 수 없다."""
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {})
    session_id = _a_session_with_turns([{"text": "a", "ok": 1}])
    client.post(f"/api/sessions/{session_id}/end")
    body = client.get(f"/api/sessions/{session_id}/report").json()
    assert body["session_id"] == session_id


def test_the_shadow_report_carries_the_session_id(client, monkeypatch):
    """Ruling 3 applies to every /end branch, not just the conversation one --
    a report reopened from my page has no "current session" for any mode."""
    sid = db.create_session("en", "script", scenario_id="standup-meeting-en", shadowing=True)
    body = client.post(f"/api/sessions/{sid}/end").json()
    assert body["session_id"] == sid


def test_the_timed_report_carries_the_session_id(client, monkeypatch):
    sid = db.create_session("en", "timed")
    body = client.post(f"/api/sessions/{sid}/end").json()
    assert body["session_id"] == sid


# --- fix round 1 -------------------------------------------------------
# finding 1: _decorate_notes must degrade, never raise, on a malformed model
# answer -- eleven shapes were unguarded (raw itself not a dict; kinds an int
# or a dict; good a str/dict/int or containing string items; summary/next/why
# not strings). These four are representative; notes.kind already guards a
# non-int kind number (app/notes.py), so that path isn't retested here.


def test_a_notes_response_that_is_not_a_dict_degrades_instead_of_500ing(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: ["not", "a", "dict"])
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제", "correction": "", "suggestion": ""}])
    client.post(f"/api/sessions/{session_id}/end")
    r = client.get(f"/api/sessions/{session_id}/report/notes")
    assert r.status_code == 200
    assert r.json() == {"summary": "", "next": "", "good": [], "kinds": [None], "repeated": []}


def test_a_kinds_field_that_is_not_a_list_degrades_instead_of_500ing(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": 1, "summary": "s", "good": [], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제", "correction": "", "suggestion": ""}])
    client.post(f"/api/sessions/{session_id}/end")
    r = client.get(f"/api/sessions/{session_id}/report/notes")
    assert r.status_code == 200
    assert r.json()["kinds"] == [None]


def test_a_good_field_that_is_not_a_list_degrades_instead_of_500ing(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [], "summary": "s", "good": "not a list", "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None}])
    client.post(f"/api/sessions/{session_id}/end")
    r = client.get(f"/api/sessions/{session_id}/report/notes")
    assert r.status_code == 200
    assert r.json()["good"] == []


def test_a_good_item_that_is_a_string_degrades_instead_of_500ing(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [], "summary": "s", "good": ["not a dict"], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None}])
    client.post(f"/api/sessions/{session_id}/end")
    r = client.get(f"/api/sessions/{session_id}/report/notes")
    assert r.status_code == 200
    assert r.json()["good"] == []


def test_summary_and_next_that_are_not_strings_degrade_to_empty(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [], "summary": 12345, "good": [], "next": ["a", "list"]})
    session_id = _a_session_with_turns([
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None}])
    client.post(f"/api/sessions/{session_id}/end")
    r = client.get(f"/api/sessions/{session_id}/report/notes")
    assert r.status_code == 200
    assert r.json()["summary"] == "" and r.json()["next"] == ""


# finding M2/M3: [:2] truncated before validation (a valid third item behind
# two invalid ones was dropped) and duplicate `no` values praised the same
# sentence twice.


def test_a_valid_good_item_survives_two_invalid_ones_ahead_of_it(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [], "summary": "s",
        "good": [{"no": 99, "why": "범위 밖"}, {"no": 1, "why": ""}, {"no": 1, "why": "진짜"}],
        "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None}])
    client.post(f"/api/sessions/{session_id}/end")
    good = client.get(f"/api/sessions/{session_id}/report/notes").json()["good"]
    assert good == [{"said": "The weather was really good.", "why": "진짜"}]


def test_the_same_sentence_is_not_praised_twice(client, monkeypatch):
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [], "summary": "s",
        "good": [{"no": 1, "why": "첫 번째"}, {"no": 1, "why": "두 번째"}],
        "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "The weather was really good.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None},
        {"text": "We ate a lot of seafood.", "ok": 1,
         "fixed": None, "tag": "없음", "correction": None, "suggestion": None}])
    client.post(f"/api/sessions/{session_id}/end")
    good = client.get(f"/api/sessions/{session_id}/report/notes").json()["good"]
    assert good == [{"said": "The weather was really good.", "why": "첫 번째"}]


# finding 3: nothing to say gets no model call, and a script session's level
# is never stored.


def test_a_content_free_session_gets_notes_with_no_model_call(client, monkeypatch):
    """스크립트 세션은 설계상 모든 턴이 ok=NULL 이라 sentences/good 이 항상 비어
    있다(/script-turn 은 채점하지 않는다) -- '이번 대화에서 고친 곳: 없음' 한 줄만
    보고 모델이 총평을 지어내게 두지 않는다. _COACH_MIN_WRONG 과 같은 생각: 할
    말이 없으면 아예 묻지 않는다. 이 테스트가 스크립트 세션이 /end 와
    /report/notes 를 거치는 유일한 커버리지다."""
    called = []
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: called.append(1) or {
        "kinds": [], "summary": "s", "good": [], "next": "n", "level": "advanced"})
    sid = db.create_session("en", "script", scenario_id="standup-meeting-en")
    db.add_message(sid, "user", "I finish the login bug yesterday")  # ok stays NULL, like /script-turn leaves it
    client.post(f"/api/sessions/{sid}/end")
    body = client.get(f"/api/sessions/{sid}/report/notes").json()
    assert called == []
    assert body == {"summary": "", "next": "", "good": [], "kinds": [], "repeated": []}
    assert db.get_session(sid)["level"] is None


def test_a_script_sessions_level_is_never_stored_even_with_content(client, monkeypatch):
    """RULING (finding 3b): reading a script and being graded on how well it
    matched the line says nothing about the level the learner would speak at
    unscripted -- same principle _shadow_report already states for
    shadowing. In practice a script session's messages are always ok=NULL
    (see the test above), so this exercises the guard directly rather than
    relying on that always being true."""
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [], "summary": "s", "good": [], "next": "n", "level": "advanced"})
    sid = db.create_session("en", "script", scenario_id="standup-meeting-en")
    db.add_message(sid, "user", "I finish the login bug yesterday", ok=0,
                   fixed="I finished the login bug yesterday.", tag="시제")
    client.post(f"/api/sessions/{sid}/end")
    client.get(f"/api/sessions/{sid}/report/notes")
    assert db.get_session(sid)["level"] is None
