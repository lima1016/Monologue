# 레트로 테마 7종 설계

2026-09-27

기존 테마 6개(기본·숲·바다·보라·먹·하양)는 색만 바꾼다. 여기에 **글꼴·테두리·모서리·그림자·
장식까지 바꾸는 레트로 테마 7개**를 추가 테마로 넣는다. 목표는 "Claude가 꾸며준 것 같지 않은
UI" — 흔한 AI 기본값(크림 바탕, 세리프 단어 바꿔치기, 보라 포인트, 부드러운 그림자 카드) 대신
각 테마가 분명한 은유 하나를 끝까지 밀고 간다.

## 1. 디자인 기준 (잠금)

사용자가 7개 시안을 보고 "다 좋다"고 확정했다. 시안이 곧 디자인 기준이다.
`docs/superpowers/specs/retro-themes-mockups/<id>.html` (대화 화면 한 장씩, 440×880).
구현은 시안의 **특징을 보존**한다. 안전한 쪽으로 누그러뜨리지 않는다(모서리를 둥글게, 테두리를
얇게, 색을 흐리게 하는 것 금지).

| id | 이름(설정 표시) | 모드 | 은유 | 반드시 살릴 특징 |
|---|---|---|---|---|
| `hardware` | 녹음기 | 밝게 고정 | 카세트 녹음기·계기판 | 회색 패널 #E3E2DD, 1px 검정 선으로 나눈 구획, 주황 #FF4F12는 REC·강조 전용, 도트 매트릭스 숫자, 대문자 고정폭 라벨(자간 넓게), 둥근 REC 버튼, 입력 레벨 막대 |
| `terminal` | 터미널 | 어둡게 고정 | CRT 터미널 | 검정 #070B07, 인광 초록 #9CFF8F, 주사선·가장자리 어둡게, 고정폭 전부, `host>`/`you >` 프롬프트, 교정은 `- 틀린`/`+ 고친`/`# 이유` 디프 |
| `pixel` | 픽셀 | 어둡게 고정 | 8비트 RPG | PICO-8 팔레트(#1A1C2C 바탕, #29366F, #41A6F6, #73EFF7, #FFCD75, #A7F070, #38B764, #EF7D57), 4px 계단 테두리(box-shadow 4방향), 화자 이름표 탭, 교정은 노란 "TIP!" 상자, 모서리 0 |
| `brutal` | 브루탈 | 밝게 고정 | 네오 브루탈리즘 | 노랑 #FFDD55 바탕, 3px 검정 테두리, 6px 6px 0 검정 그림자, 핑크 #FF7AB6(내 말)·라임 #B9F28C(교정), 모서리 0, 대문자 라벨 |
| `retro-os` | 옛 맥 | 밝게 고정 | 1비트 데스크톱 | 회색 체크 무늬 바탕, 흰 창+2px 검정 테두리+3px 그림자, 줄무늬 제목 막대, 내 말은 검정 반전, 교정은 "!" 아이콘 대화상자, 기본 버튼은 이중 테두리 |
| `y2k` | 에어로 | 밝게 고정 | Y2K 프루티거 에어로 | 하늘 그라데이션 바탕, 반투명 유리 패널(흰 테두리+inset 하이라이트), 광택 파랑 캡슐 버튼, 초록 구슬 마이크, 크롬 그라데이션 로고 글씨 |
| `riso` | 리소 | 밝게 고정 | 리소그래프 인쇄물 | 종이 #F4F1EB, 잉크 두 색(파랑 #0060A8, 핑크 #FF48B0), 망점(radial-gradient), 어긋난 인쇄(text-shadow 오프셋), 교정은 비스듬한 "FIXED!" 도장, 큰 포스터 제목 |

## 2. 구조

```
static/css/
  tokens.css         새 변수 + 기존 테마는 지금과 같은 값
  components.css     글꼴·테두리·그림자 일부를 새 변수로 (기존 테마 외형 불변)
  themes/<id>.css    [data-theme="<id>"] 아래에서만 동작: 색 변수 한 벌 + 장식
static/fonts/         자체 호스팅 글꼴 (+ LICENSE 파일)
```

- **테마 파일 = 색 변수 한 벌 + 장식.** 레트로 테마는 모드가 고정이라 다크 변형이 없다.
  테마 파일은 `tokens.css` 뒤에 로드되고 선택자 `:root[data-theme="<id>"]`가 기존 다크 블록과
  명시도가 같으므로 순서로 이긴다. `color-scheme`도 테마 파일이 정한다.
- 테마 파일은 항상 로드한다(규칙이 해당 테마에서만 걸린다). 글꼴은 쓰일 때만 받는다(@font-face).
- **장식은 CSS로만.** 마크업·JS는 테마를 모른다. 필요한 표식(디프 `-`/`+`, 프롬프트 `host>`,
  "TIP!", "FIXED!", 체크 무늬, 주사선)은 `::before`/`::after`, 배경, 그림자로 만든다.
  예외: 테마 목록과 고정 모드 처리(설정 JS·head 스크립트), 설정의 테마 고르기 마크업.
- 한 테마의 장식이 다른 테마로 새면 안 된다: 모든 규칙은 `:root[data-theme="<id>"]` 또는
  `[data-theme="<id>"] …` 아래.

### 새 변수 (tokens.css `:root`, 기존 테마는 현재 값)

| 변수 | 기본값 | 쓰임 |
|---|---|---|
| `--font-display` | `var(--font-sans)` | 제목·큰 숫자·로고 글자 |
| `--font-mono` | 기존 고정폭 스택(없으면 `ui-monospace, "D2Coding", monospace`) | 라벨·기록·코드 느낌 |
| `--border-w` | `1px` | 카드·버튼·말풍선·입력 테두리 |
| `--shadow-hard` | `none` | 옆으로 밀린 딱딱한 그림자 |
| `--label-case` / `--label-spacing` | `none` / `normal` | 작은 라벨의 대문자·자간 |

`components.css`는 **주요 부품만** 이 변수로 바꾼다: 헤더 로고 글자, h1/h2, 카드(`.theme-card`,
`.report-card`, `.review-card`, `.question-card`, `.timed-card`, `.lt-card`, `.shadow-card`), 버튼,
말풍선 `.msg`, 교정 `.chip-block`/`.fix-row`, 입력, `.mic`. 기존 6개 테마의 계산된 스타일은
변하지 않아야 한다(테스트로 확인).

## 3. 고정 모드

- `settings.js`: `THEMES`에 7개 추가. `FIXED_MODE = { hardware:'light', terminal:'dark', pixel:'dark',
  brutal:'light', 'retro-os':'light', y2k:'light', riso:'light' }`.
- 레트로 테마를 고르면 `<html data-mode>`는 고정값으로, 사용자가 고른 밝기는 저장값 그대로 둔다
  (다른 테마로 돌아가면 원래 밝기 복원). `<html>`에 `data-theme-fixed` 속성을 단다.
- 설정의 밝기 버튼 3개는 `data-theme-fixed`일 때 `disabled`, 아래 한 줄 안내
  "이 테마는 밝기가 정해져 있어요" (자리를 늘 차지해 화면이 튀지 않게).
- index.html head 스크립트도 같은 목록·같은 고정 규칙(첫 화면 깜빡임 없음). 정규식 갱신.
- 파비콘 `paintFavicon()`은 계산된 `--accent`를 쓰므로 그대로 동작해야 한다.

## 4. 테마 고르기 화면

설정 `#screen-prefs`: 기존 `.swatches` 아래 "레트로" 묶음(`role="group" aria-label="레트로 테마"`).
각 버튼은 `.swatch.swatch-retro`(id `theme-<id>`, `data-theme-choice`) — 미니 카드: 테마 바탕색,
테마 글꼴로 "Aa 가", 이름. 미리보기 색·글꼴은 인라인 변수(`--sw-bg`, `--sw-fg`, `--sw-accent`,
`--sw-font`)로 준다. 기존 견본과 같은 `aria-pressed` 규칙.

## 5. 글꼴

모두 자체 호스팅(`static/fonts/`, woff2, 라이선스 파일 동봉 — 본체는 오프라인에서도 동작해야 한다:
fonts.css 주석 참고). 한글이 없는 영문 글꼴에는 한글 짝을 스택 뒤에 둔다.

| 테마 | display | 본문/라벨 | 한글 |
|---|---|---|---|
| hardware | Doto (도트, 영문·숫자) | IBM Plex Mono(라벨) / Pretendard(본문) | Pretendard |
| terminal | VT323 | D2Coding | D2Coding |
| pixel | Press Start 2P(영문 라벨) | Galmuri11 | Galmuri11 |
| brutal | Archivo Black | Pretendard | Black Han Sans(제목) |
| retro-os | Galmuri11(제목) | D2Coding | Galmuri11/D2Coding |
| y2k | Michroma(로고·영문 제목) | Pretendard | Pretendard |
| riso | Anton | Courier Prime(영문)·D2Coding(한글) | Black Han Sans(제목) |

라이선스: 모두 SIL OFL 1.1 (Galmuri, D2Coding, Doto, VT323, Press Start 2P, Archivo Black,
Black Han Sans, Michroma, Anton, Courier Prime, IBM Plex Mono). 한글 글꼴은 용량이 크므로
`font-display: swap`, 필요한 굵기만.

## 6. 범위: 어느 화면까지

모든 화면(홈·고르기·대화·쉐도잉·1분 말하기·레벨 테스트·리포트·마이페이지·설정)이 **깨지지 않고
읽혀야** 한다(색 대비·글꼴·테두리 적용). **장식의 중심은 대화 화면**(시안이 그린 화면):
말풍선, 교정, 마이크, 입력, 헤더, 시나리오 카드. 나머지 화면은 카드·버튼·탭·차트가 테마
변수를 따라가면 된다. 차트 색은 `--accent`/`--text`를 따르므로 대비만 확인한다.

## 7. 접근성·품질 규칙

- 본문 글자 대비 4.5:1 이상(큰 글자 3:1). `tests/test_themes_css.py`의 대비 검사를 레트로 7개에도
  적용한다(고정 모드 한 벌만).
- 장식용 가짜 요소는 `pointer-events: none`, 스크린리더에 읽히지 않게(`content`에 넣는 기호는
  의미 없는 장식만: `-`, `+`, `>` 수준).
- 사용자 규칙: **화면이 튀지 않게**(자리 고정·짧은 페이드), **로딩은 보이게** — 테마가 이를 깨면 안 된다.
- `prefers-reduced-motion`: 깜빡이는 커서 등 애니메이션 끔.
- 모바일 폭(390px)에서 가로 스크롤 없음.

## 8. 진행 순서

1. 기반(변수·고정 모드·설정 UI·글꼴 파일) → 2. hardware → 3. terminal → 4. pixel →
**체크포인트: 컨트롤러가 브라우저로 세 테마의 홈·대화·리포트·설정을 캡처해 확인** →
5. brutal → 6. retro-os → 7. y2k → 8. riso → 최종 리뷰 + 7개 캡처.

## 9. 테스트

- `tests/test_themes_css.py` 확장: 새 테마 id가 settings.js·head 스크립트·index.html 견본·테마 파일에
  모두 있음, 레트로 테마 색 대비, 기존 6개 테마 토큰 불변.
- `static/js/settings.test.js`: 고정 모드 적용/복원, 밝기 버튼 비활성화, 저장값 보존.
- 테마 파일 규칙이 모두 해당 테마 선택자 아래인지 검사하는 테스트(새는 규칙 방지).
- 기존 스위트 전부 통과(엔진 테스트 제외: `-m "not engine"`; `test_api_script_turn.py`의
  미표시 엔진 테스트는 Ollama가 없으면 실패하는 기존 문제 — 이번 범위 밖).
