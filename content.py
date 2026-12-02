"""Five small, original POC lessons; not imported from or written to existing projects."""
LESSONS = [
    dict(id="transaction", title="트랜잭션", category="Database", note="여러 DB 작업을 하나의 논리적 단위로 묶습니다. 모두 성공하면 커밋하고, 실패하면 롤백합니다. 동시 실행의 격리 수준은 별도로 선택합니다.", question="계좌 이체에서 출금만 저장되는 일을 막으려면?", options=["출금과 입금을 하나의 트랜잭션으로 묶는다", "조회 결과를 캐싱한다", "인덱스를 삭제한다", "프론트엔드에서만 잔액을 확인한다"], correct=0, explanation="출금과 입금의 원자성을 보장해야 합니다. 트랜잭션은 동시성 문제를 무조건 모두 해결하지는 않습니다.", written="트랜잭션의 목적과 커밋·롤백의 차이를 설명해 주세요.", application="동시 계좌 이체가 발생합니다. 트랜잭션과 격리 수준을 어떻게 활용할지 설명해 주세요.", rubric="원자성, 커밋/롤백, 격리 수준과 동시성의 구분. 락/낙관적 동시성 등 타당한 대안 인정."),
    dict(id="http", title="HTTP 멱등성", category="API", note="같은 요청을 여러 번 보내도 의도한 서버 상태 변화가 한 번 보낸 것과 같으면 멱등합니다. 응답 코드까지 같아야 한다는 뜻은 아닙니다.", question="결제 요청이 타임아웃되어 재시도할 때 중복 결제를 막는 방법은?", options=["요청을 무조건 두 번 전송한다", "같은 작업의 멱등 키를 재사용하고 서버가 중복을 처리한다", "HTTP 대신 JSON을 사용한다", "응답 코드를 숨긴다"], correct=1, explanation="서버가 동일 작업의 키와 결과를 원자적으로 관리해야 합니다. POST라는 이유만으로 멱등성이 생기지는 않습니다.", written="HTTP 멱등성의 의미와 재시도에서 중요한 이유를 설명해 주세요.", application="결제 응답이 끊겼습니다. 안전한 재시도를 위해 클라이언트와 서버를 어떻게 설계할까요?", rubric="동일 요청의 의도된 효과, 응답과 상태의 구분, 멱등 키/중복 처리/원자적 저장."),
    dict(id="index", title="DB 인덱스", category="Database", note="조회 조건에 맞는 행을 빠르게 찾기 위한 별도 자료구조입니다. 저장 공간과 쓰기 유지 비용이 들며, 모든 쿼리를 빠르게 하지는 않습니다.", question="인덱스를 추가할 때 함께 고려해야 할 비용은?", options=["JSON 크기만 증가한다", "조회는 항상 느려진다", "쓰기 유지 비용과 저장 공간이 늘 수 있다", "트랜잭션을 사용할 수 없다"], correct=2, explanation="쿼리 패턴과 선택도, 실행 계획을 확인하고 읽기 이득과 쓰기 비용을 비교합니다.", written="DB 인덱스의 목적과 장단점을 설명해 주세요.", application="조회와 쓰기가 모두 많은 주문 테이블입니다. 인덱스를 추가할지 어떤 근거로 결정할까요?", rubric="조회 탐색 비용, 쓰기/공간 비용, 조건/정렬/선택도/실행 계획, 합리적 측정 전략."),
    dict(id="react-state", title="React 상태", category="Web", note="상태는 렌더링 사이에 보존하며 화면 변화의 기준으로 쓰는 값입니다. 직접 변경하는 대신 상태 갱신 함수를 사용합니다. 이전 값에 의존하면 함수형 갱신을 고려합니다.", question="이전 카운트에 의존해 React 상태를 안전하게 증가시키려면?", options=["일반 지역 변수만 바꾼다", "화면 DOM을 직접 지운다", "state 값을 직접 수정한다", "setCount(prev => prev + 1)을 사용한다"], correct=3, explanation="함수형 갱신은 큐에서 직전 상태를 받아 계산합니다. 직접 변경만으로 렌더링을 요청할 수 없습니다.", written="React 상태와 일반 지역 변수의 차이를 설명해 주세요.", application="빠른 연속 클릭에서 카운터 증가가 누락됩니다. 상태 갱신을 어떻게 작성하고 확인할까요?", rubric="상태 보존/리렌더링, 불변 갱신, 이전 상태에 의존하는 함수형 갱신."),
    dict(id="data-leakage", title="데이터 누수", category="Machine Learning", note="실제 예측 시점에 알 수 없는 정보가 학습에 섞이면 평가가 과장됩니다. 전처리도 학습 데이터로만 적합하고 검증·테스트에는 변환만 적용합니다.", question="검증 데이터의 정보가 학습에 새는 것을 줄이는 방법은?", options=["전체 데이터에 스케일러를 적합한 후 분할한다", "테스트 정답을 입력 변수에 넣는다", "학습 데이터로만 스케일러를 적합한다", "검증 점수가 높으면 분할을 생략한다"], correct=2, explanation="분할 후 학습 집합으로 전처리를 적합합니다. 시계열이면 미래 정보와 시간 순서도 확인합니다.", written="데이터 누수가 무엇이고 평가를 왜 왜곡하는지 설명해 주세요.", application="미래 주가 예측 모델을 평가합니다. 데이터 분할과 전처리를 어떻게 설계할까요?", rubric="예측 시점 가용 정보, train-only fit, 시간 순 분할/미래 정보 방지, 타당한 대안 인정."),
]
BY_ID = {x["id"]: x for x in LESSONS}

# Theory-first explanations (ST-05). Static local text; no AI is called to produce or show it.
THEORY = {
    "transaction": dict(
        summary="트랜잭션은 여러 DB 작업을 '전부 성공하거나 전부 취소'되는 하나의 단위로 묶는 장치입니다.",
        purpose="중간에 실패해도 데이터가 반쯤만 바뀐 상태로 남지 않게 하려는 것이 목적입니다(원자성).",
        usage="작업을 시작하고 모두 성공하면 커밋, 하나라도 실패하면 롤백합니다. 동시에 실행되는 작업끼리 얼마나 보일지는 격리 수준으로 조절합니다.",
        example="계좌 이체에서 출금과 입금을 한 트랜잭션에 넣으면, 입금이 실패할 때 출금도 함께 롤백됩니다.",
        caution="트랜잭션을 쓴다고 모든 동시성 문제가 자동으로 사라지지는 않습니다. 격리 수준과 락 전략을 따로 정해야 합니다."),
    "http": dict(
        summary="멱등성은 같은 요청을 여러 번 보내도 서버 상태가 한 번 보낸 것과 같아지는 성질입니다.",
        purpose="네트워크 타임아웃으로 재시도해야 할 때 중복 처리(예: 이중 결제)를 막기 위해 필요합니다.",
        usage="요청마다 멱등 키를 보내고, 서버는 같은 키의 작업과 결과를 원자적으로 저장해 중복 요청에는 기존 결과를 돌려줍니다.",
        example="결제 요청이 끊겨 같은 멱등 키로 다시 보내도 서버는 결제를 한 번만 처리하고 같은 결과를 응답합니다.",
        caution="POST라는 이유만으로 멱등해지지 않고, 응답 코드까지 같아야 한다는 뜻도 아닙니다. 상태 변화가 같은지가 기준입니다."),
    "index": dict(
        summary="인덱스는 조건에 맞는 행을 빠르게 찾도록 따로 유지하는 자료구조입니다.",
        purpose="전체 테이블을 훑지 않고 조회·정렬 비용을 줄이려는 것이 목적입니다.",
        usage="자주 쓰는 WHERE·JOIN·ORDER BY 컬럼에 만들고, 실행 계획으로 실제로 사용되는지 확인합니다.",
        example="주문 테이블에서 user_id로 자주 조회한다면 user_id 인덱스로 한 사용자의 주문을 빠르게 찾을 수 있습니다.",
        caution="쓰기마다 인덱스도 갱신해야 하고 저장 공간도 듭니다. 모든 쿼리가 빨라지지는 않으므로 읽기 이득과 쓰기 비용을 비교하세요."),
    "react-state": dict(
        summary="React 상태는 렌더링 사이에 보존되며 화면을 다시 그리는 기준이 되는 값입니다.",
        purpose="사용자 입력이나 이벤트로 바뀌는 값을 화면과 일관되게 동기화하기 위해 사용합니다.",
        usage="상태 값을 직접 바꾸지 않고 갱신 함수(setState)를 호출합니다. 이전 값에 의존하면 setCount(prev => prev + 1)처럼 함수형 갱신을 씁니다.",
        example="버튼을 빠르게 여러 번 눌러도 함수형 갱신을 쓰면 카운터 증가가 누락되지 않습니다.",
        caution="일반 지역 변수나 상태 객체의 직접 수정은 리렌더링을 일으키지 않거나 값이 어긋날 수 있습니다."),
    "data-leakage": dict(
        summary="데이터 누수는 예측 시점에 알 수 없는 정보가 학습에 섞여 평가 점수가 부풀려지는 문제입니다.",
        purpose="모델의 실제 성능을 정직하게 평가하고 배포 후 성능 하락을 막기 위해 방지합니다.",
        usage="먼저 데이터를 분할한 뒤 스케일러 같은 전처리를 학습 데이터로만 적합하고, 검증·테스트에는 변환만 적용합니다.",
        example="전체 데이터로 평균·표준편차를 구한 뒤 분할하면 검증 데이터의 정보가 학습에 새어 들어갑니다.",
        caution="시계열에서는 무작위 분할이 미래 정보를 섞을 수 있으므로 시간 순서대로 나누고 미래 정보를 특성에 쓰지 마세요."),
}


# Dictionary metadata for the searchable dictionary (ST-06). Entry text is reused from LESSONS/THEORY;
# only English names, abbreviations/aliases and an "added" date for recency are defined here.
DICTIONARY_META = {
    "transaction": dict(en="Transaction", abbr=["TX", "ACID"], aliases=["커밋", "롤백", "commit", "rollback", "원자성", "atomicity"], added="2026-12-02"),
    "http": dict(en="HTTP Idempotency", abbr=["HTTP"], aliases=["멱등", "멱등키", "idempotent", "idempotency key", "재시도", "retry"], added="2026-12-02"),
    "index": dict(en="Database Index", abbr=["IDX", "DB"], aliases=["색인", "B-Tree", "btree", "실행 계획"], added="2026-12-02"),
    "react-state": dict(en="React State", abbr=["useState"], aliases=["리액트", "상태", "state", "렌더링"], added="2026-12-02"),
    "data-leakage": dict(en="Data Leakage", abbr=["ML"], aliases=["데이터 누수", "누수", "leak", "train test split"], added="2026-12-02"),
}
