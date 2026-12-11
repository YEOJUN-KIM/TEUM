# 덱 시스템 (ST-DECK-01)

개념을 **개발 이론 / 개발 실무 / AI 개발** 3개 덱으로 나누어 "오늘의 학습"의 새 이론 묶음을 덱별로 운영합니다. 전체 통합 문제 풀기·복습 큐, FSRS, 이해도, 주관식/면접 답변은 그대로입니다(별도 면접 시스템 없음).

## 분류 규칙 (데이터 기반)
- 데이터: `app/seeds/decks.v1.json` (덱 목록·정렬·`assignments`·`category_defaults`·`ambiguous` 보고 목록). 개념 ID와 `catalog.v3.json`은 동결(변경 없음).
- 우선순위: 개념의 `deck` 필드(향후 콘텐츠) > `assignments` > `category_defaults` > `default_deck`. 개념은 정확히 한 덱에만 속합니다.
- 규칙: 이론+실무 → 개발 이론, AI+실무 → AI 개발, 범용 이론 → 개발 이론, AI 특화 → AI 개발.
- 기존 109개: 개발 이론 83 · 개발 실무 8 · AI 개발 18. 새 덱을 `decks[]`에 추가하고 개념에 `deck`을 달면 UI에 자동 표시(활성 개념이 없는 덱은 숨김).
- 애매한 분류는 `decks.v1.json`의 `ambiguous`에 근거와 함께 남겼습니다.

## 학습 규칙
- 덱별 기본 5개(공급이 부족하면 실제 잔량, 선수 개념 게이트 포함). 완료 후 **다음 KST 날짜**에 다음 5개.
- 미완료 이론 묶음은 그대로 유지(보충/누적/교체 없음). 완료 후 "추가 새 학습" 5개를 반복 가능.
- 모든 생성은 `BEGIN IMMEDIATE` 트랜잭션; 오래된/중복/재시도 요청(`after_batch_id` 불일치)은 아무것도 만들지 않습니다.
- 배치의 덱은 **스키마 변경 없이** 항목 개념에서 파생합니다(SCHEMA_VERSION 6 유지 → 구버전 백업/portable 호환, 백업 라운드트립 무변경).
- 레거시 혼합 배치(ST-DECK-UI-03): 행을 수정·분할하지 않고, 각 덱이 자기 항목만 보는 뷰로 처리합니다(재가져오기 멱등). 당일 레거시 혼합 배치는 포함된 덱의 당일 기본 배치로 간주합니다. **문제 열림/완료는 덱 단위**: 한 덱의 이론을 모두 확인하면 그 덱 개념의 문제는 다른 덱 이론이 남아 있어도 열리고(전체 문제 큐는 열린 개념만), 다른 덱 미완료 항목은 그대로 보존됩니다. 배치 phase는 모든 덱이 끝나기 전에는 `theory`로 유지합니다(`batch_start_quiz`는 끝난 덱이 하나라도 있으면 허용). 과거 날짜 혼합 배치에서 덱이 끝나면 더 이상 붙잡지 않고 그 덱의 오늘 기본 배치(또는 0)로 이어집니다.

## API/UI
- `POST /api/study {deck?}`, `POST /api/batch/extra {after_batch_id, deck?}`, `GET /api/stats?deck=`, `GET /api/dashboard?deck=`. `deck` 생략 시 첫 덱(구 클라이언트 호환). 응답에 `deck`, `decks[{id,title,remaining_new,pending_theory,unseen}]`.
- 오늘의 학습: 컴팩트한 세로 한 열 덱 카드(메인 영역 가로·세로 중앙, 이름/새 이론 잔량), 마지막 선택은 브라우저 `localStorage`('study.deck')에 기억(DB 설정 키를 추가하면 백업 설정 검증이 깨지므로 서버 저장 안 함).
- 학습 현황: 전체/덱 필터 + 덱별 진척도. 기존 통계 유지. '오늘 현황'의 오늘 이론/남은 새 개념은 선택한 필터를 따릅니다(전체=모든 덱 합산, 덱=그 덱의 당일 모든 묶음·추가 학습 포함). `/api/stats`의 `daily_theory_*_deck/_all`, `remaining_catalog_deck`.

## 신규 실무 30 후보
`docs/deck-practice-candidates.json` — **초안만**(비활성). 기존 개념과 중복 4(branch/merge/rebase/conflict), 부분 겹침 9, 신규 17, 분류 애매 8.

**ST-PRACTICE-FINAL**: 중복 4를 제외하고 통합해 19개 신규 개념(개념당 개념형 MCQ·이해형 서술·상황형 적용 문제 + 면접 답변)을 `app/seeds/review/catalog.practice.v1.candidate.json`(전부 pending, 미적용)에 준비했습니다. `Tools` 범주라 자동으로 개발 실무 덱입니다. 적용: 오프라인 사본 DB에서 `tools/catalogtool.py import` 후 `seedreview.py`로 개념별 승인(실제 DB 적용은 사용자 확인 후). 검증: `tests/verify_practice.py`.

**승인 기록 (2026-12-10 KST)**: 사용자가 신규 실무 19개 개념(각 개념형 MCQ·이해형·상황형 문제·면접 답변 포함)과 개인 학습 DB 활성화를 **2026-12-10에 일괄 승인**했습니다. 승인 영수증과 DB 백업은 개인 데이터라 Git에 넣지 않습니다(`data/`는 무시됨). 다른 PC에서 재현하려면 위 절차(`catalogtool.py import` → `seedreview.py`의 `preview`/`activate`, 개념별 sha256·reviewer·30자 이상 evidence·`confirm:true`)를 그 PC의 DB 사본에서 직접 실행합니다. 같은 날 사용자 승인으로 각 덱의 실제 남은 새 이론을 5개로 맞추는 1회성 보충(insert-only, 기존 행 변경 없음)을 개인 DB에만 적용했습니다. 이는 일상 정책(미완료 이론은 보충하지 않음)을 바꾸지 않습니다.

## 알려진 한계
- 새 이론 잔량(상단·덱 카드 `theory_remaining`) = 그 덱의 미완료 이론 그대로(있으면 신규 입장 수를 더하지 않음), 미완료가 없고 오늘 기본 배치가 아직 없으면 실제 입장 예정 수. 덱 카드의 "새 이론 잔량"은 선수 개념(채점 레벨 3 이상) 게이트를 통과해 지금 제공 가능한 개념 + 미완료 이론입니다. 잠긴 개념은 포함되지 않습니다.
- 구 백업(분할 전 혼합 배치)을 `prefer_backup`으로 병합하면 일반 portable 규칙대로 (batch_id,pos) 충돌이 백업 값으로 대체됩니다(`keep_local` 기본은 변경 없음).
- Android 브리지(`m02_bridge.py`)는 현재 `deck` 필드/질의(`POST study`, `batch/extra`, `stats`, `dashboard`)와 오프라인 `extra` 경로를 지원하며 알 수 없는 덱 ID는 거부합니다(과거의 "기본 덱만 동작" 한계는 해소됨). AI 평가·튜터·인증 계열은 Android에서 계속 501입니다.
