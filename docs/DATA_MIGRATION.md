# 데이터와 이전

## 현재 상태 (확인됨)

- 이 폴더(`D:\SourceBank\Study_Poc`)로의 이전은 완료되었고 기록은 [MIGRATION.md](../MIGRATION.md), `migration-verification.json`, `migration-tests.log`에 있습니다.
- 이전 당시 SQLite 3개를 backup API로 복사했고 integrity_check와 논리 데이터 일치를 통과했다고 기록되어 있습니다(원본은 삭제·이동하지 않음).
- 이전 검증 후에도 통합 테스트 6개가 통과했습니다. ST-04에서 다시 `python -m unittest verify -v`를 실행해 6개 통과를 확인했고 실제 DB의 SHA-256이 실행 전후 동일했습니다.

## 앱 내 백업·복원·병합 (ST-08)

앱의 **06 백업** 메뉴를 사용하세요(자세한 절차는 [USER_GUIDE](USER_GUIDE.md)). ZIP/JSON 전체 백업은 다른 PC·폴더의 앱으로도 가져올 수 있고(절대 경로 없음), 병합 시 같은 ID를 중복 없이 합칩니다. 적용 직전 `data/backups/`에 `pre-merge-*`/`pre-restore-*` ZIP이 자동 생성됩니다. 스키마 버전은 `PRAGMA user_version`(현재 6)과 manifest의 `schema_version`으로 관리합니다.

## 업데이트 (ST-09, `update.ps1`)

`.\update.cmd -Source <새 버전 폴더|.zip> [-DryRun] [-Force] [-SkipDeps]`. 순서: 소스 검증(zip 경로 이탈 거부) → 버전·실행 중 프로세스·로컬 수정 파일 검사(하나라도 문제면 아무것도 바꾸지 않고 거부) → DB를 `data/backups/pre-update-*.sqlite3`로 백업하고 무결성·행 수 검증(실패 시 중단) → 교체될 코드 보관(`data/backups/code-pre-update-*`) → 코드 교체·`pip install`(고정 목록) → `dbtool.py migrate`(스키마 마이그레이션, 행 수 감소 시 실패) → 실패하면 코드 복원(DB는 덮어쓰지 않음; 필요하면 백업 파일에서 직접 복원). 소스의 `data/`는 무시되며, 새 버전에서 삭제된 파일은 자동 삭제하지 않습니다.

## 수동 백업 (앱 없이 직접)

앱 기능이 아니라 사용자가 직접 하는 절차입니다.

1. 서버를 종료합니다(Ctrl+C).
2. `data/study.sqlite3`를 프로젝트 밖의 안전한 위치에 복사합니다. 서버를 종료하면 WAL이 정리되는 것이 일반적이나, `-wal`/`-shm` 파일이 남아 있으면 함께 복사하세요.
3. 복원은 서버 종료 상태에서 파일을 되돌립니다. 되돌리기 전 현재 파일을 따로 보관하세요.

백업·DB·WAL/SHM은 개인 학습 기록이므로 `.gitignore`로 제외했습니다. 외부에 올리지 마세요.

## 아직 없는 것

백업 암호화·서명, 자동 주기 백업, 두 기기 FSRS 이력의 정밀 재계산은 구현되지 않았습니다. 실행은 상대 경로이며 이동 후 MCP 설정은 `make-mcp-config.ps1`로 재생성합니다. 계획은 [ROADMAP.md](ROADMAP.md)를 보세요.

면접 설명은 콘텐츠/전체 백업에 포함되지만 이전 앱은 새 필드를 거절할 수 있습니다. 개인 학습 백업은 콘텐츠·코드 복구 수단이 아닙니다. 완전한 배포 복구에는 일관된 전체 SQLite 백업과 해당 버전 코드가 필요하며, 서버를 정상 종료하고 현재 기록을 따로 백업한 뒤 복원해야 이후 기록 손실을 피할 수 있습니다. 동작 중인 DB 파일 하나만 복사하는 대신 `dbtool.py backup`의 SQLite backup API와 무결성 검증을 사용하세요. SHA-256은 손상 확인용이며 토큰은 백업되지 않습니다.
