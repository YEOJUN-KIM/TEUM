# 틈 (Study_Poc) — 개인 개발 학습 앱

개발 개념을 짧게 반복해 익히려고 만든 **개인 학습용 프로젝트**입니다. 서비스·배포용이 아니라 로컬에서 동작을 검증하는 독립 실험이며, 추가 유료 API 없이 기본 학습이 로컬에서 동작합니다. 연결한 ChatGPT 플랜 추론은 사용자가 명시적으로 전송할 때만 수행하며 별도 유료 API 폴백은 없습니다.

## 한눈에 보기

- **3개 덱**: 개발 이론 / 개발 실무 / AI 개발. 덱별로 하루 새 이론을 운영하고 문제·복습 큐는 통합됩니다 ([docs/DECKS.md](docs/DECKS.md)).
- **FSRS 복습 일정**: py-fsrs 6.3.4 기본 가중치 ([docs/SCHEDULING.md](docs/SCHEDULING.md)).
- **웹(PC)과 Android 공통 코드**: Android 앱은 `app/`의 학습 Python 모듈(`server.py`·`siwc.py` 제외)과 웹 UI(`app/static`)를 빌드 시 복사해 재사용합니다(Chaquopy, WebView). 원본은 수정하지 않습니다.
- **기기별 독립 DB**: PC와 Android는 각자 SQLite DB를 가지며 자동 동기화가 없습니다. 기기 간 이동은 **전체 백업 ZIP을 수동으로 내보내기/가져오기**로만 합니다(Android는 병합만 허용, "전체 교체" 복원 불가).

> 이 문서는 **현재 코드에서 확인된 기능**만 "현재 기능"으로 적습니다. 계획은 [docs/ROADMAP.md](docs/ROADMAP.md)에 분리되어 있으며 구현되지 않았습니다.

## 요구 사항

- Windows 10/11 + Windows PowerShell 5.1 이상. **관리자 권한 불필요**(사용자 폴더 안에서만 동작).
- Python 3.10 이상(실제 검증: 3.14.7). 사용자별 설치(python.org, "모든 사용자용" 해제)면 충분합니다. Microsoft Store 스텁은 안 됩니다.
- 첫 설치에는 인터넷(pip)이 필요합니다. 의존성은 `requirements.lock.txt`에 전부 버전 고정(`requirements.txt`는 직접 의존성).
- 폴더는 어디에 두어도 됩니다(공백·한글 경로 검증). 코드·설정에 절대 경로가 없습니다.

## 폴더 구조

```text
setup.cmd start.cmd update.cmd   실행기(루트에서 바로 사용)
README.md VERSION requirements*.txt
app/        서버·저장소 등 애플리케이션 코드(app/server.py), 웹 UI(app/static), 콘텐츠 시드(app/seeds)
tests/      회귀 테스트(verify*.py), 브라우저/e2e 모의 서버, 픽스처, 벤치마크 데이터
tools/      유지보수 도구(dbtool, catalogtool, bench_siwc, seeds 빌드·검토 스크립트)
scripts/    내부 PowerShell(setup/start/update/make-mcp-config/_common) 및 mcp-config 예시
docs/       문서(CHANGELOG, MIGRATION, RESULTS 포함)
android/    Android 앱(Gradle, Chaquopy)과 검증 스크립트(android/tools)
data/  .venv/  mcp-config.json  .install-manifest.json   로컬 상태(Git 제외, 코드 릴리스에 포함되지 않음)
```

`app/`은 `python app\server.py`로 실행하면 `app/`가 import 경로가 되고(평면 모듈), `tests/`·`tools/`는 시작 시 `app/`를 `sys.path`에 명시적으로 추가합니다. 데이터는 항상 프로젝트 루트의 `data/`입니다.

## 설치 · 실행 · 업데이트

PowerShell(또는 `.cmd` 더블클릭; `.cmd`는 PC의 ExecutionPolicy를 바꾸지 않고 우회):

```powershell
.\setup.cmd          # .venv 생성, 고정 패키지 설치, mcp-config.json 생성, 설치 기준(.install-manifest.json) 기록
.\start.cmd          # http://127.0.0.1:8765  (-Port 8890 으로 변경 가능)
.\update.cmd -Source <새 버전 폴더 또는 .zip> -DryRun   # 먼저 미리보기, 이후 -DryRun 없이 적용
```

루트의 `setup.cmd`/`start.cmd`/`update.cmd`는 `scripts\*.ps1`을 호출하는 얇은 실행기입니다.

- `scripts\setup.ps1`은 반복 실행해도 안전하며 `data/`를 건드리지 않습니다. 복사·이동된 `.venv`는 감지해 다시 만듭니다.
- `scripts\update.ps1`은 코드 파일만 교체합니다(`data/`, `.venv`, `mcp-config.json` 제외). 서버·MCP 클라이언트가 실행 중이면, 낮은/같은 버전이면, 로컬에서 수정한 파일을 덮어쓰게 되면(`-Force` 없이) **거부**합니다. 적용 전 DB를 SQLite backup API로 `data/backups/pre-update-*.sqlite3`에 백업·검증하고 교체될 코드는 `data/backups/code-pre-update-*`에 보관하며, 마이그레이션이 실패하면 코드를 되돌립니다. 이미 설치된 폴더는 `setup.ps1`을 한 번 실행해 기준을 기록해야 업데이트할 수 있습니다. 자세한 내용은 [docs/DATA_MIGRATION.md](docs/DATA_MIGRATION.md).
- Git·원격 업로드·네트워크 코드 다운로드는 하지 않습니다(새 버전은 사용자가 폴더/zip으로 제공).

**한 번에 시작:** `start.cmd`를 더블클릭하면 서버를 시작하고, 준비되면 기본 브라우저가 `http://127.0.0.1:8765/`로 열립니다. 이미 같은 폴더의 서버가 실행 중이면 새로 시작하지 않고 브라우저만 엽니다. 다른 프로그램이 포트를 쓰고 있으면 아무것도 종료하지 않고 안내만 합니다(`start.cmd -Port 8890`). 설치 전이면 `setup.cmd`를 먼저 실행하라고 안내합니다. 동시에 여러 번 눌러도 서버는 하나, 브라우저 열기는 한 번입니다.

**종료:** 서버 창에서 `Q` 키 또는 Ctrl+C(정상 종료). 서버는 loopback(127.0.0.1)에만 바인딩하고, 숨은 백그라운드 서비스·시작프로그램 등록은 없으며 창을 닫으면 끝납니다. 옵션: `-NoBrowser`, `-TimeoutSec`.

MCP 클라이언트 등록: `.\scripts\make-mcp-config.ps1`가 이 폴더의 실제 위치로 `mcp-config.json`(git 제외)을 생성합니다. `scripts\mcp-config.example.json`은 `<PROJECT_DIR>` 자리표시자 예시입니다. 등록 자체는 직접 하세요. stdio: `.\.venv\Scripts\python.exe app\server.py --stdio`, 실행 중 서버의 Streamable HTTP는 `http://127.0.0.1:8765/mcp/mcp`.

### 데스크톱 버전 (중단·보관됨)

데스크톱 에디션은 2026-12-06에 개발을 중단하고 웹 버전으로 돌아왔습니다. 권장 설치·실행 경로는 `setup.cmd` / `start.cmd`(웹)뿐입니다. 데스크톱 소스·빌드·POC 산출물은 삭제하지 않고 저장소 밖 `..\Study_Poc_archive_20261206_web_return\desktop-abandoned`로 옮겨 두었습니다(증거 보관용).

## Android 앱 (틈)

`android/`에 Gradle 프로젝트가 있습니다(`applicationId dev.studypoc.tum`, minSdk 24, arm64-v8a/x86_64). 네트워크 권한(INTERNET)과 저장소 권한을 요청하지 않으며 ZIP은 시스템 파일 선택기로만 주고받습니다.

- 빌드 전제: Android SDK, Android Studio 번들 JBR(`android/gradle.properties`의 `org.gradle.java.home`는 이 PC 경로), Chaquopy 17.2.0. 빌드 중 Python은 `android/app/build.gradle`의 `buildPython "C:/Program Files/Python314/python.exe"`로 **고정**되어 있어 다른 경로에서는 수정이 필요합니다.
- 빌드: `cd android; .\gradlew assembleDebug` (또는 `assembleRelease`). 검증 스크립트·로그는 `android/tools`, `android/out`(PC·AVD 에뮬레이터 기준).
- release APK는 서명 설정이 없어 **unsigned**이며 서명된 릴리스는 만들지 않았습니다. 설치하려면 직접 서명해야 하고 스토어 배포도 하지 않았습니다.
- 새로 설치한 Android는 번들 시드 20개 개념만 보입니다. PC의 승인된 콘텐츠(예: 실무 19개)는 전체 백업 ZIP을 가져올 때 들어오며, 첫 가져오기에는 `prefer_backup` 선택이 필요할 수 있습니다.
- Android는 같은 3개 덱을 지원하며(브리지 `deck` 질의 허용) AI 평가·튜터·인증 계열 API는 Android에서 미지원(501)입니다.
- 실기기와 외부 파일 제공자(클라우드·USB) 검증은 하지 않았고 AVD 에뮬레이터(DocumentsUI Downloads) 기준입니다.

## 테스트

모든 회귀 테스트(임시 DB만 사용):

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p "verify*.py" -v
```

파일별 실행은 `-p "verify_theory.py"`처럼 지정합니다. `verify_portability`는 기본 오프라인이며 `STUDY_PORTABILITY_FULL=1`이면 임시 폴더에 실제 새 설치(네트워크)까지 검증합니다.

`verify`의 6개 통합 테스트와 `verify_extra`(9)·`verify_backup`(16)와 `verify_theory`의 8개 이론 우선 흐름 테스트와 `verify_dictionary`의 9개 사전 테스트가 임시 DB(`data/verify-*/test.sqlite3`)만 사용하며 실제 DB `data/study.sqlite3`는 건드리지 않습니다. 임시 HTTP 서버로 포트 8876·8877을 사용합니다. 참고: `python verify.py`로 직접 실행하면 `verification.json`을 덮어씁니다.

## 현재 기능 (코드로 확인됨)

- 오늘 학습은 이론 전용입니다. 면접 설명이 있으면 간단한 정의·관련 설명·말하기 예시를 표시하고, 없으면 기존 설명을 사용합니다. 확인 진행을 저장하며 평가하지 않습니다. 문제 풀기에서 열린 문제 → 준비된 새 문제·복습 → 평가 대기 순으로 이어집니다.
- 하루 새 개념 기본 5개(설정 0~30), 객관식(즉시 채점)·주관식·응용 문제, 오늘 및 이전 묶음의 미완료 문제 보존.
- 주관식 평가 대기열: 답 제출 → 평가 요청문 복사 → 평가 JSON 가져오기(수동). 자동 Instant 연결이 **아님**.
- 사전(ST-06): 최근 10개 기본, 분야 탭, 20개 페이지, 한글·영문·약어 검색, 상세는 지연 로드.
- 지식 노트/학습 기록/설정(학습량·ChatGPT 연결·평가 대기) 화면(`app/static/`).
- FSRS 복습 일정(py-fsrs 6.3.4, 기본 가중치, 기억률 0.9, fuzzing 끄기), 일일 신규 기본 5개(KST 날짜 기준). 설정 탭에서 새 개념 0~30개와 복습 무제한/1~1000개를 저장합니다. FSRS 학습·재학습 단계를 예정 시각 이후 이어갑니다. [일정 안내](docs/SCHEDULING.md).
- 추가 학습(ST-07): 기본 5개와 별개로 1/5/10개 복습·응용 학습·(가능할 때) 새 개념. 통계 분리, 같은 날 같은 문제 반복 없음, FSRS 동일 적용.
- 백업(ST-08): UI 05 백업은 전체 백업 ZIP 내보내기/가져오기만 제공(JSON·CSV·Markdown·범위 지정은 API/관리 도구로 유지), 가져오기 미리보기 → 병합 또는 복원, 자동 사전 백업, 트랜잭션 롤백, CSV·Markdown 읽기용 내보내기.
- MCP 도구 6개: `study_pending`, `study_history`, `study_catalog`, `study_stats`, `study_save_evaluation`, `study_connection_check` 및 리소스 `study://evaluation-guide`.
- 평가 출처는 `manual_import_unverified` 또는 `mcp_client_unverified`로 기록. MCP 사용이 GPT Instant 평가의 증거는 아닙니다.

## 알려진 한계

- GPT Instant 자동 채점은 **BLOCKED / 미검증**입니다(RESULTS.md). 독립 웹앱에는 ChatGPT 호스트 브리지가 없습니다.
- 카탈로그는 109개이며 활성 여부는 해당 설치의 검토 상태를 따릅니다. 현재 배포는 109개가 활성입니다. 새 seed의 미검토 항목은 승인 전까지 선택하지 않습니다.
- 인증·TLS·동기화 없음. 외부 네트워크 사용 시나리오는 미지원.
- 추가 연습은 복습·응용 중심입니다. 미학습 개념은 하루 이론 묶음에서 배웁니다.
- 병합은 기록을 합칠 뿐 서로 갈라진 두 기기의 FSRS 이력을 재계산하지 않습니다. 카드 상태는 복습 횟수가 많은 쪽을 통째로 택하며, 이때 내 기기에만 있던 대기 중 평가는 "카드가 이미 변경되었습니다"로 거부될 수 있습니다.
- 백업은 암호화·서명되지 않습니다(SHA-256은 손상 감지용이지 위변조 방지가 아닙니다). 개인 기록이므로 외부에 올리지 마세요.
- 가져오기 파일 한도 20MB, 표당 10만 행. 이 앱에 없는 개념 ID가 든 백업은 거부합니다. 개인 및 전체 백업에 두 학습량 설정도 포함됩니다.
- 복원·병합 중 다른 창에서 학습하면 쓰기 잠금 때문에 최대 10초 대기할 수 있습니다. 미리보기는 15분 뒤 만료되고 서버 메모리에만 보관됩니다.

## 문서

- [docs/USER_GUIDE.md](docs/USER_GUIDE.md) 사용 방법
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 구조
- [docs/DATA_MIGRATION.md](docs/DATA_MIGRATION.md) 데이터·이전·백업
- [docs/ROADMAP.md](docs/ROADMAP.md) 향후 계획(미구현)
- [docs/DECKS.md](docs/DECKS.md) 덱 구성, [docs/SCHEDULING.md](docs/SCHEDULING.md) 복습 일정
- [docs/INSTANT_FEASIBILITY.md](docs/INSTANT_FEASIBILITY.md) GPT Instant 연결 조사(ST-10): 판정 BLOCKED(로그인된 호스트 없음), 로컬 MCP 왕복·수동 폴백은 검증됨
- [docs/CHANGELOG.md](docs/CHANGELOG.md), [docs/MIGRATION.md](docs/MIGRATION.md), [docs/RESULTS.md](docs/RESULTS.md)

## 사용한 공식 자료

- [Py-FSRS](https://github.com/open-spaced-repetition/py-fsrs)
- [MCP 공식 Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [ChatGPT MCP UI 호스트 안내](https://developers.openai.com/plugins/build/chatgpt-ui)
