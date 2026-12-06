# Changelog

## 2026-12-06 · One-click launcher + layout finalization

- `start.cmd` is now a one-click launcher (starts server, waits for `/api/health`, opens the browser once; reuses an already-running instance; refuses foreign port owners without killing; Q/Ctrl+C graceful stop). New `tests/verify_launcher.py`.
- `finalize-layout.ps1` verifies every legacy file against the recorded baseline SHA-256 before moving and verifies the moved copy; ledger `moved-manifest.json`. Legacy root copies retired; `mcp-config.json` regenerated for `app\server.py`.

## 2026-12-06 · Repository layout reorganization (no feature change)

- Root reduced to launchers (`setup.cmd`/`start.cmd`/`update.cmd`), README, VERSION and requirements. Code moved to `app/` (with `app/static` and `app/seeds`), tests/fixtures/e2e to `tests/`, maintenance CLIs to `tools/`, internal PowerShell to `scripts/`.
- `update.ps1` release manifest (`Get-ReleaseFiles`), required-file check, `dbtool` path, MCP config generation (`app\server.py`), docs and test discovery (`unittest discover -s tests`) updated. Behaviour, schema and data location are unchanged.
- Existing MCP stdio client configs that point at `<project>\server.py` must be regenerated (`scripts\make-mcp-config.ps1 -Force`) once the legacy root copy is retired.

## 2026-12-04 · Learner UI simplification

- Removed the Curriculum nav item, the usage/token/model panels and developer-facing copy (LOCAL POC pill, MCP/JSON/FSRS wording) from learner screens; menus are now 01–07.
- GPT tab shows only connected/disconnected with connect, reconnect (when the plan scope is missing) and disconnect; the consent and send-to-OpenAI disclosure stays at the grade button. Backend `/api/usage`, `/api/siwc/*` and `/api/curriculum/*` unchanged.
- Backup UI is a single full-ZIP export plus ZIP import with preview, merge/restore, conflict policy, overwrite warning, explicit confirmation and automatic pre-restore backup. JSON/CSV/MD and scoped exports remain available through the API/admin tools.

## 2026-12-04 · Phase B remediation and edition 2 deployment

- Fixed stale pending-queue and old-archive fixtures; isolated route tests from the single-use MCP lifespan while retaining the separate MCP integration checks.
- Prepared 109 distinct spoken interview answers and seven semantic heading fixes; clarified serial-equivalent isolation wording. Original definitions, theory, questions and learner history are preserved.
- Hardened the explicit deployment helper for edition 1 → 2 preservation checks and edition-matched dry-run receipts. Backup/dry-run verification is separate from live deployment.
- Clarified batch dates, prior-batch problems and exact-due review visibility without changing queue selection or adding settings. Refreshed the guide, roadmap, portability and backup caveats. Exact validation and live deployment status: `data/phase-b-20261204/`.
- Deployed edition 2 after a fresh verified backup and dry run, with normal shutdown/restart of the identified service. All 109 live payload pairs match edition 2 and every protected learner/history row remains exact. Final isolated suite: 235 passed, zero failures/errors, one optional network-install skip; 14 ordering repeats passed.

## 2026-12-03 · Phase 4 foundations and individual pending-seed review

- Added nine pending OS, generative-AI and physical-AI foundations in additive v3: 109 concepts / 327 questions; frozen legacy/v2 payloads retained.
- Added individual pending-concept review UI/API/CLI with exact preview checks, prerequisite checks, separate source/question evidence, immutable question revisions, atomic cards/content/audit writes and no blanket repository-seed approval.
- Recorded actual public source retrieval and limited factual-review scope per concept; all 89 additions remain pending, with zero actual learner DB changes or activations. See `docs/PHASE4_REMEDIATION.md` for evidence and unresolved review findings.

## 2026-12-03 · Phase 4 초기 커리큘럼 100개 seed (v2)

- `seeds/catalog.v2.json`(developer-core-100): 기존 20개를 그대로 보존하고 80개 신규 개념·240문항(객관식/서술/적용)을 추가했습니다. 모든 신규 항목은 `pending`이며 출처는 미확인(`pending`)입니다.
- 기본 seed가 v2로 바뀌어 새 설치는 100개를 불러오고, 기존 DB는 추가 방식으로만 갱신됩니다. 검토 전 개념은 학습·사전·선택에서 제외됩니다(`/api/curriculum`에는 표시).
- 상세 개수·검토 상태·한계(기존 pending 개념의 승인 경로 없음)는 `docs/PHASE4_SEED_V2.md`를 참고하세요.

## 2026-12-03 · Today / 문제 풀기 UX 수정

- Today를 이론 전용으로 분리하고 기존 퀴즈·복습 자동 노출을 차단했습니다.
- 별도 문제 풀기 메뉴, 일일 이론 진행·남은 개념 분리, 미학습 추가 연습 차단을 추가했습니다.
- 사전은 간단한 목록과 접근 가능한 모달로 바꾸고 Today의 이론·튜터·저장 노트를 재사용합니다.
- 임시 DB와 실제 Orca 브라우저 회귀 검증은 `docs/UX_CORRECTION.md`를 참고하세요.

## ST-11 학습 UX 개편 + AI 튜터 (2026-12-03) — 실제 추론 0회(모든 모델 호출은 MOCK 테스트)
- 추가: 하루 신규 묶음(미학습 개념 최대 5개, 한도 설정 반영·하루 1묶음). 이론만 한 개씩 → "이해했어요"는 FSRS 평가 없이 진행, "아직 모르겠어요"는 쉬운 설명 공개 → 5개 후 명시적 "퀴즈 시작" → 퀴즈 한 문제씩. 새 테이블 `batches`/`batch_items`로 어느 단계에서든 재시작 후 이어하기. 복습은 이론 없이 문제부터. 추가 학습과 호환(진행 중 묶음 개념은 제외).
- 변경: "지식 노트"와 "사전"을 읽기 전용 검색 가능한 "지식 사전" 한 화면으로 통합(퀴즈 없음). 내비 6→5개.
- 추가: 맥락형 SIWC 튜터(`tutor.py`): 자유 질문+후속(최대 8턴), 클릭+동의 시에만 1회 전송, 컨텍스트는 해당 개념 노트+최근 3턴+질문, 재시도·유료 폴백 없음, 출력 정제(HTML·비밀 패턴 제거, 2000자). 기본 설명(쉬운 설명·예시·주의·목적·사용법)은 로컬 무료. 유용한 답변은 `tutor_notes`에 개념별로 명시 저장(서버가 보관한 실제 답변만 저장 가능).
- 추가: `usage_log` 로컬 사용량(기능별 호출·성공/오류·토큰·지연). 토큰 미보고는 '확인 불가'(추정 안 함), 플랜 한도 공유 안내, 자동 제한·삭제 없음. `GET /api/usage`, UI "04"에 표시. `app_ai_calls`는 이제 실제 카운트.
- 추가: 커리큘럼 15개(정규화, N+1, REST, CORS, 이벤트 루프, 과적합, 교차 검증, SQL 인젝션, 비밀번호 해싱, DNS, TCP/UDP, Big-O, 해시 테이블, Git 브랜치, 경쟁 상태) → 총 20개, 안정 ID, 모든 개념에 쉬운 설명. 기존 5개 ID·문장·카드 불변(`INSERT OR IGNORE`).
- 마이그레이션: 스키마 2→3은 새 테이블만 추가(가산적). 열 때 `backups/pre-migrate-*.sqlite3` 백업을 먼저 1회 생성. 백업 포맷은 schema 3에서 `tutor_notes` 포함, schema 1·2 백업도 가져옴. 묶음/사용량 로그는 백업에 포함하지 않음.
- 테스트: `verify_batch`(19), `verify_tutor`(19), 기존 스위트 갱신(개념 20개 반영), 브라우저 e2e `e2e_server.py`+`e2e_batch.playwright.js`. 서버 재시작 필요.

## ST-10b SIWC 채점 개선 (2026-12-03) — 추론 0회
- 수정: 모델에게 `attempt_id` 반환을 요구하던 방식 제거(불일치로 정상 평가가 소실). 모델은 `{level, feedback}`만 반환하고 서버가 원래 pending 시도에 결합. 불일치·알 수 없는 필드는 저장하지 않음.
- 개선: 4단계 부분 점수 루브릭, 질문 범위 밖 항목 무감점, 주입 저항. 엄격 JSON 스키마(`text.format`)는 문서에 지원 명시가 없어 기본 꺼짐.
- 추가: `grading.py`, `bench_siwc.py`, `benchmarks/siwc_grading_cases.json`(30건 고정 세트), 테스트 7개. 서버 재시작 필요(실행 중 서버는 이전 코드).

## ST-10 SIWC (2026-12-03) — ChatGPT 플랜 평가 제공자 (로그인 대기)

- 추가: `siwc.py`(교체 가능한 평가 제공자, 공식 SIWC 로컬 흐름), `/api/siwc/*`, "04 GPT 평가 연결"의 연결·상태·해제·모델 선택·명시적 평가 버튼, `verify_siwc.py`, `docs/SIWC.md`. 기존 수동 평가·MCP는 유지.
- 변경: 평가 출처 `siwc_chatgpt_plan` 허용(`store.py`, `backup.py`).
- 안전: PKCE/state/nonce, ID 토큰 검증, 루프백 전용·독점 포트, Windows 자격 증명 관리자 저장, 자동 재시도·유료 폴백 없음, 클릭당 최대 1회 요청.
- 상태: 실제 로그인·추론은 수행하지 않음(사용자 로그인 필요). 테스트는 MOCK. `dynamic_agent_client` 승인 필요 여부는 문서에 명시되지 않아 실제 로그인에서 확인.

## ST-09 / ST-10 (2026-12-02) — 이식성·설치·업데이트 스크립트, Instant 연결 조사

- 추가(ST-09): `setup.ps1`, `start.ps1`(재작성: 포트 지정·점유 검사·.venv 소유 검사), `update.ps1`, `make-mcp-config.ps1`, `_common.ps1`, `setup/start/update.cmd`, `dbtool.py`(백업·마이그레이션·무결성), `VERSION`(0.9.0), `verify_portability.py`.
- 변경: `server.py`에 `STUDY_PORT`/`--port`(기본 8765, loopback 고정). `requirements.lock.txt`의 `pywin32`에 `sys_platform == "win32"` 마커. `mcp-config.example.json`의 절대 경로를 `<PROJECT_DIR>` 자리표시자로 바꾸고 생성 스크립트로 대체. `.gitignore`에 `.install-manifest.json` 추가.
- 안전: 관리자 권한·전역 변경·Git·원격 업로드 없음. 업데이트는 서버 실행 중/다운그레이드/동일 버전/로컬 수정 파일 덮어쓰기/zip 경로 이탈/잘못된 릴리스를 거부하고, DB 백업 검증 후에만 변경하며 실패 시 코드를 되돌림.
- 검증: 공백·한글 경로의 임시 폴더에서 새 설치·시작·MCP stdio 왕복, v1 스키마 합성 DB의 업데이트(백업→v2 마이그레이션, 행 보존), 롤백, `-Force`, zip 업데이트. 실제 DB 해시 전후 동일. 세부는 RESULTS.md.
- ST-10: docs/INSTANT_FEASIBILITY.md, `verify_instant.py`(합성 DB, MCP 왕복·폴백·지연). **판정 BLOCKED** — 실제 Instant 채점은 수행·측정하지 않음.
- 한계: 새 버전에서 삭제된 파일은 남음. 이미 설치된 폴더는 `setup.ps1`로 기준을 한 번 기록해야 `update.ps1` 사용 가능. Windows PowerShell 5.1에서만 검증(PowerShell 7 미검증). 오프라인 첫 설치 불가.

## 미출시 / ST-08 (2026-12-02) — 이식 가능한 전체 백업·복원·병합

- 추가: UI "06 백업", `backup.py`, `GET /api/backup`·`/api/backup/export?format=zip|json|csv|md`, `POST /api/backup/preview`(업로드 → 미리보기만, DB 불변), `POST /api/backup/apply`(merge|restore).
- 형식: ZIP(`manifest.json` + `data.json` + 읽기용 `attempts.csv`·`summary.md`) 또는 단일 JSON. manifest에 `format_version`(1)·`schema_version`(2)·개수·SHA-256. 스키마 1(ST-07 이전) 백업도 가져오며, 더 새로운 스키마는 거부합니다.
- 안전: 업로드는 메모리에서만 읽고 디스크에 풀지 않습니다. ZIP 항목 이름 정확 일치 화이트리스트(경로 이동·절대경로·중복·NUL 이름 거부), 항목 수·업로드 20MB·해제 크기 50MB 상한(zip bomb), 암호화 ZIP 거부, 중복 JSON 키/NaN 거부, 엄격한 스키마 검증(알 수 없는 필드·개념·값 범위·FSRS 해석·열린 문제 유일성), 체크섬 검증, 매개변수화 SQL만 사용. 앱이 쓰는 파일은 자동 백업(`data/backups/`, 앱이 만든 이름)뿐입니다.
- 병합: 안정 ID(개념 id, UUID)로 중복 제거. 카드는 복습 횟수가 많은 쪽이 이기고(FSRS 상태를 섞지 않음), 시도는 진행 단계(open<pending<graded)가 앞선 쪽이 이깁니다. 같은 단계에서 내용이 다르거나 열린 문제가 겹치면 **충돌**로 목록에 표시하고 정책(`keep_local` 기본 / `prefer_backup`)대로 처리합니다. 같은 백업을 다시 병합해도 변화 없음.
- 복원: 현재 기록 전체를 백업으로 교체(확인 필수). 병합·복원 모두 적용 직전 자동 백업(`pre-merge-…`/`pre-restore-….zip`)을 만들고, 단일 SQLite 트랜잭션에서 실패하면 전부 롤백합니다.
- 내보내기: CSV(수식 주입 방지로 `=+-@` 시작 셀에 `'` 접두, Excel용 BOM)와 Markdown(이스케이프)은 읽기 전용이며 가져올 수 없습니다.
- 설정: `settings` 테이블(현재 키 `daily_new_limit`=5 하나)을 백업·복원·병합에 포함합니다.
- 검증: `verify_backup` 16개 포함 전체 48개 통과, 실제 DB 해시·mtime 전후 동일, 브라우저(Playwright)에서 악성 ZIP 거부·미리보기·복원 확인.
- 한계: 아래 "알려진 한계"(README) 참조. ST-09/ST-10은 구현하지 않음.

## 미출시 / ST-07 (2026-12-02) — 선택 추가 학습

- 추가: 기본 하루 신규 5개와 별개인 **추가 학습** 세션 1/5/10개. 유형: 복습(`review`), 응용 학습(`applied`, 응용 문제만), 새 개념(`new`, 기본 신규 한도를 채운 뒤 남은 새 개념이 있을 때만 — 현재 개념이 5개뿐이라 보통 0). `GET /api/extra`, `POST /api/extra/start`·`/api/extra/next`, UI의 "추가 학습 (선택)" 패널(오늘 학습 완료 화면).
- 통계 분리: `attempts.origin`(`base`/`extra`)·`extra_session`, `/api/stats`에 `base`·`extra`(누적·오늘 시작·오늘 완료) 추가. 기존 키는 유지. 추가 학습은 기본 신규 한도·"오늘 완료"에 영향을 주지 않습니다.
- 중복 방지: 같은 날 이미 낸 (개념, 유형) 문제는 기본·추가 구분 없이 다시 내지 않으며(개념 5 × 유형 3 = 하루 최대 15문제), 미완료 추가 문제는 새로 만들지 않고 이어집니다. 같은 개념에 진행 중 문제가 있으면 건너뜁니다.
- FSRS 유지: 채점은 기존 `_grade`를 그대로 사용(복습 횟수·기한 갱신, `card_version` 검사).
- 스키마: `attempts`에 열 2개, `extra_sessions`·`settings` 테이블 추가, `PRAGMA user_version=2`. 기존 DB는 열기 전에 SQLite backup API로 `backups/pre-migrate-*.sqlite3`를 만든 뒤 마이그레이션합니다.
- 검증: `verify_extra` 9개 통과.

## 미출시 / ST-06 (2026-12-02) — 검색 사전 + ST-05 보완

- 추가: 검색 가능한 사전. 분야 탭(최근/전체/분야별), 기본은 최근 10개, 탭·검색 결과는 20개씩 페이지. 한글·영문·약어(예: 트랜잭션, idempotency, ACID) 검색. 목록은 요약만, 자세한 설명은 "자세히 보기" 때 지연 로드. `dictionary.py`, `GET /api/dictionary`, `GET /api/dictionary/{id}`, UI "05 사전". 이론 설명(`THEORY`)을 그대로 재사용하며 DB·AI 호출 없음.
- 수정(ST-05 보완): `server.py`가 import 시점에 실제 DB를 여는 문제 제거(첫 사용 시 지연 생성). 테스트 격리 `testguard.py` 추가(STUDY_DB 안전망 + 실제 DB 해시 불변 검증).
- 검증: verify 6, verify_theory 8, verify_dictionary 9(총 23) 통과. 실제 DB 해시 전후 동일.


## 미출시 / ST-05 (2026-12-02) — 이론 우선 학습

- 추가: 개념별 한국어 이론 설명(`content.THEORY`), `theory_views` 테이블(기존 DB 호환), `/api/lesson`·`/api/quiz`·`/api/theory/{id}`, UI의 이론 단계·"퀴즈 시작"·"다음 개념으로", `verify_theory.py`(7개 테스트).
- 변경: `store.py`의 후보 선택을 `_candidate`로 분리(동작 동일). 오늘 학습 화면이 이론부터 시작.
- 유지: 객관식/주관식/응용, 수동 평가, FSRS, 일일 5개 제한, MCP 도구 6개, AI 호출 0.
- 검증: `verify` 6개, `verify_theory` 7개 통과. 실제 DB는 테스트에서 사용하지 않음.

## ST-04 (2026-12-02) — 문서·저장소 준비만

- 추가: README 재작성, `docs/USER_GUIDE.md`, `ARCHITECTURE.md`, `DATA_MIGRATION.md`, `ROADMAP.md`, 본 CHANGELOG.
- 변경: `.gitignore`에 실제 DB/WAL/SHM/백업, 비밀 파일, venv·캐시 패턴 보강.
- 코드 변경 없음. Git 저장소는 만들지 않음.

## 현재 구현·검증된 기능 (이 폴더로 이전된 POC)

검증: `python -m unittest verify -v` 6개 통과(ST-04 재실행), 이전 기록은 MIGRATION.md.

- FastAPI 로컬 서버(127.0.0.1:8765)와 순수 JS UI.
- SQLite 저장, 서버 재시작 후 기록·진행 중 문제 복구.
- 5개 개념, 객관식 즉시 채점, 주관식/응용 수동 평가 가져오기.
- py-fsrs 기반 복습 일정, 일일 신규 5개 제한.
- 공식 MCP SDK 도구 6개와 평가 가이드 리소스(stdio·Streamable HTTP).
- 로컬 전용 보안 검사(Host/Origin, JSON만 허용 등).
- 평가 출처를 `*_unverified`로 표기.

## 계획 (미구현)

백업 암호화·서명, 주기 자동 백업, 이식성(절대 경로 설정) — [docs/ROADMAP.md](docs/ROADMAP.md). (검색 사전·추가 학습·백업/가져오기/병합은 ST-06~08에서 구현됨)
GPT Instant 자동 채점은 **미검증**이며 구현되지 않음.

## ST-10c
- SIWC: 기본 모델 `gpt-6-luna`(선택이 없을 때만 런타임 폴백, 미저장). 모델 선택 유지.
- 엄격 json_schema는 검증된 `gpt-6-luna`·`gpt-6.2-sol`에만 자동 적용, 미검증 모델은 엄격 파서만. 재시도/유료 폴백 없음.
- 벤치마크 결과 문서화(docs/SIWC.md), 픽스처 라벨 유지.
