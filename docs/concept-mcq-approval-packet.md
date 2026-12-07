# 사람 승인용 개념형 MCQ 41문항 패킷 (정확한 원문·근거·hash)

- 상태: **전부 pending / 미활성**. 사람이 문항별로 승인하기 전에는 DB·출제에 반영되지 않습니다.
- 후보 파일: `app/seeds/review/concept-mcq-candidates.v2.json` (sha256 `bc988bf0045cada16fd11faf381ca3f3c1b4ea6527cc373636174a31a8b97740`)
- 패킷 hash(41개 content_sha256 목록의 해시): `478b9ab30595301d778fc67b8be456746e068adca5a2716e55611d5b4898c7b7`
- 새 ID는 `<concept>:mcq:concept-v1` 하나씩이며 기존 문항·시도·FSRS는 변경하지 않습니다(추가 전용).
- **근거 확인 구분**: `automated_fetch`는 공식 URL을 내려받아 핵심어가 있는지 기계적으로 본 것일 뿐이며, 사람이 주장(claim)을 대조한 것이 아닙니다. 모든 문항의 `human_verified`는 false입니다.
- 활성화 필요 조건: 로컬 사람 검토자 이름, `confirm:true`, 30자 이상의 구체적 증거, 미리보기의 정확한 sha256. 개념 자체가 approved/legacy여야 하며 신규 설치 개념은 먼저 seedreview로 개념을 승인해야 합니다.

- 자동 URL 확인 결과: fetched_keyword_match 40, fetched_no_keyword 1 (os-process: 이진 PDF라 키워드 grep 부적합 → 아래 33번의 AI 직접 대조 참조). AI 직접 대조는 사람 확인이 아닙니다.

## 1. `transaction:mcq:concept-v1` — 트랜잭션
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`transaction:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `760a82ccc56b2a6b77f304e8a69a00845f3a9fd60a24557a0395ef9254e0568e`

**질문**: 트랜잭션에서 원자성(Atomicity)이 뜻하는 것은?

1. 동시에 실행되는 트랜잭션이 서로의 중간 상태를 볼 수 없다
2. 커밋된 결과가 시스템 장애 후에도 유지된다
3. 묶인 작업이 모두 반영되거나 모두 취소되어 일부만 남지 않는다  ← 정답
4. 조회 결과를 메모리에 캐시해 속도를 높인다

**설명**: 원자성은 하나의 트랜잭션에 묶인 작업을 전부 반영(커밋)하거나 전부 취소(롤백)하는 성질입니다. 동시 실행 간 간섭 방지는 격리성, 장애 후 유지는 지속성입니다.

**채점 기준(rubric)**: 원자성, 커밋/롤백, 격리 수준과 동시성의 구분. 락/낙관적 동시성 등 타당한 대안 인정.

- 근거(공식 문서): [PostgreSQL docs: Transactions](https://www.postgresql.org/docs/current/tutorial-transactions.html) · 권위 구분 `official-product-docs`
- 확인할 주장: 트랜잭션의 여러 단계가 하나로 묶여 전부 반영되거나 전혀 반영되지 않는다(all-or-nothing).
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:44+00:00) 키워드 {"all-or-nothing": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `transaction:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 2. `http:mcq:concept-v1` — HTTP 멱등성
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`http:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `c8febdf27646ede7be4058b483afc49bf4ee6ae4ce6a5c5472dd7069f8571afb`

**질문**: HTTP에서 "멱등(idempotent)한 요청"의 정의로 가장 알맞은 것은?

1. 항상 완전히 같은 응답 본문과 상태 코드를 돌려준다
2. 같은 요청을 여러 번 보내도 의도한 서버 상태 변화가 한 번 보낸 것과 같다  ← 정답
3. 서버가 요청 정보를 전혀 저장하지 않는다
4. 요청이 네트워크에서 단 한 번만 전송되도록 보장된다

**설명**: 멱등성은 반복해도 서버 상태에 대한 의도한 효과가 같다는 뜻이며, 응답 코드나 본문까지 같아야 한다는 뜻은 아닙니다.

**채점 기준(rubric)**: 동일 요청의 의도된 효과, 응답과 상태의 구분, 멱등 키/중복 처리/원자적 저장.

- 근거(공식 문서): [RFC 9110 HTTP Semantics (idempotent methods)](https://www.rfc-editor.org/rfc/rfc9110.html) · 권위 구분 `standard`
- 확인할 주장: 동일 요청을 여러 번 보낸 서버에 대한 의도된 효과가 한 번 보낸 것과 같으면 멱등이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:45+00:00) 키워드 {"idempotent": true, "intended effect": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.05 (기존 `http:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 3. `index:mcq:concept-v1` — DB 인덱스
- 대상: 기존 서비스 중인 legacy 개념 · 유형 purpose · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`index:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `e964e6d9088e470670bda72fe551da350cc02e5ba1917ffdde6b887f9fc5b5a0`

**질문**: DB 인덱스의 기본 목적은?

1. 모든 쿼리를 쓰기 비용 없이 자동으로 빠르게 만드는 것
2. 저장된 데이터를 암호화해 보호하는 것
3. 테이블 사이의 참조 무결성을 강제하는 것
4. 조회 조건에 맞는 행을 빠르게 찾기 위한 별도 자료구조를 두는 것  ← 정답

**설명**: 인덱스는 조건에 맞는 행의 탐색 비용을 줄이는 보조 자료구조입니다. 저장 공간과 쓰기 유지 비용이 들고 모든 쿼리를 빠르게 하지는 않습니다.

**채점 기준(rubric)**: 조회 탐색 비용, 쓰기/공간 비용, 조건/정렬/선택도/실행 계획, 합리적 측정 전략.

- 근거(공식 문서): [PostgreSQL docs: Indexes - Introduction](https://www.postgresql.org/docs/current/indexes-intro.html) · 권위 구분 `official-product-docs`
- 확인할 주장: 인덱스는 특정 행을 더 빠르게 찾게 하지만 쓰기에 부담을 준다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:46+00:00) 키워드 {"index": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `index:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 4. `data-leakage:mcq:concept-v1` — 데이터 누수
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`data-leakage:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `d0aece39cba09ff943f0867f97cbb076486a1f956a73a3340329cf406008efe9`

**질문**: 머신러닝에서 데이터 누수(data leakage)란?

1. 예측 시점에 알 수 없는 정보가 학습에 섞여 평가 성능이 과장되는 것  ← 정답
2. 학습 데이터가 너무 적어 모델 성능이 낮은 것
3. 학습 데이터가 외부 서버로 유출되는 보안 사고
4. 모델이 학습 데이터의 잡음까지 외워 새 데이터에 약한 것

**설명**: 데이터 누수는 실제 예측 시점에는 얻을 수 없는 정보(검증·테스트 정보, 미래 정보 등)가 학습에 들어가 평가가 부풀려지는 문제입니다.

**채점 기준(rubric)**: 예측 시점 가용 정보, train-only fit, 시간 순 분할/미래 정보 방지, 타당한 대안 인정.

- 근거(공식 문서): [scikit-learn: Common pitfalls (Data leakage)](https://scikit-learn.org/stable/common_pitfalls.html) · 권위 구분 `official-library-docs`
- 확인할 주장: 데이터 누수는 예측 시점에 쓸 수 없는 정보가 모델 구축에 쓰일 때 발생한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:46+00:00) 키워드 {"leakage": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `data-leakage:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 5. `normalization:mcq:concept-v1` — 정규화
- 대상: 기존 서비스 중인 legacy 개념 · 유형 purpose · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`normalization:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `349d98f93ab9d83afb057cc1af52844a7fc5eb88e8e1ee0ec87ec3f2c54d552e`

**질문**: 관계형 DB 설계에서 정규화(normalization)의 핵심 목적은?

1. 어떤 조회든 JOIN 없이 항상 가장 빠르게 만드는 것
2. 저장 데이터를 압축해 디스크 사용량을 최소로 줄이는 것
3. 같은 정보의 중복 저장을 줄여 갱신·삽입·삭제 이상을 막는 것  ← 정답
4. 테이블 수를 가능한 한 하나로 줄이는 것

**설명**: 정규화는 테이블을 나누고 키로 연결해 중복과 그로 인한 데이터 불일치를 줄이는 설계입니다. 읽기 성능을 위해 일부러 비정규화하기도 합니다.

**채점 기준(rubric)**: 중복 제거, 갱신 이상 방지, 키 참조. 과도한 JOIN 비용과 읽기 중심 시 의도적 비정규화의 타당성.

- 근거(공식 문서): [Microsoft Learn: Database normalization description](https://learn.microsoft.com/en-us/office/troubleshoot/access/database-normalization-description) · 권위 구분 `vendor-official-docs`
- 확인할 주장: 정규화는 중복 데이터를 제거하고 데이터 의존성을 합리적으로 두도록 테이블을 조직하는 과정이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:47+00:00) 키워드 {"normalization": true, "redundant": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `normalization:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 6. `n-plus-one:mcq:concept-v1` — N+1 쿼리
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`n-plus-one:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `644731e02b2df1f72711de238b5590bdc3e674be2e027e81344ed112222a6e87`

**질문**: N+1 쿼리 문제를 가장 알맞게 설명한 것은?

1. 한 쿼리가 N+1개의 테이블을 한꺼번에 조인하는 구조의 설계
2. 목록을 1번 조회한 뒤 각 항목의 연관 데이터를 쿼리 N번으로 따로 가져오는 비효율 패턴  ← 정답
3. 트랜잭션이 실패하면 N+1번까지 자동으로 다시 시도하는 현상
4. 인덱스를 N개 만들어도 하나가 더 있어야 쓰이는 설계 문제

**설명**: N+1 쿼리는 1번의 목록 조회 뒤 항목마다 추가 쿼리를 N번 실행해 데이터 증가에 따라 왕복 횟수가 늘어나는 패턴입니다.

**채점 기준(rubric)**: 1+N 쿼리 구조, 왕복 횟수 증가, JOIN/일괄 조회/eager loading, 쿼리 로그·개수 측정.

- 근거(공식 문서): [Rails Guides: Active Record Query Interface (eager loading, N+1)](https://guides.rubyonrails.org/active_record_querying.html) · 권위 구분 `official-framework-docs`
- 확인할 주장: 목록 조회 뒤 연관 레코드를 항목마다 따로 조회하면 N+1 쿼리 문제가 생긴다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:48+00:00) 키워드 {"N + 1": true, "N+1": false} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `n-plus-one:mcq:v1`)
- 검토 수정: distractors balanced (length cue)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 7. `cors:mcq:concept-v1` — CORS
- 대상: 기존 서비스 중인 legacy 개념 · 유형 feature · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`cors:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `2d628347075779b28da30fc548302f9911ede0c5a2a967f218fbfae5106a107f`

**질문**: CORS에 대한 설명으로 옳은 것은?

1. 서버가 응답 헤더로 허용할 출처를 알리면 브라우저가 이를 적용해 교차 출처 응답을 스크립트에 허용한다  ← 정답
2. 서버가 아닌 클라이언트 JavaScript가 요청 헤더를 바꿔 브라우저의 교차 출처 정책을 끌 수 있다
3. CORS를 허용해 두면 서버가 사용자 인증(로그인) 검사를 따로 하지 않아도 안전해진다
4. 같은 출처(스킴·호스트·포트가 같은) 요청에도 항상 CORS 헤더 설정이 있어야 응답이 전달된다

**설명**: CORS는 브라우저가 적용하는 정책이며 서버의 허용 응답 헤더로 제어됩니다. 서버 인증을 대체하지 않고, 같은 출처(스킴·호스트·포트 동일) 요청에는 적용되지 않습니다.

**채점 기준(rubric)**: 출처(스킴·호스트·포트), 서버의 허용 헤더, 브라우저 정책, 와일드카드 남용·자격 증명 주의.

- 근거(공식 문서): [MDN: Cross-Origin Resource Sharing (CORS)](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS) · 권위 구분 `official-web-docs`
- 확인할 주장: 서버가 Access-Control-Allow-Origin 등 헤더로 허용 출처를 알리면 브라우저가 교차 출처 접근을 허용한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:49+00:00) 키워드 {"Access-Control-Allow-Origin": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.14 (기존 `cors:mcq:v1`)
- 검토 수정: distractors lengthened to remove correct-is-longest cue
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 8. `event-loop:mcq:concept-v1` — 이벤트 루프
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`event-loop:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `098d9f0868992fa7c3f8e338cdda579e8ebde4380f4c03abd016ae896658951b`

**질문**: 자바스크립트 이벤트 루프의 역할로 옳은 것은?

1. 여러 스레드로 자바스크립트 코드를 병렬 실행한다
2. 모든 비동기 작업을 즉시 동기 방식으로 바꾼다
3. 사용하지 않는 메모리를 해제한다
4. 호출 스택이 비면 대기 중인 콜백을 꺼내 실행한다  ← 정답

**설명**: 자바스크립트는 한 번에 한 작업만 실행하고, 호출 스택이 비면 이벤트 루프가 대기 중인 콜백을 꺼내 실행합니다.

**채점 기준(rubric)**: 단일 스레드, 콜 스택/태스크 큐, 비동기 콜백, 긴 작업 분할·Worker 사용.

- 근거(공식 문서): [MDN: The event loop](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Event_loop) · 권위 구분 `official-web-docs`
- 확인할 주장: 호출 스택이 비면 이벤트 루프가 큐의 다음 작업을 가져와 실행한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:50+00:00) 키워드 {"event loop": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.12 (기존 `event-loop:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 9. `overfitting:mcq:concept-v1` — 과적합
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`overfitting:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `73dd69cf184cf97ff4ad956c0c95ab22c245b0e7640d6c3f136175d9b56efcd4`

**질문**: 머신러닝에서 과적합(overfitting)이란?

1. 학습 데이터가 부족해 학습 점수 자체도 낮은 현상
2. 모델이 학습 데이터의 잡음까지 외워 새 데이터에서 성능이 떨어지는 현상  ← 정답
3. 테스트 데이터가 학습에 포함되어 평가가 부풀려지는 현상
4. 학습 속도가 지나치게 느려지는 현상

**설명**: 과적합은 학습 점수는 높은데 검증·새 데이터 점수가 낮은 상태입니다. 학습 점수도 낮으면 과소적합, 평가용 정보가 학습에 섞이면 데이터 누수입니다.

**채점 기준(rubric)**: 학습-검증 격차, 정규화/데이터 증가/단순화/조기 종료, 검증 설계. 타당한 대안 인정.

- 근거(공식 문서): [scikit-learn: Underfitting vs. Overfitting](https://scikit-learn.org/stable/auto_examples/model_selection/plot_underfitting_overfitting.html) · 권위 구분 `official-library-docs`
- 확인할 주장: 과적합은 모델이 학습 데이터의 잡음까지 학습해 새 데이터에서 일반화하지 못하는 것이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:50+00:00) 키워드 {"overfitting": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `overfitting:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 10. `cross-validation:mcq:concept-v1` — 교차 검증
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`cross-validation:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `df8df76e6efe2d4bbf9a030147a234afc1ac4db297651f5f9f40e39ab7dca3ae`

**질문**: k-겹 교차 검증의 방식은?

1. 테스트 세트를 k번 학습에 사용해 성능을 높이는 방식이다
2. 데이터를 k배로 복제해 한 번에 모두 학습하는 방식이다
3. 데이터를 k개 묶음으로 나눠 번갈아 한 묶음을 검증에 쓰고 결과를 평균한다  ← 정답
4. k번 분할해 본 뒤 가장 좋았던 결과 하나만 보고하는 방식이다

**설명**: 교차 검증은 여러 번 나눠 번갈아 검증하고 평균해 한 번의 분할 우연에 덜 흔들리는 성능 추정을 얻는 방법입니다.

**채점 기준(rubric)**: k개 분할 번갈아 검증, 평균 성능과 분산, 데이터 누수 방지, 시계열은 시간 순서 분할.

- 근거(공식 문서): [scikit-learn: Cross-validation](https://scikit-learn.org/stable/modules/cross_validation.html) · 권위 구분 `official-library-docs`
- 확인할 주장: k-겹 교차 검증은 데이터를 k개로 나눠 번갈아 검증에 쓰고 점수를 평균한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:50+00:00) 키워드 {"k-fold": true, "KFold": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `cross-validation:mcq:v1`)
- 검토 수정: distractors balanced (length cue)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 11. `sql-injection:mcq:concept-v1` — SQL 인젝션
- 대상: 기존 서비스 중인 legacy 개념 · 유형 cause · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`sql-injection:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `f4534c43a33a37e908426fb1edd6f74b0064045f6a5b8b1e10bc1a2adb58ddc6`

**질문**: SQL 인젝션이 발생하는 근본 원인은?

1. 사용자 입력이 SQL 문자열에 그대로 이어 붙어 쿼리 구조로 해석되기 때문  ← 정답
2. DB 접속 비밀번호가 짧아 쉽게 추측되기 때문
3. 서버와 클라이언트가 HTTPS를 쓰지 않아 통신이 노출되기 때문
4. 실행된 쿼리 기록을 로그로 남기기 때문

**설명**: 입력 값이 데이터가 아니라 SQL 구문으로 해석되는 것이 원인이며, 매개변수화 쿼리로 구문과 값을 분리해 막습니다.

**채점 기준(rubric)**: 입력이 구문으로 해석됨, 매개변수화 쿼리, 최소 권한 DB 계정, 허용 목록(정렬 컬럼 등). 이스케이프 단독 의존은 불충분.

- 근거(공식 문서): [OWASP: SQL Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html) · 권위 구분 `security-standards-body`
- 확인할 주장: 입력이 SQL 구문으로 해석되는 것이 원인이며 매개변수화 쿼리로 막는다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:50+00:00) 키워드 {"parameterized": true, "Prepared": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.06 (기존 `sql-injection:mcq:v1`)
- 검토 수정: correct option shortened, distractors lengthened (length cue)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 12. `dns:mcq:concept-v1` — DNS
- 대상: 기존 서비스 중인 legacy 개념 · 유형 purpose · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`dns:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `2b0415d801fda83fda08083d4fc7ab4ff68237f461ea2f8b2b34b1c1d03bba8e`

**질문**: DNS의 기본 역할은?

1. IP 주소를 네트워크 카드의 MAC 주소로 바꿔 준다
2. 통신 내용을 암호화해 도청을 막는다
3. 패킷이 거쳐 갈 경로를 결정한다
4. 사람이 읽는 도메인 이름을 IP 주소로 바꿔 준다  ← 정답

**설명**: DNS는 도메인 이름을 IP 주소로 조회해 주는 분산 이름 시스템입니다. 결과는 TTL 동안 캐시됩니다.

**채점 기준(rubric)**: 도메인→IP 조회, 캐시와 TTL, 이전 전 TTL 축소, 구/신 서버 동시 운영 기간.

- 근거(공식 문서): [RFC 1034 Domain Names - Concepts and Facilities](https://www.rfc-editor.org/rfc/rfc1034.html) · 권위 구분 `standard`
- 확인할 주장: DNS는 도메인 이름을 자원(주소 등)에 대응시키는 분산 이름 시스템이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:51+00:00) 키워드 {"domain name": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `dns:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 13. `tcp-udp:mcq:concept-v1` — TCP와 UDP
- 대상: 기존 서비스 중인 legacy 개념 · 유형 feature · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`tcp-udp:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `a281eadb306e8a5b4cfe1f5330a7406487154bd7ff8660e74f52461021aba386`

**질문**: TCP와 UDP의 대표적 차이로 옳은 것은?

1. TCP는 비연결 방식이고 UDP는 연결 기반 방식이다
2. TCP는 연결을 맺고 순서와 도착을 보장하며, UDP는 비연결이라 이를 스스로 보장하지 않는다  ← 정답
3. TCP와 UDP 모두 순서를 보장하며 UDP만 암호화를 제공한다
4. UDP는 재전송과 순서 보장 기능이 있어 TCP보다 항상 신뢰성이 높다

**설명**: TCP는 연결·순서·재전송으로 신뢰성을 주고, UDP는 단순하고 지연이 작은 대신 손실과 순서 변경을 스스로 처리하지 않습니다.

**채점 기준(rubric)**: 연결/신뢰성/순서 vs 비연결/저지연, 용도별 선택. UDP 위에서 애플리케이션이 신뢰성을 구현하는 대안 인정.

- 근거(공식 문서): [RFC 9293 TCP (and RFC 768 UDP)](https://www.rfc-editor.org/rfc/rfc9293.html) · 권위 구분 `standard`
- 확인할 주장: TCP는 연결 기반 신뢰성 있는 순서 보장 바이트 스트림을 제공하고, UDP는 비연결 데이터그램이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:52+00:00) 키워드 {"reliable": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `tcp-udp:mcq:v1`)
- 검토 수정: correct option shortened/distractors balanced (length cue)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 14. `hash-table:mcq:concept-v1` — 해시 테이블
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`hash-table:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `35cb8381effb9cf3b3dc3b057d6c92c3d7d2240134a4bba3e4a3c8b1ef54a022`

**질문**: 해시 테이블에서 충돌(collision)이란?

1. 같은 키를 두 번 삽입해 오류가 나는 상황
2. 테이블이 가득 차 더 이상 메모리를 할당할 수 없는 상황
3. 서로 다른 키가 같은 위치(버킷)에 대응되는 상황  ← 정답
4. 키가 정렬된 순서와 다르게 저장되는 상황

**설명**: 해시 함수가 서로 다른 키를 같은 위치로 보낼 수 있으며, 체이닝이나 개방 주소법으로 처리합니다.

**채점 기준(rubric)**: 해시 함수→버킷, 평균 O(1), 충돌 처리, 최악 경우와 순서 비보장.

- 근거(공식 문서): [NIST DADS: hash table](https://xlinux.nist.gov/dads/HTML/hashtab.html) · 권위 구분 `government-reference`
- 확인할 주장: 해시 테이블은 해시 함수로 키를 배열 위치에 대응시키는 자료구조이며 충돌이 생길 수 있다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:52+00:00) 키워드 {"hash function": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.08, 정답 보기 유사도 0.0 (기존 `hash-table:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 15. `race-condition:mcq:concept-v1` — 경쟁 상태
- 대상: 기존 서비스 중인 legacy 개념 · 유형 definition · 출처 draft_v1_reviewed · 출제 의도 `concept`
- 현재 기존 MCQ(`race-condition:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `c1364c957d76706b61829ba2097efafe1eb186ee0b29f363102dd69f6aa59555`

**질문**: 경쟁 상태(race condition)란?

1. 두 작업이 서로의 자원을 기다리며 영원히 멈추는 상태
2. 프로그램이 느려지는 일반적인 성능 저하 상태
3. 사용하지 않는 메모리가 해제되지 않고 계속 쌓이는 현상
4. 여러 실행 흐름이 공유 자원에 접근할 때 실행 순서에 따라 결과가 달라지는 버그  ← 정답

**설명**: 경쟁 상태는 비원자적 읽기-수정-쓰기처럼 실행 순서에 결과가 좌우되는 버그입니다. 서로 기다려 멈추는 것은 교착 상태입니다.

**채점 기준(rubric)**: 비원자적 읽기-수정-쓰기, 실행 순서 의존, 락/원자 연산/버전 검사/트랜잭션, 재현 어려움.

- 근거(공식 문서): [Microsoft Learn: Managed threading best practices (race conditions)](https://learn.microsoft.com/en-us/dotnet/standard/threading/managed-threading-best-practices) · 권위 구분 `vendor-official-docs`
- 확인할 주장: 경쟁 상태는 스레드 실행 순서에 결과가 의존하는 버그이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:53+00:00) 키워드 {"race condition": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `race-condition:mcq:v1`)
- 검토 수정: distractors balanced (length cue)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 16. `foreign-key:mcq:concept-v1` — 외래 키
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition+purpose · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`foreign-key:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `59ea79f044003222ff59e03c4d88c8dbdb1e2a995acdc9dd6d144018ed3ce6c4`

**질문**: 외래 키(FOREIGN KEY) 제약의 역할은?

1. 한 테이블 열의 값이 다른 테이블에 실제로 존재하는 행의 값과 일치하도록 DB가 강제한다  ← 정답
2. 한 테이블 안에서 같은 값을 가진 행이 둘 이상 생기지 않게 한다
3. 조회할 때 해당 열을 빠르게 찾을 수 있도록 정렬된 자료구조를 만든다
4. 해당 열에 NULL 값이 저장되지 못하게 막는다

**설명**: 외래 키는 자식 테이블의 값이 부모 테이블에 존재하는 값만 가리키도록 DB가 검사해 참조 무결성을 지킵니다. 중복 금지는 UNIQUE, 빠른 조회는 인덱스, NULL 금지는 NOT NULL의 역할입니다.

**채점 기준(rubric)**: 참조 무결성과 부모-자식 관계. UNIQUE/인덱스/NOT NULL과의 구분.

- 근거(공식 문서): [PostgreSQL docs: Constraints (Foreign Keys)](https://www.postgresql.org/docs/current/ddl-constraints.html) · 권위 구분 `official-product-docs`
- 확인할 주장: 외래 키는 열의 값이 다른 테이블의 어떤 행의 값과 일치하도록 하며 참조 무결성을 유지한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:53+00:00) 키워드 {"referential integrity": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.06, 정답 보기 유사도 0.0 (기존 `foreign-key:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 17. `query-plan:mcq:concept-v1` — 실행 계획
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`query-plan:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `abd34b265a7fec53da63b66762e0286c7e7fb696951e5b317462df7081ee5dad`

**질문**: 데이터베이스에서 EXPLAIN으로 확인하는 실행 계획(query plan)이 보여 주는 것은?

1. 쿼리가 반환하는 실제 데이터 행과 각 열의 평균값
2. 옵티마이저가 고른 스캔 방식·조인 방법 같은 처리 단계와 추정 비용  ← 정답
3. 테이블에 정의된 제약 조건과 인덱스의 전체 목록
4. 쿼리를 마지막으로 실행한 사용자와 실행 시각 기록

**설명**: 실행 계획은 옵티마이저가 쿼리를 어떻게 실행할지(순차 스캔·인덱스 스캔, 조인 방식 등)와 그 추정 비용을 트리로 보여 줍니다. 결과 데이터가 아니라 실행 방법에 대한 정보입니다.

**채점 기준(rubric)**: 실행 계획은 결과가 아니라 실행 방법·추정 비용이라는 점. 인덱스 사용 여부 확인 목적.

- 근거(공식 문서): [PostgreSQL docs: Using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html) · 권위 구분 `official-product-docs`
- 확인할 주장: EXPLAIN은 쿼리 계획(스캔 방식, 조인, 추정 비용)을 보여 준다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:54+00:00) 키워드 {"query plan": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `query-plan:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 18. `btree-index:mcq:concept-v1` — B-tree 인덱스
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 feature · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`btree-index:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `51c1f3d30d089c06fc0a9c5e65d4c3dbd7bd59212b420b5cfaccbfc464f839e4`

**질문**: B-tree 인덱스의 특징으로 옳은 것은?

1. 키를 해시 값으로만 저장해 같음(=) 비교 외에는 사용할 수 없다
2. 키를 정렬하지 않고 저장하므로 범위 조건에서는 테이블 전체를 읽어야 한다
3. 키를 정렬된 균형 트리로 유지해 같음 비교와 범위(<, >, BETWEEN) 조회에 쓸 수 있다  ← 정답
4. 문자열 열에만 만들 수 있고 숫자 열에는 만들 수 없다

**설명**: B-tree 인덱스는 정렬 가능한 키를 균형 트리로 유지해 같음 비교뿐 아니라 범위 조회와 정렬된 순서 읽기에도 쓰입니다. 같음 비교 전용은 해시 인덱스의 특징입니다.

**채점 기준(rubric)**: 정렬된 키, 같음·범위 조회, 해시 인덱스와의 구분.

- 근거(공식 문서): [PostgreSQL docs: Index Types (B-tree)](https://www.postgresql.org/docs/current/indexes-types.html) · 권위 구분 `official-product-docs`
- 확인할 주장: B-tree는 정렬 가능한 데이터의 같음·범위 질의를 처리할 수 있다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:55+00:00) 키워드 {"range queries": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.17, 정답 보기 유사도 0.0 (기존 `btree-index:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 19. `composite-index:mcq:concept-v1` — 복합 인덱스
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 feature · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`composite-index:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `3120ac628d79ce3f668a13a4d8de16b2a7ffcabb07b1c74fd43ccac75fec4515`

**질문**: (a, b, c) 순서로 만든 복합(multicolumn) B-tree 인덱스에 대한 설명으로 옳은 것은?

1. 컬럼 순서는 성능에 영향이 없어 (c, b, a) 순서로 만든 인덱스와 항상 같다
2. b와 c에만 조건이 있는 질의가 a에 조건이 있는 질의보다 항상 더 효율적이다
3. 세 컬럼을 하나의 문자열로 합쳐 같음 비교에만 쓸 수 있다
4. 앞쪽(왼쪽) 컬럼인 a부터 조건이 걸릴 때 가장 효율적으로 사용된다  ← 정답

**설명**: 복합 B-tree 인덱스는 컬럼 순서대로 정렬되므로 선행(왼쪽) 컬럼에 조건이 있을 때 가장 효율적입니다. 컬럼 순서는 질의 패턴에 맞춰 정해야 합니다.

**채점 기준(rubric)**: 컬럼 순서와 왼쪽 접두사(leading column) 규칙.

- 근거(공식 문서): [PostgreSQL docs: Multicolumn Indexes](https://www.postgresql.org/docs/current/indexes-multicolumn.html) · 권위 구분 `official-product-docs`
- 확인할 주장: 다중 컬럼 B-tree는 선행(가장 왼쪽) 컬럼에 제약이 있을 때 가장 효율적이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:56+00:00) 키워드 {"leading": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.05, 정답 보기 유사도 0.0 (기존 `composite-index:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 20. `mvcc:mcq:concept-v1` — MVCC
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition+feature · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`mvcc:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `7bdbdd86e50b3b2aa0c70cf7c155c31f4692aa91fb00566c3c67de45f8f7dbfa`

**질문**: MVCC(다중 버전 동시성 제어)의 특징으로 옳은 것은?

1. 행의 여러 버전을 유지해 각 트랜잭션이 스냅샷을 읽으므로, 일반적으로 읽기와 쓰기가 서로를 막지 않는다  ← 정답
2. 모든 읽기에 행 단위 배타 락을 걸어 다른 트랜잭션의 읽기와 쓰기를 모두 기다리게 한다
3. 한 번에 하나의 트랜잭션만 실행하도록 모든 트랜잭션을 한 줄로 세워 동시 실행을 없앤다
4. 쓰기가 일어나면 이전 버전을 즉시 영구 삭제해 모든 트랜잭션이 항상 최신 값만 보게 만든다

**설명**: MVCC는 행의 여러 버전을 유지해 각 트랜잭션이 일관된 스냅샷을 읽게 하므로 일반 읽기와 쓰기가 서로 락으로 기다리지 않습니다. 같은 행을 동시에 수정하는 쓰기끼리는 여전히 충돌하고 대기할 수 있습니다.

**채점 기준(rubric)**: 스냅샷 읽기, 읽기/쓰기 비차단. 쓰기-쓰기 충돌은 여전히 존재.

- 근거(공식 문서): [PostgreSQL docs: MVCC Introduction](https://www.postgresql.org/docs/current/mvcc-intro.html) · 권위 구분 `official-product-docs`
- 확인할 주장: MVCC에서 읽기는 쓰기를 막지 않고 쓰기는 읽기를 막지 않는다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:56+00:00) 키워드 {"never block": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.12, 정답 보기 유사도 0.09 (기존 `mvcc:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 21. `transaction-isolation:mcq:concept-v1` — 트랜잭션 격리 수준
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`transaction-isolation:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `2e6a0622eb1706cbf3d20492e933a3ed4a4fbcf567970d067e1663ea022fcb7b`

**질문**: 트랜잭션 격리 수준(isolation level)이 정하는 것은?

1. 트랜잭션 결과가 디스크에 영구 저장되는 속도와 그 시점을 정하는 설정
2. 동시 트랜잭션끼리 서로의 변경을 어디까지 볼 수 있는지(이상 현상 허용 범위)  ← 정답
3. 하나의 트랜잭션에 포함할 수 있는 SQL 문의 최대 개수와 최대 실행 시간
4. 커밋된 데이터가 시스템 장애가 난 뒤에도 그대로 유지되는 정도

**설명**: 격리 수준은 동시 트랜잭션이 서로의 중간·변경 결과를 어디까지 관찰할 수 있는지, 즉 더티 리드·반복 불가능 읽기·팬텀 같은 이상 현상을 어느 정도 허용할지를 정합니다. 장애 후 유지는 지속성(durability)의 몫입니다.

**채점 기준(rubric)**: 이상 현상(더티 리드, 반복 불가능 읽기, 팬텀)과 격리 수준의 관계. 지속성과 구분.

- 근거(공식 문서): [PostgreSQL docs: Transaction Isolation](https://www.postgresql.org/docs/current/transaction-iso.html) · 권위 구분 `official-product-docs`
- 확인할 주장: 격리 수준은 동시 트랜잭션 사이에 허용되는 현상(dirty read, nonrepeatable read, phantom read 등)을 정의한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:57+00:00) 키워드 {"phantom read": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.13, 정답 보기 유사도 0.0 (기존 `transaction-isolation:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 22. `db-deadlock:mcq:concept-v1` — DB 교착 상태
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`db-deadlock:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `bf6cfde5d635c28dbe3e856a85af677d44667921c5b82bfdb7ab23a35eb5787c`

**질문**: 데이터베이스 교착 상태(deadlock)란?

1. 쿼리가 너무 오래 걸려 클라이언트 쪽에서 타임아웃이 발생한 상태
2. 한 트랜잭션이 잡은 락 때문에 다른 트랜잭션이 잠시 기다리는 일반적인 락 대기
3. 둘 이상의 트랜잭션이 서로 상대가 가진 락을 기다려 어느 쪽도 진행하지 못하는 순환 대기 상태  ← 정답
4. 커밋하지 않은 트랜잭션이 연결 종료 때문에 롤백되는 상태

**설명**: 교착 상태는 트랜잭션들이 서로 상대가 가진 락을 기다리는 순환 대기로, 외부 개입 없이는 풀리지 않아 DB가 한쪽을 중단시킵니다. 한쪽이 끝나면 풀리는 일반 락 대기와는 다릅니다.

**채점 기준(rubric)**: 순환 대기와 일반 락 대기의 구분, DB의 교착 감지·한쪽 중단.

- 근거(공식 문서): [PostgreSQL docs: Explicit Locking (Deadlocks)](https://www.postgresql.org/docs/current/explicit-locking.html) · 권위 구분 `official-product-docs`
- 확인할 주장: 교착 상태는 둘 이상의 트랜잭션이 각자 상대가 원하는 락을 쥐고 있는 상황이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:58+00:00) 키워드 {"deadlock": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.17, 정답 보기 유사도 0.0 (기존 `db-deadlock:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 23. `api-pagination:mcq:concept-v1` — API 페이지네이션
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`api-pagination:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `85d984bb48c207939c88ed3f0556fb0178ec66de280e63053eafe5b03accbab0`

**질문**: 목록 API가 offset=40, limit=20 요청을 받았을 때의 의미는?

1. 40번째 항목 하나를 20번 반복해서 반환한다
2. 마지막으로 받은 항목의 ID가 40인 다음 항목부터 20개를 반환한다
3. 40번째 페이지의 20번째 항목 하나만 반환한다
4. 앞쪽 40개 항목을 건너뛰고 그다음 20개 항목을 반환한다  ← 정답

**설명**: offset은 결과의 앞쪽에서 건너뛸 항목 수, limit는 가져올 최대 개수입니다. 마지막으로 본 항목을 기준으로 다음을 가져오는 방식은 offset이 아니라 cursor(키셋) 방식입니다.

**채점 기준(rubric)**: offset=건너뛸 개수, limit=가져올 개수. cursor 방식과의 구분.

- 근거(공식 문서): [PostgreSQL docs: LIMIT and OFFSET](https://www.postgresql.org/docs/current/queries-limit.html) · 권위 구분 `official-product-docs`
- 확인할 주장: OFFSET은 앞쪽 행을 건너뛰고, LIMIT은 반환 행 수를 제한한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:57:59+00:00) 키워드 {"OFFSET": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.06, 정답 보기 유사도 0.0 (기존 `api-pagination:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 24. `retry-backoff:mcq:concept-v1` — 재시도와 지수 백오프
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`retry-backoff:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `32bf14e8922e62e542ce9b40252315efe977dbaf1583eb654098e325a695f778`

**질문**: 재시도에서 지수 백오프(exponential backoff)란?

1. 실패하면 지연 없이 같은 간격으로 계속 즉시 재시도하는 방식
2. 재시도할 때마다 대기 시간을 지수적으로(예: 1초, 2초, 4초…) 늘려 가는 방식  ← 정답
3. 실패한 요청을 영구히 버리고 다시는 보내지 않는 방식
4. 재시도마다 동시에 보내는 요청 수를 두 배로 늘리는 방식

**설명**: 지수 백오프는 실패가 반복될수록 재시도 간격을 지수적으로 늘려 과부하를 키우지 않게 하는 방식입니다. 대기 시간에 무작위 값(지터)을 더하면 여러 클라이언트가 같은 순간에 몰리는 것을 줄일 수 있습니다.

**채점 기준(rubric)**: 대기 시간의 지수적 증가, 지터(무작위 편차)의 목적, 재시도 횟수 상한.

- 근거(공식 문서): [Google Cloud: Retry strategy (exponential backoff with jitter)](https://cloud.google.com/storage/docs/retry-strategy) · 권위 구분 `vendor-official-docs`
- 확인할 주장: 지수 백오프는 재시도 간격을 지수적으로 늘리고 지터를 더한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:00+00:00) 키워드 {"exponential backoff": true, "jitter": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `retry-backoff:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 25. `async-await:mcq:concept-v1` — async/await
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`async-await:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `5dbc6f5f8badcfdf52c84d438805455c9f951cdebdaca52bf397f01caffbd5d1`

**질문**: JavaScript에서 async 함수를 호출하면 무엇이 반환되는가?

1. 항상 Promise (일반 값을 return해도 Promise로 감싸진다)  ← 정답
2. 함수 본문에서 return한 값이 가공 없이 그대로 반환된다
3. await를 만나기 전까지 계산된 값들을 모은 배열이 반환된다
4. Promise가 아니라 작업 완료 시 호출되는 콜백 함수가 반환된다

**설명**: async 함수는 항상 Promise를 반환하며, return한 일반 값은 그 값으로 이행되는 Promise로 감싸집니다. await는 Promise가 확정될 때까지 그 async 함수의 실행을 일시 중단합니다.

**채점 기준(rubric)**: async는 항상 Promise 반환, await는 확정까지 대기.

- 근거(공식 문서): [MDN: async function](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Statements/async_function) · 권위 구분 `official-web-docs`
- 확인할 주장: async 함수는 항상 Promise를 반환하고 await는 Promise 확정까지 실행을 일시 중단한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:01+00:00) 키워드 {"Promise": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.07 (기존 `async-await:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 26. `react-effects:mcq:concept-v1` — React Effect
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`react-effects:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `f2ebe4aa6a8fcc5a9cbf40b9fe012c0d61df3915b3264d5af29cf75388086fb6`

**질문**: useEffect의 의존성 배열(dependency array)이 하는 일은?

1. Effect 안에서 접근할 수 있는 변수를 제한하는 접근 제어 목록이다
2. 컴포넌트가 다시 렌더링되는 횟수를 제한한다
3. 배열에 넣은 값을 컴포넌트의 state로 자동 저장한다
4. 이전 렌더와 비교해 값이 바뀐 경우에만 Effect를 다시 실행하도록 React에 알려 준다  ← 정답

**설명**: 의존성 배열은 Effect가 읽는 반응형 값을 나열하며, React는 렌더마다 이전 값과 비교해 달라진 경우에만 Effect를 정리 후 다시 실행합니다. 렌더 횟수를 제한하거나 state를 저장하지는 않습니다.

**채점 기준(rubric)**: 의존성 비교와 Effect 재실행 시점. 렌더 횟수/state와의 구분.

- 근거(공식 문서): [React docs: useEffect](https://react.dev/reference/react/useEffect) · 권위 구분 `official-framework-docs`
- 확인할 주장: 의존성 값을 이전 값과 비교해 달라졌을 때 Effect를 다시 실행한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:02+00:00) 키워드 {"dependencies": true, "Object.is": true} — fetched with curl (python TLS chain error) · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `react-effects:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 27. `feature-scaling:mcq:concept-v1` — 특성 스케일링
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 purpose · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`feature-scaling:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `ba46aad6e21ee6338202d1ee92d962e56de9503150036cf73d0060fad5766678`

**질문**: 머신러닝에서 특성 스케일링(표준화, Min-Max 등)을 하는 주된 목적은?

1. 결측치를 평균값 등으로 자동으로 채워 넣기 위해서
2. 학습 데이터 파일의 크기를 줄여 저장 공간을 아끼기 위해서
3. 단위·범위가 다른 특성이 값의 크기 때문에 학습을 좌우하지 않도록 비슷한 척도로 맞추기 위해서  ← 정답
4. 정답 라벨을 모델 입력 특성에 포함시켜 학습을 쉽게 만들기 위해서

**설명**: 스케일링은 단위와 값의 범위가 다른 특성을 비슷한 척도로 맞춰, 값이 큰 특성이 학습을 지배하거나 최적화가 불안정해지는 것을 줄입니다. 스케일러는 학습 데이터로만 맞춰야 누수가 없습니다.

**채점 기준(rubric)**: 목적은 척도 통일, 결측치·압축과 무관. fit은 학습 데이터에만.

- 근거(공식 문서): [scikit-learn: Preprocessing data (standardization)](https://scikit-learn.org/stable/modules/preprocessing.html) · 권위 구분 `official-library-docs`
- 확인할 주장: 표준화는 많은 추정기의 일반적 요구이며 큰 분산의 특성이 학습을 지배할 수 있다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:02+00:00) 키워드 {"Standardization": true, "dominate": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `feature-scaling:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 28. `class-imbalance:mcq:concept-v1` — 클래스 불균형
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`class-imbalance:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `ff099a3c3600afd0b7c6e4325e3a8b04d14be9a7339147d6f6e47360a1c569a1`

**질문**: 머신러닝에서 클래스 불균형(class imbalance)이란?

1. 특성(feature)의 개수가 샘플 수보다 훨씬 많은 상태
2. 클래스별 샘플 수 차이가 커서 한 클래스가 다른 클래스보다 훨씬 적은 데이터 분포  ← 정답
3. 학습 데이터와 테스트 데이터의 크기가 서로 다른 상태
4. 정답 라벨의 일부가 잘못 붙어 있는 상태

**설명**: 클래스 불균형은 소수 클래스의 샘플이 다수 클래스보다 훨씬 적은 분포입니다. 이때는 다수 클래스만 맞혀도 정확도가 높게 나올 수 있어 재현율·정밀도·균형 정확도 같은 지표를 함께 봐야 합니다.

**채점 기준(rubric)**: 클래스 비율 불균형 정의, 정확도 착시와 대체 지표.

- 근거(공식 문서): [scikit-learn: Metrics and scoring (balanced accuracy for imbalanced data)](https://scikit-learn.org/stable/modules/model_evaluation.html) · 권위 구분 `official-library-docs`
- 확인할 주장: 불균형 데이터에서는 균형 정확도 등 대체 지표가 쓰인다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:02+00:00) 키워드 {"imbalanced": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `class-imbalance:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 29. `queue:mcq:concept-v1` — 큐
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`queue:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `6d0a97430ff5a0fcb87a74e84df57bb6a8577a7f73068e3031414b2979515172`

**질문**: 큐(queue) 자료구조의 기본 규칙은?

1. 먼저 들어온 항목이 먼저 나오는 FIFO(선입선출)  ← 정답
2. 나중에 들어온 항목이 먼저 나오는 LIFO(후입선출)
3. 항목의 키를 해시해 저장 위치를 정하는 규칙
4. 항상 정렬된 순서를 유지하며 중간에 끼워 넣는 규칙

**설명**: 큐는 한쪽 끝으로 넣고(enqueue) 반대쪽 끝에서 꺼내는(dequeue) FIFO 구조입니다. 나중에 넣은 것이 먼저 나오는 것은 스택(LIFO)입니다.

**채점 기준(rubric)**: FIFO와 스택(LIFO)의 구분.

- 근거(공식 문서): [Python docs: Using Lists as Queues (FIFO)](https://docs.python.org/3/tutorial/datastructures.html) · 권위 구분 `official-language-docs`
- 확인할 주장: 큐는 먼저 추가된 요소가 먼저 꺼내지는 first-in, first-out 구조이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:03+00:00) 키워드 {"first-in, first-out": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `queue:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 30. `linked-list:mcq:concept-v1` — 연결 리스트
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`linked-list:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `80d4613bf675f8573a19afaa309a797891701ac044c2bb896f9119b371a5c25d`

**질문**: 연결 리스트(linked list)의 구조로 옳은 것은?

1. 모든 원소가 연속된 메모리에 놓여 인덱스로 O(1)에 접근한다
2. 키를 해시해 위치를 정하는 구조다
3. 부모가 최대 두 개의 자식을 가지는 계층 구조다
4. 각 노드가 값과 다음 노드를 가리키는 참조(포인터)를 가지며 노드들이 참조로 이어진 구조다  ← 정답

**설명**: 연결 리스트는 각 노드가 값과 다음(이중 연결이면 이전) 노드에 대한 참조를 가지며 참조를 따라 순회하는 구조입니다. 연속 메모리와 인덱스 접근은 배열의 특징입니다.

**채점 기준(rubric)**: 노드·포인터 구조. 배열(연속 메모리)과의 구분.

- 근거(공식 문서): [NIST DADS: linked list](https://xlinux.nist.gov/dads/HTML/linkedList.html) · 권위 구분 `government-reference`
- 확인할 주장: 연결 리스트는 각 항목이 다음 항목으로의 링크를 가지는 리스트이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:03+00:00) 키워드 {"link": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.25, 정답 보기 유사도 0.03 (기존 `linked-list:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 31. `atomic-operation:mcq:concept-v1` — 원자적 연산
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`atomic-operation:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `4a1f08477870c73396443802f2d2742566a4f818621d01db387a2c3794c284da`

**질문**: 원자적(atomic) 연산이란?

1. 단일 스레드 프로그램에서만 사용할 수 있는 연산
2. 여러 단계로 나뉘어 있어 중간 상태가 다른 스레드에 그대로 보이는 연산
3. 다른 스레드가 중간 상태를 볼 수 없는, 쪼갤 수 없는 하나의 연산으로 관찰되는 연산  ← 정답
4. 반드시 운영체제 시스템 콜을 통해서만 실행되는 연산

**설명**: 원자적 연산은 다른 스레드에게 일부만 실행된 중간 상태가 보이지 않고 한 번에 일어난 것으로 관찰되는 불가분 연산입니다. count += 1처럼 읽기·더하기·쓰기로 나뉘는 연산은 기본적으로 원자적이지 않을 수 있습니다.

**채점 기준(rubric)**: 불가분성, 중간 상태 비가시성. 락 없는 갱신 맥락.

- 근거(공식 문서): [cppreference: std::atomic](https://en.cppreference.com/w/cpp/atomic/atomic) · 권위 구분 `official-reference`
- 확인할 주장: 원자 객체의 접근은 데이터 레이스 없이 서로 다른 스레드에서 이루어질 수 있다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:04+00:00) 키워드 {"data race": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.06 (기존 `atomic-operation:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 32. `optimistic-locking:mcq:concept-v1` — 낙관적 락
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`optimistic-locking:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `08aa67e4ee918dd7a972b7a950cc504afab8d037416096b27938331d1ff5dc97`

**질문**: 낙관적 락(optimistic locking)의 기본 아이디어는?

1. 읽는 즉시 해당 행에 배타 락을 걸어 다른 트랜잭션의 접근을 끝날 때까지 모두 막는다
2. 충돌이 드물다고 보고 락 없이 작업한 뒤, 저장할 때 버전 번호 등으로 그사이 값이 바뀌었는지 확인해 충돌을 감지한다  ← 정답
3. 동시에 수정이 일어나도 아무 검사 없이 나중에 쓴 쪽이 조용히 덮어쓰게 둔다
4. 모든 트랜잭션을 한 줄로 세워 한 번에 하나씩만 차례로 실행한다

**설명**: 낙관적 락은 락을 오래 잡지 않고 작업한 뒤 저장 시점에 버전 등으로 충돌을 검사해, 충돌이면 재시도하거나 오류로 알립니다. 검사 없이 덮어쓰면 갱신 손실이 생기며, 읽자마자 막는 것은 비관적 락입니다.

**채점 기준(rubric)**: 충돌 감지(버전 검사), 비관적 락·마지막 쓰기 승리와의 구분.

- 근거(공식 문서): [Microsoft Learn: EF Core concurrency conflicts (optimistic concurrency)](https://learn.microsoft.com/en-us/ef/core/saving/concurrency) · 권위 구분 `vendor-official-docs`
- 확인할 주장: 낙관적 동시성은 충돌이 드물다고 가정하고 저장 시 충돌을 감지한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:05+00:00) 키워드 {"optimistic concurrency": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.07, 정답 보기 유사도 0.0 (기존 `optimistic-locking:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 33. `os-process:mcq:concept-v1` — 프로세스와 CPU 가상화
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`os-process:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `87be36ae6a654e438cc814cefc518585b1db13fe637ede906115a6aa9bd62c0a`

**질문**: 프로세스와 스레드의 관계로 옳은 것은?

1. 스레드는 프로세스보다 큰 단위여서 하나의 스레드가 여러 프로세스를 포함한다
2. 같은 프로세스의 스레드들은 각자 서로 완전히 분리된 주소 공간을 가진다
3. 프로세스와 스레드는 같은 말이며 둘 사이에 구조적인 차이가 없다
4. 프로세스는 실행 중인 프로그램이고, 그 스레드들은 주소 공간을 공유하되 각자 PC와 스택을 가진다  ← 정답

**설명**: 프로세스는 실행 중인 프로그램이며, 한 프로세스 안의 스레드들은 주소 공간(코드·힙)을 공유하지만 각자 프로그램 카운터, 레지스터, 스택을 가집니다. 그래서 스레드끼리는 데이터를 쉽게 공유하지만 동기화가 필요합니다.

**채점 기준(rubric)**: 프로세스=실행 중 프로그램, 스레드=프로세스 내부 실행 흐름, 주소 공간 공유.

- 근거(공식 문서): [OSTEP: Concurrency - an introduction (threads)](https://pages.cs.wisc.edu/~remzi/OSTEP/threads-intro.pdf) · 권위 구분 `university-textbook`
- 확인할 주장: 스레드는 주소 공간을 공유하면서 각자 PC·레지스터·스택을 가진다.
- 자동 URL 확인: `fetched_no_keyword` (HTTP 200, 2026-12-07T05:58:05+00:00) 키워드 {"address space": false} — keyword grep of a binary PDF is unreliable; superseded by agent_source_comparison (still not human verification) · 사람 확인: **미확인**
- AI 직접 원문 대조(2026-12-07T06:16:04+00:00, 사람 승인 아님): 일치
  - 접근: https://pages.cs.wisc.edu/~remzi/OSTEP/threads-intro.pdf (HTTP 200, PDF, text extracted with pdftotext); https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-intro.pdf (HTTP 200, PDF)
  - 근거 발췌:
    - threads-intro: "each thread is very much like a separate process, except for one difference: they share the same address space and thus can access the same data."
    - threads-intro: "It has a program counter (PC)... Each thread has its own private set of registers"; context switch between threads: "the address space remains the same".
    - threads-intro: "Instead of a single stack in the address space, there will be one per thread."
    - cpu-intro: "The definition of a process, informally, is quite simple: it is a running program."
  - 결과: claim matches source; question text unchanged. The earlier fetched_no_keyword was an artifact of keyword-grepping a binary PDF, not a content mismatch.
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.05 (기존 `os-process:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 34. `genai-subword:mcq:concept-v1` — 서브워드 토큰
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`genai-subword:mcq:v1`) 의도 태그: `understanding` (교체하지 않고 유지)
- content_sha256: `1d0acf1f57462c77084a50e96f86d0247dcc9489bc9a931df13b56ab60889220`

**질문**: BPE 같은 서브워드 토큰화에서 토큰은 어떤 단위인가?

1. 항상 띄어쓰기로 구분되는 완전한 단어 하나
2. 단어보다 작고 글자보다 클 수 있는, 자주 나타나는 글자 조각  ← 정답
3. 항상 알파벳이나 한글 음절 같은 글자 하나
4. 항상 마침표로 끝나는 문장 하나 전체

**설명**: 서브워드 토큰은 단어와 글자 사이의 조각으로, 자주 나오는 조각은 하나의 토큰으로 두고 드문 단어는 여러 조각으로 나눕니다. 그래서 어휘 크기를 제한하면서도 처음 보는 단어를 표현할 수 있습니다.

**채점 기준(rubric)**: 단어와 글자 사이의 단위, 어휘 크기 제한과 미등록어 처리.

- 근거(공식 문서): [Sennrich et al. 2016: Neural Machine Translation of Rare Words with Subword Units](https://arxiv.org/abs/1508.07909) · 권위 구분 `peer-reviewed-paper`
- 확인할 주장: 드문 단어와 미등록 단어를 서브워드 단위의 열로 표현한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:07+00:00) 키워드 {"subword": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.08, 정답 보기 유사도 0.0 (기존 `genai-subword:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 35. `sql-join:mcq:concept-v1` — SQL JOIN
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`sql-join:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `267caa14d6305bf24cf25165d9b5fd79b3a986ecb63696e54f6b131151478145`

**질문**: INNER JOIN과 LEFT JOIN의 차이로 옳은 것은?

1. INNER JOIN은 조인 조건을 만족하는 행만 반환하고, LEFT JOIN은 왼쪽 테이블의 모든 행을 반환하되 짝이 없으면 오른쪽 열을 NULL로 채운다  ← 정답
2. INNER JOIN은 두 테이블의 모든 행을 반환하고, LEFT JOIN은 조건을 만족하는 행만 반환한다
3. LEFT JOIN은 오른쪽 테이블의 모든 행을 항상 보존하고 왼쪽에 짝이 없으면 NULL로 채운다
4. 두 조인은 항상 같은 결과를 내며 표기만 다르다

**설명**: INNER JOIN은 ON 조건이 맞는 행 쌍만 결과에 남기고, LEFT JOIN은 왼쪽 테이블의 모든 행을 보존하면서 짝이 없는 행의 오른쪽 열을 NULL로 채웁니다. 오른쪽 행을 모두 보존하는 것은 RIGHT JOIN입니다.

**채점 기준(rubric)**: INNER는 일치하는 행만, LEFT는 왼쪽 전체 보존 + NULL. RIGHT JOIN과 구분.

- 근거(공식 문서): [PostgreSQL docs: Table Expressions (joined tables)](https://www.postgresql.org/docs/current/queries-table-expressions.html) · 권위 구분 `official-product-docs`
- 확인할 주장: INNER JOIN은 조건을 만족하는 쌍만, LEFT OUTER JOIN은 왼쪽 행을 보존하고 NULL로 채운다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:07+00:00) 키워드 {"LEFT OUTER JOIN": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.05 (기존 `sql-join:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 36. `unique-constraint:mcq:concept-v1` — UNIQUE 제약
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 purpose · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`unique-constraint:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `965f85d129ed43db6d644da4f4eaefe1837363e492aa136893ea4eb34d1c6543`

**질문**: UNIQUE 제약의 역할은?

1. 해당 열에 NULL이 저장되지 못하게 막아 값을 반드시 채우게 한다
2. 다른 테이블에 실제로 존재하는 값만 저장하도록 강제한다
3. 지정한 열(또는 열 조합)의 값이 여러 행에서 중복되지 않도록 강제한다  ← 정답
4. 열의 값을 항상 오름차순으로 정렬해 물리적으로 저장한다

**설명**: UNIQUE 제약은 지정한 열(또는 열 조합)의 값이 여러 행에 중복되지 못하게 DB가 보장합니다. 참조 존재 검사는 외래 키, NULL 금지는 NOT NULL의 역할입니다.

**채점 기준(rubric)**: 중복 금지 보장. 외래 키/NOT NULL과의 구분.

- 근거(공식 문서): [PostgreSQL docs: Constraints (Unique)](https://www.postgresql.org/docs/current/ddl-constraints.html) · 권위 구분 `official-product-docs`
- 확인할 주장: 유니크 제약은 열 또는 열 그룹의 값이 모든 행에서 고유함을 보장한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:08+00:00) 키워드 {"unique among all the rows": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `unique-constraint:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 37. `api-idempotency-key:mcq:concept-v1` — 멱등성 키
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`api-idempotency-key:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `cdeb0640007ec44fdbcbb59d2da00d8af6e39b5463ba101db91835fdf91b5c03`

**질문**: API의 멱등성 키(Idempotency-Key)란?

1. API 호출 횟수를 제한하려고 서버가 클라이언트별로 발급해 주는 요율 제한용 토큰 값
2. 사용자를 인증하려고 로그인에 성공한 뒤 서버가 발급해 주는 세션 유지용 값
3. 응답 본문을 전송 중에 암호화하는 데 쓰려고 양쪽이 미리 공유해 두는 대칭 키 값
4. 요청마다 클라이언트가 붙이는 고유 값으로, 서버가 재전송된 같은 요청을 알아보게 하는 값  ← 정답

**설명**: 멱등성 키는 클라이언트가 요청마다 보내는 고유 값이며, 서버가 키별 처리 결과를 기억해 같은 키로 다시 온 요청을 새 작업이 아닌 재시도로 취급합니다. 인증이나 요율 제한, 암호화를 위한 값이 아닙니다.

**채점 기준(rubric)**: 고유 키 기반 중복 요청 식별. 인증 토큰/요율 제한과 구분.

- 근거(공식 문서): [Stripe API docs: Idempotent requests](https://docs.stripe.com/api/idempotent_requests) · 권위 구분 `vendor-official-docs`
- 확인할 주장: 멱등성 키로 같은 작업을 우발적으로 두 번 수행하지 않고 안전하게 재시도한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:09+00:00) 키워드 {"idempotency": true} · 사람 확인: **미확인**
- AI 직접 원문 대조(2026-12-07T06:16:04+00:00, 사람 승인 아님): 일치
  - 접근: https://docs.stripe.com/api/idempotent_requests (HTTP 200, text extracted)
  - 근거 발췌:
    - "A client generates an idempotency key, which is a unique key that the server uses to recognize subsequent retries of the same request."
    - "Stripe saves the status code and body of the first request made for any given idempotency key" (API v1); example header "Idempotency-Key: ..."
    - "The API supports idempotency for safely retrying requests without accidentally performing the same operation twice."
  - 결과: claim matches source. Only option wording changed (length balance); meaning of correct answer and distractors unchanged.
- 수정 메모: Option wording rebalanced (correct answer was 56 chars vs 30-37); no change of meaning.
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.11 (기존 `api-idempotency-key:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 38. `gradient-descent:mcq:concept-v1` — 경사 하강법
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`gradient-descent:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `e18da8a318edcf58b11a5bc8f4e069f62ee0d379adf7e7fde4be65c3134a7f00`

**질문**: 경사 하강법에서 학습률(learning rate)의 의미는?

1. 한 번의 파라미터 갱신에 사용하는 학습 샘플 개수의 설정값
2. 매 반복마다 기울기 반대 방향으로 이동하는 보폭을 정하는 값  ← 정답
3. 모델에 들어 있는 전체 파라미터(가중치)의 총 개수
4. 학습 데이터 전체를 몇 번 반복해서 볼지 정하는 설정값

**설명**: 경사 하강법은 손실이 줄어드는 방향(기울기의 반대)으로 파라미터를 반복 갱신하며, 학습률은 그 한 걸음의 크기를 정합니다. 갱신에 쓰는 샘플 수는 배치 크기, 학습 데이터를 한 바퀴 다 보는 횟수는 에폭의 개념입니다.

**채점 기준(rubric)**: 보폭=학습률. 배치 크기·에폭과 구분.

- 근거(공식 문서): [Google ML Crash Course: Linear regression - Hyperparameters (learning rate, batch size, epochs)](https://developers.google.com/machine-learning/crash-course/linear-regression/hyperparameters) · 권위 구분 `vendor-official-docs`
- 확인할 주장: 학습률은 경사 하강법의 각 단계에서 가중치·편향을 얼마나 크게 바꿀지(보폭)를 정하는 하이퍼파라미터이고, 배치 크기(갱신 전 처리 샘플 수)·에폭(학습 데이터 전체를 한 번 처리하는 횟수)과 구분된다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T06:16:04+00:00) 키워드 {"learning rate": true, "batch size": true, "epoch": true} — replaced prior URL (gradient-descent page does not define learning rate); keyword presence only · 사람 확인: **미확인**
- AI 직접 원문 대조(2026-12-07T06:16:04+00:00, 사람 승인 아님): 일치
  - 접근: https://developers.google.com/machine-learning/crash-course/linear-regression/hyperparameters (HTTP 200); https://developers.google.com/machine-learning/crash-course/linear-regression/gradient-descent (HTTP 200)
  - 근거 발췌:
    - hyperparameters: "The learning rate determines the magnitude of the changes to make to the weights and bias during each step of the gradient descent process."
    - hyperparameters: "the 'small amount' to move in the direction of negative slope refers to the learning rate."
    - hyperparameters: "Batch size is a hyperparameter that refers to the number of examples the model processes before updating its weights and bias."
    - hyperparameters: "an epoch means that the model has processed every example in the training set once."
    - gradient-descent: "Move the weight and bias values a small amount in the direction that reduces loss." (iterative process)
  - 결과: original source URL never mentions learning rate (the earlier no-keyword result was a true miss); source switched to the hyperparameters page. Explanation tightened: epoch is passes over the dataset, not "total iterations".
- 수정 메모: Source URL corrected to the hyperparameters page and epoch wording in the explanation fixed after direct source comparison.
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `gradient-descent:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 39. `authorization:mcq:concept-v1` — 인가
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`authorization:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `9758d6b86e75dcab817152e30872a98633e600d3f9145ca0f25eae457cfab626`

**질문**: 인가(authorization)가 결정하는 것은?

1. 이미 신원이 확인된 주체가 특정 자원이나 동작을 수행해도 되는지  ← 정답
2. 요청자가 주장하는 신원이 진짜인지(로그인 자격 증명이 맞는지)
3. 통신 구간을 암호화할지 여부와 사용할 TLS 버전
4. 비밀번호를 어떤 해시 알고리즘과 솔트로 저장할지

**설명**: 인가는 신원이 확인된 주체가 어떤 자원에 어떤 동작을 해도 되는지를 결정합니다. 신원이 맞는지 확인하는 것은 인증(authentication)이며, 인가는 모든 요청에서 서버가 검사해야 합니다.

**채점 기준(rubric)**: 인증(누구인가)과 인가(무엇을 해도 되는가)의 구분.

- 근거(공식 문서): [OWASP: Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) · 권위 구분 `security-standards-body`
- 확인할 주장: 인가는 요청된 동작이 특정 주체에게 허용되는지 검증하는 과정이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:10+00:00) 키워드 {"authorization": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `authorization:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 40. `secret-management:mcq:concept-v1` — 비밀 정보 관리
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 purpose · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`secret-management:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `4840839e190f12d4fe89b2731a34dfb658b729614f518696211ba754a4004c21`

**질문**: API 키·비밀번호 같은 비밀 값을 다루는 기본 원칙으로 옳은 것은?

1. 편의를 위해 소스 코드에 상수로 넣어 두고 비공개 저장소에 그대로 커밋해 둔다
2. 팀원들이 같은 비밀 값을 메신저로 주고받으며 교체 없이 계속 함께 사용한다
3. 코드와 저장소 밖에서 주입·관리하고, 접근을 최소화하며, 교체·폐기할 수 있게 한다  ← 정답
4. 유출이 걱정되면 base64로 인코딩해서 코드에 그대로 넣어 둔다

**설명**: 비밀 값은 코드와 Git 저장소 밖에서 주입하고, 필요한 주체에게만 접근을 허용하며, 노출에 대비해 교체·폐기할 수 있어야 합니다. base64는 암호화가 아니라 단순 인코딩이라 보호가 되지 않습니다.

**채점 기준(rubric)**: 코드/저장소에 두지 않기, 최소 접근, 교체·폐기 가능. 인코딩≠암호화.

- 근거(공식 문서): [OWASP: Secrets Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html) · 권위 구분 `security-standards-body`
- 확인할 주장: 비밀 값은 코드에 하드코딩하지 않고 중앙에서 관리·교체해야 한다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:11+00:00) 키워드 {"hardcoded": true, "hard-coded": false, "rotation": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.05, 정답 보기 유사도 0.0 (기존 `secret-management:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료

## 41. `dns-caching:mcq:concept-v1` — DNS 캐싱
- 대상: 신규 설치 시 개념 승인 뒤 활성 가능한 개념 · 유형 definition · 출처 new_v2 · 출제 의도 `concept`
- 현재 기존 MCQ(`dns-caching:mcq:v1`) 의도 태그: `practical` (교체하지 않고 유지)
- content_sha256: `b5e3312c4fa8623a18afb6fadb9d32e763762ab6cd9f12df99eb363859586dbf`

**질문**: DNS 레코드의 TTL(Time To Live)이 뜻하는 것은?

1. 리졸버 등이 그 레코드를 캐시해 재사용해도 되는 시간(초)  ← 정답
2. IP 패킷이 거칠 수 있는 최대 라우터 홉 수
3. 도메인 등록이 만료되기까지 남은 기간
4. 이름 서버가 응답하지 않을 때 기다리는 최대 시간

**설명**: DNS 레코드의 TTL은 그 레코드를 캐시해 둘 수 있는 시간(초)입니다. TTL이 길면 조회 부하는 줄지만 변경이 늦게 퍼지고, 짧으면 변경이 빨리 반영되는 대신 조회가 늘어납니다. 홉 수를 제한하는 것은 IP 헤더의 TTL입니다.

**채점 기준(rubric)**: DNS TTL=캐시 허용 시간. IP TTL(홉 수)과 구분. 변경 전파와의 관계.

- 근거(공식 문서): [RFC 1035 Domain Names - Implementation and Specification (TTL)](https://www.rfc-editor.org/rfc/rfc1035.html) · 권위 구분 `standard`
- 확인할 주장: TTL은 자원 레코드를 폐기하기 전에 캐시해도 되는 시간 간격(초)이다.
- 자동 URL 확인: `fetched_keyword_match` (HTTP 200, 2026-12-07T05:58:11+00:00) 키워드 {"may be cached": true} · 사람 확인: **미확인**
- 기존 MCQ와의 중복 점검: 질문 유사도 0.0, 정답 보기 유사도 0.0 (기존 `dns-caching:mcq:v1`)
- 승인 체크: [ ] 질문 명확 [ ] 정답 하나 [ ] 오답이 분명히 틀림 [ ] 설명 정확 [ ] 근거 대조 완료
