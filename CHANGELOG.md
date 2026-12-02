# Changelog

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
