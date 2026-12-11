# 학습 콘텐츠 출처 및 권리 안내

> 2026-12-11 공개 준비 점검. 이 문서는 현재 저장소 상태를 있는 그대로 기록하며, **저작권 검토를 통과했다는 선언이 아닙니다.**

## 현재 콘텐츠 구성 (`app/seeds/catalog.v3.json`, 109개 개념 / 327개 문제)

- 개념 설명, 문제, 해설, 루브릭은 프로젝트에서 작성한 한국어 원문입니다(`rights.validate`: `origin` 없음 = 원문 작성). 외부 문서를 복사·번역해 포함한 항목은 확인되지 않았습니다. 다만 문장 단위 대조는 수행하지 않았습니다.
- 개념마다 참고 링크(`sources`)가 붙어 있습니다: 116개 항목, 고유 URL 95개, 모두 `authority: primary`, **모두 `verification: pending`**. 링크는 참고용 포인터이며 해당 문서의 내용이나 라이선스를 가져온 것이 아닙니다.
- 링크 도메인: postgresql.org 19, rfc-editor.org 19, developer.mozilla.org 17, docs.python.org 15, scikit-learn.org 12, cheatsheetseries.owasp.org 12, git-scm.com 6, arxiv.org 4, 기타 12(wisc.edu, mit.edu, react.dev, northwestern.edu, ietf.org, docs.github.com, cppreference.com).
- 사실 검토 상태: 개념 109개 중 `legacy_unreviewed` 20, `pending` 89. 문제 327개 중 `legacy_unreviewed` 60, `pending` 267. 저장소 안에는 검토 통과로 표시된 항목이 없습니다. 사용자 DB에서 개별 승인된 항목은 로컬 학습 데이터에만 존재하며 이 저장소로 검증할 수 없습니다.
- 외부 출처 문제 가져오기: 실제 항목 0개. 가져오기 기능은 라이선스·접근성 증빙(`app/rights.py`)을 요구하며, `question-import.synthetic.json`은 합성 예시입니다.

## 확인하지 못한 것 (후속 조치)

1. 116개 링크의 현재 접근성과 각 사이트의 이용 조건은 검증하지 않았습니다(외부 접속 없음). 링크는 "참고 문서"로만 표기하고, 승인 상태를 근거로 문서의 정확성을 보증하지 않습니다.
2. 사실 정확성 검토는 공개 저장소 기준으로 미완료입니다. 공개 시 "검증 완료"로 안내하지 마세요.
3. 면접 답변 시드(`app/seeds/authoring/interview.*`)와 `review/` 후보 파일도 같은 원문 작성 전제이며 문장 단위 표절 대조는 하지 않았습니다.
4. 앱 아이콘은 소유자가 직접 제작했다고 확인되었습니다(소유자 진술, [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) 참고).

## 이용 안내

별도 라이선스 파일이 없으므로 이 저장소의 코드와 학습 콘텐츠는 모든 권리가 저작권자에게 있습니다. 포트폴리오 열람 목적으로 공개되며, 저작권자의 별도 허가 없이 복제·수정·재배포·상업적 이용 권한을 부여하지 않습니다. 제3자 구성요소는 각자의 라이선스를 따르고, GitHub 이용약관에 따른 열람·포크 권한은 별개입니다.
