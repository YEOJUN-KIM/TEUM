"""Offline builder for the independent Phase 4 review artifacts.

Reads the frozen runtime seed seeds/catalog.v3.json (never modified) and writes:
  seeds/review/corrections.v1.json           exact old->new text patches with reasons
  seeds/review/catalog.v3-reviewed.candidate.json   v3 + patches (NOT a runtime seed, all items still pending)
  docs/phase4-independent-review.json        per-concept decision ledger (all 89 pending concepts)

No database is opened. No network. Decisions below are the reviewer's own and are not approvals:
every concept stays factual_review.status == "pending" in every output.
"""
import copy
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SEED = ROOT / 'app' / 'seeds' / 'catalog.v3.json'
REVIEW_DATE = '2026-12-03'

# ---------------------------------------------------------------- tiers
CV = 'candidate_verified'            # no defect; key claims located in fetched primary text; ready for an owner's own explicit check
CORR = 'correction_prepared'         # defect found; patch prepared in corrections.v1.json; needs re-review after applying
PARTIAL = 'internal_pass_source_partial'  # no defect found internally; sources not claim-checked or only partly cover the claims
GAP = 'blocked_source_gap'           # content looks right but cited source does not support the core claims / not primary
DEAD = 'blocked_dead_source'         # cited URL returns 404; no honest per-source check is possible

# ------------------------------------------------------------ corrections
def sub(cid, path, old, new, reason, evidence, new_revision=False):
    return dict(concept_id=cid, op='replace_text', path=path, old=old, new=new, reason=reason,
                evidence=evidence, requires_new_question_revision=new_revision)

NEW_NINE = {
    'os-process': dict(
        mcq=("정답은 운영체제가 실행 대상을 번갈아 전환하며 CPU 시간을 나눈다(시분할)는 점입니다. 프로세스마다 물리 CPU가 생긴다거나 모두 같은 순간에 실행된다는 선택지, 프로그램 파일과 실행 상태를 같은 것으로 보는 선택지를 구분해야 합니다.",
             "한 코어는 한 순간에 하나의 명령 흐름만 실행하지만 운영체제가 실행 대상을 빠르게 바꾸면 여러 프로세스가 번갈아 진행됩니다(시분할). 프로세스마다 물리 CPU가 생기는 것은 아니며, 동시에 진행되는 것과 여러 코어에서 실제로 병렬 실행되는 것은 다릅니다."),
        written="프로그램 파일은 저장된 명령과 데이터이고 프로세스는 그것을 실행 중인 상태로 명령 위치(프로그램 카운터), 레지스터, 주소 공간 같은 실행 상태를 가진다는 구분이 필요합니다. 같은 프로그램 파일에서 여러 프로세스를 만들 수 있고 각 프로세스의 상태는 독립적이라는 점을 언급하면 좋습니다.",
        application="다운로드를 기다리는 프로세스는 I/O가 끝나기 전에는 실행할 수 없는 대기(blocked) 상태이므로, 운영체제가 그동안 CPU를 실행 가능한 계산 프로세스에 넘겨 CPU 활용도를 높일 수 있다고 설명해야 합니다. I/O가 끝나면 대기 프로세스가 다시 실행 가능(ready) 상태가 되고 어떤 프로세스를 언제 실행할지는 운영체제의 스케줄링이 정한다는 점을 포함해야 합니다."),
    'os-virtual-memory': dict(
        mcq=("정답은 서로 다른 프로세스의 같은 가상 주소가 반드시 같은 물리 메모리를 뜻하지는 않는다는 점입니다. 같은 숫자가 같은 데이터를 뜻한다거나 가상 주소가 디스크 위치라는 오해, 보호를 자동으로 우회한다는 오해를 구분해야 합니다.",
             "가상 주소는 프로세스마다 따로 가진 주소 공간 안의 주소이며 운영체제와 하드웨어가 물리 메모리 위치로 변환합니다. 그래서 두 프로세스가 같은 숫자의 주소를 써도 서로 다른 물리 위치에 대응할 수 있고, 이것이 프로세스 간 격리와 보호의 바탕입니다."),
        written="각 프로세스가 자신만의 연속된 주소 공간을 가진 것처럼 프로그래밍할 수 있다는 편의와, 다른 프로세스의 메모리를 임의로 읽거나 쓰지 못하는 격리·보호의 이점을 설명해야 합니다. 가상 메모리를 디스크 스왑과 같은 것으로 설명하면 불충분합니다.",
        application="아니요. 가상 주소가 같아도 프로세스마다 주소 공간이 달라 서로 다른 물리 메모리에 대응할 수 있으므로 같은 데이터를 공유한다고 결론 낼 수 없다고 설명해야 합니다. 공유 여부는 공유 메모리나 파일 매핑처럼 명시적으로 공유를 설정했는지로 확인해야 한다는 점을 포함해야 합니다."),
    'os-files': dict(
        mcq=("정답은 파일은 바이트의 열이고 디렉터리는 사람이 읽는 이름을 파일(또는 다른 디렉터리)에 연결한다는 설명입니다. 파일이 항상 텍스트라는 오해, 디렉터리나 경로를 CPU 실행 상태나 레지스터로 보는 오해를 구분해야 합니다.",
             "UNIX 계열에서 파일은 바이트를 순서대로 담은 열이며 내용을 어떻게 해석할지는 프로그램이 정합니다. 디렉터리는 이름과 파일 또는 하위 디렉터리의 대응을 담습니다. 텍스트만 담는다는 선택지나 CPU 상태와 연결한 선택지는 틀립니다."),
        written="파일 내용은 바이트 열이고 디렉터리는 이름을 파일이나 다른 디렉터리에 연결하는 목록 구조라는 역할 구분을 말해야 합니다. 경로를 열어 바이트를 읽는 작업과 디렉터리 목록을 조회하는 작업이 서로 다른 연산이라는 점을 언급하면 좋습니다.",
        application="쓰기 호출이 반환되었다는 것은 보통 데이터가 운영체제의 메모리 버퍼에 전달되었다는 뜻이지 저장장치에 영속적으로 기록되었다는 보장이 아님을 설명해야 합니다. 응용 프로그램이 fsync 같은 영속화 요청을 했는지, 파일 시스템과 저장장치의 캐시 설정은 어떤지 점검하는 조사 순서를 제시해야 합니다."),
    'genai-subword': dict(
        mcq=("정답은 드문 단어를 더 작은 서브워드 조각의 열로 나누어 표현한다는 설명입니다. 모든 단어를 하나의 토큰으로 만든다거나 드문 단어를 삭제한다는 선택지를 구분해야 합니다.",
             "서브워드 방식은 어휘에 없는 드문 단어도 어휘에 있는 더 작은 조각들의 열로 나누어 표현합니다. 모든 단어를 하나의 토큰으로 만들거나 드문 단어를 버리는 것이 아니며 토큰 하나가 단어 하나와 같다고 가정할 수 없습니다."),
        written="고정된 단어 어휘는 어휘에 없는 단어를 표현하지 못하지만 서브워드는 단어를 조각의 시퀀스로 분해해 드물거나 새로운 단어도 표현할 수 있다는 점을 설명해야 합니다. 분할 결과는 사용하는 토크나이저의 어휘와 규칙에 달려 있다는 점을 언급하면 좋습니다.",
        application="사전에 없는 제품 이름도 알려진 서브워드 조각들의 열로 표현할 수 있다는 점은 설명할 수 있지만, 조각으로 표현되는 것과 모델이 그 이름의 의미를 이해하는 것은 별개라고 구분해야 합니다. 의미 이해는 학습 데이터와 문맥에 달려 있어 따로 평가해야 한다는 점을 포함해야 합니다."),
    'genai-transformer': dict(
        mcq=("정답은 원래 트랜스포머가 순환이나 합성곱 대신 어텐션을 중심으로 구성되었다는 설명입니다. 어텐션을 쓰지 않는다거나 구조만으로 출력의 사실성을 보장한다는 선택지를 구분해야 합니다.",
             "원 논문의 트랜스포머는 순환 신경망이나 합성곱 없이 어텐션 메커니즘을 중심으로 시퀀스 변환 모델을 구성했습니다. 어텐션은 입력 위치 사이의 관계를 반영하는 방법이며 출력의 사실성이나 이해를 보증하지 않습니다."),
        written="원 논문이 순환과 합성곱 대신 어텐션 중심의 인코더-디코더 구조를 제안했다는 점과, 입력의 관련 위치를 직접 참조해 시퀀스를 변환한다는 개념을 설명해야 합니다. 현대의 모든 모델이 같은 구조는 아니라는 한계를 언급하면 좋습니다.",
        application="어텐션은 입력 위치 사이의 관련성을 계산하는 구조적 메커니즘이고 출력이 참인지는 근거 대조나 평가 같은 별도 검증이 필요하다고 구분해야 합니다. 어텐션 가중치를 사실성이나 이해의 증거로 취급하지 않는다는 점과 출처 확인 같은 검증 방법을 제시해야 합니다."),
    'genai-rag': dict(
        mcq=("정답은 생성 모델의 파라미터 지식과 외부 문서 검색을 결합한다는 설명입니다. 검색 없는 암기나 정확성 보증을 내세운 선택지, 하드웨어 개념을 섞은 선택지를 구분해야 합니다.",
             "RAG는 모델 파라미터에 저장된 지식에 더해 질문과 관련된 외부 문서를 검색해 생성에 활용합니다. 검색을 쓴다고 정확성이 보증되는 것은 아니며 검색 누락이나 근거와 다른 답변을 따로 점검해야 합니다."),
        written="검색 부분은 질문과 관련된 문서를 찾아 근거를 제공하고 생성 부분은 그 근거와 모델 지식을 바탕으로 답변을 만든다는 역할 구분이 필요합니다. 검색 품질과 답변 품질을 따로 평가해야 한다는 점을 언급해야 합니다.",
        application="검색 단계에서는 관련 문서가 검색 결과에 포함되었는지(검색 누락)와 해당 수치가 문서에 있는지를, 생성 단계에서는 답변이 검색된 문서의 내용과 일치하는지(근거 일치)를 각각 확인해야 합니다. 원인이 검색 실패인지 생성 오류인지 구분해 개선한다는 점을 포함해야 합니다."),
    'physical-feedback': dict(
        mcq=("정답은 센서 측정이 현재 상태를 제어기에 알려 구동기 명령을 갱신하게 한다는 설명입니다. 고정 명령만 보낸다거나 명령 전송만으로 성공을 확정한다는 선택지를 구분해야 합니다.",
             "피드백 제어에서 제어기는 목표와 센서로 측정한 현재 상태를 바탕으로 구동기 명령을 반복해서 갱신합니다. 명령을 보냈다고 목표에 도달한 것은 아니므로 센서 측정으로 확인해야 합니다."),
        written="목표는 원하는 동작이고 센서는 현재 상태를 측정하며 제어기는 목표와 측정값을 바탕으로 명령을 계산하고 구동기는 그 명령을 물리적 동작으로 바꾼다는 관계를 설명해야 합니다. 이 과정이 반복되는 루프라는 점을 언급하면 좋습니다.",
        application="명령 전송은 제어기가 구동기에 요청을 낸 것이고 목표 도달은 센서 측정으로 확인되는 별개의 사실이라고 구분해야 합니다. 관절 센서 값을 목표와 비교하고 허용 오차와 제한 시간 안에 도달했는지 확인하며 실패 시 처리 방안을 제시해야 합니다."),
    'physical-frames': dict(
        mcq=("정답은 T_sc = T_sb T_bc 로, 인접한 첨자가 맞물리도록 순서대로 곱한다는 점입니다. 덧셈이나 순서 무관·교환 가능하다는 선택지를 구분해야 합니다.",
             "T_sb는 {b} 좌표계를 {s} 기준으로 나타내고 T_bc는 {c}를 {b} 기준으로 나타내므로 T_sb T_bc가 {c}를 {s} 기준으로 나타내는 T_sc입니다. 행렬 곱은 일반적으로 교환법칙이 성립하지 않아 순서를 바꾸면 안 되고 덧셈은 합성이 아닙니다."),
        written="동차 변환 행렬이 회전과 병진을 하나의 4×4 행렬로 표현한다는 점, 첨자가 어떤 좌표계를 어느 좌표계 기준으로 나타내는지 보여 준다는 점, 합성은 행렬 곱이며 순서가 결과를 바꾼다는 점을 설명해야 합니다. 역변환은 변환의 방향을 뒤집는다는 점을 언급하면 좋습니다.",
        application="카메라 기준 물체 위치 T_c,obj를 로봇 기준으로 옮기려면 로봇 기준에서 본 카메라의 위치·방향 T_r,c가 필요하며 T_r,obj = T_r,c T_c,obj 로 합성한다고 설명해야 합니다. 각 변환이 어느 좌표계에서 어느 좌표계로의 것인지 확인하고 방향이 반대이면 역변환을 써야 한다는 점을 포함해야 합니다."),
    'physical-sim2real': dict(
        mcq=("정답은 시뮬레이터의 렌더링 조건(예: 텍스처)을 다양하게 무작위로 바꾸는 것입니다. 현실 성능을 검증 없이 확정하거나 센서를 제거한다는 선택지를 구분해야 합니다.",
             "도메인 무작위화는 시뮬레이터 이미지의 렌더링 조건(원 논문에서는 무작위 텍스처 등)을 다양하게 바꿔 학습시켜 모델이 시뮬레이션의 특정 모습에 의존하지 않게 하려는 방법입니다. 시뮬레이션 성능만으로 현실 성능을 확정할 수 없으며 별도 검증이 필요합니다."),
        written="시뮬레이션과 현실의 차이 때문에 시뮬레이션 이미지로만 학습한 시각 모델이 현실에서 성능이 떨어질 수 있다는 문제와, 렌더링 조건을 무작위로 다양화하면 모델이 그 변화에 둔감해져 전이 가능성이 커질 수 있다는 관계를 설명해야 합니다. 그 효과가 모든 로봇과 환경에서 보장되는 것은 아니라는 한계를 언급해야 합니다.",
        application="시뮬레이션 점수가 실제 성공을 보장하지 않으므로 실제 환경에서의 별도 평가가 필요하며, 센서·조명·물체·환경이 시뮬레이션과 다르다는 점, 사용한 무작위화의 범위, 안전에 대한 보증이 없다는 점을 밝혀야 합니다. 실제 데이터로 검증한 결과를 함께 보고해야 한다는 점을 포함해야 합니다."),
}


def build_corrections(seed):
    c = {x['id']: x for x in seed['concepts']}
    q = {x['id']: x for x in seed['questions']}
    out = []
    out.append(sub('sql-select', 'theory.summary', '만드는 읽기 전용 질의입니다.',
                   '만드는 질의입니다. 일반 SELECT는 데이터를 바꾸지 않지만 FOR UPDATE를 붙이면 선택한 행에 잠금을 겁니다.',
                   'PostgreSQL SELECT reference: FOR UPDATE/FOR SHARE make SELECT lock the selected rows, so an unqualified "read-only" claim is wrong.',
                   'Fetched https://www.postgresql.org/docs/current/sql-select.html on 2026-12-03 and located the Locking Clause text.'))
    out.append(sub('sql-select', 'lesson.note', '조회는 데이터를 바꾸지 않습니다.', '일반 조회는 데이터를 바꾸지 않습니다.',
                   'Keep the lesson note consistent with the corrected summary.', 'Same source as above.'))
    out.append(sub('sql-aggregation', 'theory.caution', 'SELECT의 비집계 열은 GROUP BY에 있어야 합니다.',
                   'SELECT의 비집계 열은 GROUP BY에 있어야 합니다(기본 키로 그룹화하면 같은 테이블의 다른 열을 허용하는 DB도 있습니다).',
                   'Overbroad rule; PostgreSQL allows functionally dependent columns when grouping by a primary key. Reviewer knowledge, PostgreSQL page not fetched.',
                   'Not externally located in this review; low-risk qualification.'))
    out.append(sub('foreign-key', 'theory.caution', '일부 DB는 자식 열 인덱스를 자동으로 만들지 않습니다.',
                   '일부 DB는 자식 열 인덱스를 자동으로 만들지 않습니다. 참조하는 열이 NULL이면 기본적으로 검사를 건너뛰므로 필수 관계에는 NOT NULL도 함께 선언해야 합니다.',
                   'Prior ledger flagged nullable foreign keys; the lesson never mentions that NULL referencing values bypass the check.',
                   'Fetched https://www.postgresql.org/docs/current/ddl-constraints.html: "a referencing row need not satisfy the foreign key constraint if any of its referencing columns are null ... declare the referencing column(s) as NOT NULL".'))
    out.append(sub('btree-index', 'theory.caution', 'LIKE \'%abc\' 같은 앞부분 와일드카드나 열에 함수를 씌운 조건은 일반 B-tree를 쓰기 어렵습니다.',
                   'LIKE \'%abc\' 같은 앞부분 와일드카드나 열에 함수를 씌운 조건은 일반 B-tree를 쓰기 어렵습니다. 접두어 LIKE도 PostgreSQL에서 DB가 C 로케일이 아니면 특수 연산자 클래스로 만든 인덱스가 필요합니다.',
                   'Prefix LIKE claim is correct only with qualification in PostgreSQL.',
                   'Fetched https://www.postgresql.org/docs/current/indexes-types.html: anchored LIKE can use B-tree, but "if your database does not use the C locale you will need to create the index with a special operator class".'))
    out.append(sub('mvcc', 'theory.example', '트랜잭션 A가 긴 보고서 조회를 하는 동안 B가 같은 행을 수정해 커밋해도 A는 시작 시점 스냅샷의 이전 값을 계속 읽습니다.',
                   '트랜잭션 A가 하나의 긴 보고서 질의를 실행하는 동안 B가 같은 행을 수정해 커밋해도 A의 그 질의는 자신의 스냅샷의 이전 값을 계속 읽습니다. (PostgreSQL의 READ COMMITTED는 문장마다 새 스냅샷을 쓰고, REPEATABLE READ 이상은 트랜잭션 전체에 하나의 스냅샷을 씁니다.)',
                   'Example implied a transaction-wide start-time snapshot, which is true only for REPEATABLE READ and above or within one statement.',
                   'Fetched https://www.postgresql.org/docs/current/transaction-iso.html: "Read Committed mode starts each command with a new snapshot"; repeatable read snapshot is as of the first statement.'))
    out.append(sub('csrf', 'theory.caution', 'CORS는 응답을 읽는 것을 제한할 뿐 요청 전송 자체를 막지 못하므로 CSRF 방어가 아닙니다.',
                   'CORS는 다른 출처가 응답을 읽는 것을 제한할 뿐, 폼 전송 같은 단순 요청이 서버에 도달하는 것을 막지 못하므로 CSRF 방어가 아닙니다.',
                   'The summary generalized to all requests; non-simple cross-origin requests are preflighted. The written rubric already says "simple request".',
                   'Reviewer knowledge of the CORS preflight model; OWASP CSRF page fetched and lists SameSite, tokens and Origin checks, but the CORS wording was not located there.'))
    out.append(sub('stack', 'question:application:rubric', "이 입력은 ')'에서 pop한 '['과 종류가 달라",
                   "이 입력은 ']'를 만났을 때 pop한 '('과 종류가 달라",
                   "Factual error. For '{[(])}' the stack is {,[,( when ']' arrives, so the popped item is '(' not '[' and the first mismatch is at ']' not ')'.",
                   "Traced by hand and by running a 6-line stack checker (see docs/PHASE4_INDEPENDENT_REVIEW.md).", new_revision=True))
    out.append(sub('feature-scaling', 'theory.usage', 'KNN, SVM, 선형·로지스틱 회귀, 신경망처럼 거리나 경사에 민감한 모델에 적용합니다.',
                   'KNN, SVM처럼 거리에 민감한 모델과, 경사하강법이나 규제를 쓰는 선형·로지스틱 회귀, 신경망에서 특히 중요합니다.',
                   'Plain least-squares linear regression is not scale-sensitive in its fit; the old wording overstated it.',
                   'Reviewer knowledge; scikit-learn preprocessing page fetched for the fit-on-train rule only.'))
    out.append(sub('git-conflict', 'theory.caution', '어려우면 --abort로 중단할 수 있습니다.',
                   '어려우면 --abort로 중단할 수 있습니다. 리베이스 중에는 현재 쪽과 합쳐지는 쪽의 의미가 병합 때와 뒤바뀌어 보일 수 있으니 표시의 출처를 확인합니다.',
                   'The marker meaning in the written rubric (current branch vs merged branch) holds for merge but is swapped during rebase.',
                   'Reviewer knowledge of git rebase semantics; git-rebase docs fetched but the exact sentence was not located.'))
    out.append(sub('nat', 'theory.caution', '일부 프로토콜은 주소가 패킷 안에 있어 변환 시 문제가 생깁니다.',
                   '일부 프로토콜은 주소가 패킷 안에 있어 변환 시 문제가 생깁니다. 주소만 바꾸는 Basic NAT와 포트까지 바꾸는 NAPT가 있으며 가정용 공유기는 보통 NAPT입니다.',
                   'Prior ledger flagged NAT versus port translation; the summary describes NAPT while the source (RFC 3022) distinguishes Basic NAT from NAPT.',
                   'Fetched https://www.rfc-editor.org/rfc/rfc3022.txt: abstract defines Basic NAT and Network Address Port Translation (NAPT).'))
    out.append(dict(concept_id='routing', op='set_prerequisites', path='prerequisites', old=['ip-address'], new=['ip-address', 'cidr'],
                    reason='Lesson, MCQ rubric and application rely on prefix notation, longest-prefix match and 0.0.0.0/0, which cidr introduces; order 71 < 72 so no cycle.',
                    evidence='Content read; cidr.order=71, routing.order=72, subnet.order=70.', requires_new_question_revision=False))
    out.append(dict(concept_id='least-privilege', op='replace_source', path='sources[0]',
                    old=copy.deepcopy(c['least-privilege']['sources'][0]),
                    new=dict(title='OWASP Authorization Cheat Sheet: Enforce Least Privileges',
                             url='https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html#enforce-least-privileges',
                             authority='primary', verification='pending'),
                    reason='The prior source was the OWASP index page, which the earlier ledger itself called inadequate.',
                    evidence='Fetched the OWASP Authorization Cheat Sheet; it has an "Enforce Least Privileges" section and an id="enforce-least-privileges" anchor.',
                    requires_new_question_revision=False))
    out.append(dict(concept_id='http-connection', op='add_source', path='sources[+]', old=None,
                    new=dict(title='RFC 9114: HTTP/3', url='https://www.rfc-editor.org/rfc/rfc9114', authority='primary', verification='pending'),
                    reason='The lesson says HTTP/3 runs over QUIC; neither cited source (RFC 9113 = HTTP/2, MDN HTTP/1.x connection management) covers HTTP/3.',
                    evidence='Fetched https://www.rfc-editor.org/rfc/rfc9114.txt: "RFC 9114 HTTP/3 ... a mapping of HTTP semantics over QUIC".',
                    requires_new_question_revision=False))
    out.append(dict(concept_id='pessimistic-locking', op='add_source', path='sources[+]', old=None,
                    new=dict(title='PostgreSQL documentation: SELECT (The Locking Clause)', url='https://www.postgresql.org/docs/current/sql-select.html',
                             authority='primary', verification='pending'),
                    reason='NOWAIT and SKIP LOCKED are documented on the SELECT page, not on the cited explicit-locking page.',
                    evidence='Fetched both pages: sql-select.html contains NOWAIT/SKIP LOCKED; explicit-locking.html does not.',
                    requires_new_question_revision=False))
    for cid, spec in NEW_NINE.items():
        mcq_rubric, mcq_expl = spec['mcq']
        out.append(dict(concept_id=cid, op='set_question_field', path=f'{cid}:mcq:v1.rubric', old=q[f'{cid}:mcq:v1']['rubric'], new=mcq_rubric,
                        reason='Rubric was a mechanical template (prompt + theory summary + caution) that does not state the correct answer or distractor logic.',
                        evidence='Compared with the cited primary source scope (see ledger); content authored by this reviewer, not by the source.', requires_new_question_revision=True))
        out.append(dict(concept_id=cid, op='set_question_field', path=f'{cid}:mcq:v1.explanation', old=q[f'{cid}:mcq:v1']['explanation'], new=mcq_expl,
                        reason='Explanation duplicated theory text instead of explaining why the answer is right and the others are wrong.',
                        evidence='Same as above.', requires_new_question_revision=True))
        for kind in ('written', 'application'):
            out.append(dict(concept_id=cid, op='set_question_field', path=f'{cid}:{kind}:v1.rubric', old=q[f'{cid}:{kind}:v1']['rubric'], new=spec[kind],
                            reason='Templated rubric not specific to this question.', evidence='Same as above.', requires_new_question_revision=True))
    return out


def apply_corrections(seed, corrections):
    seed = copy.deepcopy(seed)
    C = {x['id']: x for x in seed['concepts']}
    Q = {x['id']: x for x in seed['questions']}
    for fix in corrections:
        cid, op, path = fix['concept_id'], fix['op'], fix['path']
        if op == 'replace_text':
            if path.startswith('question:'):
                _, kind, field = path.split(':')
                target, key = Q[f'{cid}:{kind}:v1'], field
            else:
                a, key = path.split('.')
                target = C[cid][a]
            assert target[key].count(fix['old']) == 1, (cid, path, 'old text not found exactly once')
            target[key] = target[key].replace(fix['old'], fix['new'])
        elif op == 'set_question_field':
            qid, field = path.split('.')
            assert Q[qid][field] == fix['old'], qid
            Q[qid][field] = fix['new']
        elif op == 'set_prerequisites':
            assert C[cid]['prerequisites'] == fix['old']
            C[cid]['prerequisites'] = list(fix['new'])
        elif op == 'replace_source':
            assert C[cid]['sources'][0] == fix['old']
            C[cid]['sources'][0] = dict(fix['new'])
        elif op == 'add_source':
            assert all(s['url'] != fix['new']['url'] for s in C[cid]['sources'])
            C[cid]['sources'].append(dict(fix['new']))
        else:
            raise AssertionError(op)
    return seed


# ---------------------------------------------------------------- decisions
# concept_id -> (tier, defects, external_checks, source_notes)
D = {}
def d(cid, tier, ext='', defects='', corr=(), src=''):
    D[cid] = dict(tier=tier, external_claim_checks=ext, defects=defects, corrections=list(corr), source_notes=src)

# Database
d('sql-select', CORR, 'PG SELECT page located: FOR UPDATE/SHARE lock rows; PG LIMIT page: ORDER BY needed for predictable subsets.',
  '"읽기 전용 질의" is overstated (FOR UPDATE locks rows).', ['sql-select'])
d('sql-join', PARTIAL, src='PG table-expressions page not claim-checked by this reviewer. Internal check: INNER/LEFT semantics, row duplication on one-to-many joins, LEFT+WHERE caveat all correct.')
d('sql-aggregation', CORR, '', 'Rule "non-aggregate columns must be in GROUP BY" lacks the primary-key functional-dependency exception.', ['sql-aggregation'], 'PG aggregate-function page not fetched.')
d('foreign-key', CORR, 'PG ddl-constraints located: NULL referencing columns skip the check; MATCH FULL; NOT NULL advice.', 'Nullable foreign keys not mentioned (also flagged by the prior ledger).', ['foreign-key'])
d('unique-constraint', CV, 'PG ddl-constraints located: "By default, two null values are not considered equal"; unique constraint definition. Concurrency/race claim is standard and consistent with the doc.', src='Lesson already hedges NULL/case behaviour per DB.')
d('query-plan', CV, 'PG using-explain located: "EXPLAIN actually executes the query ... any side-effects will happen as usual"; ROLLBACK example for data-modifying queries.', src='Prerequisite sql-select is pending, so approval is gated until it is approved.')
d('btree-index', CORR, 'PG indexes-types located: anchored LIKE works; locale caveat present in doc.', 'Prefix-LIKE claim lacks the PostgreSQL non-C-locale caveat.', ['btree-index'])
d('composite-index', CV, 'PG indexes-multicolumn located: leading (leftmost) column equality rule.', src='Cosmetic: MCQ distractor "LOWER(user_id) = 7" applies LOWER to an integer column; harmless but odd.')
d('mvcc', CORR, 'PG mvcc-intro located: "reading never blocks writing and writing never blocks reading"; transaction-iso: READ COMMITTED snapshot per command.', 'Example implies a transaction-wide start-time snapshot, only true for REPEATABLE READ+ or a single statement.', ['mvcc'])
d('transaction-isolation', CV, 'PG transaction-iso located: Read Committed per-command snapshot; Repeatable Read snapshot at first statement; serializable/repeatable read require retry on serialization failure.', src='Lesson correctly defers defaults/guarantees to the DB documentation.')
d('db-deadlock', CV, 'PG explicit-locking located: "best defense against deadlocks is ... acquire locks on multiple objects in a consistent order".')
# API
d('http-methods', CV, 'MDN HTTP request methods page fetched: states methods can be safe, idempotent or cacheable.', src='RFC 9110 not claim-checked; MDN is a secondary explainer but listed as primary in the seed schema.')
d('http-status', PARTIAL, src='RFC 9110/MDN status pages not claim-checked. Internal check: 401 vs 403, 4xx vs 5xx, 409/422 usage are conventional and the rubric hedges 400/422 and 500/503.')
d('request-validation', CV, 'OWASP Input Validation cheat sheet fetched: "Allowlist vs Denylist" section present; client-side validation caveat present.')
d('api-pagination', GAP, '', 'Cited source (PG LIMIT/OFFSET) supports only "use ORDER BY with LIMIT"; offset-vs-cursor/keyset API claims have no cited primary source.', src='Content internally correct. Needs an added primary source for cursor pagination before it can honestly be checked.')
d('api-versioning', GAP, 'MDN Content_negotiation fetched (now redirects to /Web/HTTP/Guides/Content_negotiation): it is about Accept headers, not API compatibility policy.', 'Cited source does not support the compatibility claims.', src='Content internally correct; source replacement required.')
d('rate-limiting', CV, 'RFC 6585 fetched: 429 Too Many Requests, "MAY include a Retry-After header", rate-limiting purpose. Token-bucket/fixed-window text is not in the RFC (general algorithm knowledge, internally consistent).')
d('api-authentication', PARTIAL, 'RFC 6750 fetched: Bearer scheme, Authorization header (2.1) and URI query parameter (2.3) sections exist.', src='Claims about 401, expiry and revocation not individually located.')
d('api-idempotency-key', CV, 'Fetched IETF datatracker API: draft-ietf-httpapi-idempotency-key-header rev 09, dated 2026-11-21, rfc=null (NOT an RFC). Draft text rev 09: missing key -> 400; same key different payload -> 422; concurrent -> resource conflict error.', src='Source title correctly says Internet-Draft; the lesson text should not be read as an RFC requirement. Prereq api-authentication is looser than necessary.')
d('webhook', DEAD, 'https://developer.mozilla.org/en-US/docs/Glossary/Webhook returns HTTP 404 (re-fetched by this reviewer).', 'Sole source is dead.', src='Content internally correct (signature verification, fast 2xx, dedupe by event id). Replacement source required; a reviewer cannot truthfully mark a 404 URL as checked.')
d('retry-backoff', GAP, 'RFC 9110 fetched and searched: no occurrence of "backoff" or "exponential".', 'Source does not support exponential backoff/jitter claims.', src='Content internally correct and conventional. Needs a real primary source on backoff and jitter.')
# Web
d('dom', PARTIAL, src='MDN DOM page not claim-checked. Internal check passed.')
d('css-box-model', PARTIAL, src='MDN page not claim-checked. Arithmetic re-verified: 200+2*20+2*2 = 244px content-box.')
d('html-semantics', PARTIAL, src='MDN element reference not claim-checked. Internal check passed.')
d('js-closure', PARTIAL, src='MDN Closures not claim-checked. for(var) 3,3,3 output and let-per-iteration behaviour are correct.')
d('js-promise', PARTIAL, src='MDN Promise page not claim-checked. Promise.all rejection semantics correct.')
d('async-await', PARTIAL, src='MDN async function page not claim-checked. "parallel" Promise.all wording is loose (concurrent) but acceptable for a beginner.')
d('react-props', CV, 'react.dev passing-props page fetched: "props are immutable", "read-only snapshots in time". (A prior direct fetch by the old worker failed TLS; reviewer used curl.)', src='Prerequisite react-state is a legacy active concept.')
d('react-effects', PARTIAL, src='react.dev synchronizing-with-effects could not be retrieved by this reviewer (TLS/timeout); not checked. Internal check passed.')
d('browser-storage', GAP, 'MDN Web Storage API page fetched: covers localStorage/sessionStorage, mentions cookies and IndexedDB only in passing.', 'HttpOnly/Secure/cookie-transmission claims are not on the cited page.', src='Add MDN cookie documentation as a second source before checking.')
# ML
d('train-test-split', PARTIAL, 'scikit-learn common_pitfalls fetched: data leakage defined; preprocessing page: fit on training data.', src='cross_validation page could not be retrieved by this reviewer.')
d('feature-scaling', CORR, 'sklearn preprocessing fetched: pipeline fits scaler on training data only.', 'Linear regression listed as scale-sensitive without qualification.', ['feature-scaling'])
d('linear-regression', PARTIAL, src='sklearn linear_model fetched (coef_/intercept_ definition); OLS/MSE and interpretation claims otherwise standard. Internal check passed.')
d('logistic-regression', PARTIAL, src='Internal check passed. "binary" framing is simplified (sklearn also does multiclass).')
d('classification-metrics', PARTIAL, src='model_evaluation page not fetched. Arithmetic re-verified: 70/100 recall, 70/140 precision. Prereq logistic-regression is stricter than necessary.')
d('class-imbalance', PARTIAL, src='Cited doc covers class_weight only; resampling-after-split claim is consistent with the pitfalls page leakage definition.')
d('regularization', PARTIAL, src='sklearn linear_model fetched (L2 Ridge); L1 sparsity and intercept-not-penalized claims standard. Internal check passed.')
d('gradient-descent', PARTIAL, src='sgd page is SGD-classifier oriented; batch/mini-batch/learning-rate claims standard. Internal check passed.')
d('model-drift', GAP, 'scikit-learn common_pitfalls fetched: covers leakage/randomness/inconsistent preprocessing, nothing about data or concept drift.', 'Cited source does not support the claims (the prior ledger flagged the mismatch).', src='Content internally correct. Needs a drift primary source (e.g., a survey on concept drift adaptation).')
# Security
d('authentication', CV, 'OWASP Authentication cheat sheet fetched: generic error message for login/reset regardless of account existence; MFA section.')
d('authorization', CV, 'OWASP Authorization cheat sheet fetched: Deny by Default; Validate the Permissions on Every Request; IDOR section.')
d('least-privilege', CORR, 'OWASP Authorization cheat sheet has "Enforce Least Privileges" and the anchor id.', 'Cited the OWASP index page, not a least-privilege page.', ['least-privilege'])
d('csrf', CORR, 'OWASP CSRF cheat sheet fetched: synchronizer token, SameSite, Origin header checks, defense in depth.', 'CORS sentence overgeneralized (single/simple requests only).', ['csrf'])
d('xss', CV, 'OWASP XSS Prevention fetched: output encoding by context; textContent guidance present.')
d('session-security', CV, 'OWASP Session Management fetched: "Renew the Session ID After Any Privilege Level Change", HttpOnly/Secure/SameSite attributes, idle/absolute timeouts, logout.')
d('tls-basics', CV, 'MDN Transport Layer Security fetched: "TLS secures a network connection in three ways" (encryption, authentication, integrity).', src='RFC 8446 (TLS 1.3) listed; lesson is version-neutral.')
d('secret-management', CV, 'OWASP Secrets Management fetched: rotation, revocation, centralization, CI/CD handling sections.')
d('dependency-security', CV, 'OWASP Vulnerable Dependency Management fetched: transitive dependency handling and triage guidance.')
d('secure-logging', CV, 'OWASP Logging cheat sheet fetched: sensitive data handling, log injection, protection sections.')
# Network
d('ip-address', PARTIAL, 'RFC 1918 fetched: 10/8, 172.16/12, 192.168/16 private blocks confirmed.', src='Loopback 127.0.0.1 and IPv6 128-bit claims are not in RFC 791/1918 (RFC 1122 / RFC 8200 would cover them); cheap to add a source.')
d('subnet', PARTIAL, src='RFC 950 not fetched. Internal check passed (mask logic, 2 reserved host addresses, /25 mismatch scenario).')
d('cidr', PARTIAL, 'RFC 4632 fetched (prefix notation). Arithmetic re-verified: /24=256, /16=65,536, /32=1.', src='Internal check passed.')
d('routing', CORR, '', 'Prerequisite gap: lesson uses prefix notation and longest-prefix match but does not require cidr.', ['routing'], 'RFC 1812 not fetched by this reviewer.')
d('nat', CORR, 'RFC 3022 fetched: defines both Basic NAT and NAPT.', 'Summary describes NAPT without distinguishing it from Basic NAT (flagged by the prior ledger).', ['nat'])
d('load-balancing', DEAD, 'https://developer.mozilla.org/en-US/docs/Glossary/Load_balancing returns HTTP 404 (re-fetched by this reviewer).', 'Sole source is dead.', src='Content internally correct. Replacement source required.')
d('http-connection', CORR, 'RFC 9113 fetched: stream multiplexing and header compression. RFC 9114 fetched: HTTP/3 over QUIC.', 'HTTP/3 claim had no covering source.', ['http-connection'])
d('dns-caching', CV, 'RFC 2308 fetched: negative caching defined; RFC 1035 TTL semantics.', src='Prior worker could not fetch these over TLS; reviewer used curl with certificate verification on.')
# Algorithms
d('binary-search', PARTIAL, 'Python bisect page fetched: no "binary search" or O(log n) text; supports bisect_left/right insertion points only.', src='Trace re-verified: [1,3,5,7,9,11] find 7 -> compares 5, 9, 7. log2(1,000,000)=19.93.')
d('sorting', PARTIAL, 'Python Sorting HOWTO fetched: "Sorts are guaranteed to be stable".', src='Complexity statements are standard but not in the cited page.')
d('stack', CORR, 'Python tutorial data-structures page fetched (list-as-stack section).', 'Application rubric contains a factual trace error for the input {[(])}.', ['stack'])
d('queue', CV, 'Python tutorial fetched: "lists are not efficient for this purpose ... pops from the beginning of a list is slow"; use collections.deque. collections docs list popleft().')
d('linked-list', GAP, '', 'Cited source (collections.deque docs) does not teach linked lists.', src='Content internally correct (pointer-order insertion, reversal O(n)/O(1)). Needs a data-structures primary source.')
d('tree-traversal', GAP, '', 'Cited Python tutorial page does not cover tree traversal.', src='Example traversals hand-checked: root 2, left 1, right 3 -> in 1,2,3; pre 2,1,3; post 1,3,2.')
d('graph-traversal', GAP, '', 'Cited deque docs do not cover graph search.', src='BFS/DFS statements correct; BFS shortest only for unweighted graphs.')
d('heap', PARTIAL, 'Python heapq page fetched: min-heap invariant, priority queue implementation notes.', src='O(log n)/O(1) claims standard, not located; heapq max-heap helpers exist in newer Python, lesson wording still valid.')
d('recursion', PARTIAL, src='Cited page covers sys.setrecursionlimit only. Internal check passed.')
d('dynamic-programming', PARTIAL, src='Cited lru_cache covers memoization only. Coin example hand-verified: greedy 4+1+1=3 coins, optimal 3+3=2.')
# Tools
d('git-commit', PARTIAL, src='git-commit docs and Pro Git not claim-checked. Internal check passed.')
d('git-merge', CV, 'git-merge docs fetched: --no-ff creates a merge commit in all cases; --ff-only resolves as fast-forward or refuses with non-zero status.')
d('git-rebase', PARTIAL, src='git-rebase docs fetched but individual claims not located. Internal check passed.')
d('git-conflict', CORR, '', 'Marker meaning (current vs merged branch) is swapped during rebase; lesson does not warn.', ['git-conflict'])
d('unit-testing', PARTIAL, src='unittest docs cover the framework, not test-design principles. Internal check passed.')
d('debugging', GAP, '', 'Cited source (pdb docs) covers a debugger tool, not the reproduce-observe-hypothesize method.', src='Content internally correct.')
d('ci-basics', PARTIAL, src='GitHub Actions page fetched but claims not individually located; branch protection rules live on a different page.')
# Concurrency
d('mutex', PARTIAL, src='Python threading Lock objects page fetched; with-statement release claim standard. Internal check passed.')
d('atomic-operation', GAP, 'cppreference is a community wiki and C++-specific.', 'Authority label "primary" is not justified for a community reference; catalog.validate only accepts authority=="primary", so it cannot be relabelled.', src='Replace with the ISO C++ standard or a language-neutral primary source; Python atomicity caveat is correct.')
d('deadlock', PARTIAL, src='Python threading docs do not teach Coffman conditions. Internal check passed (four conditions, lock ordering).')
d('optimistic-locking', GAP, '', 'PG explicit-locking page documents pessimistic row locks; optimistic version-column locking is an application pattern not in the cited page.', src='Content internally correct (UPDATE ... WHERE version=? and rows-affected=0).')
d('pessimistic-locking', CORR, 'PG sql-select contains NOWAIT/SKIP LOCKED; explicit-locking does not.', 'NOWAIT/SKIP LOCKED claims are not on the cited page.', ['pessimistic-locking'])
d('thread-safety', PARTIAL, 'Python threading thread-local data page fetched.', src='Remaining claims standard. "putIfAbsent" is Java vocabulary used in a Python lesson (minor).')
# New nine
NINE_NOTE = ('Source scope confirmed at abstract/chapter level only. Theory is a one-line-per-field stub (6 short sentences) and the rubric/explanation were mechanical templates; '
             'rewritten rubrics are in the correction patch. Lesson is accurate but very thin for a beginner.')
for cid, ext in {
    'os-process': 'OSTEP cpu-intro text (pdftotext) fetched: time sharing, process states running/ready/blocked.',
    'os-virtual-memory': 'OSTEP vm-intro text fetched: address-space abstraction, protection and isolation goals.',
    'os-files': 'OSTEP file-intro text fetched: "A file is simply a linear array of bytes"; directory maps names to files. fsync coverage not individually located.',
    'genai-subword': 'arXiv 1508.07909 abstract page fetched: Neural Machine Translation of Rare Words with Subword Units.',
    'genai-transformer': 'arXiv 1706.03762 abstract page fetched: Attention Is All You Need.',
    'genai-rag': 'arXiv 2005.11401 abstract page fetched: parametric seq2seq + non-parametric dense vector index of Wikipedia.',
    'physical-feedback': 'Modern Robotics 11.1 page fetched: "controller continuously reads from sensors ... updates the actuator commands".',
    'physical-frames': 'Modern Robotics 3.3.1 page fetched: 4x4 homogeneous transformation matrix, T_sb notation.',
    'physical-sim2real': 'arXiv 1703.06907 abstract page fetched: detector trained "only ... from a simulator with non-realistic random textures".',
}.items():
    d(cid, CORR, ext, 'Templated rubric on all 3 questions; MCQ explanation duplicates theory; theory very thin.', [cid], NINE_NOTE)

PRE_EXISTING_URL_STATUS = {
    'https://developer.mozilla.org/en-US/docs/Glossary/Load_balancing': 'HTTP 404 confirmed by reviewer',
    'https://developer.mozilla.org/en-US/docs/Glossary/Webhook': 'HTTP 404 confirmed by reviewer',
}


def sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def main():
    seed = json.loads(SEED.read_text(encoding='utf-8'))
    pend = [c for c in seed['concepts'] if c['factual_review']['status'] == 'pending']
    assert len(pend) == 89 and set(D) == {c['id'] for c in pend}, (len(pend), set(D) ^ {c['id'] for c in pend})
    corrections = build_corrections(seed)
    for cid, rec in D.items():
        got = sorted({f['concept_id'] for f in corrections if f['concept_id'] == cid})
        assert (rec['corrections'] == [cid]) == bool(got), cid
    candidate = apply_corrections(seed, corrections)
    # The candidate must stay inert: every concept/question status is unchanged.
    assert [c['factual_review'] for c in candidate['concepts']] == [c['factual_review'] for c in seed['concepts']]
    out = ROOT / 'app' / 'seeds' / 'review'
    (out / 'corrections.v1.json').write_text(json.dumps(dict(
        basis='seeds/catalog.v3.json', basis_sha256=sha(seed), reviewed=REVIEW_DATE,
        warning='Patches are reviewer proposals. The runtime activation path cannot rewrite lesson/question text; applying these to an installed pending concept needs a reviewed update workflow with new question revision IDs.',
        corrections=corrections), ensure_ascii=False, indent=1), encoding='utf-8')
    candidate = dict(candidate, release='developer-foundations-109-reviewed-candidate')
    (out / 'catalog.v3-reviewed.candidate.json').write_text(json.dumps(candidate, ensure_ascii=False, indent=1), encoding='utf-8')
    Q = {}
    for q in seed['questions']:
        Q.setdefault(q['concept_id'], []).append(q)
    rows = []
    for c in pend:
        rec = D[c['id']]
        rows.append(dict(
            concept_id=c['id'], category=c['category'], difficulty=c['difficulty'], prerequisites=c['prerequisites'],
            payload_sha256=sha(dict(concept=c, questions=Q[c['id']])), question_ids=[q['id'] for q in Q[c['id']]],
            sources=[dict(url=s['url'], reviewer_url_note=PRE_EXISTING_URL_STATUS.get(s['url'], '')) for s in c['sources']],
            decision=rec['tier'], factual_internal_review='done (theory, 3 prompts, answer key, distractors, rubric)',
            external_claim_checks=rec['external_claim_checks'] or 'none located by this reviewer',
            defects=rec['defects'] or 'none found', corrections=rec['corrections'], source_notes=rec['source_notes'],
            approved=False, activation_authority=False))
    counts = {}
    for r in rows:
        counts[r['decision']] = counts.get(r['decision'], 0) + 1
    ledger = dict(
        scope='Independent Claude review, reviewer-authored. Not an approval receipt, not authenticated certification, not a bulk approval. '
              '"candidate_verified" means: no defect found AND the key distinguishing claims were located in primary-source text fetched by this reviewer on '
              + REVIEW_DATE + ' (claim-level, not exhaustive). Every item remains pending; the owner must run the explicit per-concept review.',
        basis_sha256=sha(seed), concepts=len(rows), questions=sum(len(r['question_ids']) for r in rows), counts=counts, rows=rows)
    (ROOT / 'docs' / 'phase4-independent-review.json').write_text(json.dumps(ledger, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(counts, indent=1), len(corrections), 'corrections')


if __name__ == '__main__':
    main()
