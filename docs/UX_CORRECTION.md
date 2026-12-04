# Today 이론 전용 / 문제 풀기 분리

2026-12-03

## 동작

- 메뉴 순서: 오늘의 학습 → 문제 풀기 → 지식 사전 → 학습 기록 → GPT 평가 연결 → 백업.
- Today는 가운데 이론 카드 하나만 표시합니다. 한국어·영어 제목, 분야, 개념·목적, 핵심 용어를 짧게 표시하고 사용법·예시는 접어서 제공합니다.
- `아직 모르겠어`는 쉬운 설명을 보여 주고 같은 카드에 머뭅니다. `이해했어 · 다음 이론`은 이론 진행만 저장합니다. FSRS와 문제 기록은 바꾸지 않습니다.
- 5개 이론 완료 후에도 Today는 완료 안내를 유지합니다. `문제 풀기로 이동`은 별도 메뉴의 선택 화면을 엽니다. Today는 기존 open/pending 문제, 복습, 진행 중 퀴즈를 자동으로 표시하지 않습니다.
- 문제 풀기에서 오늘 배운 이론 / 예정된 복습 / 추가 연습을 직접 고릅니다. 오늘 배운 문제는 이론 전체 완료 후 시작하고, 기존 batch와 attempt를 그대로 재개합니다. 재접속 기본 화면은 항상 Today입니다.
- 미학습 seed 카드는 예정된 복습으로 만들지 않습니다. 추가 연습은 이미 배웠거나 정당한 과거 평가가 있는 개념에 한정하며 기존 `new` 모드로 미학습 문제를 새로 만들지 않습니다. 기존 기록·FSRS·세션 행은 삭제하지 않습니다.
- 상단은 오늘 이론 `0/5`~`5/5`와 남은 새 개념 수를 따로 표시합니다. 오늘 푼 문제는 생성일 대신 실제 평가 완료일(KST)로 셉니다.
- 사전 목록은 제목·한 줄 요약·자세히 보기만 표시합니다. 상세는 네이티브 `dialog.showModal()`을 사용하고 Today와 같은 `theoryCard`를 렌더링합니다. Escape/닫기, 초점 복원, 모달 안 스크롤, 모바일 크기 제한을 지원합니다.
- 두 카드에서 같은 개념별 튜터와 저장 노트를 씁니다. 자유 질문·후속 질문·답변 저장은 명시적 사용자 조작 후 실행합니다. 사전 열람·튜터 사용은 일일 이론 진행이나 문제 기록을 바꾸지 않습니다.

## 구현 경계

`static/index.html` → `static/learn.js` → `static/app.js`의 실제 로딩 경로를 확인했습니다. `/api/study`와 `Store.study_state()`는 이론 전용이며, 명시적 문제 재개는 `/api/problems` / `Store.problem_state(mode)`로 분리했습니다. `batch/theory`는 이론 상태를, `batch/quiz`는 문제 상태를 반환합니다. 기존 `/api/next`, `/api/lesson`, `/api/quiz`는 호환성을 위해 보존하며 기본 UI에서는 사용하지 않습니다. `renderQuestion()`도 현재 메뉴가 문제 풀기인지 확인합니다.

스키마 변경은 없습니다. 기존 DB/auth 파일을 수정하거나 live 서버를 재시작하지 않았습니다. 테스트 서버만 별도 포트 8793/8794에서 임시 DB와 메모리 인증·MockTransport로 실행했습니다. `/__mock/reset/*`는 `e2e_server.py`에만 존재하며 실제 `server.py`에는 없습니다.

## 검증과 재현

```powershell
.venv/Scripts/python.exe verify_ux_offline.py
node --check static/app.js
node --check static/learn.js
```

오프라인 runner는 외부 소켓을 차단하고 실제 DB 파일의 SHA-256/mtime이 변하지 않았는지 확인합니다. tutor의 OpenAI URL 로그는 `httpx.MockTransport`가 반환한 가짜 응답입니다. 실제 추론이나 실제 인증 정보를 사용하지 않습니다. Credential Manager·설치·Instant 확장 테스트는 이번 UX 변경 검증 대상에서 제외했습니다.

최종 오프라인 회귀: **91개 통과**, 62.6초. 로그: `ux-final-regression.log`. 실제 DB fingerprint 불변 및 외부 소켓 차단 확인. 브라우저에서 fresh/legacy 각각 다섯 단계(initial/theory/quiz_start/quiz_resume/dictionary)가 통과했습니다.

전체 증거 인덱스: `ux-verification.json`. 데스크톱 Today 캡처: `ux-today-desktop.png` (due 0 / 남은 새 개념 19 / 오늘 이론 0/5 / HTTP 멱등성 이론 카드). 시험용 mock 서버는 검증 후 종료했습니다. 실제 서버는 재시작하지 않았으므로 실제 서버에 새 Python API를 반영하려면 별도 승인된 재시작이 필요합니다.

`verify_ux.py`는 새 DB와 구형 카드 5개·attempt 4개를 가진 합성 v1 DB를 검사합니다. 기존 1개 개념의 평가 3개와 HTTP open 문제 1개를 만들어 migration 후 seeded20 / due0 / new19 / no batch를 재현합니다. 이론 진행 중 카드·attempt 원본 행을 비교하고 legacy pending, 문제 전체 완료, 재개, 신규 문제 차단도 검사합니다. `verify_batch.py`, `verify_extra.py`는 새 메뉴 분리와 미학습 추가 연습 금지 정책에 맞게 갱신했습니다.

실제 Orca 브라우저 DOM 회귀는 `e2e_ux.browser.js`로 수행했습니다. `e2e_server.py 8794`로 임시 mock 서버를 시작한 뒤 별도 Orca 탭에서 파일의 함수 정의와 `runUx('initial')`을 eval합니다. 새로고침 후 `theory`, 새로고침 후 `quiz_start`, 새로고침 후 `quiz_resume`, 새로고침 후 `dictionary`를 각각 실행합니다. `/__mock/reset/fresh` 또는 `/__mock/reset/legacy` POST는 별도의 새 임시 DB만 만들며 원본 DB는 열지 않습니다.

`ux-browser-fresh-*.json`, `ux-browser-legacy-*.json`에 실제 DOM 검증 결과가 있습니다. 이론/쉬운 설명 재접속, 5번째 이론 후 완료 화면, 두 번째 문제에서 전체 페이지 새로고침 후 동일 attempt 재개, 한 번에 하나의 문제, 사전 모달, AI 모의 후속 질문·저장, 일일 진행 불변을 검사합니다. `ux-browser-escape.json`과 `ux-browser-mobile.json`은 실제 Escape 입력과 390×844 모바일 모달의 화면 경계·초점·내부 스크롤 검사입니다. `ux-mobile-modal.png`는 실제 브라우저 캡처입니다.

`e2e_batch.playwright.js`는 현재의 Today/문제 풀기 분리, 체크박스 없는 튜터 전송, 사전 실시간 검색 흐름으로 갱신했습니다. 이번 실제 브라우저 실행 증거는 아래 Orca DOM 회귀를 참고하세요.

## 독립 검증 (2026-12-03)

별도 검증자가 임시 DB(fresh / legacy 20개+attempt 4개)로 실제 브라우저에서 Today·문제 풀기·사전 모달·모바일(390px)·Escape를 재검증했습니다. 오프라인 회귀 91개 통과, 실제 DB 해시 불변. 발견한 모바일 문제 하나(사전 목록이 390px에서 가로로 넘침: grid 암묵 열)를 `static/style.css` 끝의 `.dict-list{grid-template-columns:minmax(0,1fr)}` 등으로 수정했습니다. 브라우저 캐시가 오래된 CSS를 쓸 수 있으니 강력 새로고침이 필요할 수 있습니다. 활성화: 127.0.0.1:8765에서 `server.py` 시작(기존 실행 중이던 서버 없음), 실제 DB 해시 불변, SIWC connected.

## 튜터 전송과 사전 실시간 검색 (2026-12-03)

Today와 사전 모달의 공통 튜터에서 반복 동의 체크박스를 제거했습니다. 입력 옆 안내를 읽고 보내기 또는 Enter를 누르는 행위가 해당 1회 요청의 승인입니다. 서버의 confirm 요구는 그대로이며 명시적 전송에서만 true를 보냅니다. Shift+Enter 줄바꿈, composition 이벤트/isComposing/keyCode 229, 빈 질문, pending 중 중복 전송을 방어합니다. 자동 호출·재시도·유료 fallback은 추가하지 않았습니다.

사전은 input 이벤트 후 180ms에 로컬 검색합니다. 입력 DOM을 유지하고 새 입력 즉시 이전 요청을 취소하며 응답 버전도 검사합니다. 검색어 변경은 페이지를 1로 되돌리고 분야 필터는 보존합니다. 빈 입력은 현재 분야의 기본 목록을 복원합니다. 검색 버튼/Enter도 계속 지원하며 IME 조합 중 검색은 미룹니다.

검증: `verify_ux_offline.py` 91개 통과(60.466초), 외부 소켓 차단, 실제 DB 불변. 최초 sandbox 실행은 임시 디렉터리 접근 오류로 실패했고, 권한이 있는 실행에서 통과했습니다. `ux-send-search-tests.log` 참조. `e2e_send_search.browser.js`를 Orca 브라우저의 임시 DB/메모리 인증/MockTransport 서버 8796에서 fresh와 legacy 각각 실행하여 21개 검사를 통과했습니다. Enter 1회, 중복 방어, draft 무호출, 실패 무재시도, gi/git/clear의 실제 기존 결과, 취소와 늦은 응답 방어, 분야 유지, IME 이벤트, 모달/초점/일일 진행 불변을 확인했습니다. `ux-send-search-browser.json`, `ux-send-search-browser-legacy.json` 참조.

Orca의 실제 키 입력으로도 Shift+Enter 후 값 `native key test\n`과 mock 호출 3회를 확인하고, Enter 후 호출이 정확히 4회가 됨을 확인했습니다. IME는 합성 composition/keyboard 이벤트로 검증했으며 실제 OS의 한글/일본어 입력기 수동 검사는 하지 않았습니다. `e2e_batch.playwright.js`는 현재 메뉴와 전송/검색 흐름으로 갱신하고 구문 검사를 했으며 별도의 Playwright 실행은 하지 않았습니다. Python 코드는 변경하지 않았고 라이브 서버도 재시작하지 않았습니다. `ux-send-search-live-assets.json`의 4개 파일 모두 live 8765 응답과 byte-identical입니다. 실제 DB SHA-256은 작업 전후 `e6133123850433ecda6594bc252fd0c1e3e4ad59e0c6f977f82d0696a68d666c`입니다. 실제 인증·추론·Git·관리자 작업은 수행하지 않았습니다.
