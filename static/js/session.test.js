/* startScript builds the script panel's HTML by interpolating each line's
 * text directly into innerHTML. Scenario text now comes from a local LLM
 * (POST /scenarios/generate), so a script line is no longer necessarily
 * something this codebase wrote -- it must be escaped the same way
 * renderTokens (reading.js) already escapes every token it draws.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import './dom-shim.js';
import { $, state } from './api.js';
import * as router from './router.js';
import { jsonResponse, resetDom, stubFetch } from './dom-shim.js';

/* A fake SpeechRecognition, installed before session.js (and, transitively,
 * audio.js) is ever evaluated -- mirrors audio.test.js's own fake, and for
 * the same reason: without one, `recognition` comes back null (a real,
 * mic-less browser is dom-shim's default -- see its own header comment), and
 * `startRespeak` bails out on its `if (!recognition)` guard before ever
 * touching `activeRespeak` or the turn state machine. The re-speak-ends-via-
 * the-big-mic bug below cannot be driven at all without this.
 *
 * `session.js` is therefore imported dynamically, after this is installed on
 * `window` -- a plain top-level `import` is hoisted and would evaluate
 * audio.js (and cache its `recognition` as null) before this file's own code
 * had a chance to run. */
let rec = null;
class FakeRecognition {
  constructor() { this.calls = []; rec = this; }
  start() { this.calls.push('start'); }
  stop() { this.calls.push('stop'); }
  abort() { this.calls.push('abort'); }
}
window.webkitSpeechRecognition = FakeRecognition;

/* dom-shim's Audio records nothing; this one keeps every clip made, so a test
 * can see which key the report's ▶ 원어민 button played (shadow.test.js has
 * the same override, for the same reason). */
const clips = [];
globalThis.Audio = class Audio {
  constructor(src) { this.src = src; clips.push(this); }
  addEventListener() {}
  play() { return Promise.resolve(); }
  pause() { this.paused = true; }
};
const lastClip = () => clips[clips.length - 1];

const session = await import('./session.js');
const { startSession, nextScriptLine, endSession, refreshHealth } = session;

/* dom-shim's textContent is a plain field, not an aggregate of children --
 * these walk the tree the way a browser's textContent would. Same helpers as
 * mypage.test.js / home.test.js. */
const text = (n) => (n.textContent || '') + (n.childNodes || []).map(text).join('');
function findByClass(el, cls) {
  if (el.classList && el.classList.contains(cls)) return el;
  for (const c of el.children || []) { const hit = findByClass(c, cls); if (hit) return hit; }
  return null;
}
/* Task 7: the round table has more than one row, so a test needs every match,
 * not just the first. */
function findAllByClass(el, cls, out = []) {
  if (el.classList && el.classList.contains(cls)) out.push(el);
  for (const c of el.children || []) findAllByClass(c, cls, out);
  return out;
}

test('a script line with HTML-like text is escaped, not injected, into the panel', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en'; // avoid the ja-only annotate() round trip; irrelevant to escaping
  stubFetch(async (url) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 1,
        mode: 'script',
        lines: [{ speaker: 'bot', text: '<img src=x onerror=alert(1)>' }],
      });
    }
    return jsonResponse({});
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 's1' });

  const html = $('panel-body').innerHTML;
  assert.doesNotMatch(html, /<img/, 'raw HTML from a script line must not reach innerHTML unescaped');
  assert.match(html, /&lt;img/);
});

/* Fix 1: advanceScript plays a bot line's audio and draws its bubble at the
 * same moment. Before this fix the bubble was drawn a beat later, only when
 * the learner pressed next -- what they heard was never what the chat log
 * showed at the time they heard it. */
test('a bot script line gets its bubble the same moment its audio would play', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  stubFetch(async (url) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 1,
        mode: 'script',
        lines: [
          { speaker: 'bot', text: 'Morning! Ready for standup?', audio_key: 'k0' },
          { speaker: 'user', text: "Yeah, give me a sec. Okay, I'm ready." },
        ],
      });
    }
    return jsonResponse({});
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'standup-meeting-en' });

  const bubbles = $('conversation').children.filter((n) => n.className === 'msg bot');
  assert.equal(bubbles.length, 1, 'the opening bot line must already be drawn, not deferred to next');
  assert.equal(bubbles[0].textContent, 'Morning! Ready for standup?');
  assert.equal(bubbles[0].dataset.audioKey, 'k0');
});

test('advancing past a bot line does not draw a second bubble for it', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  stubFetch(async (url) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 1,
        mode: 'script',
        lines: [
          { speaker: 'bot', text: 'Morning!', audio_key: 'k0' },
          { speaker: 'user', text: 'Hi.' },
        ],
      });
    }
    return jsonResponse({});
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });
  await nextScriptLine(); // learner presses "next" past the bot's line

  const botBubbles = $('conversation').children.filter((n) => n.className === 'msg bot');
  assert.equal(botBubbles.length, 1, 'the bot line must be drawn exactly once, not twice');
});

test('drawing a bot script line stores it, keyed by its own index', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  const stored = [];
  stubFetch(async (url, options) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 42,
        mode: 'script',
        lines: [{ speaker: 'bot', text: 'Morning!', audio_key: 'k0' }],
      });
    }
    if (url === '/api/sessions/42/script-line') {
      stored.push(JSON.parse(options.body));
      return jsonResponse({ stored: true });
    }
    return jsonResponse({});
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });

  assert.deepEqual(stored, [{ index: 0 }]);
});

test('a failed script-line store does not interrupt the session', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  stubFetch(async (url) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 1,
        mode: 'script',
        lines: [{ speaker: 'bot', text: 'Morning!', audio_key: 'k0' }],
      });
    }
    if (url === '/api/sessions/1/script-line') return jsonResponse({}, { ok: false, status: 500 });
    return jsonResponse({});
  });

  // Must not throw or reject -- the bubble is already drawn and that is the
  // contract, the same as reading.js's annotate().
  await assert.doesNotReject(
    startSession({ language: 'en', mode: 'script', scenarioId: 'x' }),
  );
  assert.equal($('conversation').children.filter((n) => n.className === 'msg bot').length, 1);
});

/* Fix 3: the learner's script turn posts to /script-turn, not /chat -- no LLM
 * reply to invent, no grammar feedback to render. */
test('a script turn is sent to /script-turn, not /chat', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  const calls = [];
  stubFetch(async (url, options) => {
    calls.push(url);
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 7,
        mode: 'script',
        lines: [{ speaker: 'user', text: 'Hello.' }],
      });
    }
    if (url === '/api/script-turn') return jsonResponse({ turn: 1 });
    return jsonResponse({});
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });
  $('text-input').value = 'Hello.';
  await nextScriptLine();

  assert.ok(calls.includes('/api/script-turn'), 'must post to /script-turn');
  assert.ok(!calls.includes('/api/chat'), 'must not post to /chat');
});

test('reading the script line correctly shows a good accuracy result', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  stubFetch(async (url) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 7,
        mode: 'script',
        lines: [{ speaker: 'user', text: 'Hello there.' }],
      });
    }
    return jsonResponse({ turn: 1 });
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });
  $('text-input').value = 'hello there'; // matches() ignores case/punctuation
  await nextScriptLine();

  const result = $('conversation').children.find((n) => n.className.includes('respeak-result'));
  assert.ok(result, 'an accuracy result must be rendered under the learner bubble');
  assert.ok(result.className.includes('good'));
});

test('reading the script line differently shows the script original, not a grammar chip', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  stubFetch(async (url) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 7,
        mode: 'script',
        lines: [{ speaker: 'user', text: 'Hello there.' }],
      });
    }
    return jsonResponse({ turn: 1 });
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });
  $('text-input').value = 'This is something completely different.';
  await nextScriptLine();

  const result = $('conversation').children.find((n) => n.className.includes('respeak-result'));
  assert.ok(result);
  assert.ok(result.className.includes('bad'));
  assert.match(result.textContent, /Hello there\./, 'must show the script line itself, not just "wrong"');
  // Not a grammar chip -- there is nothing to correct, the learner read the line.
  assert.equal($('conversation').children.some((n) => n.className.includes('chip')), false);
});

/* Fix 2 (fix round) -- a script session stores ok=None on every learner turn
 * by design, so s.wrong is always 0 and s.ungraded always equals s.turns.
 * The free-mode report line ("교정을 받지 못한 발화 N회") exists to flag a
 * genuine grading outage; reused for script mode it would appear on every
 * single script report and read as the app having broken. */
test('a script session report does not use the free-mode grading-failure wording', async () => {
  resetDom();
  router.register('session', 'session');
  router.register('report', 'report');
  state.mode = 'script';
  state.sessionId = 1;
  stubFetch(async (url) => {
    if (url === '/api/sessions/1/end') {
      return jsonResponse({
        summary: '요약', weak_points: [], expressions: [], next_focus: '',
        stats: { turns: 4, wrong: 0, ungraded: 4, sentences: [] },
      });
    }
    return jsonResponse({});
  });

  await endSession();

  const text = $('report-counts').textContent;
  assert.match(text, /말한 횟수 4/);
  assert.doesNotMatch(
    text, /교정을 받지 못한 발화/,
    'a by-design ungraded script session must not read as a grading failure',
  );
});

test('a free session with a genuine grading failure still reports it', async () => {
  resetDom();
  router.register('session', 'session');
  router.register('report', 'report');
  state.mode = 'free';
  state.sessionId = 1;
  stubFetch(async (url) => {
    if (url === '/api/sessions/1/end') {
      return jsonResponse({
        summary: '요약', weak_points: [], expressions: [], next_focus: '',
        stats: { turns: 3, wrong: 0, ungraded: 2, sentences: [] },
      });
    }
    return jsonResponse({});
  });

  await endSession();

  const text = $('report-counts').textContent;
  assert.match(
    text, /교정을 받지 못한 발화 2회/,
    'a real grading outage in free mode must still be visible, not silently dropped',
  );
});

/* Task 7: the headline is assembled from counts the app already has, and
 * script mode gets its own phrasing -- same reason the counts line above
 * already forks (script sessions store ok=None on every turn by design). */
test('대본 세션의 헤드라인은 턴이 아니라 줄을 센다', () => {
  resetDom();
  state.mode = 'script';
  session.renderReport({ summary: 'x', stats: { turns: 8, wrong: 0, minutes: 3 } });
  assert.equal($('report-headline').textContent, '대본 8줄을 읽었어요.');
  // 대본 세션은 문법 교정을 하지 않으므로 "0 고침"이 아니라 '—' -- 0은
  // 완벽하게 읽었다는 뜻으로 오해된다.
  assert.equal($('rep-wrong').textContent, '—');
});

test('자유 세션의 헤드라인', () => {
  resetDom();
  state.mode = 'free';
  session.renderReport({ summary: 'x', stats: { turns: 12, wrong: 5, minutes: 9 } });
  assert.equal($('report-headline').textContent, '오늘 12턴을 주고받았어요.');
  assert.equal($('rep-wrong').textContent, '5');
});

/* An old prose report (graded: false from /sessions/{id}/report) predates
 * grading: its turns are ungraded because nothing graded them then, not
 * because grading failed. */
test('an old report that was never graded does not count its turns as ungraded', () => {
  resetDom();
  state.mode = 'free';
  session.renderReport({ summary: 'x', graded: false, stats: { turns: 3, wrong: 0, ungraded: 3, minutes: 2 } });
  assert.equal($('report-counts').textContent, '말한 횟수 3 · 고칠 곳이 있던 횟수 0');
  session.renderReport({ summary: 'x', stats: { turns: 3, wrong: 0, ungraded: 3, minutes: 2 } });
  assert.match($('report-counts').textContent, /교정을 받지 못한 발화 3회/);
});

/* Task 4: a shadowing session's report (kind: 'shadow') never called the
 * local model -- no 총평/부족한 부분/외워둘 표현/다음엔 이것을, just the counts
 * and the lines to try again. Keyed on data.kind, not state.mode/state.shadowing
 * -- a report reopened from my page belongs to no current session. */
test('쉐도잉 리포트: 줄 수, 어려웠던 줄, ▶ 원어민, 누적 약점 없음', () => {
  resetDom();
  let fetched = false;
  stubFetch(async () => { fetched = true; return jsonResponse({}); });

  session.renderReport({
    kind: 'shadow',
    stats: { turns: 3, minutes: 2 },
    shadow: {
      lines: 16, done: 3, matched: 2, peeked: 1,
      hard: [{ index: 1, said: 'banana', target: 'Yes, I am ready.', message_id: 5, audio_key: 'k' }],
    },
  });

  assert.equal($('report-headline').textContent, '3줄을 따라 말했어요.');
  assert.equal($('report-counts').textContent, '따라 한 줄 3/16 · 대본과 같음 2 · 글자 보고 함 1');

  const body = $('report-body');
  const bodyText = text(body);
  assert.match(bodyText, /어려웠던 줄/);
  assert.match(bodyText, /banana/);
  assert.match(bodyText, /Yes, I am ready\./);
  assert.match(bodyText, /이 줄들은 내일 복습에 나와요/);
  for (const gone of ['총평', '부족한 부분', '외워둘 표현', '다음엔 이것을']) {
    assert.ok(!bodyText.includes(gone), `${gone} 카드는 쉐도잉 리포트에 없어야 한다`);
  }

  assert.equal($('rep-wrong').textContent, '—');
  assert.equal($('rep-turns').textContent, 3);
  assert.equal($('rep-minutes').textContent, 2);
  assert.equal($('report-weak').hidden, true);
  assert.equal(fetched, false, '쉐도잉 리포트는 누적 약점(/stats/home)을 부르지 않는다');

  // 내 말은 틀린 문장이 아니다: 교정의 .said(취소선)가 아니라 제 클래스와
  // 라벨을 단다 -- 마이페이지 복습 카드와 같은 내 말 / 대본.
  const row = findByClass(body, 'fix-row');
  const [mine, target] = row.children;
  assert.equal(mine.className, 'mine');
  assert.equal(findByClass(body, 'said'), null, '취소선 클래스는 쓰지 않는다');
  assert.equal(text(mine), '내 말 banana');
  assert.equal(text(target), '대본 Yes, I am ready.');

  const playBtn = findByClass(body, 'btn-stable');
  assert.ok(playBtn, '▶ 원어민 버튼이 있어야 한다');
  playBtn.listeners.click[0]();
  assert.match(lastClip().src, /k\.wav$/);
});

test('쉐도잉 리포트: 어려웠던 줄이 없으면 축하 문구만 보인다', () => {
  resetDom();
  session.renderReport({
    kind: 'shadow',
    stats: { turns: 16, minutes: 5 },
    shadow: { lines: 16, done: 16, matched: 16, peeked: 0, hard: [] },
  });
  const bodyText = text($('report-body'));
  assert.match(bodyText, /전부 대본대로 따라 했어요 🎉/);
  assert.ok(!bodyText.includes('어려웠던 줄'));
});

/* Task 7: 1분 말하기's report (kind: 'timed') -- every round side by side, the
 * later ones measured against round 1 with the same compareRounds/
 * formatMetric/.timed-better the live result screen (timed.js) uses, round
 * 1's own sentences, and the last round's 원어민이라면. Fixture shape matches
 * _timed_report's actual output (app/api.py). */
test('1분 말하기 리포트: 회차 표 두 줄, 강조 방향, 1회차 문장 목록, 마지막 회차의 원어민이라면', async () => {
  resetDom();
  let fetched = false;
  stubFetch(async () => { fetched = true; return jsonResponse({ top_tags: [] }); });
  state.language = 'en';

  session.renderReport({
    kind: 'timed', topic: 'Weekend plans', level: 'B1',
    rounds: [
      {
        round: 1, seconds: 60, words: 87, wpm: 87, long_pauses: 5, fixed: 1, graded: 3,
        sentences: [
          { text: 'I like cats.', graded: true, ok: true, fixed: null, correction: null, suggestion: null, tag: null, message_id: 10 },
          { text: 'They is cute.', graded: true, ok: false, fixed: 'They are cute.', correction: '복수 주어에는 are를 써요', suggestion: null, tag: 'agreement', message_id: 11 },
          { text: 'Um.', graded: true, ok: null, fixed: null, correction: null, suggestion: null, tag: null, message_id: null, filler: true },
        ],
        native: 'On weekends I usually relax at home.',
      },
      {
        round: 2, seconds: 55, words: 112, wpm: 80, long_pauses: 3, fixed: 0, graded: 2,
        sentences: [
          { text: 'I like cats.', graded: true, ok: true, fixed: null, correction: null, suggestion: null, tag: null, message_id: null },
          { text: 'They are cute.', graded: true, ok: true, fixed: null, correction: null, suggestion: null, tag: null, message_id: null },
        ],
        native: 'On weekends I like to relax and see friends.',
      },
    ],
    summary: '', weak_points: [], expressions: [], next_focus: '',
    stats: { turns: 3, wrong: 1, minutes: 2 },
  });

  assert.equal($('report-headline').textContent, '1분 말하기 2회');
  assert.equal($('report-counts').textContent, 'Weekend plans');

  const body = $('report-body');
  const rows = findAllByClass(body, 'timed-report-round-n').map((el) => el.parentNode);
  assert.equal(rows.length, 2, '회차 표는 회차마다 한 줄');
  assert.equal(text(rows[0]), '1회차 · 단어 87 · 분당 87 · 긴 멈춤 5 · 고친 곳 1');
  assert.equal(text(rows[1]), '2회차 · 단어 87 → 112 · 분당 87 → 80 · 긴 멈춤 5 → 3 · 고친 곳 1 → 0');

  // 1회차 대비 변화 강조: 단어 늘고 긴 멈춤·고친 곳 줄면 좋아진 것, 분당이 줄어든 것은 아니다.
  const metrics2 = findAllByClass(rows[1], 'timed-metric');
  assert.deepEqual(metrics2.map((m) => m.classList.contains('timed-better')), [true, false, true, true]);
  // 1회차 자신은 비교할 대상이 없다 -- 아무 것도 강조되지 않는다.
  const metrics1 = findAllByClass(rows[0], 'timed-metric');
  assert.deepEqual(metrics1.map((m) => m.classList.contains('timed-better')), [false, false, false, false]);

  const bodyText = text(body);
  assert.match(bodyText, /1회차에 말한 문장/);
  assert.match(bodyText, /They is cute\./);
  assert.match(bodyText, /They are cute\./);
  assert.match(bodyText, /복수 주어에는 are를 써요/);
  assert.match(bodyText, /원어민이라면/);
  assert.match(bodyText, /On weekends I like to relax and see friends\./);
  assert.ok(!bodyText.includes('On weekends I usually relax at home.'),
    '리포트에는 마지막 회차의 원어민이라면만 나온다');

  assert.equal($('rep-turns').textContent, 3);
  assert.equal($('rep-wrong').textContent, '1');
  assert.equal($('rep-minutes').textContent, 2);
  await Promise.resolve();
  assert.equal(fetched, true, '1회차가 채점한 것은 누적 약점(/stats/home)에 들어간다 -- 쉐도잉과 다르다');
});

test('1분 말하기 리포트: 맞은 문장은 설명 없이 ✓ 좋아요만 보여준다 (틀린 문장은 그대로 고친 문장+설명)', () => {
  resetDom();
  stubFetch(async () => jsonResponse({ top_tags: [] }));
  state.language = 'en';
  session.renderReport({
    kind: 'timed', topic: 'x',
    rounds: [{
      round: 1, seconds: 60, words: 10, wpm: 10, long_pauses: 0, fixed: 0, graded: 2,
      sentences: [
        { text: 'I like cats.', graded: true, ok: true, fixed: null,
          correction: '이미 맞습니다', suggestion: null, tag: null, message_id: null },
        { text: 'They is cute.', graded: true, ok: false, fixed: 'They are cute.',
          correction: '복수 주어에는 are를 써요', suggestion: null, tag: 'agreement', message_id: 11 },
      ],
      native: null,
    }],
    stats: { turns: 2, wrong: 1, minutes: 1 },
  });
  const body = $('report-body');
  const rows = findAllByClass(body, 'fix-row');
  assert.equal(rows.length, 2);

  const good = findByClass(rows[0], 'timed-good');
  assert.ok(good, '맞은 문장에는 ✓ 좋아요가 있다');
  assert.equal(text(good), '✓ 좋아요');
  assert.equal(findByClass(rows[0], 'fixed'), null, '맞은 문장에는 고친 문장이 없다');
  assert.ok(!text(rows[0]).includes('이미 맞습니다'), '맞은 문장은 설명을 보여주지 않는다');

  assert.equal(findByClass(rows[1], 'timed-good'), null, '틀린 문장에는 ✓ 좋아요가 없다');
  const fixed = findByClass(rows[1], 'fixed');
  assert.equal(text(fixed), '고친 문장 They are cute.');
  assert.match(text(rows[1]), /복수 주어에는 are를 써요/);
});

test('1분 말하기 리포트: 내 말은 취소선이 없고(.said 아님), 원어민이라면이 없으면 카드도 없다', () => {
  resetDom();
  stubFetch(async () => jsonResponse({ top_tags: [] }));
  state.language = 'en';
  session.renderReport({
    kind: 'timed', topic: 'x',
    rounds: [{
      round: 1, seconds: 60, words: 10, wpm: 10, long_pauses: 0, fixed: 1, graded: 1,
      sentences: [{
        text: 'He go home.', graded: true, ok: false, fixed: 'He goes home.',
        correction: '3인칭 단수에는 s를 붙여요', suggestion: null, tag: 'agreement', message_id: 1,
      }],
      native: null,
    }],
    stats: { turns: 1, wrong: 1, minutes: 1 },
  });
  const body = $('report-body');
  assert.equal(findByClass(body, 'said'), null, '리포트의 문장 목록은 .said(취소선)를 쓰지 않는다');
  const mine = findByClass(body, 'mine');
  assert.equal(text(mine), '내 말 He go home.');
  const fixed = findByClass(body, 'fixed');
  assert.equal(text(fixed), '고친 문장 He goes home.');
  assert.ok(!text(body).includes('원어민이라면'), 'native가 없으면 원어민이라면 카드도 없다');
});

test('1분 말하기 리포트: 회차가 0개면 말한 기록이 없다고 보여준다', () => {
  resetDom();
  stubFetch(async () => jsonResponse({ top_tags: [] }));
  state.language = 'en';
  session.renderReport({
    kind: 'timed', topic: 'Weekend plans', rounds: [],
    stats: { turns: 0, wrong: 0, minutes: 0 },
  });
  assert.equal($('report-headline').textContent, '1분 말하기 0회');
  assert.equal($('report-counts').textContent, 'Weekend plans');
  assert.equal(text($('report-body')), '말한 기록이 없어요');
});

test('an English bot bubble carries a meaning toggle; a learner bubble does not', () => {
  resetDom();
  state.language = 'en';
  const bot = session.addMessage('bot', 'Welcome back!');
  const me = session.addMessage('user', 'Thanks.');
  assert.ok(bot.childNodes.some((n) => n.className === 'meaning'), '봇 말풍선에 ▸ 뜻 버튼이 없다');
  assert.equal(bot.dataset.source, 'Welcome back!');
  assert.ok(!me.childNodes.some((n) => n.className === 'meaning'));
});

test('Esc cancels a listen, but not while the settings dialog is open or an IME is composing', () => {
  /* 설정 창의 Esc는 창을 닫는 키다. 여기서 preventDefault로 가로채면 창이
     안 닫히고 녹음만 사라진다. 일본어 IME의 Esc는 변환을 취소하는 키다. */
  resetDom();
  session.setTurnState('MIC');
  assert.equal(session.escapeCancels({ key: 'Escape', isComposing: false }), true);
  assert.equal(session.escapeCancels({ key: 'Enter', isComposing: false }), false);
  assert.equal(session.escapeCancels({ key: 'Escape', isComposing: true }), false);
  $('settings').open = true;
  assert.equal(session.escapeCancels({ key: 'Escape', isComposing: false }), false);
  $('settings').open = false;
  session.setTurnState('CANCEL');
  assert.equal(session.escapeCancels({ key: 'Escape', isComposing: false }), false);
});

test('cancelling a listen returns to idle, hides the cancel button, and sends nothing', async () => {
  resetDom();
  const requests = [];
  stubFetch(async (url) => { requests.push(url); return jsonResponse({}); });

  session.setTurnState('MIC');
  assert.equal($('btn-cancel').classList.contains('is-invisible'), false, '듣는 동안 취소 버튼이 보여야 한다');

  session.handleCancelled();
  assert.ok($('btn-cancel').classList.contains('is-invisible'));
  assert.equal(session.canDo('send'), true, '취소 뒤에는 바로 다시 말하거나 입력할 수 있어야 한다');
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(requests, [], '취소한 발화가 서버로 가면 안 된다');
});

/* 세션 화면이 출렁이지 않게 (spec R5, R6, R8): 취소 버튼과 생각 중 점은 자리를
   지키고, 긴 실시간 문구는 두 줄 안에 들어가고, 칩 상세는 hidden 대신 클래스로
   접힌다. */
test('the mic dock keeps its layout: cancel keeps its place while idle', () => {
  resetDom();
  session.setTurnState('CANCEL');   // back to idle from anywhere the existing tests use
  assert.equal($('btn-cancel').hidden, false);
  assert.ok($('btn-cancel').classList.contains('is-invisible'));
  session.setTurnState('MIC');
  assert.equal($('btn-cancel').classList.contains('is-invisible'), false);
  session.setTurnState('CANCEL');
});

test('the thinking dots keep their place when the bot is not thinking', () => {
  resetDom();
  session.setTurnState('CANCEL');
  assert.equal($('thinking').hidden, false);
  assert.ok($('thinking').classList.contains('is-invisible'));
  session.setTurnState('SEND');
  assert.equal($('thinking').classList.contains('is-invisible'), false, '보내는 동안에는 보여야 한다');
  session.setTurnState('SEND_FAILED');
  assert.ok($('thinking').classList.contains('is-invisible'));
});

test('a long live transcript is clamped from the front so the newest words stay visible', () => {
  const long = 'word '.repeat(40).trim();
  const out = session.clampHint(long);
  assert.ok(out.length <= 65);
  assert.ok(out.startsWith('…'));
  assert.ok(out.endsWith('word'));
  assert.equal(session.clampHint('short'), 'short');
  // Words that differ, so a cut from the back (which would also end on
  // "word" above) cannot pass: the last word said must survive.
  const numbered = Array.from({ length: 40 }, (_, i) => `w${i}`).join(' ');
  const clipped = session.clampHint(numbered);
  assert.ok(clipped.startsWith('…') && clipped.endsWith('w39'), clipped);
  assert.ok(!clipped.includes('w0 '), clipped);
});

/* Full-width glyphs are about twice as wide as Latin letters at the hint's
   size, so a Japanese transcript under the old 80-character cap still ran to
   three lines on a phone and line-clamp cut its END. The cap is in width
   units: CJK, kana and Hangul count 2, everything else 1, 64 units in all. */
test('a long Japanese transcript is clamped by width, keeping its last glyph', () => {
  const kana = 'あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほ';   // 30
  const long = `${kana}${kana.slice(0, 29)}ん`;                              // 60 glyphs, ends ん
  assert.equal([...long].length, 60);
  const out = session.clampHint(long);
  assert.ok(out.startsWith('…'), out);
  assert.ok([...out.slice(1)].length <= 32, out);
  assert.ok(out.endsWith('ん'), out);
  assert.equal(session.clampHint('こんにちは'), 'こんにちは');
});

test('a long English transcript is clamped to 64 units plus the ellipsis, keeping its last word', () => {
  const words = Array.from({ length: 20 }, (_, i) => `ab${String(i).padStart(2, '0')}`).join(' ');
  const long = `${words}`.padStart(100, 'x');
  assert.equal(long.length, 100);
  const out = session.clampHint(long);
  assert.ok(out.startsWith('…'), out);
  assert.ok(out.length - 1 <= 64, out);
  assert.ok(out.endsWith('ab19'), out);
  assert.equal(session.clampHint('I went there.'), 'I went there.');
});

/* The budget is the hint's own width: a desktop dock holds far more than 64
   units on two lines, and cutting there showed a third of a line. */
test('clampHint takes a unit budget; a wider budget keeps more and still ends on the last word', () => {
  const numbered = Array.from({ length: 60 }, (_, i) => `w${i}`).join(' ');
  const narrow = session.clampHint(numbered);
  const wide = session.clampHint(numbered, 200);
  assert.ok(wide.startsWith('…') && wide.endsWith('w59'), wide);
  assert.ok(wide.length - 1 <= 200 && wide.length > narrow.length, wide);
  assert.equal(session.clampHint(numbered, 64), narrow, 'the default budget is 64 units');
});

test('the hint budget comes from #mic-hint width and font size, 64 when either is unknown', () => {
  resetDom();
  assert.equal(session.hintUnits($('mic-hint')), 64, 'dom-shim has no layout: fall back');
  const hint = $('mic-hint');
  hint.clientWidth = 400;
  const saved = globalThis.getComputedStyle;
  globalThis.getComputedStyle = () => ({ fontSize: '13px' });
  try {
    // floor(2 * 400 / (13 * 0.55) * 0.85) = 95
    assert.equal(session.hintUnits(hint), 95);
    globalThis.getComputedStyle = () => ({ fontSize: '' });
    assert.equal(session.hintUnits(hint), 64, 'no font size: fall back');
    globalThis.getComputedStyle = () => ({ fontSize: '13px' });
    hint.clientWidth = 0;
    assert.equal(session.hintUnits(hint), 64, 'a hidden hint has no width: fall back');

    hint.clientWidth = 400;
    session.setTurnState('CANCEL');
    session.setTurnState('MIC');
    const long = `${'old '.repeat(40)}newest words`;
    audioInterim(long);
    assert.equal(hint.textContent, session.clampHint(long, 95), 'the live hint must use the width budget');
    session.setTurnState('CANCEL');
  } finally {
    globalThis.getComputedStyle = saved;
  }
});

/* One interim result through the fake recognition's own onresult, the way
   Chrome streams the live transcript to audio.js and on to #mic-hint. */
function audioInterim(text) {
  const result = Object.assign([{ transcript: text }], { isFinal: false });
  rec.onresult({ resultIndex: 0, results: [result] });
}

test('the live transcript in the mic hint is the clamped one', () => {
  resetDom();
  session.setTurnState('CANCEL');
  session.setTurnState('MIC');
  const long = `${'old '.repeat(30)}newest words`;
  audioInterim(long);
  assert.equal($('mic-hint').textContent, session.clampHint(long));
  assert.ok($('mic-hint').textContent.endsWith('newest words'));
  session.setTurnState('CANCEL');
});

test('a correction chip expands by class, not by hiding', () => {
  resetDom();
  state.language = 'en';
  const bubble = session.addMessage('user', 'I go there');
  const wrap = session.addChip(bubble, { ok: false, fixed: 'I went there.', tag: '시제', correction: 'c', suggestion: null });
  const [summary, detail] = wrap.children;
  assert.equal(detail.hidden, false);
  assert.ok(detail.classList.contains('is-collapsed'));
  summary.listeners.click[0]();
  assert.equal(detail.classList.contains('is-collapsed'), false);
  assert.equal(summary.getAttribute('aria-expanded'), 'true');
});

/* Whisper 최종 받아쓰기. 브라우저 인식은 미리보기이고, 턴은 받아쓴 문장으로 간다.
   실패하면 브라우저 문장으로 -- 연습이 막히면 안 된다. */
async function openFree(extraRoutes = {}) {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  const chats = [];
  const transcribes = [];
  stubFetch(async (url, options) => {
    if (url === '/api/sessions') {
      // The fields startSession actually reads for a free session.
      return jsonResponse({ session_id: 5, mode: 'free', opening: 'Hi.', opening_audio: null, goal: null });
    }
    if (url === '/api/transcribe') {
      transcribes.push(options.body);
      return extraRoutes.transcribe ? extraRoutes.transcribe(options) : jsonResponse({ text: 'I went there yesterday.' });
    }
    if (url === '/api/chat') {
      chats.push(JSON.parse(options.body).text);
      return jsonResponse({ bot_reply: 'Nice.', audio_key: extraRoutes.replyAudio ? `r${chats.length}` : null, ok: true, fixed: '', tag: '없음', correction: '', suggestion: '' });
    }
    return jsonResponse({});
  });
  await startSession({ language: 'en', mode: 'free', scenarioId: 'x' });
  return { chats, transcribes };
}
const clip = () => Promise.resolve(new Blob(['audio']));

test('a turn is sent as Whisper heard it, not as the browser did', async () => {
  const { chats, transcribes } = await openFree();
  session.setTurnState('MIC');
  await session.handleHeard('I go there yesterday', clip());
  assert.equal(transcribes.length, 1);
  assert.deepEqual(chats, ['I went there yesterday.']);
});

test('when Whisper is unavailable the browser transcript is sent', async () => {
  const { chats } = await openFree({ transcribe: () => jsonResponse({ detail: 'loading' }, { ok: false, status: 503 }) });
  session.setTurnState('MIC');
  await session.handleHeard('I go there yesterday', clip());
  assert.deepEqual(chats, ['I go there yesterday']);
});

test('silence from Whisper falls back to what the browser heard', async () => {
  const { chats } = await openFree({ transcribe: () => jsonResponse({ text: '' }) });
  session.setTurnState('MIC');
  await session.handleHeard('I go there', clip());
  assert.deepEqual(chats, ['I go there']);
});

test('nothing from either returns to idle without sending', async () => {
  const { chats } = await openFree({ transcribe: () => jsonResponse({ text: '' }) });
  session.setTurnState('MIC');
  await session.handleHeard(null, clip());
  assert.deepEqual(chats, []);
  assert.equal(session.canDo('send'), true);
});

test('with no recording Whisper is not asked', async () => {
  const { chats, transcribes } = await openFree();
  session.setTurnState('MIC');
  await session.handleHeard('I go there', Promise.resolve(null));
  assert.equal(transcribes.length, 0);
  assert.deepEqual(chats, ['I go there']);
});

/* A reply typed over the bot's still-playing clip: the old clip is cut off,
   and its stop must not end the NEW reply's `speaking` (undo stays shut
   until the new clip is done). */
test('a reply sent over a playing reply keeps speaking until its own clip ends', async () => {
  await openFree({ replyAudio: true });
  session.setTurnState('MIC');
  await session.handleHeard('I go there', Promise.resolve(null));
  await new Promise((resolve) => setTimeout(resolve, 0));   // sendText's reply
  const first = lastClip();
  assert.match(first.src, /r1/);
  assert.equal(session.canDo('undo'), false, 'speaking');
  session.setTurnState('SEND');
  await session.sendText('And then?');
  assert.equal(first.paused, true, 'the first reply stops');
  assert.match(lastClip().src, /r2/);
  assert.equal(session.canDo('undo'), false, 'still speaking the second reply');
});

test('cancelling while Whisper works drops the late result', async () => {
  const releases = [];
  const { chats } = await openFree({
    transcribe: () => new Promise((resolve) => { releases.push((text) => resolve(jsonResponse({ text }))); }),
  });
  session.setTurnState('MIC');
  const pending = session.handleHeard('browser', clip());
  await new Promise((r) => setTimeout(r, 0));
  assert.equal($('btn-cancel').classList.contains('is-invisible'), false, '받아쓰는 중에도 취소할 수 있어야 한다');
  session.cancelTurn();
  assert.equal(session.canDo('send'), true);

  // A second turn is already transcribing when the first one's answer
  // arrives. Only the generation tells the two apart -- the state alone is
  // `transcribing` for both.
  session.setTurnState('MIC');
  const second = session.handleHeard('browser two', clip());
  await new Promise((r) => setTimeout(r, 0));
  releases[0]('late');
  await pending;
  releases[1]('second');
  await second;
  assert.deepEqual(chats, ['second'], '취소한 뒤 도착한 받아쓰기로 턴이 생기면 안 된다');
});

test('ending the session while Whisper works drops the late result', async () => {
  let release;
  router.register('report', 'report');
  const { chats } = await openFree({
    transcribe: () => new Promise((resolve) => { release = () => resolve(jsonResponse({ text: 'late' })); }),
  });
  session.setTurnState('MIC');
  const pending = session.handleHeard('browser', clip());
  await new Promise((r) => setTimeout(r, 0));
  await endSession();
  release();
  await pending;
  assert.deepEqual(chats, [], '끝난 세션에 턴이 들어가면 안 된다');
  assert.equal(session.canDo('send'), true, '다음 세션이 받아쓰는 중에 묶여 있으면 안 된다');
});

test('a transcription that takes too long gives way to the browser transcript', async () => {
  const { chats } = await openFree({
    transcribe: (options) => new Promise((resolve, reject) => {
      options.signal.addEventListener('abort', () => {
        const err = new Error('aborted');
        err.name = 'AbortError';
        reject(err);
      });
    }),
  });
  session.setTranscribeTimeout(5);
  try {
    session.setTurnState('MIC');
    await session.handleHeard('I go there', clip());
  } finally {
    session.setTranscribeTimeout(8000);
  }
  assert.deepEqual(chats, ['I go there']);
});

test('a recording that failed to finish counts as no recording', async () => {
  const { chats, transcribes } = await openFree();
  session.setTurnState('MIC');
  await session.handleHeard('browser', Promise.reject(new Error('x')));
  assert.equal(transcribes.length, 0);
  assert.deepEqual(chats, ['browser']);
});

test('hearing nothing throws the silent recording away', async () => {
  await openFree({ transcribe: () => jsonResponse({ text: '' }) });
  session.setTurnState('MIC');
  state.chunks = [new Blob(['silence'])];
  await session.handleHeard(null, clip());
  assert.deepEqual(state.chunks, [], '다음에 입력한 턴에 조용한 녹음이 붙어 올라가면 안 된다');
});

test('a script line is read back as Whisper heard it', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  const turns = [];
  stubFetch(async (url, options) => {
    if (url === '/api/sessions') {
      return jsonResponse({ session_id: 8, mode: 'script', lines: [{ speaker: 'user', text: 'Hello there.' }] });
    }
    if (url === '/api/transcribe') return jsonResponse({ text: 'Hello their.' });
    if (url === '/api/script-turn') { turns.push(JSON.parse(options.body).text); return jsonResponse({ turn: 1 }); }
    return jsonResponse({});
  });
  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });
  session.setTurnState('MIC');
  await session.handleHeard('hello dare', clip());
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(turns, ['Hello their.'], 'Whisper가 들은 대로 -- 대본 문장이 아니라');
});

/* 리포트는 로컬 모델이 10~20초에 걸쳐 쓴다. 그동안 화면이 그대로면 버튼이
   눌렸는지조차 알 수 없다 -- 실제로 여러 번 눌러도 반응이 없다는 말이 나왔다. */
function pendingEnd() {
  let finish;
  stubFetch((url) => {
    if (url === '/api/sessions/9/end') {
      return new Promise((resolve) => { finish = resolve; });
    }
    return Promise.resolve(jsonResponse({}));
  });
  return (response) => finish(response);
}

test('a failed report takes the waiting card down and says so', async () => {
  resetDom();
  router.register('session', 'session');
  router.register('report', 'report');
  state.mode = 'free';
  state.sessionId = 9;
  const finish = pendingEnd();

  const ending = endSession();
  finish(jsonResponse({ detail: 'model down' }, { ok: false, status: 503 }));
  await ending;
  assert.equal($('report-wait').hidden, true, '실패하면 표시를 내리고 다시 누를 수 있어야 한다');
  assert.equal($('btn-end').textContent, '세션 끝내기');
  assert.match($('notice-text').textContent, /리포트 생성 실패/);
});

/* The pulsing-mic-does-nothing bug: syncControls disabled #btn-mic through
 * the whole of `respeaking`, even though the mic visibly pulses then (the
 * `listening` class is shared by `listening` and `respeaking`) and the
 * learner has no other way to end a re-speak than the chip's own
 * `그만 말하기` button. Only one re-speak can ever be active (startRespeak's
 * own `activeRespeak.btn === btn` guard), so there is no ambiguity about
 * whose session the big mic would be ending -- it may end it too.
 *
 * main.js's own `$('btn-mic')` click handler is not exercised here (main.js
 * pulls in home.js/settings.js, which hit the network at import time) -- it
 * already calls `recognition.stop()` whenever `canDo('stop')` is true, and
 * `canDo('stop')` is true in `respeaking` the same as in `listening`
 * (turnstate.js), so once the button is no longer disabled, pressing it ends
 * the re-speak exactly like the chip's own button does. That much is
 * confirmed by reading, not by a test -- the `canDo('stop')` assertion below
 * is what main.js's handler itself checks before calling recognition.stop(). */
const respeakFinal = (transcript) => ({
  resultIndex: 0,
  results: [Object.assign([{ transcript }], { isFinal: true })],
});

test('the big mic is pressable the instant a re-speak starts, before anything is heard', () => {
  resetDom();
  rec.calls = [];
  const btn = document.createElement('button');
  const result = document.createElement('p');

  session.startRespeak('Hello there.', result, btn);
  rec.onstart();
  // No onresult at all yet -- a learner who presses the chip and immediately
  // wants to stop (or who stays silent) must not find the big mic dead. This
  // is the moment startRespeak itself sets `activeRespeak`; syncControls must
  // already reflect it here, not only once some later event (an interim
  // result) happens to call syncControls again.

  assert.equal($('btn-mic').disabled, false,
    '재발화가 시작된 순간부터 큰 마이크를 눌러 끝낼 수 있어야 한다 (아직 아무것도 못 들었어도)');
  assert.equal($('btn-mic').classList.contains('listening'), true, '펄스는 원래도 돌고 있었다');
  // What main.js's own mic handler actually checks before calling
  // recognition.stop() -- the disabled check above is the DOM's reflection
  // of this, but this is the authority syncControls itself reads.
  assert.equal(session.canDo('stop'), true, '누르면 main.js가 recognition.stop()을 부를 수 있어야 한다');

  // Let this re-speak finish so it does not bleed into the next test.
  rec.onresult(respeakFinal('Hello there.'));
  rec.onend();
});

test('once Whisper is transcribing the re-speak, the big mic goes dead again', async () => {
  resetDom();
  rec.calls = [];
  const btn = document.createElement('button');
  const result = document.createElement('p');

  session.startRespeak('Hello there.', result, btn);
  rec.onstart();
  rec.onresult(respeakFinal('Hello there.'));
  // onend runs the re-speak handler synchronously up to its first await --
  // by the time control returns here, `transcribingRespeak` is set,
  // `activeRespeak` is already cleared, and syncControls has already run
  // reflecting both.
  rec.onend();

  assert.equal($('btn-mic').disabled, true,
    '받아쓰는 동안에는 끝낼 대상이 없으니 다시 죽어 있어야 한다');

  // Let the pending transcript resolve before the next test reuses `rec`.
  await new Promise((r) => setTimeout(r, 0));
});

test('a session that could not be created says so in the same voice as the pick screen', async () => {
  resetDom();
  router.register('home', 'home');
  router.register('session', 'session');
  stubFetch(async (url) => {
    if (url === '/api/sessions') return jsonResponse({ detail: 'boom' }, { ok: false, status: 500 });
    return jsonResponse({});
  });
  await startSession({ language: 'en', mode: 'free', scenarioId: 'x' });
  assert.match($('notice-text').textContent, /^세션을 시작하지 못했어요: /);
});

/* my page's 🎤 말해보기 runs the same re-speak and needs its verdict: the chip
 * path never passed a callback and still does not. */
async function respeakOnce(target, heard) {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({}));
  const results = [];
  const btn = document.createElement('button');
  btn.textContent = '🎤 말해보기';
  const resultEl = document.createElement('p');
  session.startRespeak(target, resultEl, btn, (good, spoken) => results.push([good, spoken]));
  rec.onstart();
  if (heard) rec.onresult(respeakFinal(heard));
  rec.onend();
  await new Promise((r) => setTimeout(r, 20));
  return { results, btn, resultEl };
}

test('startRespeak reports the verdict to an onResult callback', async () => {
  // No recording in node, so Whisper is not asked: the browser's words are the verdict's.
  const { results } = await respeakOnce('I went there.', 'I went there');
  assert.deepEqual(results, [[true, 'I went there']]);
});

test('startRespeak reports a different sentence as false', async () => {
  const { results } = await respeakOnce('I went there.', 'I go there');
  assert.deepEqual(results, [[false, 'I go there']]);
});

test('startRespeak reports hearing nothing as null, null', async () => {
  const { results } = await respeakOnce('I went there.', null);
  assert.deepEqual(results, [[null, null]]);
});

test("a re-speak gives its button back its own label, not the chip's", async () => {
  const { btn } = await respeakOnce('I went there.', 'I went there');
  assert.equal(btn.textContent, '🎤 말해보기');
});

test('a result line that holds its place is shown and hidden by class, not hidden', async () => {
  resetDom();
  const btn = document.createElement('button');
  const resultEl = document.createElement('p');
  resultEl.dataset.hold = '1';
  resultEl.className = 'review-result is-invisible';
  session.startRespeak('Hello.', resultEl, btn, () => {});
  rec.onstart();
  assert.equal(resultEl.classList.contains('is-invisible'), false);
  assert.ok(resultEl.classList.contains('review-result'), 'the caller\'s own class survives');
  session.cancelTurn();
  rec.onend();
  assert.equal(resultEl.hidden, false);
  assert.ok(resultEl.classList.contains('is-invisible'));
});

/* The header's 마이페이지 is a way out of a live session that does not reload.
 * my page shares this file's session.js (and its fake recognition), so it is
 * imported here rather than in mypage.test.js. */
const mypage = await import('./mypage.js');

test('opening my page while listening throws the listen away instead of sending it', async () => {
  resetDom();
  ['home', 'session', 'report', 'mypage'].forEach((s) => router.register(s, s));
  state.language = 'en';
  state.mode = 'free';
  const posted = [];
  stubFetch(async (url) => {
    if (url === '/api/chat') posted.push(url);
    return jsonResponse({});
  });
  session.setTurnState('MIC');
  rec.onstart();
  rec.onresult(respeakFinal('I was saying'));
  const opening = mypage.openMypage();
  // abort() raises the onend that reports the cancel.
  rec.onend();
  await opening;
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(session.canDo('cancel'), false, 'the listen is still running on the hidden screen');
  assert.equal(session.canDo('respeak'), true, 'the turn did not go back to idle');
  assert.deepEqual(posted, []);
  assert.ok(rec.calls.includes('abort'));
});

test("a review refused mid-turn says another practice is running; the chip's words stay", async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({}));
  mypage.renderReviewList([{ id: 11, text: 'I go', fixed: 'I went.', correction: '', tag: '' }], { due: 1, mastered: 0 });
  session.setTurnState('SEND');
  try {
    mypage.speakReview({ id: 11, fixed: 'I went.' }, $('review-list').children[0]);
    assert.equal($('notice-text').textContent, '지금은 다른 연습이 진행 중이에요');
    session.startRespeak('I went.', document.createElement('p'), document.createElement('button'));
    assert.match($('notice-text').textContent, /^봇이 말하는 동안에는/);
  } finally {
    session.setTurnState('SEND_FAILED');
  }
});

test('startRespeak says whether it started, and a cancel tells the caller through onCancel', async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({}));
  const btn = document.createElement('button');
  const other = document.createElement('button');
  const resultEl = document.createElement('p');
  let cancelled = 0;
  const results = [];
  assert.equal(session.startRespeak('Hi.', resultEl, btn, (g) => results.push(g), { onCancel: () => { cancelled += 1; } }), true);
  rec.onstart();
  // Another button is refused while this one listens.
  assert.equal(session.startRespeak('Hi.', document.createElement('p'), other, () => {}), false);
  session.cancelTurn();
  rec.onend();
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(cancelled, 1);
  assert.deepEqual(results, []);
});

/* my page's ← 홈 is a way out of a listen on a review card, the same as the
 * header's 마이페이지 is out of a session's. */
test('leaving my page mid-listen throws the listen away and wakes the card', async () => {
  resetDom();
  ['home', 'session', 'report', 'mypage'].forEach((s) => router.register(s, s));
  state.language = 'en';
  const posted = [];
  stubFetch(async (url) => {
    if (url.includes('/result')) posted.push(url);
    return jsonResponse({});
  });
  rec.calls = [];
  mypage.renderReviewList([{ id: 11, text: 'I go', fixed: 'I went.', correction: '', tag: '' }], { due: 1, mastered: 0, total: 1 });
  router.show('mypage');
  const card = $('review-list').children[0];
  mypage.speakReview({ id: 11, fixed: 'I went.' }, card);
  rec.onstart();
  assert.equal(session.canDo('cancel'), true);
  mypage.leaveMypage();
  assert.ok(rec.calls.includes('abort'), 'leaving did not abort the listen');
  rec.onend();
  await new Promise((r) => setTimeout(r, 20));
  assert.equal(router.current(), 'home');
  assert.equal(session.canDo('cancel'), false, 'the listen kept running behind the home screen');
  assert.ok(rec.calls.includes('abort'));
  assert.deepEqual(posted, []);
  const skip = card.children.find((c) => c.classList.contains('actions')).children.find((c) => c.classList.contains('skip'));
  assert.equal(skip.disabled, false, 'a cancelled listen left the card busy');
});

/* The level line's 결과 보기, 다시 테스트 and 레벨 테스트 (7분) leave my page too:
 * a review card's listen must not run on under the level test. */
test("the level line's buttons throw a review listen away before leaving", async () => {
  const lt = await import('./leveltest.js');
  const TEST = { cefr: 'B1', step: '상위', ielts: '4.5–5.0', jf: null };
  const LEVELS = [
    ['결과 보기', { value: 'intermediate', test: TEST }],
    ['다시 테스트', { value: 'intermediate', test: TEST }],
    ['레벨 테스트 (7분)', { value: null, sessions: 0, utterances: 0, need_sessions: 3, need_utterances: 15, test: null }],
  ];
  for (const [label, level] of LEVELS) {
    resetDom();
    ['home', 'session', 'report', 'mypage', 'leveltest'].forEach((s) => router.register(s, s));
    state.language = 'en';
    stubFetch(async () => jsonResponse({ result: null }));
    rec.calls = [];
    mypage.renderReviewList([{ id: 11, text: 'I go', fixed: 'I went.', correction: '', tag: '' }], { due: 1, mastered: 0, total: 1 });
    router.show('mypage');
    mypage.renderLevel(level);
    mypage.speakReview({ id: 11, fixed: 'I went.' }, $('review-list').children[0]);
    rec.onstart();
    assert.equal(session.canDo('cancel'), true);
    const btn = Array.from($('level-body').children[0].children.find((c) => c.classList.contains('level-actions')).children)
      .find((b) => b.textContent === label);
    const pressed = btn.listeners.click[0]();
    assert.ok(rec.calls.includes('abort'), `${label} did not abort the listen`);
    rec.onend();
    await pressed;
    await new Promise((r) => setTimeout(r, 20));
    assert.equal(session.canDo('cancel'), false, `${label} left the listen running`);
    lt.leaveLevelTest();
  }
});

/* The report's numbers panel is one DOM for every kind. A 1분 말하기 report
 * counts round 1's sentences, not conversation turns, so the first stat is
 * labelled 문장 there -- and the next report of another kind, drawn into the
 * same panel, must say 턴 again. */
test('1분 말하기 리포트의 첫 숫자는 문장, 다른 리포트로 돌아가면 다시 턴', () => {
  resetDom();
  stubFetch(async () => jsonResponse({ top_tags: [] }));
  state.language = 'en';
  state.mode = 'free';
  session.renderReport({
    kind: 'timed', topic: 'x',
    rounds: [{ round: 1, seconds: 60, words: 10, wpm: 10, long_pauses: 0, fixed: 0, graded: 1,
               sentences: [], native: null }],
    stats: { turns: 1, wrong: 0, minutes: 1 },
  });
  assert.equal($('rep-turns-label').textContent, '문장');
  session.renderReport({ summary: 'x', stats: { turns: 12, wrong: 5, minutes: 9 } });
  assert.equal($('rep-turns-label').textContent, '턴', 'a free report after a timed one');
  session.renderReport({ kind: 'timed', topic: 'x', rounds: [], stats: { turns: 0, wrong: 0, minutes: 0 } });
  session.renderReport({ kind: 'shadow', lines: [], stats: { turns: 3, minutes: 2 } });
  assert.equal($('rep-turns-label').textContent, '턴', 'a shadowing report after a timed one');
});

/* #health-notice replaces the old status dots: nothing shown while every
 * service answers, one plain-language line -- possibly several joined with
 * " · " -- the moment something doesn't, and gone again the moment it
 * recovers. The fade is a class now, not [hidden] (base.css's
 * `[hidden] { display: none !important }` always beat the old
 * `.health-notice[hidden] { opacity: 0 }` rule, so it never actually faded)
 * -- shown/hidden is read off .is-shown and aria-hidden instead. */
function isShown(id = 'health-notice') {
  return $(id).classList.contains('is-shown');
}

test('every service up: the health notice stays faded out and empty', async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({ ollama: true, voicevox: true, whisper: 'ready' }));
  await refreshHealth();
  assert.equal(isShown(), false);
  assert.equal($('health-notice').getAttribute('aria-hidden'), 'true');
  assert.equal($('health-notice').textContent, '');
});

test('whisper "loading" reads the same as "ready": nothing shown', async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({ ollama: true, voicevox: true, whisper: 'loading' }));
  await refreshHealth();
  assert.equal(isShown(), false);
  assert.equal($('health-notice').textContent, '');
});

test('ollama down: the AI line, and only it', async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({ ollama: false, voicevox: true, whisper: 'ready' }));
  await refreshHealth();
  assert.equal(isShown(), true);
  assert.equal($('health-notice').getAttribute('aria-hidden'), 'false');
  assert.equal($('health-notice').textContent, 'AI가 꺼져 있어요 — 대화·교정·리포트가 안 돼요');
});

test('voicevox down in a Japanese session: the Japanese-voice line', async () => {
  resetDom();
  state.language = 'ja';
  stubFetch(async () => jsonResponse({ ollama: true, voicevox: false, whisper: 'ready' }));
  await refreshHealth();
  assert.equal(isShown(), true);
  assert.equal($('health-notice').textContent, '일본어 음성이 꺼져 있어요 — 일본어 문장을 들을 수 없어요');
});

// VOICEVOX only ever speaks Japanese -- an English learner never touches it,
// so its being down means nothing to them (as it did before this branch;
// the branch's own refreshHealth rewrite dropped the language check).
test('voicevox down in an English session: no line at all', async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({ ollama: true, voicevox: false, whisper: 'ready' }));
  await refreshHealth();
  assert.equal(isShown(), false);
  assert.equal($('health-notice').textContent, '');
});

test('whisper unavailable: the dictation line', async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => jsonResponse({ ollama: true, voicevox: true, whisper: 'unavailable' }));
  await refreshHealth();
  assert.equal(isShown(), true);
  assert.equal($('health-notice').textContent, '받아쓰기가 꺼져 있어요 — 브라우저 인식으로 대신해요');
});

test('every one of the three down joins into one line with " · "', async () => {
  resetDom();
  state.language = 'ja';
  stubFetch(async () => jsonResponse({ ollama: false, voicevox: false, whisper: 'unavailable' }));
  await refreshHealth();
  assert.equal(isShown(), true);
  assert.equal(
    $('health-notice').textContent,
    'AI가 꺼져 있어요 — 대화·교정·리포트가 안 돼요 · 일본어 음성이 꺼져 있어요 — 일본어 문장을 들을 수 없어요 · 받아쓰기가 꺼져 있어요 — 브라우저 인식으로 대신해요'
  );
});

test('recovery: a later healthy poll hides the notice again', async () => {
  resetDom();
  state.language = 'en';
  let ollama = false;
  stubFetch(async () => jsonResponse({ ollama, voicevox: true, whisper: 'ready' }));
  await refreshHealth();
  assert.equal(isShown(), true);
  ollama = true;
  await refreshHealth();
  assert.equal(isShown(), false);
  assert.equal($('health-notice').textContent, '');
});

test('a health check that succeeds clears a stale "서버에 연결할 수 없습니다" toast', async () => {
  resetDom();
  state.language = 'en';
  stubFetch(async () => { throw new Error('offline'); });
  await refreshHealth();
  assert.equal($('notice-text').textContent, '서버에 연결할 수 없습니다.');
  assert.equal($('notice').hidden, false);
  stubFetch(async () => jsonResponse({ ollama: true, voicevox: true, whisper: 'ready' }));
  await refreshHealth();
  // notify('') starts the toast's own fade-out (api.js) rather than hiding it
  // outright -- .is-leaving is that fade having actually been asked for.
  assert.equal($('notice').classList.contains('is-leaving'), true);
});

test('an overlapping poll (the 30s timer landing mid-request, or a language switch right after) never starts a second fetch', async () => {
  resetDom();
  state.language = 'en';
  let inFlight = 0;
  let maxInFlight = 0;
  const release = [];
  stubFetch(async () => {
    inFlight += 1;
    maxInFlight = Math.max(maxInFlight, inFlight);
    await new Promise((r) => release.push(r));
    inFlight -= 1;
    return jsonResponse({ ollama: true, voicevox: true, whisper: 'ready' });
  });
  const first = refreshHealth();
  const second = refreshHealth(); // fired while the first is still in flight
  release.forEach((r) => r());
  await Promise.all([first, second]);
  assert.equal(maxInFlight, 1, 'the second call must never have started its own fetch');
});

test('startHealthPoll re-polls every 30s so a recovered/failed service updates without a reload, and only ever arms one interval', async () => {
  resetDom();
  state.language = 'en';
  let ollama = false;
  let fetches = 0;
  stubFetch(async () => { fetches += 1; return jsonResponse({ ollama, voicevox: true, whisper: 'ready' }); });
  let tick = null;
  let everyCalls = 0;
  const realEvery = session.healthClock.every;
  const realCancel = session.healthClock.cancel;
  session.healthClock.every = (fn, ms) => { everyCalls += 1; tick = fn; assert.equal(ms, 30000); return everyCalls; };
  session.healthClock.cancel = () => {};
  try {
    session.startHealthPoll();
    session.startHealthPoll(); // a second call must not arm a second interval
    assert.equal(everyCalls, 1);
    await refreshHealth(); // the page's own first check, same as main.js's
    assert.equal(isShown(), true);
    ollama = true;
    await tick(); // 30s later
    assert.equal(isShown(), false);
    assert.equal(fetches, 2);
  } finally {
    session.stopHealthPoll();
    session.healthClock.every = realEvery;
    session.healthClock.cancel = realCancel;
  }
});

/* Task 6 -- the report opens with no model call (Task 5): the stats/sentences
 * in `/end`'s response already carry the 왜/이렇게도 stored while the learner
 * was talking, and the rest (총평/규칙/잘한 것/다음엔/되풀이된 것) is a second,
 * slower request. `notes_pending: false` below keeps these fixtures from
 * firing that second request -- the tests that care about it stub fetch and
 * drive it explicitly further down; the rest just exercise fillReportNotes/
 * reportNotesFailed directly, the way the module exports them for this. */
/* dom-shim never applies CSS -- getAttribute('style')/className checks (the
 * test just below) can only ever prove nothing SETS a strike-through, never
 * that the stylesheet doesn't draw one. growth.test.js/timed.test.js already
 * read components.css as text for exactly this reason; ruleBody does the
 * same for .fix-row .said (coordinator review I5). */
const css = readFileSync(new URL('../css/components.css', import.meta.url), 'utf8').replace(/\r\n/g, '\n');
/* Coordinator review round 4 (scope extension): ruleBody used to be a plain
 * `indexOf('${selector} {')` -- comment-blind in both directions (a rationale
 * comment above a rule can supply the string a regex is then checking for
 * INSIDE the returned body, which is exactly how two of this task's own CSS
 * tests failed to catch their own sabotage) and it took the FIRST literal
 * match, so a selector repeated inside a later @media override would win
 * silently over its base rule with every assertion here still green.
 * Mirrors tests/test_practice_desktop_css.py's _close/_without_media/_rule
 * on the Python side of this same repo -- same reasoning, same shape:
 * comments stripped, @media blocks cut out (brace-matched, not by counting
 * newlines, so a one-line block is cut exactly like a multi-line one), and
 * the selector must be the ONE surviving top-level match or the helper fails
 * loudly instead of quietly reading whichever copy happens to come first. */
function cssClose(text, start) {
  let depth = 1;
  let i = start;
  while (depth > 0 && i < text.length) {
    if (text[i] === '{') depth += 1;
    else if (text[i] === '}') depth -= 1;
    i += 1;
  }
  return i;
}
function withoutMediaBlocks(text) {
  const out = [];
  const re = /@media\s[^{]*\{/g;
  let i = 0;
  for (;;) {
    re.lastIndex = i;
    const m = re.exec(text);
    if (!m) { out.push(text.slice(i)); break; }
    out.push(text.slice(i, m.index));
    i = cssClose(text, m.index + m[0].length);
  }
  return out.join('');
}
const cssTopLevel = withoutMediaBlocks(css.replace(/\/\*[\s\S]*?\*\//g, ''));
function ruleBody(selector) {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const re = new RegExp(`(?:^|\\n|\\})\\s*${escaped}\\s*\\{([^}]*)\\}`, 'g');
  const found = [...cssTopLevel.matchAll(re)].map((m) => m[1]);
  assert.ok(found.length > 0, `${selector} has a rule`);
  assert.equal(found.length, 1, `${found.length} rules for ${selector} outside the media blocks`);
  return found[0];
}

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
  summary: '', weak_points: [], next_focus: '', notes_pending: false, session_id: 42,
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
  resetDom();
  session.renderReport(REPORT);
  const row = findByClass($('report-body'), 'fix-row');
  const rowText = text(row);
  assert.ok(rowText.includes('Last weekend I go to Busan.'));
  assert.ok(rowText.includes('Last weekend, I went to Busan.'));
  assert.ok(rowText.includes('지난 주말 일이니 과거형 went 를 씁니다.'));
  assert.ok(rowText.includes('I took the KTX down to Busan last weekend.'));
});

test('the learner’s own words are never struck through', () => {
  resetDom();
  session.renderReport(REPORT);
  const row = findByClass($('report-body'), 'fix-row');
  const said = findByClass(row, 'said');
  assert.ok(!/line-through/.test(said.getAttribute('style') || ''));
  assert.ok(!said.className.includes('strike'));
  // Coordinator review I5: the two checks above can never fail -- nothing in
  // this file ever sets an inline style or a "strike" class, so they prove
  // nothing about the actual (CSS-driven) strike-through this commit's
  // headline behaviour is about. Read the real rule as text instead.
  assert.doesNotMatch(ruleBody('.fix-row .said'), /line-through/);
});

test('a sentence with no stored explanation draws no empty rows', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats,
    sentences: [{ ...REPORT.stats.sentences[0], correction: '', suggestion: '' }] } });
  const row = findByClass($('report-body'), 'fix-row');
  assert.equal(findAllByClass(row, 'fix-why').length, 0);
  assert.equal(findAllByClass(row, 'fix-also').length, 0);
});

test('the rule slot holds its place before the notes land, and does not move after', () => {
  resetDom();
  session.renderReport(REPORT);
  const row = findByClass($('report-body'), 'fix-row');
  const slot = findByClass(row, 'fix-rule');
  assert.ok(slot, '규칙 자리는 처음부터 있다');
  assert.ok(slot.className.includes('skeleton'));
  const lines = findAllByClass(slot, 'skeleton-line').length;
  assert.equal(lines, 5, '이름 1줄 + 규칙 2줄 + 예문 2 × 1줄 (coordinator review C1)');
  session.fillReportNotes(NOTES);
  assert.ok(!slot.className.includes('skeleton'));
  assert.ok(text(slot).includes('지난 일은 동사를 과거형으로'));
  assert.ok(text(slot).includes('I ate lunch at noon.'));
});

/* Coordinator review C1: dom-shim cannot measure real heights, so the only
 * thing a test here can pin down is that the CSS actually enforces the same
 * budget on both states -- a skeleton line count matching the filled block
 * count (already asserted above) is necessary but not sufficient if the
 * clamp rules themselves are missing or wrong. */
test('the rule slot clamps its filled content to the same line budget the skeleton reserves', () => {
  const name = ruleBody('.fix-rule .rule-name, .fix-rule .rule-ex');
  assert.match(name, /white-space:\s*nowrap/, '이름/예문은 한 줄 -- 넘치면 줄임표');
  const rule = ruleBody('.fix-rule .rule-text');
  assert.match(rule, /-webkit-line-clamp:\s*2/, '규칙은 두 줄');
  const container = ruleBody('.fix-rule');
  assert.match(container, /--rule-line-h/, '예약된 높이와 잘림 높이가 같은 커스텀 프로퍼티를 쓴다');
});

/* Coordinator review round 3, fix 4: the test above only proved --rule-line-h
 * is mentioned somewhere in .fix-rule -- it would still pass if min-height
 * read `calc(4 * var(--rule-line-h))` while the skeleton kept building 5
 * bars. Pin the two numbers against EACH OTHER, not each against a
 * hardcoded 5, so they can't silently diverge. */
test("the rule slot's reserved-height multiplier matches its own skeleton line count", () => {
  resetDom();
  session.renderReport(REPORT);
  const row = findByClass($('report-body'), 'fix-row');
  const slot = findByClass(row, 'fix-rule');
  const lineCount = findAllByClass(slot, 'skeleton-line').length;
  const container = ruleBody('.fix-rule');
  const match = container.match(/min-height:\s*calc\((\d+)\s*\*\s*var\(--rule-line-h\)\)/);
  assert.ok(match, 'min-height는 calc(N * var(--rule-line-h)) 모양이어야 한다');
  assert.equal(Number(match[1]), lineCount,
    '예약된 줄 수(min-height)와 실제로 그리는 스켈레톤 줄 개수가 같아야 한다');
});

/* Coordinator review round 3, fix 1: zeroing the gap between skeleton bars
 * (to make the height parity above exact) also let each bar's OWN
 * background touch its neighbour's, painting one solid slab instead of
 * separate lines -- the exact symptom the earlier MINOR fix (skeleton on
 * each line, not the container) was meant to solve, reintroduced from the
 * other side. dom-shim cannot render this, so read the rule as text: the
 * paint must be inset from the box it reserves (padding + a clipped
 * background), not fill it edge to edge. */
/* Coordinator review round 4, fix C1: `padding:\s*\S` is satisfied by
 * `padding: 0`, which paired with background-clip: content-box paints edge
 * to edge again -- the exact slab this test exists to rule out. Pin an
 * actual nonzero pixel inset, not just the presence of a padding
 * declaration. */
test('the skeleton bars paint inset from their reserved box, not edge to edge', () => {
  const fixRuleLine = ruleBody('.fix-rule .skeleton-line');
  assert.match(fixRuleLine, /background-clip:\s*content-box/);
  assert.match(fixRuleLine, /padding:\s*[1-9]\d*px/, '칠하는 자리를 0이 아닌 만큼 접어야 한다');
  const cardSkeletonLine = ruleBody('.report-card-skeleton .skeleton-line');
  assert.match(cardSkeletonLine, /background-clip:\s*content-box/);
  assert.match(cardSkeletonLine, /padding:\s*[1-9]\d*px/);
});

test('the reserved cards sit in a fixed order: 총평, the sentence card, then 되풀이된 것/잘한 것/다음엔', () => {
  resetDom();
  session.renderReport(REPORT);
  const order = Array.from($('report-body').children).map((c) => c.className);
  assert.deepEqual(order, [
    'report-card report-summary',
    'report-card', // 다시 말해볼 문장
    'report-card report-repeated',
    'report-card report-good',
    'report-card report-next',
  ]);
});

test('with no sentence card, 되풀이된 것 still sits right after 총평', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats, sentences: [], wrong: 0 } });
  const order = Array.from($('report-body').children).map((c) => c.className);
  assert.deepEqual(order, [
    'report-card report-summary',
    'report-card report-repeated',
    'report-card report-good',
    'report-card report-next',
  ]);
});

/* Coordinator review round 3, fix 2a: .report-summary-text (the filled 총평
 * paragraph) needs the same fixed height as its 3-line skeleton, not just a
 * line-clamp -- a renderer without -webkit-line-clamp support would
 * otherwise let it grow past 3 lines, and a SHORT summary (one line) would
 * otherwise sit shorter than the skeleton it replaced. min-height AND
 * height, matching .rule-text's own fallback for the same reason. */
test('총평 keeps a fixed 3-line height whatever it says', () => {
  const rule = ruleBody('.report-card p.report-summary-text');
  assert.match(rule, /min-height:\s*calc\(3 \* var\(--skel-line-h\)\)/);
  assert.match(rule, /(?<!min-)height:\s*calc\(3 \* var\(--skel-line-h\)\)/, 'line-clamp 없는 렌더러를 위한 고정 height도 있어야 한다');
});

/* Coordinator review round 4, fix B: the test above only pinned 3 against a
 * hardcoded 3 on each side -- change pendingCard('총평', 'report-summary', 3)
 * to some other number and 총평 jumps with the suite green, the exact
 * divergence round 3's fix 4 was created to catch for the rule slot. Same
 * cure: read the actual skeleton line count off a freshly rendered report
 * and compare it against the multiplier parsed out of the CSS, not each
 * independently against 3. */
test("총평's reserved-height multiplier matches its own skeleton line count", () => {
  resetDom();
  session.renderReport(REPORT);
  const summaryCard = findByClass($('report-body'), 'report-summary');
  const lineCount = findAllByClass(summaryCard, 'skeleton-line').length;
  const rule = ruleBody('.report-card p.report-summary-text');
  const match = rule.match(/min-height:\s*calc\((\d+)\s*\*\s*var\(--skel-line-h\)\)/);
  assert.ok(match, 'min-height는 calc(N * var(--skel-line-h)) 모양이어야 한다');
  assert.equal(Number(match[1]), lineCount,
    '예약된 줄 수와 실제로 그리는 스켈레톤 줄 개수가 같아야 한다');
});

/* Coordinator review round 4, fix A: keepEmpty was keyed on hasSentenceCard
 * ("is there a REAL sentence card"), not "is there anything below 총평 at
 * all" -- on the 부족한 부분 fallback path (no sentences, but s.wrong > 0)
 * hasSentenceCard was false, so an empty 총평 still yanked ~150px out from
 * directly above that card, the exact bug this fix exists to prevent. Now
 * keyed on notesSlots.midCardEl (whatever sits in that slot, sentence card
 * or fallback), and instead of a blank paragraph -- a label with nothing
 * under it is "만들다 만" (fillTextCard's own words) -- a short line saying
 * there is nothing to summarise, the same register as the notes-failed and
 * nothing-to-show lines elsewhere on this screen. */
test('an empty 총평 keeps its card and says so, with a real sentence card below it', () => {
  resetDom();
  session.renderReport(REPORT); // has a sentence card
  session.fillReportNotes({ ...NOTES, summary: '' });
  const summaryCard = findByClass($('report-body'), 'report-summary');
  assert.ok(summaryCard, '총평 카드 자체는 남는다');
  const p = findByClass(summaryCard, 'report-summary-text');
  assert.ok(p, '높이를 예약하는 문단도 남는다');
  assert.notEqual(text(p), '', '라벨만 있고 빈 문단이면 안 된다 -- 짧은 문구가 있어야 한다');
});

test('an empty 총평 keeps its card and says so, with only the 부족한 부분 fallback below it (no real sentence card)', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats, sentences: [], wrong: 2 } });
  session.fillReportNotes({ ...NOTES, summary: '' });
  const summaryCard = findByClass($('report-body'), 'report-summary');
  assert.ok(summaryCard, '문장 카드는 없지만 부족한 부분 폴백 카드가 있으니 총평도 남아야 한다');
  const p = findByClass(summaryCard, 'report-summary-text');
  assert.ok(p);
  assert.notEqual(text(p), '');
});

test('an empty 총평 is removed like any other card when there is nothing at all below it', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats, sentences: [], wrong: 0 } });
  session.fillReportNotes({ ...NOTES, summary: '' });
  assert.equal(findAllByClass($('report-body'), 'report-summary').length, 0);
});

/* Coordinator review round 3, fix 3: emptying a rule slot (a failed fetch,
 * or kind === null) must not collapse its reserved height -- that used to
 * yank ~109px out of EVERY sentence row at once on a multi-sentence report,
 * worse than the original bug this whole task exists to fix. The old
 * `.fix-rule:empty { min-height: 0 }` override is gone; read the stylesheet
 * to confirm nothing re-collapses an empty slot's height. */
test('an emptied rule slot keeps its reserved height -- no :empty override collapses it', () => {
  assert.doesNotMatch(css, /\.fix-rule:empty\s*\{[^}]*min-height:\s*0/,
    '빈 규칙 자리가 예약된 높이를 잃으면 안 된다');
});

/* Coordinator review round 4, fix C2: presence + empty text + no `skeleton`
 * class proves nothing about SPACE -- a grouped selector or a `height: 0`
 * override would walk straight past those three checks. Assert the reserved
 * height itself, read off the CSS the same way the multiplier test does,
 * and pin each emptied slot's className to exactly `fix-rule` (nothing
 * else): combined with the separate `:empty` CSS-scan test (fix 3, which
 * proves no override collapses it), an element carrying only that one class
 * has nothing else that could apply a competing, more specific rule. */
test('after a failure, every rule slot is empty but keeps exactly its reserved-height class', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats,
    sentences: [REPORT.stats.sentences[0], { ...REPORT.stats.sentences[0], said: 'x', fixed: 'y' }] } });
  session.reportNotesFailed();
  const container = ruleBody('.fix-rule');
  const match = container.match(/min-height:\s*calc\((\d+)\s*\*\s*var\(--rule-line-h\)\)/);
  assert.ok(match, '.fix-rule 자체가 예약된 높이를 갖고 있어야 한다');
  assert.ok(Number(match[1]) > 0);
  const rows = findAllByClass($('report-body'), 'fix-row');
  assert.equal(rows.length, 2);
  for (const row of rows) {
    const slot = findByClass(row, 'fix-rule');
    assert.ok(slot, '자리 자체는 여전히 있다');
    assert.equal(text(slot), '', '내용은 비어 있다');
    // 정확히 'fix-rule'만 남아야 한다 -- 다른 클래스가 붙으면 더 구체적인
    // 선택자가 이 min-height를 덮어쓸 길이 열린다.
    assert.equal(slot.className, 'fix-rule');
  }
});

/* Coordinator review I3: s.wrong counts every ok===0 turn, but a sentence
 * needs a non-empty `fixed` to earn a row -- restores the pre-Task-6
 * fallback line, deleted silently along with reportCard. */
test('a wrong turn with no sentence detailed enough to show still says so', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats, sentences: [], wrong: 2 } });
  const body = $('report-body');
  const bodyText = text(body);
  assert.ok(bodyText.includes('고칠 곳이 있었지만 자세한 내용을 만들지 못했습니다.'));
  // Sits where the sentence card would have, between 총평 and 되풀이된 것.
  const order = Array.from(body.children).map((c) => c.className);
  assert.equal(order[0], 'report-card report-summary');
  assert.equal(order[1], 'report-card');
  assert.equal(order[2], 'report-card report-repeated');
});

/* Coordinator review I4: a script session's turns are all ok=NULL, so
 * sentences/good/wrong are all empty/zero -- every reserved card removes
 * itself and there was never a sentence card either, leaving zero children
 * and no explanation for why. */
test('a session with nothing at all to show leaves a line saying so, not an empty body', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats, sentences: [], good: [], wrong: 0 } });
  session.fillReportNotes({ summary: '', next: '', good: [], kinds: [], repeated: [] });
  const body = $('report-body');
  assert.equal(body.children.length, 1);
  assert.ok(text(body).includes('이 세션은 따로 남길 내용이 없어요.'));
});

/* Coordinator review I1: app/api.py's GET .../report/notes already falls
 * data.summary/data.next_focus back to a legacy stored report so an old,
 * pre-Task-5 session still renders something even before/without real notes. */
test('a stored summary/next fills in when the notes themselves have none', () => {
  resetDom();
  session.renderReport({ ...REPORT, summary: '예전 요약입니다.', next_focus: '예전 다음 계획입니다.' });
  session.fillReportNotes({ ...NOTES, summary: '', next: '' });
  const body = $('report-body');
  assert.ok(text(findByClass(body, 'report-summary')).includes('예전 요약입니다.'));
  assert.ok(text(findByClass(body, 'report-next')).includes('예전 다음 계획입니다.'));
});

test('a stored summary is shown, not hidden behind 설명을 붙이지 못했어요, when the notes fetch fails', () => {
  resetDom();
  session.renderReport({ ...REPORT, summary: '예전 요약입니다.' });
  session.reportNotesFailed();
  const body = text($('report-body'));
  assert.ok(body.includes('예전 요약입니다.'));
  assert.ok(!body.includes('설명을 붙이지 못했어요'));
  assert.ok(findByClass($('report-body'), 'report-notes-retry'), '규칙/되풀이된 것 등은 여전히 못 받았으니 다시 시도는 그대로 있다');
});

/* Coordinator review I7: no fixture ever carried data.notes -- the branch
 * that skips the second request entirely was untested. */
test('a report that already carries its notes renders them without asking again', async () => {
  resetDom();
  const requestedUrls = [];
  stubFetch(async (url) => { requestedUrls.push(url); return jsonResponse({ top_tags: [] }); });
  session.renderReport({ ...REPORT, notes_pending: true, notes: NOTES });
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(!requestedUrls.includes('/api/sessions/42/report/notes'));
  assert.ok(text(findByClass($('report-body'), 'report-summary')).includes('이야기를 잘 이어 갔어요.'));
});

/* Coordinator review I2: loadReportNotes's own finally only hid the status
 * line `if (token === notesToken)` -- a late answer for a report the learner
 * had already left (a shadow/timed report opens without ever touching the
 * line at all) could leave "설명을 붙이는 중이에요" stuck forever. Moved to
 * the top of renderReport, unconditionally, before any branch. */
test('opening a new report hides any stale "설명을 붙이는 중" line left by the one before it', () => {
  resetDom();
  stubFetch(() => new Promise(() => {})); // report A's notes fetch never resolves in this test
  session.renderReport({ ...REPORT, notes_pending: true });
  assert.equal($('report-notes-status').classList.contains('is-invisible'), false, 'A는 안내를 보여준다');
  // Report B opens (a shadow report, which never touches this line itself)
  // while A's request is still hanging.
  session.renderReport({ kind: 'shadow', stats: { turns: 1, minutes: 1 },
    shadow: { lines: 1, done: 1, matched: 1, peeked: 0, hard: [] } });
  assert.equal($('report-notes-status').classList.contains('is-invisible'), true,
    'B로 넘어오면 A의 안내가 즉시 사라져야 한다');
});

/* Coordinator review I8: kinds was only ever tested with one sentence, so
 * positional alignment with stats.sentences (the contract's "same length and
 * order") was unprovable. Two sentences, kinds: [null, {...}] -- covers a
 * mixed-null state at the same time. */
test('kinds line up with sentences by position -- a null kind empties only that slot', () => {
  resetDom();
  const secondSentence = {
    said: 'He go home.', fixed: 'He goes home.', tag: '수일치',
    correction: '3인칭 단수에는 s를 붙여요.', suggestion: '',
  };
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats,
    sentences: [REPORT.stats.sentences[0], secondSentence] } });
  session.fillReportNotes({ ...NOTES, kinds: [null, {
    name: '3인칭 단수 s 빠짐', rule: '3인칭 단수 현재형에는 동사에 s를 붙입니다.',
    examples: ['He goes home.', 'She works here.'],
  }] });
  const rows = findAllByClass($('report-body'), 'fix-row');
  assert.equal(rows.length, 2);
  const rule0 = findByClass(rows[0], 'fix-rule');
  assert.equal(text(rule0), '', '첫 문장은 kind가 null이라 빈 채로 남는다');
  assert.ok(!rule0.className.includes('skeleton'));
  const rule1 = findByClass(rows[1], 'fix-rule');
  assert.ok(text(rule1).includes('3인칭 단수 현재형에는 동사에 s를 붙입니다.'));
  assert.ok(text(rule1).includes('She works here.'));
});

test('the summary, what went well and what is next arrive with the notes, each in its own card', () => {
  resetDom();
  session.renderReport(REPORT);
  session.fillReportNotes(NOTES);
  const body = $('report-body');
  // Coordinator review I9: tied to the specific card each belongs to --
  // substrings-anywhere-in-body would still pass if 총평 and 다음엔 landed
  // swapped.
  const summaryCard = findByClass(body, 'report-summary');
  assert.ok(text(summaryCard).includes('이야기를 잘 이어 갔어요.'));
  const goodCard = findByClass(body, 'report-good');
  assert.ok(text(goodCard).includes('잘한 것'));
  assert.ok(text(goodCard).includes('The weather was really good.'));
  assert.ok(text(goodCard).includes('날씨를 자연스럽게 말했어요.'));
  const nextCard = findByClass(body, 'report-next');
  assert.ok(text(nextCard).includes('지난 일을 말할 때 과거형을 먼저'));
});

test('nothing worth praising leaves no empty card', () => {
  resetDom();
  session.renderReport(REPORT);
  session.fillReportNotes({ ...NOTES, good: [] });
  assert.equal(findAllByClass($('report-body'), 'report-good').length, 0);
});

test('a repeated tag is named with its count and its rule', () => {
  resetDom();
  session.renderReport({ ...REPORT, stats: { ...REPORT.stats, tags: { 시제: 3 } } });
  session.fillReportNotes({ ...NOTES,
    repeated: [{ tag: '시제', count: 3, rule: '지난 일은 동사를 과거형으로.' }] });
  const card = findByClass($('report-body'), 'report-repeated');
  const cardText = text(card);
  assert.ok(cardText.includes('시제'));
  assert.ok(cardText.includes('3회'));
  assert.ok(cardText.includes('지난 일은 동사를 과거형으로.'));
});

test('a failed note leaves the sentences and offers another go', () => {
  resetDom();
  session.renderReport(REPORT);
  session.reportNotesFailed();
  const body = text($('report-body'));
  assert.ok(body.includes('설명을 붙이지 못했어요'));
  assert.ok(body.includes('지난 주말 일이니 과거형 went 를 씁니다.'), '앞부분은 남는다');
  assert.ok(findByClass($('report-body'), 'report-notes-retry'));
});

/* Coordinator review round: a skeleton left on after a definite failure lies
 * about what the screen is doing -- it says "coming" when nothing is, until
 * the learner presses 다시 시도. These four pin the fix down. */
test('after a failure, nothing in the report is left in the skeleton state', () => {
  resetDom();
  session.renderReport(REPORT);
  session.reportNotesFailed();
  assert.equal(findAllByClass($('report-body'), 'skeleton').length, 0);
});

test('after a failure, the three prose cards are gone and exactly one failure card remains', () => {
  resetDom();
  session.renderReport(REPORT);
  session.reportNotesFailed();
  const body = $('report-body');
  assert.equal(findAllByClass(body, 'report-repeated').length, 0);
  assert.equal(findAllByClass(body, 'report-good').length, 0);
  assert.equal(findAllByClass(body, 'report-next').length, 0);
  assert.equal(findAllByClass(body, 'report-notes-fail').length, 1);
  assert.equal(findAllByClass(body, 'report-notes-retry').length, 1);
});

test('after a failure the sentence card keeps my words, the fix, why, and what to say instead', () => {
  resetDom();
  session.renderReport(REPORT);
  session.reportNotesFailed();
  const row = findByClass($('report-body'), 'fix-row');
  const rowText = text(row);
  assert.ok(rowText.includes('Last weekend I go to Busan.'));
  assert.ok(rowText.includes('Last weekend, I went to Busan.'));
  assert.ok(rowText.includes('지난 주말 일이니 과거형 went 를 씁니다.'));
  assert.ok(rowText.includes('I took the KTX down to Busan last weekend.'));
});

test('a retry that succeeds renders everything fresh, with nothing left over from the failed state', async () => {
  resetDom();
  session.renderReport(REPORT); // notes_pending: false -- no auto-fetch racing the manual failure below
  session.reportNotesFailed();
  // A non-empty repeated here (NOTES itself has none) so the order check
  // below covers all five cards, not four.
  stubFetch(async () => jsonResponse({ ...NOTES,
    repeated: [{ tag: '시제', count: 2, rule: '지난 일은 동사를 과거형으로.' }] }));
  const retryBtn = findByClass($('report-body'), 'report-notes-retry');
  retryBtn.listeners.click[0]();
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  const body = $('report-body');
  assert.equal(findAllByClass(body, 'skeleton').length, 0, '다 채워졌으니 스켈레톤도 없다');
  assert.equal(findAllByClass(body, 'report-notes-fail').length, 0, '실패 문구는 남지 않는다');
  assert.equal(findAllByClass(body, 'report-notes-retry').length, 0, '다시 시도 버튼도 남지 않는다');
  const bodyText = text(body);
  assert.ok(bodyText.includes('이야기를 잘 이어 갔어요.'), '총평');
  assert.ok(bodyText.includes('잘한 것'));
  assert.ok(bodyText.includes('The weather was really good.'));
  assert.ok(bodyText.includes('날씨를 자연스럽게 말했어요.'));
  assert.ok(bodyText.includes('지난 일을 말할 때 과거형을 먼저'), '다음엔');
  const rule = findByClass(body, 'fix-rule');
  assert.ok(text(rule).includes('지난 일은 동사를 과거형으로'), '규칙 자리도 다시 채워진다');
  // Coordinator review I6: the retry's mountNotesCards() rebuild is the
  // riskiest new logic (.after() chains) -- pin the actual sequence down, not
  // just that the substrings exist somewhere.
  assert.deepEqual(Array.from(body.children).map((c) => c.className), [
    'report-card report-summary',
    'report-card', // 다시 말해볼 문장
    'report-card report-repeated',
    'report-card report-good',
    'report-card report-next',
  ]);
});

test('the old 외워둘 표현 card is gone', () => {
  resetDom();
  session.renderReport({ ...REPORT, expressions: ['하나', '둘'] });
  assert.ok(!text($('report-body')).includes('외워둘 표현'));
});

/* The two tests above drive fillReportNotes/reportNotesFailed directly --
 * these two drive the real wiring (`notes_pending: true` + a stubbed fetch),
 * so a break in loadReportNotes itself (wrong URL, never called, status line
 * never toggled) has a test that catches it too. */
test('a pending report asks for its own notes and fills the reserved slots when they arrive', async () => {
  resetDom();
  state.sessionId = 999; // some other session is "open" -- must not be asked for
  const requestedUrls = [];
  // renderReport also fires loadWeakPoints() (누적 약점, /stats/home) for a
  // conversation report -- routing per URL, not just recording the last one,
  // so that unrelated fetch racing this one can't hide a wrong URL here.
  stubFetch(async (url) => { requestedUrls.push(url); return jsonResponse(NOTES); });
  session.renderReport({ ...REPORT, notes_pending: true });
  assert.equal($('report-notes-status').classList.contains('is-invisible'), false,
    '기다리는 동안 안내가 보인다');
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(requestedUrls.includes('/api/sessions/42/report/notes'),
    'data.session_id를 쓴다, state.sessionId가 아니라');
  assert.ok(text($('report-body')).includes('이야기를 잘 이어 갔어요.'));
  assert.equal($('report-notes-status').classList.contains('is-invisible'), true, '끝나면 다시 숨는다');
});

test('a failed notes fetch shows the retry offer and hides the waiting line', async () => {
  resetDom();
  stubFetch(async () => jsonResponse({ detail: 'model down' }, { ok: false, status: 503 }));
  session.renderReport({ ...REPORT, notes_pending: true });
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  assert.ok(text($('report-body')).includes('설명을 붙이지 못했어요'));
  assert.ok(findByClass($('report-body'), 'report-notes-retry'));
  assert.equal($('report-notes-status').classList.contains('is-invisible'), true);
});

/* Task 6 -- endSession's full-page wait card (#report-wait) predates Task 5:
 * /end used to run the model itself and take 10-20s, so the card was shown
 * for every kind of session. A conversation session's /end no longer calls
 * the model at all (Task 5) -- showing the card for it would just flash on
 * and off, so it is gated on state.shadowing (still genuinely a multi-step
 * finish: recordings, hard lines, tomorrow's review queue). #report-wait
 * itself stays in the markup -- 1분 말하기 (its own #timed-end-status) and
 * shadowing still use it. */
test('a shadowing session still shows the full-page wait card while /end is in flight', async () => {
  resetDom();
  router.register('session', 'session');
  router.register('report', 'report');
  state.mode = 'script';
  state.shadowing = true;
  state.sessionId = 9;
  // try/finally (coordinator review MINOR): a failed assertion above used to
  // skip the reset at the bottom and leak state.shadowing = true into
  // whatever test ran next -- this guarantees the reset runs either way.
  try {
    const finish = pendingEnd();
    $('report-wait').hidden = true;

    const ending = endSession();
    assert.equal($('report-wait').hidden, false, '쉐도잉은 여전히 덮개를 보여준다');
    assert.equal($('btn-end').textContent, '리포트 만드는 중…');

    finish(jsonResponse({
      kind: 'shadow', stats: { turns: 1, minutes: 1 },
      shadow: { lines: 1, done: 1, matched: 1, peeked: 0, hard: [] },
    }));
    await ending;
    assert.equal($('report-wait').hidden, true);
    assert.equal($('btn-end').textContent, '세션 끝내기');
  } finally {
    state.shadowing = false; // 뒤에 오는 테스트가 이 값을 물려받지 않게 한다
  }
});

test('a conversation session never shows the full-page wait card -- /end returns with no model call', async () => {
  resetDom();
  router.register('session', 'session');
  router.register('report', 'report');
  state.mode = 'free';
  state.shadowing = false;
  state.sessionId = 9;
  const finish = pendingEnd();
  $('report-wait').hidden = true;

  const ending = endSession();
  assert.equal($('report-wait').hidden, true, '대화 세션은 모델을 부르지 않아 기다릴 것이 없다');

  finish(jsonResponse({ summary: '', weak_points: [], next_focus: '',
    stats: { turns: 2, wrong: 0, ungraded: 0, sentences: [] } }));
  await ending;
  assert.equal($('report-wait').hidden, true);
  assert.equal($('btn-end').textContent, '세션 끝내기');
});

/* The bot's line plays the moment it becomes current, and the learner answers
 * it -- they do not press 다음 first. nextScriptLine's bot branch only moved
 * the index on, so what the mic heard was left in #text-input for whatever
 * pressed 다음 next to pick up and send as some other line's answer. */
test('answering the bot line that just played sends what was said', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  const posts = [];
  stubFetch(async (url, options) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 9,
        mode: 'script',
        lines: [
          { speaker: 'bot', text: 'Any suggestions?', audio_key: 'b0' },
          { speaker: 'user', text: 'Somewhere quiet.', audio_key: 'u1' },
        ],
      });
    }
    if (url === '/api/script-turn') { posts.push(JSON.parse(options.body)); return jsonResponse({ turn: 1 }); }
    return jsonResponse({});
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });
  session.setTurnState('MIC');
  await session.handleHeard('somewhere quiet', null);
  await new Promise((r) => setTimeout(r, 0));

  assert.deepEqual(posts.map((p) => p.text), ['somewhere quiet']);
  assert.equal($('text-input').value, '', 'nothing is left for a later 다음 to send');
});

/* The step past a heard line is only ever one line. Two bot lines in a row
 * means the second has not been played yet, and skipping it to land the
 * transcript would take a line away from the learner -- so the answer waits
 * rather than jumping the queue. (Every script in the library alternates, so
 * this pins the choice rather than a case in daily use.) */
test('a second bot line still to be heard is not skipped to land what was said', async () => {
  resetDom();
  router.register('session', 'session');
  state.language = 'en';
  const posts = [];
  stubFetch(async (url, options) => {
    if (url === '/api/sessions') {
      return jsonResponse({
        session_id: 11,
        mode: 'script',
        lines: [
          { speaker: 'bot', text: 'Any suggestions?', audio_key: 'b0' },
          { speaker: 'bot', text: 'A park, maybe?', audio_key: 'b1' },
          { speaker: 'user', text: 'Somewhere quiet.', audio_key: 'u2' },
        ],
      });
    }
    if (url === '/api/script-turn') { posts.push(JSON.parse(options.body)); return jsonResponse({ turn: 1 }); }
    return jsonResponse({});
  });

  await startSession({ language: 'en', mode: 'script', scenarioId: 'x' });
  session.setTurnState('MIC');
  await session.handleHeard('somewhere quiet', null);
  await new Promise((r) => setTimeout(r, 0));

  assert.deepEqual(posts, [], 'nothing is sent over a line the learner has not heard');
  assert.equal(state.scriptIndex, 1, 'the heard line is still stepped past');
});
