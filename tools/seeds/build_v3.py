"""Offline additive build. Frozen v2 + nine foundational concepts, never repurpose IDs.

All authored records stay pending. Retrieval scope is documented separately in the report.
"""
import copy
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
ROOT = PROJECT / 'app' / 'seeds'  # seed data dir
sys.path.insert(0, str(PROJECT / 'app'))
import catalog

PENDING = dict(status='pending', reviewer=None, reviewed_at=None)

# id, category, title, English term, prereqs, summary, purpose, usage, example,
# caution, easy, primary URL, MCQ prompt/options, written prompt, application prompt
ROWS = [
('os-process', 'Operating Systems', '프로세스와 CPU 가상화', 'Process', [],
 '프로세스는 실행 중인 프로그램이며 명령 위치, 레지스터와 주소 공간 같은 실행 상태를 가집니다.',
 '운영체제가 여러 프로그램에 CPU 시간을 나누는 방식을 이해합니다.',
 '실행 가능 상태와 I/O 대기 상태를 구분해 CPU 사용률을 해석합니다.',
 '한 코어에서도 운영체제가 실행 대상을 바꾸면 여러 프로세스가 번갈아 진행합니다.',
 '동시에 진행되는 것과 여러 코어에서 실제 병렬 실행되는 것은 다릅니다.',
 '한 요리사가 여러 주문을 번갈아 처리하듯 CPU 시간을 나눕니다.',
 'https://pages.cs.wisc.edu/~remzi/OSTEP/cpu-intro.pdf',
 '한 코어에서 여러 프로세스가 진행할 수 있는 이유는?',
 ['운영체제가 실행 대상을 전환하며 CPU 시간을 나눈다', '각 프로세스가 물리 CPU를 새로 만든다', '모든 프로세스가 항상 같은 순간 실행된다', '프로그램 파일은 실행 상태와 같다'],
 '프로그램 파일과 실행 중인 프로세스의 차이를 설명하세요.',
 '다운로드를 기다리는 프로세스와 계산 중인 프로세스가 있습니다. CPU 시간을 어떻게 사용할 수 있나요?'),
('os-virtual-memory', 'Operating Systems', '가상 주소 공간', 'Virtual Address Space', ['os-process'],
 '각 프로세스의 가상 주소 공간은 물리 메모리와 구분되는 메모리 추상화입니다.',
 '주소 변환과 프로세스 사이의 메모리 격리가 필요한 이유를 이해합니다.',
 '가상 주소를 물리 RAM 위치와 동일하게 취급하지 않고 주소 공간의 관점에서 봅니다.',
 '두 프로세스에서 같은 숫자의 가상 주소를 사용해도 같은 물리 위치를 뜻하지 않습니다.',
 '가상 메모리를 단순히 디스크 스왑과 동일시하면 주소 변환과 보호 기능을 놓칩니다.',
 '각 입주자에게 별도 방 번호 체계를 보여 주는 것처럼 주소를 추상화합니다.',
 'https://pages.cs.wisc.edu/~remzi/OSTEP/vm-intro.pdf',
 '서로 다른 프로세스의 같은 가상 주소는 무엇을 의미하나요?',
 ['반드시 같은 물리 메모리를 뜻하지 않는다', '반드시 같은 데이터를 뜻한다', '메모리 보호를 자동으로 우회한다', '가상 주소는 항상 디스크 위치다'],
 '가상 주소 공간이 격리와 프로그래밍에 주는 이점을 설명하세요.',
 '두 프로세스가 같은 주소를 출력했습니다. 같은 데이터를 공유한다고 결론 내려도 될까요?'),
('os-files', 'Operating Systems', '파일과 디렉터리', 'Files and Directories', ['os-process'],
 'UNIX 계열 파일 인터페이스에서 파일은 바이트 열이고 디렉터리는 이름과 파일을 연결합니다.',
 '영속 저장소를 프로그램에서 다루는 기본 추상화를 이해합니다.',
 '파일을 열어 얻은 디스크립터로 읽기와 쓰기를 요청하고 사용 후 닫습니다.',
 '문서의 경로를 열어 바이트를 읽는 것과 디렉터리 목록을 조회하는 것은 다른 작업입니다.',
 '메모리에서 쓰기 호출이 끝난 것만으로 정전 이후의 영속성을 보장했다고 단정하지 않습니다.',
 '파일은 내용이 담긴 공책, 디렉터리는 공책 이름을 찾는 목록과 비슷합니다.',
 'https://pages.cs.wisc.edu/~remzi/OSTEP/file-intro.pdf',
 'UNIX 파일과 디렉터리의 기본 역할은?',
 ['파일은 바이트 열, 디렉터리는 이름을 파일에 연결한다', '디렉터리는 CPU 실행 상태다', '파일은 항상 텍스트만 담는다', '파일 경로는 프로세스 레지스터다'],
 '파일 내용과 디렉터리 이름의 역할을 구분하세요.',
 '저장 성공 후 정전으로 데이터가 사라졌습니다. 쓰기 완료와 영속성의 차이를 어떻게 조사하나요?'),
('genai-subword', 'Generative AI', '서브워드 토큰', 'Subword Tokenization', [],
 '서브워드 토큰화는 단어보다 작은 조각을 활용해 드문 단어도 조각의 시퀀스로 표현합니다.',
 '텍스트를 모델이 처리하는 단위로 바꾸는 방법을 이해합니다.',
 '토큰화 결과는 해당 토크나이저의 어휘와 분할 규칙을 기준으로 확인합니다.',
 '드문 합성어를 이미 알려진 여러 서브워드로 나누어 표현할 수 있습니다.',
 '토큰 하나가 항상 단어 하나이거나 문자 하나라고 가정하지 않습니다.',
 '낯선 단어를 익숙한 작은 블록으로 나누어 읽는 것과 비슷합니다.',
 'https://arxiv.org/abs/1508.07909',
 '서브워드 방식이 드문 단어를 다루는 방법은?',
 ['작은 조각의 시퀀스로 표현한다', '모든 드문 단어를 반드시 삭제한다', '단어 하나를 언제나 토큰 하나로 만든다', '토큰화 없이 원문을 숫자로 동일시한다'],
 '서브워드가 고정 단어 어휘의 한계를 어떻게 줄이는지 설명하세요.',
 '새로운 제품 이름이 사전에 없습니다. 서브워드 방식의 표현과 의미 이해를 구분해 설명하세요.'),
('genai-transformer', 'Generative AI', '트랜스포머와 어텐션', 'Transformer and Attention', ['genai-subword'],
 '원래 트랜스포머는 순환이나 합성곱 없이 어텐션 중심으로 구성한 시퀀스 변환 구조입니다.',
 '입력 위치 사이의 관계를 사용하는 구조적 아이디어를 이해합니다.',
 '원 논문의 인코더와 디코더 구조를 구분하고 모든 현대 모델이 같은 구조라고 일반화하지 않습니다.',
 '번역 모델은 문장의 관련 위치에 어텐션을 적용해 시퀀스를 변환합니다.',
 '어텐션 가중치를 사실 검증이나 사람과 같은 이해의 보증으로 취급하지 않습니다.',
 '문장을 읽으며 관련된 위치를 서로 연결해 참고하는 구조로 생각할 수 있습니다.',
 'https://arxiv.org/abs/1706.03762',
 '원래 트랜스포머의 핵심 구조적 특징은?',
 ['순환과 합성곱 대신 어텐션을 중심으로 구성한다', '어텐션을 전혀 사용하지 않는다', '입력 위치 사이 관계를 모두 무시한다', '모든 출력의 사실성을 구조만으로 보장한다'],
 '트랜스포머가 원 논문에서 제시한 구조적 변화를 설명하세요.',
 '팀원이 어텐션이 있으므로 출력은 항상 참이라고 주장합니다. 구조와 검증을 어떻게 구분하나요?'),
('genai-rag', 'Generative AI', '검색 증강 생성', 'Retrieval Augmented Generation', ['genai-transformer'],
 'RAG는 생성 모델의 파라미터 지식과 외부 문서 검색을 결합하는 접근입니다.',
 '외부 지식에 접근하고 답변 근거를 추적할 수 있는 설계 방향을 이해합니다.',
 '질문과 관련된 문서를 검색해 생성에 활용하며 검색 품질과 답변 품질을 따로 평가합니다.',
 '원 논문은 위키피디아의 밀집 벡터 인덱스를 생성 모델과 결합합니다.',
 '논문의 성능 개선은 모든 답변의 정확성 보증이 아닙니다. 검색 누락과 근거 불일치를 점검합니다.',
 '기억만으로 답하는 대신 자료를 찾아 참고하며 답을 만드는 방식입니다.',
 'https://arxiv.org/abs/2005.11401',
 'RAG가 결합하는 두 요소는?',
 ['생성 모델의 파라미터 지식과 외부 검색 메모리', '디스크 포맷과 CPU 스케줄러', '검색 없는 암기와 정확성 보증', '답변 삭제와 네트워크 차단'],
 'RAG에서 검색과 생성이 맡는 역할을 구분하세요.',
 '검색된 문서와 다른 수치를 답한 시스템을 평가하려면 무엇을 각각 확인해야 하나요?'),
('physical-feedback', 'Physical AI', '센서와 피드백 제어', 'Sensor Feedback Control', [],
 '로봇 제어기는 센서 측정과 목표를 바탕으로 구동기 명령을 반복 갱신합니다.',
 '물리 세계에서 관찰과 행동이 연결되는 기본 루프를 이해합니다.',
 '목표 동작, 센서 피드백, 제어기와 구동기의 역할을 구분합니다.',
 '관절 제어기는 목표 움직임과 관절 센서 측정을 입력으로 모터 명령을 갱신합니다.',
 '명령을 보낸 것과 목표 상태에 도달한 것은 다릅니다. 피드백을 확인해야 합니다.',
 '자전거를 탈 때 현재 방향을 보고 핸들을 계속 조정하는 것과 비슷합니다.',
 'https://modernrobotics.northwestern.edu/nu-gm-book-resource/11-1-control-system-overview/',
 '피드백 제어 루프에서 센서 측정의 역할은?',
 ['현재 상태를 반영해 구동기 명령을 갱신하게 한다', '물리 세계를 관찰하지 못하게 한다', '목표와 무관한 고정 명령만 강제한다', '명령이 성공했다는 증거 없이 성공을 확정한다'],
 '목표, 센서, 제어기와 구동기의 관계를 설명하세요.',
 '로봇 관절에 목표를 보냈지만 아직 도달하지 않았습니다. 명령 전송과 피드백 확인을 구분하세요.'),
('physical-frames', 'Physical AI', '좌표계와 강체 변환', 'Coordinate Frames and Rigid Transformations', ['physical-feedback'],
 '3차원 강체의 위치와 방향은 회전과 병진을 합친 4×4 동차 변환으로 표현할 수 있습니다.',
 '센서 좌표와 로봇 기준 좌표를 혼동하지 않고 표현을 변환합니다.',
 '변환이 어느 좌표계에서 어느 좌표계로 가는지 첨자로 명시해 합성합니다.',
 'T_sb와 T_bc를 곱하면 T_sc를 얻으며 곱셈 순서는 일반적으로 바꿀 수 없습니다.',
 '행렬 곱은 일반적으로 교환법칙이 성립하지 않습니다. 역변환은 좌표계 방향을 바꿉니다.',
 '각자 다른 지도 기준으로 적은 위치를 같은 지도 기준으로 바꾸는 것과 비슷합니다.',
 'https://modernrobotics.northwestern.edu/nu-gm-book-resource/3-3-1-homogeneous-transformation-matrices/',
 'T_sb와 T_bc의 합성으로 T_sc를 얻는 식은?',
 ['T_sb T_bc', 'T_bc T_sb가 항상 같다', 'T_sb + T_bc', '변환 순서는 어떤 경우에도 무관하다'],
 '회전과 병진, 변환 방향과 곱셈 순서를 설명하세요.',
 '카메라 기준 물체 위치를 로봇 기준 위치로 옮길 때 어떤 좌표계 관계를 확인해야 하나요?'),
('physical-sim2real', 'Physical AI', '시뮬레이션과 현실의 차이', 'Simulation to Reality', ['physical-feedback'],
 '시뮬레이션과 현실의 차이는 학습한 시각 모델의 실제 환경 전이를 어렵게 할 수 있습니다.',
 '시뮬레이션 성능만으로 실제 로봇 성능을 확정할 수 없는 이유를 이해합니다.',
 '도메인 무작위화는 렌더링 조건을 다양하게 바꾸어 시각 모델의 전이를 돕는 방법입니다.',
 '원 논문은 무작위 텍스처로 만든 시뮬레이션 이미지로 물체 위치 검출기를 학습했습니다.',
 '그 실험의 성공을 모든 로봇과 환경의 성능 또는 안전성 보증으로 일반화하지 않습니다.',
 '연습장의 다양한 모습을 경험해 실제 현장 변화에 대비하는 것과 비슷합니다.',
 'https://arxiv.org/abs/1703.06907',
 '원 논문의 도메인 무작위화가 바꾼 것은?',
 ['시뮬레이터의 렌더링 조건을 다양화했다', '현실에서의 성능을 검증 없이 확정했다', '모든 센서를 제거했다', '학습 데이터를 항상 한 장으로 고정했다'],
 '현실 차이와 시각적 도메인 무작위화의 관계를 설명하세요.',
 '시뮬레이션 검출 점수가 높습니다. 실제 환경에서도 성공한다고 말하기 전에 어떤 한계를 밝혀야 하나요?'),
]


def build():
    p = json.loads((ROOT / 'catalog.v2.json').read_text(encoding='utf-8'))
    p.update(release='developer-foundations-109', version=1)
    p['categories'] += [dict(id=k, title=k) for k in ('Operating Systems', 'Generative AI', 'Physical AI')]
    for order, row in enumerate(ROWS, 100):
        cid, cat, title, en, pre, summary, purpose, usage, example, caution, easy, url, mcq, opts, written, application = row
        p['concepts'].append(dict(id=cid, category=cat, difficulty=1 if not pre else 2, order=order,
            prerequisites=pre, related_terms=[en], lesson=dict(id=cid, category=cat, title=title, note=summary),
            theory=dict(summary=summary, purpose=purpose, usage=usage, example=example, caution=caution, easy=easy),
            meta=dict(en=en, abbr=[], aliases=[title], added='2026-12-03'),
            sources=[dict(title=en + ' — primary author source', url=url, authority='primary', verification='pending')],
            factual_review=copy.deepcopy(PENDING)))
        # Unique rubrics explicitly link the question to required reasoning and a misconception.
        for kind, prompt in (('mcq', mcq), ('written', written), ('application', application)):
            q = dict(id=f'{cid}:{kind}:v1', concept_id=cid, kind=kind, prompt=prompt,
                     rubric=f'{title}: {prompt} 핵심 설명은 다음을 포함해야 합니다: {summary} 오해를 피할 점: {caution}',
                     factual_review=copy.deepcopy(PENDING))
            if kind == 'mcq':
                choices = list(opts)
                slot = (order - 100) % 4
                choices[0], choices[slot] = choices[slot], choices[0]
                q.update(options=choices, correct=slot, explanation=summary + ' ' + caution)
            p['questions'].append(q)
    catalog.validate(p)
    return p


if __name__ == '__main__':
    p = build()
    (ROOT / 'catalog.v3.json').write_text(json.dumps(p, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(len(p['concepts']), len(p['questions']))
