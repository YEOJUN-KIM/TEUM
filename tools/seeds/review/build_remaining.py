"""Author exact remaining-hold patches; frozen seeds and earlier reviews stay intact."""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'app'))
import catalog
import seedreview

REASONS = {
 'api-pagination': 'Keyset performance depends on a matching index and query plan; stable unique ordering is required and mutable sort keys can still cause skipped or repeated rows.',
 'webhook': 'Delivery latency and retry behavior are provider-specific; authenticate by the documented mechanism, acknowledge only after durable acceptance, and deduplicate repeated deliveries.',
 'retry-backoff': 'Unchanged invalid credentials should not be retried blindly; a supported credential refresh can make a later request valid, and transient status alone never proves retry safety.',
 'linked-list': 'Constant-time link updates require the relevant node or predecessor already known; locating it can take linear time, and cache behavior is workload-dependent.',
 'atomic-operation': 'Atomicity is indivisibility, not a universal lock-free or performance guarantee; read-modify-write and multi-variable invariants need explicit language and implementation guarantees.',
 'optimistic-locking': 'Zero rows matching both ID and version means no match: stale version or deletion/absence are distinct possible causes; reload and handle absence instead of blindly recreating the row.',
 'thread-safety': 'Rechecked independently: individual atomic calls do not make a multi-step invariant atomic; this concept can activate only after its corrected atomic-operation prerequisite is approved.',
}
REFERENCES = {
 'api-pagination': ['https://www.postgresql.org/docs/17/queries-limit.html'],
 'webhook': ['https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks'],
 'retry-backoff': ['https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/', 'https://www.rfc-editor.org/rfc/rfc9110#section-15.5.2'],
 'linked-list': ['https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/LinkedList.html'],
 'atomic-operation': ['https://eel.is/c++draft/atomics.lockfree'],
 'optimistic-locking': ['https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/DynamoDBMapper.OptimisticLocking.html'],
 'thread-safety': ['https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/LinkedList.html'],
}


def build():
    original=catalog.load_seed(ROOT / 'app' / 'seeds' / 'review/catalog.v3-reviewed.candidate.json')
    candidate=copy.deepcopy(original)
    patches=[]
    def edit(cid,path,text,kind=None):
        row=next(c for c in candidate['concepts'] if c['id']==cid) if kind is None else next(q for q in candidate['questions'] if q['concept_id']==cid and q['kind']==kind)
        keys=path.split('.')
        parent=row
        for k in keys[:-1]:parent=parent[k]
        last=int(keys[-1]) if isinstance(parent,list) else keys[-1]
        old=parent[last];parent[last]=text
        patches.append(dict(concept_id=cid,kind=kind,path=path,old=old,new=text,reason=REASONS[cid]))
    edit('api-pagination','theory.usage','offset 방식은 구현과 임의 페이지 이동이 단순하지만 큰 offset은 많은 행을 건너뛸 수 있습니다. keyset 방식은 마지막 정렬 키 이후를 조회하며, 성능 이점은 정렬 조건에 맞는 인덱스와 실행 계획에 달려 있습니다. 고유한 보조 키를 포함해 순서를 정합니다.')
    edit('api-pagination','theory.caution','동시 삽입·삭제로 offset 페이지가 밀릴 수 있습니다. keyset도 정렬 키가 변경되면 누락·중복이 생길 수 있어 완전한 스냅샷 일관성을 보장하지 않습니다. 일관된 스냅샷이 필요하면 별도 설계를 하고 limit 상한을 둡니다.')
    edit('api-pagination','explanation','offset은 앞쪽 삽입·삭제로 페이지 경계가 밀릴 수 있습니다. 안정적인 고유 정렬 키를 쓰는 keyset은 이 문제를 줄이지만, 정렬 키 변경이나 스냅샷 일관성까지 자동 해결하지는 않습니다.','mcq')
    edit('api-pagination','rubric','offset은 구현과 임의 페이지 이동이 단순하지만 큰 offset과 동시 변경에 불리할 수 있습니다. keyset은 고유한 안정적 정렬과 맞는 인덱스가 필요하고 임의 페이지 이동이 어렵습니다. 정렬 키 변경 때 누락·중복 가능성과 스냅샷 보장이 별개임을 설명합니다.','written')
    edit('api-pagination','rubric','created_at과 고유 id의 복합 정렬, 동일 정렬 방향의 keyset 조건, 인덱스와 실행 계획 확인, limit 상한과 다음 cursor를 설명합니다. 정렬 키 변경 시 누락·중복 가능성과 별도 스냅샷 설계가 필요한 조건도 구분합니다.','application')
    edit('webhook','theory.purpose','이벤트 발생 후 공급자가 HTTP 알림을 보내도록 해 반복 조회 비용을 줄입니다. 전달 지연이나 실패가 가능하며 즉시 수신을 보장하지 않습니다.')
    edit('webhook','theory.usage','공급자 문서에 맞는 서명 검증 등 인증 방식을 적용합니다. 이벤트를 내구성 있게 수락한 뒤 제한 시간 내 2xx로 응답하고 무거운 처리는 비동기로 수행합니다. 이벤트 ID로 중복 처리를 방지합니다.')
    edit('webhook','theory.example','결제 공급자가 완료 이벤트를 POST하면 공급자가 정한 인증 절차를 검증하고 이벤트를 저장한 뒤 주문 상태 갱신을 처리합니다.')
    edit('webhook','theory.caution','공급자별 인증·재전송·제한 시간을 확인합니다. 실패가 자동 재전송되지 않는 공급자도 있으며 중복이나 순서 역전도 대비해야 합니다. 이벤트 저장 전에 성공 응답하면 장애 시 처리를 잃을 수 있습니다.')
    edit('webhook','prompt','HMAC 서명을 제공하는 공급자의 웹훅을 받을 때 발신자 인증에 적절한 조치는?','mcq')
    edit('webhook','rubric','문제에서 명시한 HMAC 제공 조건에서 공유 비밀과 원문 본문으로 서명을 검증하는 선택지가 정답입니다. 모든 공급자에 같은 인증 방식이 있다는 일반화는 하지 않습니다.','mcq')
    edit('webhook','explanation','이 공급자는 HMAC 서명을 제공하므로 문서에 따라 원문 본문과 비밀키로 서명을 검증합니다. 주소 은닉이나 무조건 신뢰는 인증이 아니며, 다른 공급자는 별도 인증 방식을 사용할 수 있습니다.','mcq')
    edit('webhook','rubric','반복 조회를 줄이는 이벤트 알림의 장점과 전달 지연·실패 가능성을 설명합니다. 공급자의 재전송 정책을 확인하고 동일 이벤트 재수신 시 이벤트 ID로 중복 처리를 방지해야 합니다.','written')
    edit('webhook','rubric','공급자가 정한 인증 방식으로 검증하고 이벤트를 내구성 있게 저장하거나 큐에 수락한 후 제한 시간 내 2xx를 응답합니다. 무거운 처리는 비동기로 하며 이벤트 ID 기반 멱등성과 실패 재처리를 설계합니다. 3초 자체가 모든 공급자의 제한 시간이라는 가정은 하지 않습니다.','application')
    edit('retry-backoff','theory.usage','5xx·타임아웃·429도 API 정책과 멱등성에 따라 재시도 여부를 판단합니다. 잘못된 요청이나 변경 없는 잘못된 인증은 맹목적으로 반복하지 않습니다. 401은 지원되는 자격 갱신 후 다시 시도할 수 있습니다. 횟수·총 시간·백오프 상한을 두고 Retry-After를 존중합니다.')
    edit('retry-backoff','explanation','503은 일시적일 수 있어 API 정책, 멱등성, Retry-After와 재시도 한도를 확인한 뒤 후보가 됩니다. 변경 없는 잘못된 요청·인증은 반복해도 해결되지 않지만, 지원되는 인증 갱신 후의 401 재시도는 별도 판단합니다.','mcq')
    edit('linked-list','theory.purpose','삽입할 위치의 이전 노드 등 필요한 참조를 이미 알고 있을 때 원소 이동 없이 연결을 바꿉니다. 해당 위치를 찾는 데 O(n)이 들 수 있어 중간 삽입 전체가 항상 O(1)은 아닙니다.')
    edit('linked-list','theory.caution','단일 연결 리스트의 삭제·삽입에는 보통 이전 노드 참조가 필요하며 이를 찾는 비용은 별도입니다. 연결 변경 순서와 메모리·캐시 특성에 주의하고 실제 성능은 작업 부하로 확인합니다.')
    edit('linked-list','theory.easy','연결 리스트는 다음 쪽지 위치가 적힌 보물찾기 쪽지와 같아요. 끼울 곳의 이전 쪽지를 이미 알면 연결만 고치지만, 그 쪽지를 찾으려면 앞에서 따라가야 할 수 있어요.')
    edit('linked-list','explanation','인덱스로 위치를 찾는 데 O(n)이 들 수 있습니다. 단일 연결 리스트에서 삽입할 이전 노드 참조를 이미 알면 연결 변경은 O(1)입니다. 배열은 임의 접근이 O(1)이지만 중간 삽입 때 원소 이동이 필요할 수 있습니다.','mcq')
    edit('atomic-operation','theory.purpose','공유 카운터나 플래그의 한 연산을 다른 스레드에 대해 불가분으로 갱신합니다. 원자성은 항상 락 없이 실행되거나 락보다 빠르다는 뜻이 아니며 구현과 경합에 따라 달라집니다.')
    edit('atomic-operation','theory.usage','문서가 보장하는 atomic 타입과 fetch-and-add 또는 CAS를 사용합니다. 단일 연산의 원자성과 메모리 순서를 구분하고 여러 변수의 불변식은 락 등 추가 동기화로 보호합니다. lock-free 여부는 구현이 제공하는 조회로 확인합니다.')
    edit('atomic-operation','prompt','초기값이 0인 공유 카운터에 비원자적 읽기·더하기·쓰기를 두 스레드가 각 1000번 수행하며 실행 환경이 갱신 손실을 허용할 때 가능한 결과는?','mcq')
    edit('atomic-operation','rubric','두 방식 모두 적절히 사용하면 갱신 손실을 막습니다. 원자 연산의 성능과 lock-free 여부는 구현·타입·경합에 달려 있으므로 항상 더 가볍다고 요구하지 않습니다. 여러 값의 불변식은 개별 원자 연산만으로 보장되지 않아 락 등 추가 동기화가 필요함을 설명합니다.','application')
    edit('optimistic-locking','theory.summary','UPDATE ... WHERE id=? AND version=?로 갱신하고 버전을 증가시킵니다. 영향받은 행이 0이면 조건과 맞는 행이 없다는 뜻이며 버전 변경뿐 아니라 행 삭제·부재도 가능합니다. 최신 상태를 확인해 충돌과 부재를 구분합니다.')
    edit('optimistic-locking','options.1','버전 불일치 또는 행 삭제·부재 등으로 조건과 맞는 행이 없다','mcq')
    edit('optimistic-locking','explanation','id와 version 조건을 모두 만족한 행이 없었다는 뜻입니다. 다른 수정으로 버전이 바뀌었을 수도 있고 행이 삭제되었거나 처음부터 없었을 수도 있습니다. 최신 상태를 조회해 구분하고 무조건 재생성하지 않습니다.','mcq')
    edit('optimistic-locking','rubric','영향 행 수 0은 id와 version을 만족하는 행이 없음을 뜻합니다. 버전 변경과 행 삭제·부재 모두 가능하며, 최신 상태를 확인해 적절히 충돌 또는 없음으로 처리함을 이해해야 합니다.','mcq')
    edit('optimistic-locking','rubric','version 열과 WHERE id AND version 조건을 함께 사용하고 성공 시 버전을 증가시킵니다. 0행이면 최신 상태를 다시 읽어 버전 충돌인지 삭제·부재인지 구분하고, 사용자에게 비교·병합 또는 없음 처리를 제공합니다. 무조건 재시도하거나 삭제된 행을 재생성하지 않습니다.','application')
    catalog.validate(candidate)
    rows=[]
    for cid,reason in REASONS.items():
        c=next(c for c in candidate['concepts'] if c['id']==cid)
        qs=[q for q in candidate['questions'] if q['concept_id']==cid]
        rows.append(dict(concept_id=cid,decision='factual_review_eligible',reason=reason,
                         candidate_payload_sha256=seedreview.digest(dict(concept=c,questions=qs)),
                         concept_evidence=reason,
                         question_reviews={q['id']: reason+' Exact '+q['kind']+' review: '+q['rubric'] for q in qs},
                         internal_references=REFERENCES[cid],source_access_asserted=False))
    return candidate,dict(basis_sha256=seedreview.digest(original),corrections=patches,rows=rows)


if __name__=='__main__':
    # Numeric list paths are handled by the builder for the one option replacement.
    candidate,report=build()
    for name,value in [('catalog.remaining.candidate.json',candidate),('remaining-review.json',report)]:
        (ROOT/'app'/'seeds'/'review'/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(reviewed=len(report['rows']),patches=len(report['corrections']))))
