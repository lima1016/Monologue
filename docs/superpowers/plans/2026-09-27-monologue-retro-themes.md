# 레트로 테마 7종 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** 설정에서 고를 수 있는 레트로 테마 7개(hardware, terminal, pixel, brutal, retro-os, y2k, riso)를
추가한다. 각 테마는 색·글꼴·테두리·그림자·장식을 바꾸고 밝기가 고정된다. 기존 6개 테마는 그대로.

**Spec:** `docs/superpowers/specs/2026-09-27-monologue-retro-themes-design.md` — 반드시 먼저 읽는다.
**디자인 기준(잠금):** `docs/superpowers/specs/retro-themes-mockups/<id>.html` — 테마 작업은 해당 시안을
열어 색·글꼴·테두리·그림자 값을 **그대로** 가져온다.

**Tech:** FastAPI가 서빙하는 빌드 도구 없는 정적 프론트(ES 모듈), pytest(`venv/Scripts/python.exe -m pytest -m "not engine"`),
node(`node --test "static/js/*.test.js"` — 따옴표 필수).

## Global Constraints

- 브랜치 `retro-themes`(main에서 분기). 커밋 메시지는 이 저장소 관례대로 **영어 소문자 conventional
  (`feat:`/`fix:`/`test:`)**, 무엇이 사용자에게 어떻게 보이는지 한 줄로. 끝에
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **기존 6개 테마(default, forest, sea, lavender, ink, white)와 라이트/다크 동작은 한 픽셀도 바뀌면 안 된다.**
- 테마 파일의 모든 규칙은 `:root[data-theme="<id>"]` 또는 `[data-theme="<id>"] …` 아래(다른 테마로 새지 않음).
- 장식은 CSS로만(가상 요소·배경·그림자). 마크업·JS는 테마를 모른다(예외: 테마 목록·고정 모드·설정 마크업).
- 사용자 규칙: 화면이 튀지 않게(자리 고정, 짧은 페이드), 오래 걸리는 동작은 문장으로 보이게 — 테마가 깨면 안 됨.
- 본문 대비 4.5:1(큰 글자 3:1). 390px 폭에서 가로 스크롤 없음. `prefers-reduced-motion`에서 애니메이션 끔.
- 글꼴은 자체 호스팅(오프라인 동작). CDN 링크 금지.
- 테스트 기준선: pytest `-m "not engine"` 에서 기존 실패 1건 `tests/test_api_script_turn.py::test_script_turn_on_a_free_session_is_rejected`
  (Ollama 필요한데 engine 표시가 없음, 범위 밖)만 허용. node 전부 통과.

---

### Task 1: 테마 변수 추가 (기존 외형 불변)

**Files:** `static/css/tokens.css`, `static/css/components.css`, `tests/test_themes_css.py`(또는 새 `tests/test_theme_vars_css.py`)

- [ ] `:root`에 spec §2 표의 변수 추가: `--font-display`, `--font-mono`, `--border-w`, `--shadow-hard`,
  `--label-case`, `--label-spacing` — 기본값은 현재 모습과 같게.
- [ ] `components.css`에서 **주요 부품만** 변수로 교체: 헤더 로고 글자·h1/h2 → `--font-display`;
  카드(`.theme-card`, `.report-card`, `.review-card`, `.question-card`, `.timed-card`, `.lt-card`, `.shadow-card`),
  버튼, `.msg`, `.chip-block`, `.fix-row`, 입력, `.mic`의 `1px solid` 테두리 두께 → `var(--border-w)`;
  같은 부품에 `box-shadow`가 없으면 `var(--shadow-hard)`는 넣지 않는다(테마 파일이 직접 준다).
  **값이 같은 곳만 바꾼다** — 2px 테두리 등 다른 값은 건드리지 않는다.
- [ ] 테스트: 새 변수가 `:root`에 있고 기본값이 위와 같음; 교체한 선언이 변수를 쓰는지(대표 3곳).
- [ ] 전체 스위트 통과. 커밋.

### Task 2: 테마 목록·고정 모드·설정 UI·색 변수 한 벌

**Files:** `static/js/settings.js`, `static/js/settings.test.js`, `static/index.html`(head 스크립트, 설정 마크업,
`<link>` 7개), `static/css/components.css`(`.swatch-retro`, 안내 줄), 새 `static/css/themes/<id>.css` 7개(색 변수 블록만),
`tests/test_themes_css.py`

- [ ] `THEMES`에 7개 추가, `FIXED_MODE` 맵(spec §3). `applyTheme`: 레트로 테마면 `<html data-mode>`=고정값,
  `data-theme-fixed` 속성 부여, **저장되는 밝기는 사용자가 고른 값 그대로**; 일반 테마로 돌아가면 저장된 밝기 적용,
  `data-theme-fixed` 제거. 밝기 버튼은 고정일 때 `disabled`. `readScreenPrefs`/`readCurrentTheme` 갱신.
- [ ] head 스크립트: 같은 목록·같은 고정 규칙(정규식과 맵). settings.test.js가 이 스크립트를 실행하므로 테스트 추가.
- [ ] 설정 마크업: 기존 `.swatches` 뒤에 `<div class="swatches swatches-retro" role="group" aria-label="레트로 테마">`,
  버튼 7개 `class="swatch swatch-retro" id="theme-<id>" data-theme-choice="<id>"` — 미니 카드(테마 바탕·글자색,
  테마 글꼴로 "Aa 가", 이름). 이름: 녹음기·터미널·픽셀·브루탈·옛 맥·에어로·리소. 밝기 버튼 아래 안내 줄
  (`#mode-fixed-note`, 늘 자리 차지, 고정일 때만 문구 "이 테마는 밝기가 정해져 있어요").
- [ ] `themes/<id>.css` 7개: 각 시안의 색으로 `:root[data-theme="<id>"] { color-scheme; --bg; --surface; …전체 색 토큰… }`
  (기존 테마 블록과 같은 토큰 이름 전부 — tokens.css의 한 테마 블록을 목록으로 삼는다). 대비 기준 충족.
  `index.html`에서 tokens.css 뒤·components.css 앞에 7개 `<link>`.
- [ ] 테스트 확장: 테마 id가 js·head·html·css에 모두 일치; 레트로 테마 색 대비(고정 모드 한 벌); 레트로 테마 파일의
  모든 선택자가 자기 테마 아래(누수 방지 파서 — 간단히 선택자 문자열 검사); 고정 모드 적용/복원/밝기 보존;
  기존 테마 테스트는 레트로 테마를 라이트/다크 매트릭스에서 제외.
- [ ] 스위트 통과. 커밋.

### Task 3: 글꼴 자체 호스팅

**Files:** `static/fonts/*.woff2`, `static/fonts/LICENSES/*.txt`, `static/css/fonts.css`, `tests/`(글꼴 파일 존재 검사)

- [ ] spec §5 글꼴을 woff2로 `static/fonts/`에: Doto, IBM Plex Mono(400/500), VT323, D2Coding(400/700), Press Start 2P,
  Galmuri11(400/700), Archivo Black, Black Han Sans, Michroma, Anton, Courier Prime(400/700).
  출처: Google Fonts css2 API(woff2 UA로 받음 — 한글 글꼴은 unicode-range 조각이 여러 개면 **하나의 전체 파일**을
  구하거나 fonttools로 합친다), Galmuri는 npm `galmuri` dist, D2Coding은 naver/d2codingfont 릴리스(ttf→woff2는
  `pip install fonttools brotli` 후 변환). 각 라이선스(OFL) 텍스트 동봉.
- [ ] `fonts.css`에 `@font-face` 추가(`font-display: swap`). 파일 이름과 family 이름 표는 커밋 메시지·주석에.
- [ ] 용량 보고(합계). 한글 전체 글꼴 하나가 4MB를 넘으면 보고하고 KS X 1001 2,350자 서브셋 대신 전체를 쓴다
  (fonts.css 주석: 서브셋은 드문 음절이 다른 글꼴로 튄다).
- [ ] 테스트: fonts.css가 가리키는 파일이 모두 존재. 커밋.

### Task 4: hardware(녹음기) 장식
### Task 5: terminal 장식
### Task 6: pixel 장식
### Task 7: brutal 장식
### Task 8: retro-os(옛 맥) 장식
### Task 9: y2k(에어로) 장식
### Task 10: riso 장식

각 테마 작업의 공통 절차 (**Files:** `static/css/themes/<id>.css`, 필요하면 `tests/`):

- [ ] 시안 `retro-themes-mockups/<id>.html`과 spec §1 표의 "반드시 살릴 특징"을 읽는다.
- [ ] 테마 변수 설정: `--font-sans`(본문)·`--font-display`·`--font-mono`·`--border-w`·`--radius*`·`--shadow`·`--shadow-lift`·
  `--shadow-hard`·`--label-case`·`--label-spacing`.
- [ ] 대화 화면(`#session`)을 시안처럼: 헤더(로고 글자), 시나리오 카드/목표, 말풍선 `.msg.bot`/`.msg.user`,
  교정(`.chip-row`, `.chip-block.corr`/`.sug`, `.fix-row` 등 실제 클래스 확인), 마이크 `.mic`와 `#mic-hint`,
  입력줄(`#controls`), 버튼. 시안의 표식은 가상 요소로(예: terminal의 `host>`·`- `·`+ `, pixel의 "TIP!",
  riso의 "FIXED!").
- [ ] 다른 화면이 깨지지 않게: 홈 카드·타일, 고르기(`#pick`), 쉐도잉, 1분 말하기, 레벨 테스트, 리포트, 마이페이지 탭·차트,
  설정 대화상자·토스트 — 테두리·모서리·글꼴·대비만 맞춘다(새 장식 불필요).
- [ ] 애니메이션은 `prefers-reduced-motion: reduce`에서 끔. 장식 요소 `pointer-events: none`.
- [ ] 규칙 전부 `[data-theme="<id>"]` 아래(누수 테스트 통과). 스위트 통과. 커밋.
- [ ] 보고서에 바꾼 선택자 목록과 "시안 특징 → 구현 위치" 대응표.

**체크포인트(컨트롤러):** Task 6 뒤 브라우저로 hardware·terminal·pixel의 홈·대화·리포트·설정을 캡처해 시안과 비교,
어긋남은 해당 테마 작업의 수정 라운드로 돌린다.
