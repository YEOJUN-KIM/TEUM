# 아키텍처

## 구성

| 파일 | 역할 |
|---|---|
| `server.py` | FastAPI 앱(`/api/*`), 정적 UI, 공식 MCP SDK(FastMCP) 도구·리소스. `/mcp` 마운트(Streamable HTTP는 `/mcp/mcp`). `--stdio`로 stdio 모드. |
| `store.py` | SQLite 저장소 `Store`: 카드(FSRS 상태), 시도(attempts), 문제 선택, 채점, 통계. |
| `content.py` | 고정 개념 5개(transaction, http, index, react-state, data-leakage)와 개념별 이론 설명 `THEORY`(요약·목적·사용법·예시·주의점). |
| `dictionary.py` | 검색 사전(ST-06). `content`의 개념·이론을 재사용하는 순수 함수: 분야 필터, 한/영/약어 검색(정확>접두>부분 일치), 최근 10개 기본, 20개 페이지, 지연 상세. DB·네트워크 미사용. |
| `backup.py` | 백업(ST-08): 스냅샷, ZIP/JSON/CSV/MD 내보내기, 엄격한 검증·파싱, 순수 함수 병합 계획 `plan_merge`, 트랜잭션 적용(`apply`), 자동 백업. |
| `testguard.py` | 테스트 격리: `STUDY_DB`를 임시 DB로 지정하고 실제 DB 해시 불변을 검증. 테스트 모듈이 가장 먼저 import. |
| `static/` | 순수 HTML/CSS/JS UI(빌드 도구 없음). |
| `verify.py` | 통합 테스트 6개(unittest). |
| `verify_theory.py` | 이론 우선 흐름·import 부작용 테스트 8개(임시 DB 전용). |
| `verify_dictionary.py` | 사전 테스트 9개(DB 미사용). |
| `verify_extra.py` | 추가 학습 테스트 9개(임시 DB 전용). |
| `verify_backup.py` | 백업 테스트 16개(임시 DB, 악성 아카이브·롤백·HTTP 포함). |
| `scripts/start.ps1` | 원클릭 런처(루트 `start.cmd`가 호출): 폴더+포트 뮤텍스, 포트 소유자 검증(이 폴더의 `app\server.py` 명령줄만 인정), `/api/health` 준비 확인 후 브라우저 열기, 중복 시작 방지, Q/Ctrl+C 정상 종료. 메시지는 `scripts/start.messages.ko.txt`. |
| `scripts/finalize-layout.ps1` | 구 루트 복사본을 SHA-256 검증 후 `data/backups/legacy-root-layout-*`로 이동(삭제 없음, `moved-manifest.json` 기록). |

> 2026-12-06 폴더 재구성: 위 표의 `*.py` 중 서버·저장소·콘텐츠 모듈은 `app/`, `verify*.py`·`e2e_*`·픽스처는 `tests/`, `dbtool`·`catalogtool`·`bench_siwc`와 시드 빌드 스크립트는 `tools/`, PowerShell은 `scripts/`에 있습니다(README "폴더 구조").

## 저장소

- 기본 경로 `data/study.sqlite3`, 환경 변수 `STUDY_DB`로 변경 가능하되 **프로젝트 폴더 안**이어야 합니다.
- 테이블 `cards(id, fsrs, level, reviews, first_seen, last_review)`, `attempts(id, concept_id, kind, question, answer, status, level, feedback, source, created, completed, card_version, fsrs_log)`.
- 개념당 열린 시도(`open`/`pending`)는 하나만 허용하는 부분 유니크 인덱스. WAL 모드. 쓰기는 `BEGIN IMMEDIATE`로 직렬화.
- `card_version`으로 오래된 평가가 변경된 카드에 적용되는 것을 막습니다.

- `theory_views(id, concept_id, attempt_id, started)`: "퀴즈 시작" 기록. `CREATE TABLE IF NOT EXISTS`로 추가되어 기존 DB는 데이터 손실 없이 열립니다(별도 마이그레이션 불필요).
- 이론 흐름 API: `POST /api/lesson`(이론 단계 또는 진행 중 문제 이어하기), `POST /api/quiz`(명시적 퀴즈 시작), `GET /api/theory/{id}`. 기존 `/api/next` 등은 변경 없음. MCP 도구는 그대로 6개.

- 사전 API: `GET /api/dictionary?category=&q=&page=`(목록, 요약만), `GET /api/dictionary/{id}`(상세). 개념 메타(영문명·약어·별칭)는 `content.DICTIONARY_META`.
- `server.py`의 `store`는 지연 생성입니다. import만으로는 DB를 열지 않으며 첫 API/MCP 사용 시 열립니다.

- ST-07: `attempts.origin`(`base`/`extra`), `attempts.extra_session`, `extra_sessions(id, day, mode, quota, created)`, `settings(key, value JSON)`. `PRAGMA user_version=2`. 구 DB는 열 때 `backups/pre-migrate-*.sqlite3` 사본을 만든 뒤 `ALTER TABLE`. API: `GET /api/extra`, `POST /api/extra/start`(quota 1|5|10, mode review|applied|new), `POST /api/extra/next`.
- ST-08: 백업 API `GET /api/backup`(목록), `GET /api/backup/export?format=`, `POST /api/backup/preview`(본문은 원본 바이트, `application/octet-stream`은 이 경로에만 허용, 20MB 초과 413), `POST /api/backup/apply`(`preview_id`, `mode`, `policy`, `confirm`). 미리보기 결과는 서버 메모리에 최대 4개·15분 보관. 적용은 `BEGIN IMMEDIATE` 아래에서 현재 DB로 계획을 다시 세우고, 자동 백업 → 변경 → 검증(행 일치·`integrity_check`) → `COMMIT`, 예외 시 `ROLLBACK`.
- 백업 형식 v1: `manifest.json`{format, format_version, schema_version, created, counts, data_sha256(정규화 JSON)} + `data.json`{cards, attempts, theory_views, extra_sessions, settings}. 안정 ID: 카드=개념 id, 나머지=UUID.

## 시도 상태

`open` → (객관식) 즉시 `graded` / (주관식) `pending` → 평가 반영 후 `graded`.

## 보안 경계

- loopback(127.0.0.1)만 바인딩, TrustedHost 검사, 쓰기 요청의 외부 Origin·cross-site 거부, JSON만 허용, CSP 헤더.
- 백업 가져오기: 업로드를 디스크에 풀지 않고(ZIP 이름 화이트리스트, 크기·항목 수 상한) 메모리에서 엄격 검증한 뒤 매개변수화 SQL로만 적용합니다. 파일 쓰기는 앱이 이름을 만드는 `backups/` 자동 백업뿐입니다.
- 인증·TLS·사용자 구분 없음(로컬 단일 사용자 전제).
- 답안·평가 텍스트는 신뢰할 수 없는 데이터로 취급하며 MCP 안내문에 지시를 따르지 않도록 명시합니다.

## 의존성

fastapi, uvicorn, fsrs, mcp, httpx (`requirements.txt`, 전체는 `requirements.lock.txt`).

## 설정

앱이 읽는 설정은 선택적 `STUDY_DB` 하나뿐입니다. `.env`는 읽지 않으므로 `.env.example`을 만들지 않았습니다.

## ST-11 (학습 묶음·튜터·사용량)

- `curriculum.py`: 추가 개념 15개 + 쉬운 설명(`content.py`가 끝에서 병합). `tutor.py`: 로컬 설명·정제·제한된 컨텍스트·서버 보관 스레드/답변. `siwc.py`: `complete()`, `last_call`(지연·보고된 토큰·오류 코드), 요청당 HTTP 1회.
- 테이블(스키마 3, 가산적): `batches`, `batch_items`(이론 상태 NULL/understood/review_easy/not_understood, 퀴즈 attempt 연결), `tutor_notes`, `usage_log`.
- API: `POST /api/study`, `/api/batch/theory`, `/api/batch/quiz`, `/api/tutor/{local,ask,save,notes/delete}`, `GET /api/tutor/notes/{id}`, `GET /api/usage`. 기존 `/api/lesson` 등은 자유 연습용으로 유지.
- 테스트용 `e2e_server.py`는 임시 DB와 모의 OpenAI 전송만 사용.

## Phase 1 dynamic curriculum (schema 4)

The current catalog is persisted in SQLite and seeded idempotently from `data/catalog.seed.json`.
`content.py` now provides compatibility views of that JSON; `curriculum.py` is retained as historical source.
See [CONTENT_CATALOG.md](CONTENT_CATALOG.md) for stable IDs, verified additive migration, deterministic
prerequisite/readiness selection, immutable question revisions and the generation/export extension contracts.
Actual verification and deferred work are recorded in [PHASE1_VERIFICATION.md](PHASE1_VERIFICATION.md).
