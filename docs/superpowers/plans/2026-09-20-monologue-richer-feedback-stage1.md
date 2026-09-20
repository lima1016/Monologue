# 자세한 피드백 1단계 — 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 대화 리포트가 이미 저장해 둔 `correction`·`suggestion`을 되찾아 보여주고, 오류 종류별 규칙·예문 카탈로그를 붙이고, 모델은 총평·잘한 것·갈래 번호만 쓰게 해서 — 지금보다 빨리 뜨면서 3배 자세해지게 한다.

**Architecture:** 리포트를 두 번에 나눠 보낸다. `POST /sessions/{id}/end`는 **모델을 부르지 않고** 즉시 돌아오고(내 말·고친 문장·왜·이렇게도·숫자), 새 `GET /sessions/{id}/report/notes`가 3~5초 뒤 규칙·총평·잘한 것·다음엔을 채운다. 규칙은 생성이 아니라 `data/feedback_notes.json` 조회이고, 모델은 갈래 **번호**만 고른다.

**Tech Stack:** FastAPI + SQLite(`app/`), 순수 JS 모듈(`static/js/`), pytest, `node --test`, Ollama `qwen2.5:14b`.

**Spec:** `docs/superpowers/specs/2026-09-20-monologue-richer-feedback-stage1-design.md`

## Global Constraints

- 색은 `tokens.css` 토큰만. 새 크기 값은 토큰으로. **transform 애니메이션 금지.** 학습자 말 **취소선 금지**.
- 기존 id·이벤트 연결·`inert`/`aria-hidden` 규칙·스켈레톤·자리 예약·opacity 페이드는 유지한다.
- 900px 아래에서는 한 줄. 480px 규칙은 유지.
- **`app/prompts.py`의 `FEEDBACK_SYSTEM`·`FEEDBACK_EXAMPLES`·`feedback_schema`는 건드리지 않는다.** 대화 중 피드백 경로는 품질 테스트가 걸린 민감한 경로다.
- dom-shim 함정: `children`은 브라우저에서 HTMLCollection이다(`Array.from`), 셀렉터 엔진 없음, `closest()`는 null, SVG는 `createElementNS` + `setAttribute('class')`.
- CSS/JSON 테스트는 `\r\n`을 정규화해서 읽는다(메인 트리는 autocrlf).
- 모델이 사용자에게 보이는 한국어를 쓸 때는 **마크다운과 이모지를 쓰지 않는다**.
- 테스트 명령:
  - `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 C:/git/Monologue/venv/Scripts/python.exe -m pytest -m "not engine" -q -p no:cacheprovider`
  - `node --test --test-force-exit static/js/*.test.js`
- 기준선(`-m "not engine"`, 실측): **pytest 1135 passed** (34 deselected), **node 594 passed**.
  계획 초안에 적혔던 1144 는 engine 테스트까지 함께 돈 `pytest -q` 의 숫자였다.
- 커밋 메시지: `feat: …`/`fix: …`/`docs: …` 소문자 영어 한 줄, 끝에 `Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>`.
- 새 테스트는 일부러 부숴서 **자기 단언으로** 빨갛게 되는지 확인한다.

---

## File Structure

| 파일 | 책임 |
|---|---|
| `data/feedback_notes.json` (새로) | 오류 종류별 갈래 — 이름·규칙·예문. 내용만, 코드 없음. |
| `app/notes.py` (새로) | 그 JSON을 읽고 갈래를 꺼내는 **순수 함수**. 모델도 DB도 부르지 않는다(`app/timed.py`와 같은 성격). |
| `app/db.py` | `session_stats`가 `correction`·`suggestion`도 실어 나르게. 한 줄. |
| `app/prompts.py` | 새 `REPORT_NOTES_SYSTEM`·`report_notes_schema`·`build_report_notes_messages`. 옛 `REPORT_SYSTEM`/`REPORT_SCHEMA`는 지운다. |
| `app/api.py` | `finish_session`에서 모델 호출 제거, `GET /sessions/{id}/report/notes` 신설, `session_report`가 새 모양을 읽게. |
| `static/js/session.js` | 새 문장 카드·되풀이 카드·자리 예약·두 번째 요청. |
| `static/css/components.css`, `static/css/tokens.css` | 두 칸 카드, 900px 접힘, 취소선 제거. |
| `tests/test_feedback_notes.py` (새로) | 카탈로그 내용 검증. |
| `tests/test_notes.py` (새로) | `app/notes.py` 순수 함수. |
| `tests/test_api_report.py` | 서버 흐름. |
| `tests/test_report_desktop_css.py` (새로) | 배치 규칙. |
| `tests/test_report_quality.py` (새로, `-m engine`) | 실제 모델로 갈래·한국어·`good`. |
| `static/js/session.test.js` | 화면. |

---

## Task 1: 오류 설명 카탈로그

**Files:**
- Create: `data/feedback_notes.json`
- Test: `tests/test_feedback_notes.py`

**Interfaces:**
- Consumes: 없음
- Produces: `data/feedback_notes.json` — `{language: {tag: [{name, rule, examples: [str, str]}, ...]}}`. `language`는 `"en"`·`"ja"`. `tag`는 `app/config`가 아니라 `app/prompts.py:127` `TAGS[language]`에서 `"없음"`을 뺀 것. 배열 색인이 갈래 번호의 0-기반 근거이고, 모델에게는 1-기반으로 보여준다.

- [ ] **Step 1: 카탈로그 검증 테스트를 먼저 쓴다 (실패하는 상태로)**

`tests/test_feedback_notes.py`:

```python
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
    assert not re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", blob)


def test_the_names_within_one_tag_are_distinct():
    for language, tags in NOTES.items():
        for tag, kinds in tags.items():
            names = [k["name"] for k in kinds]
            assert len(names) == len(set(names)), (language, tag, names)
```

- [ ] **Step 2: 실패를 확인한다**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 C:/git/Monologue/venv/Scripts/python.exe -m pytest tests/test_feedback_notes.py -q -p no:cacheprovider`
Expected: FAIL — `FileNotFoundError: data/feedback_notes.json`

- [ ] **Step 3: 카탈로그를 쓴다**

`data/feedback_notes.json`. 어조는 **규칙 한 줄 + 예문 2개**. 문법책처럼 길게 쓰지 않는다.
영어 6태그 · 일본어 6태그, 태그마다 갈래 3~4개.

아래가 전체 내용이다. 그대로 쓴다.

```json
{
  "en": {
    "시제": [
      {"name": "지난 일을 현재형으로 말함",
       "rule": "지난 일은 동사를 과거형으로. go → went, eat → ate",
       "examples": ["Last weekend I went to Busan.", "I ate lunch at noon."]},
      {"name": "현재완료 자리에 과거형",
       "rule": "언제인지 말하지 않고 '해 본 적 있다'는 have + 과거분사",
       "examples": ["I have been to Japan twice.", "Have you finished it yet?"]},
      {"name": "지금 하는 중인데 진행형을 안 씀",
       "rule": "지금 하고 있는 중이면 be + -ing",
       "examples": ["I'm working on it now.", "She is waiting outside."]},
      {"name": "앞으로의 일을 현재형으로 말함",
       "rule": "앞으로 할 일은 will 또는 be going to",
       "examples": ["I'll call you tonight.", "We're going to move next month."]}
    ],
    "관사": [
      {"name": "처음 말하는 것에 a/an을 안 붙임",
       "rule": "셀 수 있는 명사를 처음 꺼낼 때는 a 또는 an",
       "examples": ["I bought a new phone.", "She works at an office downtown."]},
      {"name": "이미 말한 것에 the를 안 붙임",
       "rule": "서로 아는 그것을 다시 가리키면 the",
       "examples": ["The phone I bought is already broken.", "Can you close the door?"]},
      {"name": "필요 없는 the를 붙임",
       "rule": "일반적인 이야기나 고유명사 앞에는 the를 쓰지 않는다",
       "examples": ["I like coffee.", "She lives in Seoul."]},
      {"name": "a와 an을 잘못 고름",
       "rule": "뒤에 오는 소리가 모음이면 an. 철자가 아니라 소리 기준이다",
       "examples": ["It took an hour.", "He is a university student."]}
    ],
    "전치사": [
      {"name": "시간 전치사를 잘못 고름",
       "rule": "연도·달은 in, 날짜·요일은 on, 시각은 at",
       "examples": ["We met in March.", "The class starts at nine on Monday."]},
      {"name": "장소 전치사를 잘못 고름",
       "rule": "넓은 공간 안은 in, 표면 위는 on, 한 지점은 at",
       "examples": ["He is in the kitchen.", "I'll wait at the bus stop."]},
      {"name": "이동 방향에 to를 안 씀",
       "rule": "어디로 가는지는 to. 단 home, there, abroad 앞에는 붙이지 않는다",
       "examples": ["I went to the library.", "She flew to Osaka last night."]},
      {"name": "동사에 딸린 전치사를 잘못 씀",
       "rule": "동사마다 붙는 전치사가 정해져 있다. listen to, depend on, wait for",
       "examples": ["I'm waiting for the bus.", "It depends on the weather."]}
    ],
    "어순": [
      {"name": "형용사나 부사를 엉뚱한 자리에 둠",
       "rule": "빈도 부사는 일반동사 앞, be동사 뒤",
       "examples": ["I always drink coffee.", "She is always late."]},
      {"name": "의문문 어순으로 안 바꿈",
       "rule": "묻는 말은 조동사나 do를 주어 앞으로",
       "examples": ["Where did you go?", "Do you know his name?"]},
      {"name": "간접의문문을 의문문 어순으로 씀",
       "rule": "문장 안에 들어간 물음은 평서문 순서 그대로",
       "examples": ["I don't know where he is.", "Could you tell me when it starts?"]},
      {"name": "목적어와 부사구의 순서가 뒤바뀜",
       "rule": "동사 바로 뒤에 목적어, 장소나 때는 그 뒤에",
       "examples": ["I read the book at home.", "She met her friend yesterday."]}
    ],
    "어휘": [
      {"name": "뜻은 비슷하지만 쓰임이 다른 단어",
       "rule": "한국어로 같아 보여도 영어에서 쓰이는 자리가 다르다",
       "examples": ["I watched a movie last night.", "I'm looking at the map."]},
      {"name": "사람의 느낌에 -ing 형을 씀",
       "rule": "사람이 느끼면 -ed, 그렇게 만드는 것이 -ing",
       "examples": ["I was relaxed after the trip.", "The movie was boring."]},
      {"name": "뜻이 겹치는 말을 둘 다 씀",
       "rule": "이미 뜻이 들어 있으면 덧붙이지 않는다",
       "examples": ["Next time I want to stay longer.", "Let's go back home."]},
      {"name": "한국어를 그대로 옮긴 표현",
       "rule": "영어에서 실제로 쓰는 말로 바꾼다",
       "examples": ["I have an appointment.", "Let's keep in touch."]}
    ],
    "단복수": [
      {"name": "셀 수 있는 명사를 복수로 안 만듦",
       "rule": "둘 이상이면 -s. 하나면 a를 붙인다",
       "examples": ["I have two brothers.", "She bought three books."]},
      {"name": "주어와 동사의 수가 안 맞음",
       "rule": "he, she, it이 주어면 동사에 -s",
       "examples": ["He doesn't like coffee.", "She likes to read."]},
      {"name": "셀 수 없는 명사를 복수로 만듦",
       "rule": "information, advice, money는 복수형이 없다",
       "examples": ["I need some advice.", "He gave me a lot of information."]},
      {"name": "수를 나타내는 말을 잘못 고름",
       "rule": "셀 수 있으면 many·few, 셀 수 없으면 much·little",
       "examples": ["There were many people.", "I don't have much time."]}
    ]
  },
  "ja": {
    "시제": [
      {"name": "지난 일을 현재형으로 말함",
       "rule": "지난 일은 과거형으로. 行く → 行った, 食べる → 食べた",
       "examples": ["先週、釜山に行きました。", "昼ごはんを食べました。"]},
      {"name": "지금 하는 중인데 ている를 안 씀",
       "rule": "지금 하고 있는 중이면 て형 + いる",
       "examples": ["今、仕事をしています。", "外で待っています。"]},
      {"name": "상태를 나타내는 ている를 안 씀",
       "rule": "결과가 남아 있는 상태도 ている로 말한다",
       "examples": ["彼はもう来ています。", "窓が開いています。"]},
      {"name": "앞으로의 일에 과거형을 씀",
       "rule": "앞으로 할 일은 현재형 그대로 쓴다",
       "examples": ["明日、電話します。", "来月、引っ越します。"]}
    ],
    "조사": [
      {"name": "は와 が를 잘못 고름",
       "rule": "이미 아는 것을 말할 때는 は, 새로 꺼내거나 그것임을 짚을 때는 が",
       "examples": ["私は学生です。", "誰が来ましたか。"]},
      {"name": "に와 で를 잘못 고름",
       "rule": "있는 자리나 도착점은 に, 무언가를 하는 자리는 で",
       "examples": ["部屋にいます。", "図書館で勉強します。"]},
      {"name": "を를 빠뜨림",
       "rule": "동작이 닿는 대상에는 を",
       "examples": ["ごはんを食べます。", "音楽を聞きます。"]},
      {"name": "の를 빠뜨리거나 잘못 겹침",
       "rule": "명사가 명사를 꾸미면 사이에 の",
       "examples": ["友だちの本です。", "日本語の先生です。"]}
    ],
    "활용": [
      {"name": "て형을 잘못 만듦",
       "rule": "동사 무리마다 て형이 다르다. 書く → 書いて, 読む → 読んで",
       "examples": ["手紙を書いています。", "本を読んでいます。"]},
      {"name": "ない형을 잘못 만듦",
       "rule": "정중하게 아니라고 할 때는 ません, 보통체는 ない",
       "examples": ["今日は行きません。", "まだ食べていない。"]},
      {"name": "형용사 활용이 틀림",
       "rule": "い형용사는 어미를 바꾸고, な형용사는 で·な를 쓴다",
       "examples": ["昨日は寒かったです。", "この町は静かで、きれいです。"]},
      {"name": "명사를 꾸미는 형태가 틀림",
       "rule": "동사와 い형용사는 그대로, な형용사는 な를 붙여 명사를 꾸민다",
       "examples": ["昨日買った本です。", "有名な店に行きました。"]}
    ],
    "어순": [
      {"name": "동사를 문장 끝에 두지 않음",
       "rule": "일본어는 동사가 맨 뒤에 온다",
       "examples": ["友だちとごはんを食べました。", "明日、大阪へ行きます。"]},
      {"name": "꾸미는 말을 뒤에 둠",
       "rule": "꾸미는 말은 항상 꾸밈받는 말 앞에 온다",
       "examples": ["きれいな花が咲いています。", "母が作った料理です。"]},
      {"name": "때나 장소를 목적어 뒤에 둠",
       "rule": "때와 장소는 보통 문장 앞쪽에 둔다",
       "examples": ["昨日、映画を見ました。", "週末に友だちと会います。"]},
      {"name": "물음말의 자리가 어색함",
       "rule": "물음말은 묻는 자리에 그대로 두고 끝에 か를 붙인다",
       "examples": ["どこへ行きますか。", "何を食べましたか。"]}
    ],
    "어휘": [
      {"name": "뜻은 비슷하지만 쓰임이 다른 말",
       "rule": "한국어로 같아 보여도 일본어에서 쓰이는 자리가 다르다",
       "examples": ["写真を撮ります。", "時間がかかります。"]},
      {"name": "주고받는 동사를 잘못 고름",
       "rule": "내가 주면 あげる, 내가 받으면 もらう, 남이 나에게 주면 くれる",
       "examples": ["友だちに本をあげました。", "先生が本をくれました。"]},
      {"name": "한국어를 그대로 옮긴 표현",
       "rule": "일본어에서 실제로 쓰는 말로 바꾼다",
       "examples": ["お世話になっております。", "よろしくお願いします。"]},
      {"name": "자동사와 타동사를 바꿔 씀",
       "rule": "내가 하면 타동사, 저절로 되면 자동사. 開ける와 開く",
       "examples": ["窓を開けました。", "ドアが開きました。"]}
    ],
    "경어": [
      {"name": "정중체와 보통체를 섞어 씀",
       "rule": "한 이야기 안에서는 です·ます든 보통체든 하나로 맞춘다",
       "examples": ["昨日は友だちと会いました。とても楽しかったです。",
                    "昨日は友だちと会った。とても楽しかった。"]},
      {"name": "윗사람에게 보통체를 씀",
       "rule": "선생님이나 처음 만난 사람에게는 です·ます",
       "examples": ["先生、質問があります。", "はじめまして、キムと申します。"]},
      {"name": "자기 행동에 존경어를 씀",
       "rule": "자기 행동은 낮춰 말한다. 見る → 拝見する",
       "examples": ["資料を拝見しました。", "明日、伺います。"]},
      {"name": "부탁하는 말이 무뚝뚝함",
       "rule": "부탁은 ていただけますか처럼 감싸 말한다",
       "examples": ["少し待っていただけますか。", "もう一度お願いできますか。"]}
    ]
  }
}
```

- [ ] **Step 4: 통과를 확인한다**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 C:/git/Monologue/venv/Scripts/python.exe -m pytest tests/test_feedback_notes.py -q -p no:cacheprovider`
Expected: PASS (6 tests)

- [ ] **Step 5: 사보타주로 테스트가 진짜 잡는지 본다**

하나씩 넣고 돌린 뒤 되돌린다. 각각 **자기 단언**에서 빨개져야 한다.

1. `en.시제`의 첫 갈래에서 `"examples"` 하나를 지운다 → `test_every_kind_has_a_name_a_rule_and_two_examples`
2. `en.관사` 전체를 지운다 → `test_every_tag_has_kinds`
3. `ja.조사` 첫 갈래의 `rule`을 `"は and が are different"`로 바꾼다 → `test_the_name_and_the_rule_are_korean`
4. `en.시제` 첫 갈래의 예문 하나를 `"지난 주말에 부산에 갔어요."`로 바꾼다 → `test_the_examples_are_in_the_language_being_learnt`
5. `ja.시제`의 두 갈래 `name`을 같게 만든다 → `test_the_names_within_one_tag_are_distinct`
6. 아무 `rule`에 `**굵게**`를 넣는다 → `test_no_markdown_and_no_emoji`

- [ ] **Step 6: 커밋**

```bash
git add data/feedback_notes.json tests/test_feedback_notes.py
git commit -m "feat: an error-kind catalogue -- one rule and two examples for each way a tag goes wrong

Six tags per language, three to four kinds each. Prose that is written once
and checked cannot drift into Chinese the way a long generated explanation
does, and looking it up costs nothing. The tests hold the shape: every tag
covered, a name and a rule in Korean, two examples in the language being
learnt and no Korean in them, no markdown, no emoji.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 2: 카탈로그를 읽는 순수 함수

**Files:**
- Create: `app/notes.py`
- Test: `tests/test_notes.py`

**Interfaces:**
- Consumes: Task 1의 `data/feedback_notes.json`
- Produces:
  - `notes.kinds(language, tag) -> list[dict]` — 그 태그의 갈래 목록. 없는 언어·태그·`"없음"`이면 `[]`.
  - `notes.kind(language, tag, number) -> dict | None` — **1-기반** 번호로 갈래 하나. 범위 밖이면 `None`.
  - `notes.choices(language, tag) -> str` — 모델에게 보여줄 한 줄. `"1) 지난 일을 현재형으로 말함 2) 현재완료 자리에 과거형 ..."`. 갈래가 없으면 `""`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_notes.py`:

```python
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
```

- [ ] **Step 2: 실패를 확인한다**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 C:/git/Monologue/venv/Scripts/python.exe -m pytest tests/test_notes.py -q -p no:cacheprovider`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.notes'`

- [ ] **Step 3: 구현한다**

`app/notes.py`:

```python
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
```

- [ ] **Step 4: 통과를 확인한다**

Run: `PYTHONIOENCODING=utf-8 PYTHONUTF8=1 C:/git/Monologue/venv/Scripts/python.exe -m pytest tests/test_notes.py -q -p no:cacheprovider`
Expected: PASS (6 tests)

- [ ] **Step 5: 사보타주**

1. `kind`에서 `number - 1`을 `number`로 → `test_kind_is_one_based`
2. `kind`의 `isinstance` 검사를 지운다 → `test_kind_out_of_range_is_none` (`"1"`에서 `TypeError`)
3. `kinds`의 `or _EMPTY`를 지운다 → `test_kinds_for_something_that_is_not_an_error` (None 반환)
4. `choices`의 `start=1`을 `start=0`으로 → `test_choices_numbers_every_kind_from_one`
5. `_NOTES`를 함수 안에서 매번 읽게 → `test_the_file_is_read_once`

- [ ] **Step 6: 커밋**

```bash
git add app/notes.py tests/test_notes.py
git commit -m "feat: look a kind up in the catalogue -- one-based, and anything the model could hand back is filtered

The number comes from a model, so kind() takes only a real int in range and
returns None otherwise; choices() renders the line the model picks from. The
file is read once at import, not per report.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 3: 저장된 설명을 리포트까지 실어 나른다

**Files:**
- Modify: `app/db.py:627-654` (`session_stats`)
- Test: `tests/test_api_report.py`

**Interfaces:**
- Consumes: 없음
- Produces: `db.session_stats(session_id)["sentences"]`의 각 항목이 이제 `{said, fixed, tag, correction, suggestion}`. `correction`·`suggestion`은 없으면 `""`. 또 같은 반환값에 `good: [{said}]` — `ok == 1`인 학습자 발화의 원문 목록(순서는 대화 순서). Task 5의 `good` 번호가 이 목록의 1-기반 색인이다.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_api_report.py` 끝에 덧붙인다. 기존 파일의 픽스처·헬퍼를 그대로 쓴다 — **파일을 먼저 읽고** 세션과 발화를 만드는 기존 방식에 맞춘다.

```python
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
```

`_a_session_with_turns`를 같은 파일에 더한다. 실제 시그니처는 확인했다 —
`db.create_session(language, mode, scenario_id=...)`와
`db.add_message(session_id, speaker, text, correction=None, suggestion=None, ok=None, fixed=None, tag=None)`
(`app/db.py:306`). `turn`은 INSERT 안에서 자동으로 붙으므로 넘기지 않는다.

```python
def _a_session_with_turns(turns, language="en"):
    """학습자 발화만 있는 세션 하나. `client` 픽스처가 DB를 이미 깔아 둔 뒤에 부른다."""
    sid = db.create_session(language, "free", scenario_id="airport-checkin-en")
    for t in turns:
        db.add_message(sid, "user", t["text"],
                       correction=t.get("correction"), suggestion=t.get("suggestion"),
                       ok=t["ok"], fixed=t.get("fixed"), tag=t.get("tag"))
    return sid
```

새 테스트는 **`client` 픽스처만** 받는다 — 그것이 `config.DB_PATH`를 tmp로 돌리고
`db.init_db()`를 부르므로 DB 픽스처가 따로 필요 없다. 세션은 반드시 `client`를 받은 **뒤에**
만든다.

모델을 가로채는 자리도 이 파일의 기존 방식 그대로다:
`monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: ...)`.
`app.llm`이 아니라 **`app.api.llm`**이어야 `api.py`가 이미 들고 있는 참조가 바뀐다.

- [ ] **Step 2: 실패를 확인한다**

Run: `... -m pytest tests/test_api_report.py -q -p no:cacheprovider -k "already_stored or empty_string"`
Expected: FAIL — `KeyError: 'correction'` / `KeyError: 'good'`

- [ ] **Step 3: `session_stats`를 고친다**

`app/db.py`의 `session_stats` 안, `sentences.append(...)` 줄을 바꾸고 `good`을 모은다:

```python
    rows = [m for m in get_messages(session_id) if m["speaker"] == "user"]
    tags, sentences, good = {}, [], []
    for m in rows:
        if m["ok"]:
            # 맞은 문장. 리포트의 '잘한 것' 은 이 목록에서 번호로 고른다 --
            # 모델이 하지 않은 말을 지어낼 수 없게.
            good.append({"said": m["text"]})
            continue
        if m["ok"] is None:
            continue
        if m["tag"] and m["tag"] != "없음":
            tags[m["tag"]] = tags.get(m["tag"], 0) + 1
        if m["fixed"]:
            # correction 과 suggestion 은 대화 중에 이미 만들어 저장해 둔 것이다.
            # 여기서 싣지 않으면 리포트가 두 줄짜리로 줄어든다.
            sentences.append({"said": m["text"], "fixed": m["fixed"], "tag": m["tag"],
                              "correction": m["correction"] or "",
                              "suggestion": m["suggestion"] or ""})
    return {"turns": len(rows),
            "wrong": sum(1 for m in rows if m["ok"] == 0),
            "ungraded": sum(1 for m in rows if m["ok"] is None),
            "tags": tags,
            "sentences": sentences,
            "good": good}
```

docstring 끝에 한 문단을 덧붙인다:

```
    `sentences` 는 said/fixed/tag 만이 아니라 대화 중 저장된 `correction` 과
    `suggestion` 도 싣는다. 리포트의 '왜' 와 '이렇게도' 가 그것이고, 이미 만들어
    둔 것을 버리고 리포트 때 다시 만들 이유가 없다. `good` 은 맞은 문장의 원문
    목록으로, 모델이 '잘한 것' 을 번호로만 고르게 하는 데 쓴다.
```

- [ ] **Step 4: 통과를 확인한다**

Run: `... -m pytest tests/test_api_report.py -q -p no:cacheprovider`
Expected: PASS. 다른 테스트가 `sentences`의 정확한 모양을 단언해 깨지면, 그 테스트가 지키려던 것(말한 것/고친 것이 실린다)을 새 모양에서 지키도록 고치고 이유를 커밋 메시지에 적는다.

- [ ] **Step 5: 전체 스위트**

Run: `... -m pytest -m "not engine" -q -p no:cacheprovider`
Expected: 1135 + 새 테스트 수만큼 passed

- [ ] **Step 6: 커밋**

```bash
git add app/db.py tests/test_api_report.py
git commit -m "fix: the report's stats carry the explanation the conversation already stored

Every wrong turn has had a `correction` and a `suggestion` on its messages
row all along -- made while the learner was still talking -- and
session_stats read only text/fixed/tag, so the report threw both away and
drew two lines. It carries them now, plus the list of sentences that were
right, which is what the model will pick 'what went well' from by number.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 4: 새 리포트 프롬프트

**Files:**
- Modify: `app/prompts.py` (`REPORT_SYSTEM`·`REPORT_SCHEMA`·`build_report_messages` 자리)
- Test: `tests/test_prompts_report.py` (새로)

**Interfaces:**
- Consumes: `notes.choices(language, tag)` (Task 2), `stats["sentences"]`·`stats["good"]` (Task 3)
- Produces:
  - `prompts.REPORT_NOTES_SCHEMA` — `{kinds: [int], summary: str, good: [{no: int, why: str}], next: str}`, 전부 required.
  - `prompts.build_report_notes_messages(language, stats) -> list[dict]`
  - 옛 `REPORT_SYSTEM`·`REPORT_SCHEMA`·`build_report_messages`는 **지운다**.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_prompts_report.py`:

```python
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


def test_each_wrong_sentence_is_numbered_with_its_kinds_to_choose_from():
    text = _text()
    assert "Last weekend I go to Busan." in text
    assert "Last weekend, I went to Busan." in text
    # 갈래는 카탈로그에서 오고, 번호가 붙어 있어야 모델이 숫자로 답할 수 있다.
    assert "1) 지난 일을 현재형으로 말함" in text


def test_the_right_sentences_are_numbered_too_so_good_can_be_picked_by_number():
    text = _text()
    assert "The weather was really good." in text
    assert "We ate a lot of seafood." in text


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


def test_the_schema_asks_for_four_things():
    props = prompts.REPORT_NOTES_SCHEMA["properties"]
    assert set(props) == {"kinds", "summary", "good", "next"}
    assert props["kinds"]["items"]["type"] == "integer"
    assert set(props["good"]["items"]["properties"]) == {"no", "why"}
    assert set(prompts.REPORT_NOTES_SCHEMA["required"]) == set(props)


def test_the_old_report_prompt_is_gone():
    # 한 자리에서만 리포트를 묻는다. 옛 것이 남아 있으면 둘이 갈라진다.
    for name in ("REPORT_SYSTEM", "REPORT_SCHEMA", "build_report_messages"):
        assert not hasattr(prompts, name), name
```

- [ ] **Step 2: 실패를 확인한다**

Run: `... -m pytest tests/test_prompts_report.py -q -p no:cacheprovider`
Expected: FAIL — `AttributeError: module 'app.prompts' has no attribute 'build_report_notes_messages'`

- [ ] **Step 3: 구현한다**

`app/prompts.py`의 옛 `REPORT_SYSTEM`·`REPORT_SCHEMA`·`build_report_messages`를 지우고 그 자리에 쓴다. `from app import notes`를 파일 위쪽 import에 더한다.

```python
# 리포트는 두 번에 나눠 온다. 첫 요청은 모델을 부르지 않고 -- 내 말, 고친 문장,
# 대화 중 저장해 둔 '왜' 와 '이렇게도' 는 이미 손에 있다 -- 이 프롬프트는 두 번째
# 요청이 쓴다. 모델에게 남는 일은 네 가지뿐이다:
#   kinds   틀린 문장이 그 태그의 어느 갈래인가. 숫자만. 규칙과 예문은 카탈로그에서
#           온다 -- 모델에게 긴 설명을 시키면 초당 25~30토큰으로 느리고, 길어질수록
#           한국어에서 이탈한다(실측: 중국어로 답했다).
#   summary 이번 세션 총평.
#   good    맞은 문장 중 좋았던 것. 번호로만 고르게 한다 -- 코치 한마디의
#           example_no 와 같은 방식이라 하지 않은 말이 화면에 오를 수 없다.
#   next    다음에 무엇을 연습할지.
# 지시를 한국어로 쓰는 이유는 REPORT 프롬프트 때와 같다: 영어로 "한국어로 답하라"고
# 하면 이 모델은 영어로 답한다.
# Editing this string? Run pytest tests/test_report_quality.py -m engine
REPORT_NOTES_SYSTEM = """\
당신은 한국인 학생을 가르치는 한국어 원어민 교사입니다.
당신이 말하고 쓰는 언어는 오직 한국어입니다. {lang}은(는) 설명하는 '대상'일 뿐입니다.

학생이 방금 끝낸 {lang} 대화를 보고 네 가지를 답하세요.

- kinds: 고친 문장마다 주어진 갈래 중 어느 것인지 번호 하나. 고친 문장이 나온 순서대로,
  하나도 빠뜨리지 말고 같은 개수로 씁니다. 확신이 서지 않으면 가장 가까운 것을 고릅니다
- summary: 이번 대화가 어땠는지 두세 문장. 잘한 것부터 말합니다. 숫자를 지어내지 않습니다
- good: 맞은 문장 중 좋았던 것 최대 2개. no는 주어진 번호 그대로, why는 무엇이 좋았는지
  한국어 한 문장(40자 이내). 주어진 번호 밖의 문장은 고르지 않습니다.
  좋았다고 할 만한 것이 없으면 빈 배열입니다
- next: 다음 대화에서 무엇을 연습할지 한 문장. 구체적으로

summary, why, next는 모두 한국어로 씁니다. {lang} 표현을 인용할 때만 따옴표 안에 그대로 씁니다.
마크다운과 이모지는 쓰지 않습니다."""


REPORT_NOTES_SCHEMA = {
    "type": "object",
    "properties": {
        "kinds": {"type": "array", "items": {"type": "integer"}},
        "summary": {"type": "string"},
        "good": {
            "type": "array",
            "items": {"type": "object",
                      "properties": {"no": {"type": "integer"}, "why": {"type": "string"}},
                      "required": ["no", "why"]},
        },
        "next": {"type": "string"},
    },
    "required": ["kinds", "summary", "good", "next"],
}


def build_report_notes_messages(language, stats):
    """두 번째 요청. 이미 저장된 correction/suggestion 은 **보내지 않는다** --
    모델이 다시 쓸 필요가 없고, 보내면 그것을 베껴 쓰기만 한다."""
    lang = LANG_NAME[language]
    lines = []

    if stats.get("sentences"):
        lines.append("고친 문장")
        for i, s in enumerate(stats["sentences"], start=1):
            lines.append(f"[{i}] 학생: {s['said']}")
            lines.append(f"    고침: {s['fixed']}")
            choices = notes.choices(language, s.get("tag"))
            lines.append(f"    갈래({s.get('tag') or '없음'}): {choices or '없음'}")
        lines.append("")

    if stats.get("good"):
        lines.append("맞은 문장")
        for i, g in enumerate(stats["good"], start=1):
            lines.append(f"[{i}] {g['said']}")
        lines.append("")

    ranked = sorted(stats.get("tags", {}).items(), key=lambda kv: -kv[1])
    lines.append("이번 대화에서 고친 곳: "
                 + (", ".join(f"{t} {n}회" for t, n in ranked) if ranked else "없음"))

    return [
        {"role": "system", "content": REPORT_NOTES_SYSTEM.format(lang=lang)},
        {"role": "user", "content": "\n".join(lines)},
    ]
```

- [ ] **Step 4: 통과를 확인한다**

Run: `... -m pytest tests/test_prompts_report.py -q -p no:cacheprovider`
Expected: PASS (8 tests)

- [ ] **Step 5: 사보타주**

1. `enumerate(..., start=1)`을 `start=0`으로 (고친 문장 쪽) → `test_each_wrong_sentence_is_numbered_with_its_kinds_to_choose_from`
2. `notes.choices(...)` 줄을 지운다 → 같은 테스트
3. 맞은 문장 블록을 지운다 → `test_the_right_sentences_are_numbered_too_so_good_can_be_picked_by_number`
4. `s['correction']`을 user 턴에 넣는다 → `test_the_stored_explanation_is_not_re_asked_for`
5. `REPORT_NOTES_SYSTEM`에서 `마크다운` 문장을 지운다 → `test_the_system_turn_is_written_in_korean`
6. 옛 `REPORT_SCHEMA`를 되살린다 → `test_the_old_report_prompt_is_gone`
7. 스키마의 `kinds` 항목 타입을 `string`으로 → `test_the_schema_asks_for_four_things`

- [ ] **Step 6: 커밋**

```bash
git add app/prompts.py tests/test_prompts_report.py
git commit -m "feat: the report asks the model for four things -- a kind per fixed sentence, a summary, what went well by number, and what to practise next

The long explanation is gone from the prompt: the rule and the examples come
out of the catalogue, and a number cannot drift into Chinese the way three
paragraphs can. `good` is picked by number off a list the code supplied, the
way 코치 한마디 already picks its example, so nothing the learner did not say
can reach the screen. The correction already stored is not sent back -- the
model would only copy it.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 5: 서버 — 두 번에 나눠 보낸다

**Files:**
- Modify: `app/api.py` (`finish_session` 1597-1655, `session_report` 2046-2070)
- Test: `tests/test_api_report.py`

**Interfaces:**
- Consumes: Task 2 `notes`, Task 3 `stats`, Task 4 `prompts.build_report_notes_messages`·`REPORT_NOTES_SCHEMA`
- Produces:
  - `POST /api/sessions/{id}/end` — 모델 호출 없음. `{summary: "", weak_points: [], next_focus: "", level: "beginner", stats, notes_pending: true}`
  - `GET /api/sessions/{id}/report/notes` — `{summary, next, good: [{said, why}], kinds: [{tag, name, rule, examples} | None], repeated: [{tag, count, rule}]}`. 실패하면 503 `REPORT_NOTES_UNAVAILABLE`.
  - `GET /api/sessions/{id}/report` — 저장된 노트가 있으면 같이 실어 보내고 `notes_pending: false`.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_api_report.py`에 덧붙인다:

```python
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
    kinds = client.get(f"/api/sessions/{session_id}/report/notes").json()["kinds"]
    assert kinds[0] is None
    assert kinds[1]["name"]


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
```

- [ ] **Step 2: 실패를 확인한다**

Run: `... -m pytest tests/test_api_report.py -q -p no:cacheprovider`
Expected: FAIL — `/report/notes` 404, `notes_pending` KeyError

- [ ] **Step 3: `finish_session`을 고친다**

`app/api.py:1620-1655`의 대화 세션 갈래를 통째로 바꾼다:

```python
    stats = db.session_stats(session_id)
    # The right-hand panel's "분" -- active time, not wall time since the
    # session opened (see db.active_minutes).
    stats["minutes"] = db.active_minutes(session_id)

    # No model call here. Everything this screen needs first -- the learner's
    # own words, the fix, and the `왜`/`이렇게도` written while they were still
    # talking -- is already in hand, so the report opens with no wait at all.
    # The rest (the rule for each fix, a summary, what went well) comes from
    # GET .../report/notes, the way my page's 코치 한마디 already works.
    report = {"summary": "", "weak_points": [], "next_focus": ""}
    db.end_session(session_id, json.dumps(report, ensure_ascii=False), "beginner")

    _sweep_recordings(session_id)

    return {**report, "level": "beginner", "stats": stats, "notes_pending": True}
```

> `level`: 세션 하나로 레벨을 정하면 동전 던지기라는 것이 이미 밝혀져 화면에 안 쓴다(`session.js:1029` 주석). 모델을 안 부르므로 `"beginner"`를 그대로 저장한다. `db.stable_level`은 레벨 테스트를 먼저 읽으므로 이 값이 난이도를 바꾸지 않는다.

`REPORT_UNAVAILABLE`이 이제 안 쓰이면 지운다.

- [ ] **Step 4: `GET .../report/notes`를 만든다**

`session_report` 바로 아래에 더한다. 파일 위쪽에 `from app import notes` 와 `_report_notes_locks = defaultdict(threading.Lock)`(코치의 `_coach_locks`와 같은 방식)을 더한다.

```python
REPORT_NOTES_UNAVAILABLE = "설명을 붙이지 못했어요"


def _decorate_notes(language, stats, raw):
    """모델이 돌려준 번호를 카탈로그 내용으로 바꾼다.

    번호는 모델이 고른 값이라 무엇이든 올 수 있다고 보고 거른다 -- 범위를 벗어난
    갈래는 그 문장의 규칙 칸만 비우고, 학습자가 하지 않은 말을 가리키는 `good` 은
    버린다(코치 한마디의 example_no 와 같은 규칙)."""
    sentences = stats.get("sentences") or []
    raw_kinds = raw.get("kinds") or []
    kinds = []
    for i, s in enumerate(sentences):
        number = raw_kinds[i] if i < len(raw_kinds) else None
        kinds.append(notes.kind(language, s.get("tag"), number))

    said = [g["said"] for g in (stats.get("good") or [])]
    good = []
    for g in (raw.get("good") or [])[:2]:
        no, why = g.get("no"), (g.get("why") or "").strip()
        if isinstance(no, int) and not isinstance(no, bool) and 1 <= no <= len(said) and why:
            good.append({"said": said[no - 1], "why": why})

    # 되풀이된 태그의 규칙은 그 태그의 문장들이 고른 갈래 중 가장 많은 것에서
    # 가져온다. 하나도 안 정해졌으면 규칙 없이 태그와 횟수만 남는다.
    repeated = []
    for tag, count in sorted((stats.get("tags") or {}).items(), key=lambda kv: -kv[1]):
        if count < 2:
            continue
        picked = [k for s, k in zip(sentences, kinds) if s.get("tag") == tag and k]
        rule = ""
        if picked:
            names = [k["name"] for k in picked]
            rule = max(picked, key=lambda k: names.count(k["name"]))["rule"]
        repeated.append({"tag": tag, "count": count, "rule": rule})

    return {"summary": (raw.get("summary") or "").strip(),
            "next": (raw.get("next") or "").strip(),
            "good": good, "kinds": kinds, "repeated": repeated}


@router.get("/sessions/{session_id}/report/notes")
def session_report_notes(session_id: int):
    """리포트의 두 번째 절반. 처음 열 때 한 번 만들고 리포트 JSON 안에 저장한다.

    끝난 지 오래된 세션도 여기서 만들어 붙일 수 있다 -- 갈래는 저장된 said/fixed
    만으로 고를 수 있기 때문이다."""
    session = db.get_session(session_id)
    if session is None or not session["report"]:
        raise HTTPException(404, "no report for this session")
    try:
        stored = json.loads(session["report"])
        if not isinstance(stored, dict):
            raise ValueError
    except ValueError:
        stored = {}
    if stored.get("kind") in ("shadow", "timed"):
        raise HTTPException(404, "this report has no notes")

    with _report_notes_locks[session_id]:
        session = db.get_session(session_id)
        stored = json.loads(session["report"]) if session["report"] else {}
        if isinstance(stored, dict) and stored.get("notes"):
            return stored["notes"]

        stats = db.session_stats(session_id)
        try:
            raw = llm.chat_json(
                prompts.build_report_notes_messages(session["language"], stats),
                prompts.REPORT_NOTES_SCHEMA,
            )
        except Exception:
            raise HTTPException(503, REPORT_NOTES_UNAVAILABLE)

        result = _decorate_notes(session["language"], stats, raw)
        stored = stored if isinstance(stored, dict) else {}
        stored["notes"] = result
        db.set_session_report(session_id, json.dumps(stored, ensure_ascii=False))
    return result
```

`app/db.py`에 저장만 바꾸는 함수를 더한다 (`end_session`은 `ended_at`도 건드리므로 재사용할 수 없다):

```python
def set_session_report(session_id, report):
    """리포트 JSON 만 바꾼다. 세션은 이미 끝나 있다."""
    with _connect() as c:
        c.execute("UPDATE sessions SET report = ? WHERE id = ?", (report, session_id))
```

- [ ] **Step 5: `session_report`가 저장된 노트를 실어 보내게 한다**

```python
    stats = db.session_stats(session_id)
    stats["minutes"] = db.active_minutes(session_id)
    saved = report.get("notes")
    return {"summary": (saved or {}).get("summary") or report.get("summary") or "",
            "weak_points": report.get("weak_points") or [],
            "next_focus": (saved or {}).get("next") or report.get("next_focus") or "",
            "notes": saved, "notes_pending": saved is None,
            "level": session["level"], "stats": stats, "mode": session["mode"], "graded": graded}
```

- [ ] **Step 6: 통과를 확인한다**

Run: `... -m pytest tests/test_api_report.py -q -p no:cacheprovider`
Expected: PASS (새 8개 포함)

- [ ] **Step 7: 전체 스위트**

Run: `... -m pytest -m "not engine" -q -p no:cacheprovider`
`build_report_messages`를 쓰던 다른 테스트가 깨지면 새 경로로 옮긴다.

- [ ] **Step 8: 사보타주**

1. `finish_session`에 `llm.chat_json`을 되살린다 → `test_ending_a_session_does_not_call_the_model`
2. `notes` 저장 줄을 지운다 → `test_the_notes_are_made_once_and_stored`
3. `_decorate_notes`의 `1 <= no <= len(said)` 검사를 지운다 → `test_a_good_number_the_learner_never_said_is_dropped`
4. `raw_kinds[i] if i < len(raw_kinds) else None`을 `raw_kinds[i]`로 → `test_a_short_kinds_array_leaves_the_rest_empty` (IndexError)
5. `count < 2` 문턱을 지운다 → `test_a_tag_seen_twice_is_reported_with_its_rule` (1회짜리도 들어옴)
6. `except Exception: raise HTTPException(503, ...)`을 `result = {}`로 → `test_a_failed_note_leaves_the_report_standing`

- [ ] **Step 9: 커밋**

```bash
git add app/api.py app/db.py tests/test_api_report.py
git commit -m "feat: the report opens with no model call and fills in from a second request

Ending a session no longer waits on the model -- the learner's words, the
fix, and the 왜/이렇게도 stored during the conversation are already in hand,
so the report is there the moment 끝내기 is pressed. GET .../report/notes
then brings the rule for each fix, a summary, what went well and what to
practise next, once, stored back into the report JSON.

Everything the model returns is a number that gets checked: a kind out of
range empties only that sentence's rule, a short kinds array leaves the rest
empty, and a `good` pointing at a sentence the learner never said is dropped.
When the call fails the report still stands with its sentences intact --
until now a dead model left one line of apology.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 6: 화면 — 새 문장 카드와 자리 예약

**Files:**
- Modify: `static/js/session.js` (`renderReport` 1041-1110, `reportCard` ~1352, `sentenceCard` 1367)
- Modify: `static/index.html` (`#report` 523-545)
- Test: `static/js/session.test.js`

**Interfaces:**
- Consumes: Task 5의 두 응답
- Produces:
  - `renderReport(data)` — 첫 응답만으로 전부 그리고, `data.notes_pending`이면 `loadReportNotes()`를 부른다.
  - `sentenceCard(sentences)` — 문장마다 `.fix-row`, 그 안에 `.fix-mine`(내 말 · 고친 문장)과 `.fix-learn`(왜 · 규칙 · 이렇게도).
  - `fillReportNotes(notes)` — 비어 있던 자리를 채운다. 테스트가 부를 수 있게 export.

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`static/js/session.test.js`에 덧붙인다. 파일 위쪽의 기존 dom-shim 설정과 `$` 헬퍼를 그대로 쓴다.

```js
const REPORT = {
  stats: {
    turns: 4, wrong: 1, ungraded: 0, minutes: 6,
    tags: { 시제: 1 },
    sentences: [{
      said: 'Last weekend I go to Busan.',
      fixed: 'Last weekend, I went to Busan.',
      tag: '시제',
      correction: '지난 주말 일이니 과거형 went 를 씁니다.',
      suggestion: 'I took the KTX down to Busan last weekend.',
    }],
    good: [{ said: 'The weather was really good.' }],
  },
  summary: '', weak_points: [], next_focus: '', notes_pending: true,
};

const NOTES = {
  summary: '이야기를 잘 이어 갔어요.',
  next: '지난 일을 말할 때 과거형을 먼저 떠올려 보세요.',
  good: [{ said: 'The weather was really good.', why: '날씨를 자연스럽게 말했어요.' }],
  kinds: [{ name: '지난 일을 현재형으로 말함',
            rule: '지난 일은 동사를 과거형으로. go → went, eat → ate',
            examples: ['Last weekend I went to Busan.', 'I ate lunch at noon.'] }],
  repeated: [],
};

test('the sentence card shows my words, the fix, why, and what to say instead', () => {
  onReportScreen();
  session.renderReport(REPORT);
  const row = document.querySelector('.fix-row');
  const text = row.textContent;
  assert.ok(text.includes('Last weekend I go to Busan.'));
  assert.ok(text.includes('Last weekend, I went to Busan.'));
  assert.ok(text.includes('지난 주말 일이니 과거형 went 를 씁니다.'));
  assert.ok(text.includes('I took the KTX down to Busan last weekend.'));
});

test('the learner\u2019s own words are never struck through', () => {
  onReportScreen();
  session.renderReport(REPORT);
  const said = document.querySelector('.fix-row .said');
  assert.ok(!/line-through/.test(said.getAttribute('style') || ''));
  assert.ok(!said.className.includes('strike'));
});

test('a sentence with no stored explanation draws no empty rows', () => {
  onReportScreen();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats,
    sentences: [{ ...REPORT.stats.sentences[0], correction: '', suggestion: '' }] } });
  const row = document.querySelector('.fix-row');
  assert.equal(row.querySelectorAll('.fix-why').length, 0);
  assert.equal(row.querySelectorAll('.fix-also').length, 0);
});

test('the rule slot holds its place before the notes land, and does not move after', () => {
  onReportScreen();
  session.renderReport(REPORT);
  const slot = document.querySelector('.fix-rule');
  assert.ok(slot, '규칙 자리는 처음부터 있다');
  assert.ok(slot.className.includes('skeleton'));
  const lines = slot.querySelectorAll('.skeleton-line').length;
  assert.equal(lines, 3, '규칙 1줄 + 예문 2줄');
  session.fillReportNotes(NOTES);
  assert.ok(!slot.className.includes('skeleton'));
  assert.ok(slot.textContent.includes('지난 일은 동사를 과거형으로'));
  assert.ok(slot.textContent.includes('I ate lunch at noon.'));
});

test('the summary, what went well and what is next arrive with the notes', () => {
  onReportScreen();
  session.renderReport(REPORT);
  session.fillReportNotes(NOTES);
  const body = $('report-body').textContent;
  assert.ok(body.includes('이야기를 잘 이어 갔어요.'));
  assert.ok(body.includes('잘한 것'));
  assert.ok(body.includes('The weather was really good.'));
  assert.ok(body.includes('날씨를 자연스럽게 말했어요.'));
  assert.ok(body.includes('지난 일을 말할 때 과거형을 먼저'));
});

test('nothing worth praising leaves no empty card', () => {
  onReportScreen();
  session.renderReport(REPORT);
  session.fillReportNotes({ ...NOTES, good: [] });
  assert.equal(document.querySelectorAll('.report-good').length, 0);
});

test('a repeated tag is named with its count and its rule', () => {
  onReportScreen();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats, tags: { 시제: 3 } } });
  session.fillReportNotes({ ...NOTES,
    repeated: [{ tag: '시제', count: 3, rule: '지난 일은 동사를 과거형으로.' }] });
  const card = document.querySelector('.report-repeated');
  assert.ok(card.textContent.includes('시제'));
  assert.ok(card.textContent.includes('3회'));
  assert.ok(card.textContent.includes('지난 일은 동사를 과거형으로.'));
});

test('a failed note leaves the sentences and offers another go', () => {
  onReportScreen();
  session.renderReport(REPORT);
  session.reportNotesFailed();
  const body = $('report-body').textContent;
  assert.ok(body.includes('설명을 붙이지 못했어요'));
  assert.ok(body.includes('지난 주말 일이니 과거형 went 를 씁니다.'), '앞부분은 남는다');
  assert.ok($('report-notes-retry'));
});

test('the old 외워둘 표현 card is gone', () => {
  onReportScreen();
  session.renderReport({ ...REPORT, expressions: ['하나', '둘'] });
  assert.ok(!$('report-body').textContent.includes('외워둘 표현'));
});
```

`onReportScreen()`이 그 파일에 없으면, 다른 스크린 헬퍼(`onResultScreen` 등)와 같은 방식으로 `#report`를 보이게 하는 헬퍼를 쓴다.

- [ ] **Step 2: 실패를 확인한다**

Run: `node --test --test-force-exit static/js/session.test.js`
Expected: FAIL — `session.fillReportNotes is not a function`

- [ ] **Step 3: 마크업을 더한다**

`static/index.html`의 `#report` 안, `#report-counts` 바로 아래에 한 줄을 더한다:

```html
          <p id="report-notes-status" class="hint fade is-invisible" aria-live="polite" aria-hidden="true">설명을 붙이는 중이에요 · 3~5초</p>
```

`#report-wait` 덮개(`index.html:385-391`)는 남겨 둔다 — 1분 말하기와 쉐도잉이 아직 쓴다. 대화 세션에서만 안 띄운다.

- [ ] **Step 4: `session.js`를 고친다**

`sentenceCard`를 다시 쓴다:

```js
/* 문장 하나가 곧 한 번의 배움이다. 왼쪽은 학습자가 한 말과 고친 문장, 오른쪽은
   배울 것 -- 왜 틀렸는지, 규칙과 예문, 이렇게도 말할 수 있다. 왜와 이렇게도는
   대화 중에 이미 만들어 저장해 둔 것이라 리포트가 뜨는 순간 차 있고, 규칙만
   자리를 잡아 둔 채 두 번째 요청을 기다린다.

   학습자가 한 말에 줄을 긋지 않는다: 1분 말하기가 이미 긋지 않고, 틀린 말을
   지워야 할 것으로 보이게 하는 것이 이 화면이 하려는 일이 아니다. */
function sentenceCard(sentences) {
  const card = document.createElement('section');
  card.className = 'report-card';
  const heading = document.createElement('p');
  heading.className = 'label';
  heading.textContent = '다시 말해볼 문장';
  card.append(heading);
  for (const s of sentences) {
    const row = document.createElement('div');
    row.className = 'fix-row';

    const mine = document.createElement('div');
    mine.className = 'fix-mine';
    mine.append(labelled('내 말', s.said, 'said'),
                labelled('고친 문장', s.fixed, 'fixed'));

    const learn = document.createElement('div');
    learn.className = 'fix-learn';
    if (s.tag && s.tag !== '없음') {
      const tag = document.createElement('p');
      tag.className = 'fix-tag';
      tag.textContent = s.tag;
      learn.append(tag);
    }
    if (s.correction) learn.append(labelled('왜', s.correction, 'fix-why'));
    // 규칙은 두 번째 요청에서 온다. 세 줄(규칙 1 + 예문 2) 자리를 미리 잡아 두어
    // 채워질 때 아래가 밀리지 않는다.
    learn.append(ruleSlot());
    if (s.suggestion) learn.append(labelled('이렇게도', s.suggestion, 'fix-also'));

    row.append(mine, learn);
    card.append(row);
  }
  return card;
}

function labelled(label, body, cls) {
  const box = document.createElement('div');
  box.className = cls;
  const head = document.createElement('p');
  head.className = 'label';
  head.textContent = label;
  const text = document.createElement('p');
  text.textContent = body;
  box.append(head, text);
  return box;
}

function ruleSlot() {
  const box = document.createElement('div');
  box.className = 'fix-rule skeleton';
  for (let i = 0; i < 3; i++) {
    const line = document.createElement('span');
    line.className = 'skeleton-line';
    box.append(line);
  }
  return box;
}
```

`renderReport`의 카드 조립 부분을 바꾼다:

```js
  const body = $('report-body');
  body.replaceChildren();
  // 총평·되풀이된 것·잘한 것·다음엔 은 두 번째 요청에서 온다. 자리를 먼저
  // 잡아 두고 채운다 -- 나중에 끼워 넣으면 읽던 자리가 밀린다.
  body.append(pendingCard('총평', 'report-summary', 3));
  body.append(pendingCard('이번에 되풀이된 것', 'report-repeated', 2));
  const hasSentenceCard = Boolean(s.sentences && s.sentences.length);
  if (hasSentenceCard) body.append(sentenceCard(s.sentences));
  body.append(pendingCard('잘한 것', 'report-good', 2));
  body.append(pendingCard('다음엔 이것을', 'report-next', 1));
```

그리고 `renderReport` 끝에서:

```js
  if (data.notes) fillReportNotes(data.notes);
  else if (data.notes_pending) loadReportNotes(data.session_id ?? state.sessionId);
```

새 함수들 (`pendingCard`·`fillReportNotes`·`reportNotesFailed`·`loadReportNotes`)을 더하고 `fillReportNotes`와 `reportNotesFailed`를 **export**한다. 빈 카드는 채울 것이 없으면 **지운다**(빈 껍데기를 남기지 않는다). `loadReportNotes`는 `#report-notes-status`의 `is-invisible`을 벗기고, 끝나면 다시 씌운다.

- [ ] **Step 5: 통과를 확인한다**

Run: `node --test --test-force-exit static/js/session.test.js`
Expected: PASS

- [ ] **Step 6: 전체 node 스위트**

Run: `node --test --test-force-exit static/js/*.test.js`
Expected: 594 + 새 9개

- [ ] **Step 7: 사보타주**

1. `ruleSlot`의 `skeleton-line` 개수를 2로 → 자리 예약 테스트
2. `fillReportNotes`에서 `skeleton` 클래스를 안 벗긴다 → 같은 테스트
3. `s.correction` 조건을 지워 빈 것도 그린다 → `a sentence with no stored explanation...`
4. `.said`에 `text-decoration: line-through`를 준다 → 취소선 테스트
5. `good`이 비어도 카드를 남긴다 → `nothing worth praising...`
6. `reportNotesFailed`가 `body.replaceChildren()`을 부른다 → `a failed note leaves the sentences...`
7. `expressions` 카드를 되살린다 → `the old 외워둘 표현 card is gone`

- [ ] **Step 8: 커밋**

```bash
git add static/js/session.js static/js/session.test.js static/index.html
git commit -m "feat: a fixed sentence gets my words and the fix on the left, and why, the rule and 이렇게도 on the right

The 왜 and the 이렇게도 were stored while the learner was still talking, so
they are there the moment the report opens; only the rule waits, in a slot
already three lines tall so nothing moves when it lands. The learner's own
words are no longer struck through -- 1분 말하기 never struck them, and a
mistake is not something to cross out.

외워둘 표현 is gone: it was handing back the fixes from the card above it.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 7: 배치 — 두 칸 카드와 900px 접힘

**Files:**
- Modify: `static/css/components.css` (리포트 구역), `static/css/tokens.css`
- Test: `tests/test_report_desktop_css.py` (새로)

**Interfaces:**
- Consumes: Task 6의 클래스 이름 (`.fix-row`, `.fix-mine`, `.fix-learn`, `.fix-rule`, `.fix-tag`, `.report-repeated`, `.report-good`)
- Produces: 없음 (마지막 화면 작업)

- [ ] **Step 1: 실패하는 테스트를 쓴다**

`tests/test_report_desktop_css.py`. **Task 4에서 쓴 `tests/test_practice_desktop_css.py`의 헬퍼를 그대로 베껴 온다** — `_without_media`/`_rule`(미디어 밖 유일성 검사)/`_block_with`/`_TREE` 파싱까지. 그 파일이 왜 그렇게 생겼는지는 그 파일 docstring에 있다.

```python
def test_the_report_fills_the_content_width():
    assert "max-width: var(--content-w)" in _rule("#report")


def test_a_fixed_sentence_is_my_words_beside_what_to_learn():
    row = _rule(".fix-row")
    assert "display: grid" in row
    assert "grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)" in row
    assert "gap: var(--space-6)" in row
    assert "align-items: start" in row


def test_the_learners_words_are_never_struck_through():
    # 이 한 줄이 이 파일의 이유 중 하나다.
    assert "line-through" not in _rule(".fix-row .said")
    assert "line-through" not in COMPONENTS.split("/* --- report")[-1]


def test_the_rule_slot_is_three_lines_tall_before_it_is_filled():
    slot = _rule(".fix-rule")
    assert "min-height: calc(3 * 1.55em)" in slot


def test_the_slot_is_the_same_height_once_it_is_filled():
    # 스켈레톤이 아니라 자리 자체가 높이를 갖는다 -- 채워져도 안 움직인다.
    assert "min-height" not in _rule(".fix-rule.skeleton")


def test_below_900px_the_card_is_one_column():
    fold = _block_with(900, ".fix-row")
    assert "grid-template-columns: minmax(0, 1fr)" in _rule(".fix-row", fold)


def test_no_motion_and_no_literal_colours():
    _no_motion_or_literal_colour((
        "#report", ".fix-row", ".fix-mine", ".fix-learn", ".fix-rule", ".fix-tag",
        ".report-repeated", ".report-good",
    ))
```

- [ ] **Step 2: 실패를 확인한다**

Run: `... -m pytest tests/test_report_desktop_css.py -q -p no:cacheprovider`
Expected: FAIL — `no rule for .fix-mine`

- [ ] **Step 3: CSS를 쓴다**

`components.css`의 리포트 구역. `.fix-row`의 기존 규칙(취소선 포함)을 바꾼다.

```css
/* --- 리포트의 고친 문장 ---
   왼쪽은 학습자가 한 말과 고친 문장, 오른쪽은 배울 것. 눈이 왼쪽에서 문장을
   확인하고 오른쪽으로 넘어간다. 규칙만 두 번째 요청에서 오므로 그 자리는 처음부터
   세 줄(규칙 1 + 예문 2) 높이를 갖는다 -- 스켈레톤이 아니라 자리 자체가 높이를
   가져야 채워질 때 아래가 밀리지 않는다.
   학습자가 한 말에 줄을 긋지 않는다: 1분 말하기가 이미 긋지 않는다. */
#report { max-width: var(--content-w); margin: 0 auto; }
.fix-row { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
           gap: var(--space-6); align-items: start;
           padding: var(--space-4) 0; border-top: 1px solid var(--line); }
.fix-row:first-of-type { border-top: 0; }
.fix-mine, .fix-learn { display: grid; gap: var(--space-3); min-width: 0; }
.fix-row .said { color: var(--text); }
.fix-row .fixed p:last-child { color: var(--correct-ink); font-weight: 600; }
.fix-tag { font-size: var(--text-xs); font-weight: 600; padding: 2px var(--space-2);
           border-radius: var(--radius-pill); background: var(--surface-sunken);
           color: var(--text-dim); justify-self: start; }
.fix-rule { display: grid; gap: var(--space-1); min-height: calc(3 * 1.55em);
            align-content: start; }
.fix-rule .example { color: var(--text-dim); font-size: var(--text-sm); }
.report-repeated .count { color: var(--text-dim); }
@media (max-width: 900px) {
  .fix-row { grid-template-columns: minmax(0, 1fr); gap: var(--space-4); }
}
```

`.skeleton`·`.skeleton-line`은 이미 있는 것을 쓴다. 없으면 마이페이지 코치가 쓰는 규칙을 찾아 같은 것을 쓴다.

- [ ] **Step 4: 통과를 확인한다**

Run: `... -m pytest tests/test_report_desktop_css.py -q -p no:cacheprovider`
Expected: PASS (7 tests)

- [ ] **Step 5: 사보타주**

1. `.fix-row`를 한 칸으로 → `test_a_fixed_sentence_is_my_words_beside_what_to_learn`
2. `.fix-row .said`에 `text-decoration: line-through`를 준다 → `test_the_learners_words_are_never_struck_through`
3. `.fix-rule`의 `min-height`를 지운다 → `test_the_rule_slot_is_three_lines_tall_before_it_is_filled`
4. `min-height`를 `.fix-rule.skeleton`으로 옮긴다 → `test_the_slot_is_the_same_height_once_it_is_filled`
5. 900px 블록을 지운다 → `test_below_900px_the_card_is_one_column`
6. `.fix-tag`에 `transition`을 준다 → `test_no_motion_and_no_literal_colours`
7. 파일 뒤에 `.fix-rule { min-height: 0 }`을 붙인다 → `_rule`의 유일성 검사

- [ ] **Step 6: 브라우저로 잰다**

8010을 띄우고(`C:/git/Monologue/venv/Scripts/python.exe -m uvicorn app.main:app --port 8010 --app-dir <워크트리>`), 창이 넓으면 iframe 하니스로 폭을 고정해 잰다(메모리 `phase2c-status` 참고).

- 1570 / 1200 / 901 / 880 / 820px에서 리포트를 연다
- **규칙이 채워지기 전과 후, 카드 높이가 같은지** — 이것이 이 작업의 핵심 측정이다
- 두 칸이 900px 위에서만 나오는지, 아래에서 한 칸이 되는지
- 취소선이 없는지
- 설명을 붙이는 중 줄이 뜨고 사라질 때 아래가 안 밀리는지

- [ ] **Step 7: 전체 스위트 + 커밋**

```bash
... -m pytest -m "not engine" -q -p no:cacheprovider
node --test --test-force-exit static/js/*.test.js
git add static/css/components.css static/css/tokens.css tests/test_report_desktop_css.py
git commit -m "feat: the report's fixed sentences go two columns -- my words beside what to learn

The rule slot carries its three lines (one rule, two examples) on the slot
itself, not on the skeleton, so the card is the same height before and after
the notes land. Under 900px it is one column, the phone's order.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 8: 실제 모델로 품질을 확인한다

**Files:**
- Create: `tests/test_report_quality.py`

**Interfaces:**
- Consumes: Task 4 프롬프트, Task 2 카탈로그
- Produces: 없음

- [ ] **Step 1: 품질 테스트를 쓴다**

`tests/test_report_quality.py`. 기존 `tests/test_coach_quality.py`의 `-m engine` 표시·표본 반복 방식을 따른다.

```python
"""실제 모델로 리포트 노트를 본다. Ollama 가 켜져 있어야 한다.

Run: pytest tests/test_report_quality.py -m engine
"""
import re

import pytest

from app import llm, prompts

pytestmark = pytest.mark.engine

HANGUL = re.compile(r"[가-힣]")
CJK = re.compile(r"[\u4e00-\u9fff]")

CASES = [
    ({"said": "Last weekend I go to Busan.", "fixed": "Last weekend, I went to Busan.",
      "tag": "시제"}, 1),
    ({"said": "I felt very relax.", "fixed": "I felt really relaxed.", "tag": "어휘"}, 2),
    ({"said": "She like coffee.", "fixed": "She likes coffee.", "tag": "단복수"}, 2),
    ({"said": "I go to the school by bus.", "fixed": "I go to school by bus.",
      "tag": "관사"}, 3),
]


def _ask(stats):
    return llm.chat_json(prompts.build_report_notes_messages("en", stats),
                         prompts.REPORT_NOTES_SCHEMA)


def _stats(sentences, good=()):
    tags = {}
    for s in sentences:
        tags[s["tag"]] = tags.get(s["tag"], 0) + 1
    return {"turns": len(sentences) + len(good), "wrong": len(sentences), "ungraded": 0,
            "tags": tags,
            "sentences": [{**s, "correction": "", "suggestion": ""} for s in sentences],
            "good": [{"said": g} for g in good]}


def test_the_kind_it_picks_is_mostly_the_right_one():
    """갈래가 틀려도 규칙이 조금 빗나갈 뿐 화면은 무너지지 않는다. 그래도 과반은 맞아야
    이 설계가 값을 한다."""
    hits = 0
    for sentence, want in CASES:
        got = _ask(_stats([sentence])).get("kinds") or []
        if got and got[0] == want:
            hits += 1
    assert hits >= 3, f"{hits}/4"


def test_the_summary_is_korean_and_never_chinese():
    """이 모델은 길게 쓰게 하면 중국어로 샌다. 짧게 쓰게 하는 것이 그 대책이고,
    이 테스트가 그 대책을 지킨다."""
    for _ in range(3):
        got = _ask(_stats([c[0] for c in CASES],
                          good=["The weather was really good.", "We ate a lot of seafood."]))
        for field in (got.get("summary", ""), got.get("next", "")):
            assert HANGUL.search(field), field
            assert len(CJK.findall(field)) <= len(HANGUL.findall(field)) * 0.1, field


def test_good_points_at_a_sentence_that_was_actually_said():
    got = _ask(_stats([CASES[0][0]],
                      good=["The weather was really good.", "We ate a lot of seafood."]))
    for g in got.get("good") or []:
        assert 1 <= g["no"] <= 2, g
        assert HANGUL.search(g["why"]), g


def test_it_returns_one_kind_per_fixed_sentence():
    sentences = [c[0] for c in CASES]
    got = _ask(_stats(sentences))
    assert len(got.get("kinds") or []) == len(sentences)
```

- [ ] **Step 2: Ollama를 켜고 돌린다**

```bash
"C:/Users/kimyo/AppData/Local/Programs/Ollama/ollama.exe" serve &
... -m pytest tests/test_report_quality.py -m engine -q -p no:cacheprovider
```

- [ ] **Step 3: 떨어지면 프롬프트를 고친다**

`test_the_kind_it_picks_is_mostly_the_right_one`이 떨어지면 `REPORT_NOTES_SYSTEM`의 `kinds` 설명을 손본다(갈래 이름을 더 또렷하게 쓰거나, 카탈로그의 `name`을 고친다). **고친 이유와 전후 수치를 리포트에 적는다.**

`test_the_summary_is_korean_and_never_chinese`가 떨어지면 총평 길이 제한을 더 죈다("두세 문장" → "두 문장, 80자 이내").

- [ ] **Step 4: 커밋**

```bash
git add tests/test_report_quality.py
git commit -m "test: the real model picks the right kind, writes Korean, and points good at something that was said

Marked engine, so it runs only with Ollama up. The Chinese check is the one
that matters: this model drifts out of Korean as the answer gets longer, and
keeping every generated field short is the whole defence.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Task 9: 옛 리포트와 마무리

**Files:**
- Modify: `static/js/mypage.js` (기록 탭에서 옛 리포트를 여는 경로), `app/api.py`
- Test: `tests/test_api_report.py`, `static/js/session.test.js`

**Interfaces:**
- Consumes: Task 5·6 전부
- Produces: 없음

- [ ] **Step 1: 실패하는 테스트를 쓴다**

```python
def test_an_old_prose_report_still_opens(client):
    """리포트 칸에는 네 모양이 있다 -- 옛 산문, 옛 JSON, kind 표시, 새 JSON."""
    from app import db
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제",
         "correction": "왜", "suggestion": "이렇게도"}])
    db.end_session(session_id, "옛날에는 산문이 저장됐다.", "beginner")
    body = client.get(f"/api/sessions/{session_id}/report").json()
    assert body["graded"] is False
    assert body["summary"] == "옛날에는 산문이 저장됐다."
    # 설명은 messages 에 있으므로 옛 세션도 바로 받는다.
    assert body["stats"]["sentences"][0]["correction"] == "왜"


def test_an_old_json_report_can_still_get_notes(client, monkeypatch):
    from app import db
    monkeypatch.setattr("app.api.llm.chat_json", lambda messages, schema, **kw: {
        "kinds": [1], "summary": "새로 붙인 총평", "good": [], "next": "n"})
    session_id = _a_session_with_turns([
        {"text": "a", "ok": 0, "fixed": "b", "tag": "시제", "correction": "", "suggestion": ""}])
    db.end_session(session_id, '{"summary": "옛 총평", "weak_points": [], '
                               '"expressions": [], "next_focus": ""}', "beginner")
    got = client.get(f"/api/sessions/{session_id}/report/notes").json()
    assert got["summary"] == "새로 붙인 총평"
    assert got["kinds"][0]["name"]


def test_a_shadow_or_timed_report_has_no_notes(client):
    from app import db
    session_id = _a_session_with_turns([])
    db.end_session(session_id, '{"kind": "timed"}', "beginner")
    assert client.get(f"/api/sessions/{session_id}/report/notes").status_code == 404
```

- [ ] **Step 2: 실패를 확인하고 고친다**

Run: `... -m pytest tests/test_api_report.py -q -p no:cacheprovider -k old_or_shadow`

Task 5의 `session_report_notes`가 이미 `kind` 검사를 하고 있으면 세 번째는 바로 통과한다. 앞의 둘은 `session_report`가 옛 모양을 계속 다루는지에 달려 있다.

- [ ] **Step 3: 마이페이지에서 옛 리포트를 열 때도 노트가 붙게 한다**

`static/js/mypage.js`가 리포트를 열 때 `renderReport`를 부르므로, `notes_pending`이 실려 오면 Task 6의 `loadReportNotes`가 그대로 돈다. 세션 id가 `renderReport`에 닿는지 확인하고, 안 닿으면 응답에 `session_id`를 실어 보낸다.

- [ ] **Step 4: 전체 스위트**

```bash
... -m pytest -m "not engine" -q -p no:cacheprovider
node --test --test-force-exit static/js/*.test.js
```

- [ ] **Step 5: 브라우저로 끝에서 끝까지 한 번**

Ollama를 켜고 8010에서 **진짜 대화를 한 번** 하고 끝낸다.

- 끝내기를 누른 순간 리포트가 **바로** 뜨는지 (덮개 없이)
- 문장 카드에 내 말·고친 문장·왜·이렇게도가 이미 차 있는지
- `설명을 붙이는 중이에요 · 3~5초`가 뜨고, 규칙·총평·잘한 것·다음엔이 채워지는지
- **채워질 때 아무것도 안 움직이는지**
- 마이페이지 기록에서 그 리포트를 다시 열면 모델을 안 부르고 바로 다 보이는지
- 옛 세션 하나를 열어서 왜·이렇게도가 나오고, 노트가 붙는지

- [ ] **Step 6: 커밋**

```bash
git add app/api.py static/js/mypage.js tests/test_api_report.py
git commit -m "fix: reports written before this change open too, and can still be given their notes

sessions.report now holds four shapes -- old prose, the old JSON, the
shadow/timed markers, and the new JSON with notes. The explanation an old
session shows comes off its messages rows, so it is there without asking the
model anything; its rule and summary are made the first time it is opened.

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

## Self-Review

**스펙 대비 빠진 것:** 없음.

| 스펙 | 작업 |
|---|---|
| 카탈로그 (`data/feedback_notes.json`), 어조 | Task 1 |
| `app/notes.py` 순수 함수 | Task 2 |
| `session_stats`가 correction·suggestion·good | Task 3 |
| 새 프롬프트, 옛 것 삭제, `FEEDBACK_SYSTEM` 불변 | Task 4 |
| `/end`에서 모델 제거, `/report/notes` 신설, 캐시, 실패 처리, `kinds`·`good` 검증, 되풀이 카드 | Task 5 |
| 문장 카드 네 줄, 자리 예약, 외워둘 표현 삭제, 취소선 제거, 대기 줄 | Task 6 |
| 두 칸 배치, 900px 접힘, 모션·색상 금지 | Task 7 |
| 품질 테스트 (`-m engine`) | Task 8 |
| 옛 리포트 네 모양 | Task 9 |

**이름 일관성:** `notes.kinds/kind/choices` (Task 2) → Task 4·5에서 같은 이름으로 쓴다. `REPORT_NOTES_SCHEMA`·`build_report_notes_messages` (Task 4) → Task 5·8에서 같다. `.fix-row`·`.fix-mine`·`.fix-learn`·`.fix-rule`·`.fix-tag` (Task 6) → Task 7에서 같다. `fillReportNotes`·`reportNotesFailed` (Task 6) → 테스트에서 같다.

**주의:** Task 3의 `_a_session_with_turns`는 `db.add_message`의 실제 시그니처를 확인하고 맞춰야 한다 — 그 한 군데만 계획이 현물을 가정한다. Task 6의 `onReportScreen()`도 마찬가지로 기존 헬퍼를 확인하고 쓴다.
