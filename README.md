# 틈 (TEUM)

**개발 지식을 조금씩 익히고, 잊기 전에 다시 복습하는 개인 학습 앱.**

개발 공부를 하면서 배운 개념을 꾸준히 복습하고, 자신의 말로 설명할 수 있도록 만들었습니다. PC 웹과 Android 앱에서 사용할 수 있으며, 기본 학습은 외부 서버나 유료 AI API 없이 로컬에서 동작합니다.

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| 오늘의 학습 | 개발 이론 · 개발 실무 · AI 개발의 3개 덱에서 이론 학습 |
| 문제 풀기 | 객관식·주관식·상황형 문제와 이해도에 따른 출제 |
| 맞춤형 복습 | FSRS 알고리즘으로 다음 복습 시점 계산 |
| 지식 사전 · 내 노트 | 개념 검색, 설명 확인 및 개인 학습 노트 |
| 학습 현황 | 전체 및 덱별 학습 진척도 확인 |
| AI 학습 지원 | PC의 ChatGPT 연동·수동 평가, Android의 선택적 Gemini 평가·튜터 |
| 백업 | 전체 학습 데이터를 ZIP으로 내보내기 및 가져오기 |

### 학습 흐름

1. 원하는 덱을 선택하고 기본 5개의 새 이론을 학습합니다.
2. 해당 덱의 이론을 마치면 문제를 풀 수 있습니다.
3. 평가 결과에 따라 FSRS가 복습 일정을 갱신합니다.
4. 미완료 이론은 다음 날 이어서 학습하고, 완료한 덱에서는 최대 5개씩 추가 새 학습을 진행할 수 있습니다.

## 기술 스택

| 구분 | 기술 |
| --- | --- |
| PC 백엔드 | Python, FastAPI, Uvicorn |
| 공통 UI | HTML, CSS, JavaScript |
| 데이터 저장 | SQLite |
| 복습 알고리즘 | py-fsrs 6.3.4 |
| Android | Java, WebView, Chaquopy, Gradle |
| AI 연동 | ChatGPT / MCP (PC), Gemini API (Android) |

## 시스템 구조

```mermaid
flowchart TD
    Core["공통 학습 로직 · FSRS · 콘텐츠 · 웹 UI"]
    Core --> Web["PC 웹: FastAPI + 브라우저"]
    Core --> Mobile["Android: Chaquopy + WebView"]
    Web --> PCDB[("PC 로컬 SQLite")]
    Mobile --> AppDB[("Android 로컬 SQLite")]
    PCDB <-->|"수동 ZIP 내보내기 / 가져오기"| AppDB
    Web -. "선택적 AI 연동" .-> GPT["ChatGPT"]
    Mobile -. "선택적 AI 연동" .-> Gemini["Gemini API"]
```

Android는 빌드 시 기존 Python 학습 모듈과 웹 UI를 재사용하며, 모바일 전용 브리지와 UI를 추가합니다. PC 서버에 연결하지 않아도 앱에서 독립적으로 학습할 수 있습니다. 각 기기는 별도의 SQLite 데이터베이스를 사용하며 자동 동기화는 제공하지 않습니다.

## 프로젝트 구조

```text
Study_Poc/
├── app/                     # 공통 Python 학습 로직 및 PC 서버
│   ├── static/              # 공통 HTML/CSS/JavaScript UI
│   └── seeds/               # 초기 학습 콘텐츠 및 덱 정의
├── android/                 # Android 앱 및 Gradle 빌드 설정
│   └── app/src/main/        # Android 호스트 및 모바일 전용 UI
├── docs/                    # 기술 문서 및 개발 이력
├── scripts/                 # PowerShell 설치·실행·업데이트 도구
├── tests/                   # 기능 및 회귀 테스트
├── tools/                   # 콘텐츠·DB 유지보수 도구
├── data/                    # 로컬 학습 데이터 및 백업 (Git 제외)
├── setup.cmd                # PC 최초 설치
├── start.cmd                # PC 실행
├── update.cmd               # PC 업데이트
├── requirements.txt         # 직접 의존성
├── requirements.lock.txt    # 고정된 설치 의존성
├── VERSION                  # 버전 정보
└── README.md
```

## 설치 및 실행

### PC 웹

Windows 10/11, PowerShell 5.1 이상, Python 환경이 필요합니다. 기존 설치 검증에는 Python 3.14.7을 사용했습니다. 최초 의존성 설치에는 인터넷이 필요하며 별도 DB 서버나 Docker는 필요하지 않습니다.

저장소를 내려받은 뒤 프로젝트 루트에서 실행합니다.

```powershell
.\setup.cmd
.\start.cmd
```

브라우저에서 [http://127.0.0.1:8765](http://127.0.0.1:8765)를 엽니다. 설치 이후에는 `start.cmd`만 실행하면 됩니다.

기존 설치 업데이트는 `update.cmd`를 사용합니다. 적용 전 `-DryRun`으로 변경 사항을 확인하는 것을 권장합니다.

### Android

Android 7.0(API 24) 이상, arm64-v8a 또는 x86_64 기기를 대상으로 합니다. APK를 설치한 사용자는 Python이나 PC 서버를 별도로 설치할 필요가 없습니다.

소스 빌드에는 Android Studio/JDK 환경, Android SDK 37, Python 3.14가 필요합니다. 현재 Gradle 설정에는 개발 PC의 Python/JDK 경로가 포함될 수 있으므로 다른 컴퓨터에서는 해당 경로를 확인해야 합니다.

```powershell
cd android
.\gradlew assembleDebug
```

디버그 APK 위치: `android/app/build/outputs/apk/debug/app-debug.apk`

서명된 배포용 릴리스 및 스토어 배포는 제공하지 않습니다.

## 데이터 및 AI 연동

- 개인 학습 DB와 백업은 Git에 포함하지 않습니다. 새 설치의 학습 콘텐츠와 개인 환경에서 검토·추가한 콘텐츠는 다를 수 있습니다.
- PC와 Android 사이의 데이터 이동은 앱의 백업 메뉴에서 ZIP을 내보내고 가져오는 방식입니다. Android는 병합을 지원하며 PC와 동일한 전체 교체 복원 기능을 전제하지 않습니다.
- AI 연동은 선택 사항입니다. Android의 Gemini 기능은 사용자가 API 키를 설정하고 요청할 때 인터넷을 사용합니다. 기본 학습은 AI 없이도 가능합니다.
- PC의 ChatGPT Instant 자동 평가 연동은 완전한 검증을 마치지 않았으며 수동 평가 방식도 지원합니다.

## 테스트 및 기술 문서

PC 회귀 테스트는 임시 데이터베이스를 사용하는 테스트 모듈로 실행합니다.

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p "verify*.py" -v
```

- [아키텍처](docs/ARCHITECTURE.md)
- [덱 및 학습 규칙](docs/DECKS.md)
- [FSRS 복습 일정](docs/SCHEDULING.md)
- [데이터 이전 및 백업](docs/DATA_MIGRATION.md)

상세 문서에는 이전 개발 단계의 기록도 포함되어 있습니다. 최신 학습 정책은 이 README와 덱 문서를 기준으로 확인하세요.

## 라이선스 및 출처

- 이 저장소는 포트폴리오 열람을 위해 공개되며 별도 라이선스를 부여하지 않습니다. 저작권자의 허가 없이 복제·수정·재배포·상업적 이용을 할 수 없습니다(제3자 구성요소와 GitHub 이용약관에 따른 권한은 별개).
- 외부 의존성 고지: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- 학습 콘텐츠 출처와 검토 상태(대부분 사실 검토 대기): [docs/CONTENT_SOURCES.md](docs/CONTENT_SOURCES.md)

## 개발 방향

개인 학습을 위한 프로젝트로, 실제 사용 중 발견한 불편과 학습 콘텐츠를 중심으로 유지보수합니다. 공개 서비스 운영이나 별도의 배포 시스템 구축은 현재 목표가 아닙니다.
