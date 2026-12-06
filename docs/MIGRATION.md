# Study_Poc 이전 결과

- 새 경로: `D:\SourceBank\Study_Poc`
- 원본: (이전 전 로컬 경로, 비공개)
- 원본 파일을 삭제하거나 이동하지 않았습니다. 새 대상은 생성 전 존재하지 않았으며 기존 대상 덮어쓰기는 없었습니다.
- SQLite 3개를 backup API로 복사했고 integrity_check 및 논리 데이터 일치가 모두 통과했습니다. 실제 학습 DB: cards 5개, attempts 4개.
- 원본 DB 본체와 프로그램 파일의 SHA-256은 이전 전과 동일합니다. SQLite 읽기 전용 백업 연결로 WAL/SHM 보조 파일이 생성·갱신되었습니다. 학습 데이터는 그대로입니다.
- .venv를 새 경로에서 다시 구성하고 기존 로컬 패키지를 재사용했습니다. requirements.lock.txt 버전이 모두 일치하고 pip check가 통과했습니다. 시스템 Python 3.14에 대한 의존은 유지됩니다.
- MCP 예시의 이름과 절대경로를 Study_Poc로 변경했습니다. 실제 클라이언트 등록은 수행하지 않았습니다. DB·정적 파일 경로는 프로그램 위치 기준입니다.
- 기존 통합 테스트 6개 모두 통과(HTTP 재시작·동시 채점·MCP stdio·Streamable HTTP 포함). start.ps1을 다른 작업 폴더에서 실행해 HTTP 조회 8개가 모두 200임을 확인했습니다. 검증으로 실제 학습 데이터는 변경되지 않았습니다.
- 검증용 서버만 종료했습니다. 8765·8876·8877 포트가 비어 있고 기존 서버 종료는 없었습니다.
- 이전 verification.json은 verification.before-migration.json에 보존했습니다. 새 결과: migration-verification.json, migration-tests.log, migration-launch.log.
- GitHub 생성·배포·관리자 권한·Orca 프로젝트 등록·기능 추가를 수행하지 않았습니다.

## 실행

PowerShell에서 `Set-Location -LiteralPath 'D:\SourceBank\Study_Poc'` 후 `./start.ps1`을 실행하고 http://127.0.0.1:8765 를 여세요. 종료는 Ctrl+C입니다. 8765를 이미 사용하는 서버가 있으면 먼저 해당 서버를 확인하세요.

## 다음 개발

사용자가 Orca 프로젝트에 `D:\SourceBank\Study_Poc`를 등록한 뒤 기존 개발 채팅에서 Orca A 모드로 재개합니다. 오늘의 학습 추가 버튼 등 기능 추가는 이번 이전 범위에 포함되지 않았습니다.
