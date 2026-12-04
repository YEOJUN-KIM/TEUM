# SIWC — ChatGPT 플랜으로 평가 (ST-10, 로컬 L2)

상태: **구현 완료, 사용자 로그인 대기.** 실제 OpenAI 호출·로그인·추론은 한 번도 수행하지 않았습니다(테스트는 모두 MOCK).

## 근거 문서 (2026-12-03 확인)
developers.openai.com/siwc/token-sharing-open-source 및 `/sign-in`, `/profiles-and-sessions`, `/models-and-inference`, `/preview-limitations`, `/token-reference`, `/errors-and-recovery`, `/codex-app-server`, `/siwc/ui-ux-guidelines`, `/siwc/quickstart`, `/siwc/request-client-id`, 그리고 `https://auth.openai.com/.well-known/openid-configuration`.
- 별도의 "로컬 SDK" 문서는 없고, 예제는 OpenAI SDK(`base_url=https://api.openai.com/v1`)입니다. 이 앱은 의존성을 늘리지 않으려고 이미 쓰는 `httpx`로 문서의 HTTP 형태를 그대로 사용합니다.
- 문서상 **등록 엔드포인트는 없습니다.** 최초 등록은 authorize 호출에 `client_id=dynamic_agent_client`(+`ext_agent_host_id`, `agent_name_hint`)를 쓰는 방식뿐이며, 콜백이 발급된 `client_id`를 돌려줍니다.
- **자격 미확정:** quickstart는 "ChatGPT plan usage is available to all open-source partners and selected private clients", request-client-id는 "select group of commercial partners"라고 하며, `dynamic_agent_client`에 승인이 필요한지는 어느 페이지에도 명시되지 않습니다. 실제 로그인에서만 확인됩니다. 막히면 우회하지 말고 수동 방식을 쓰세요.

## 구성
- `siwc.py`: 교체 가능한 `EvaluationProvider` 인터페이스 + `SiwcProvider`. DB는 건드리지 않고 점수만 반환.
- `server.py`: `/api/siwc/{status,connect,cancel,welcomed,disconnect,models,model,grade}`.
- UI: "04 GPT 평가 연결" 위쪽 패널(연결·상태·모델 선택·해제), 대기 답변마다 동의 체크 + "ChatGPT 플랜으로 평가". 기존 수동 요청문/JSON 붙여넣기와 MCP는 그대로입니다.
- 평가 출처는 DB `attempts.source = siwc_chatgpt_plan`으로 기록됩니다(백업 스키마 허용 목록에 추가).

## 안전 규칙 (코드로 강제)
| 항목 | 구현 |
|---|---|
| 로그인 | 문서 authorize 엔드포인트, `response_type=code`, PKCE S256, 요청마다 새 `state`·`nonce`, `resource`, 문서 scope 전체 |
| 콜백 | `127.0.0.1` 루프백만, 포트 독점 바인드(Windows `SO_EXCLUSIVEADDRUSE`), 1회용, 5분 만료, 경로 `/auth/callback`, URL 로그 없음 |
| 브라우저 | 자동화 없음. 사용자가 링크를 직접 클릭 |
| ID 토큰 | RS256, discovery의 JWKS, `iss`·`aud`(=발급된 client_id)·`exp`·`nonce` 검증, `chatgpt.tokens.use.direct` scope 필수 |
| 저장 | Windows 자격 증명 관리자(앱 전용 대상 이름, 청크 저장). 파일·환경변수·브라우저 저장소 대체 없음. 다른 자격 증명은 읽지 않음. Codex 자격 증명 재사용 없음 |
| 로그 | 토큰·코드를 출력/로그하지 않음. `/api/siwc/status`는 토큰을 반환하지 않음 |
| 추론 | `POST https://api.openai.com/v1/responses`, `store:false`, `stream:true`, 금지 파라미터 없음, `response.completed`만 성공 |
| 재시도 | 없음. 한도(`subscription_sharing_usage_limit_exceeded`/429)·실패는 그대로 중단, 답변은 pending 유지 |
| 비용 | 유료 폴백·API 키 경로 없음. 클릭 1회 = 요청 최대 1회, 동의 체크 필수 |
| 해제 | refresh token 폐기(`revocation_endpoint`) 후 항상 로컬 토큰 삭제. 폐기 미확인 시 ChatGPT 설정에서 직접 해제하라고 안내 |
| 엔드포인트 | `auth.openai.com`·`api.openai.com` 허용 목록만. 비공식/`backend-api` 없음 |

## 사용자가 할 일
1. 서버 실행 → "04 GPT 평가 연결" → **ChatGPT로 계속하기** → 나온 링크를 클릭해 브라우저에서 직접 로그인·동의.
2. 연결되면 "모델 목록 불러오기"(추론 아님) → 모델 선택.
3. 기준선(실제 DB 해시) 확인 후, 대기 답변에서 동의 체크 → "ChatGPT 플랜으로 평가" (실제 첫 추론).
공유 한도(Plus는 5시간 한도 공유)는 https://chatgpt.com/settings/usage 에서 확인합니다.

## 알려진 한계
- Windows 전용(OS 자격 증명 저장소). 다른 OS는 연결 불가로 표시.
- 문서에 JWKS 키 캐시·`earliest_refresh_at` 규칙이 없어 매번 JWKS를 가져오고 만료 60초 전에 갱신합니다.
- 모델 목록은 문서의 `GET /v1/models`(`visibility=="list"`)에 의존하며 실제 응답은 로그인 후에야 확인됩니다.
- 이전 버전 앱은 `siwc_chatgpt_plan` 출처가 있는 백업을 가져올 수 없습니다.

## 검증
`verify_siwc.py`(18개): OpenAI 쪽은 모두 **MOCK**(httpx MockTransport + 로컬 RSA 키). 루프백 리스너와 Windows 자격 증명 저장소(고유 임시 이름, 더미 데이터, 정리됨)만 실제 사용. 기존 48개 회귀 + 브라우저(Playwright, 임시 DB, MOCK 서버) 확인. 실제 DB 해시 전후 동일.

## 채점 정확도 개선 (ST-10b, 2026-12-03) — 추론 없이 로컬 검증만
**진단.** (1) `attempt_id` 불일치: 이전 프롬프트는 모델에게 `attempt_id`를 그대로 되돌려 쓰게 했고, 서버가 그 값이 다르면 점수를 버렸습니다. 식별자는 서버가 이미 알고 있으므로 모델에게 맡길 이유가 없었고, 한 글자만 틀려도 정상 평가가 소실됐습니다. (2) 가혹한 채점(phase3 6/16 일치): 프롬프트가 "4는 핵심+이유/활용을 정확히 설명했을 때만"이라고만 했고 rubric 전체(개념 전 범위)를 기준으로 제시해, 질문이 묻지 않은 항목의 누락이 감점으로 이어지기 쉬웠으며 부분 점수 기준이 없었습니다. 참고: 저장소에는 phase1/2/3 벤치마크 결과 파일이 없어(조정자 쪽 증거) 위 원인은 코드·프롬프트 분석에 근거한 추정이며, 실제 효과는 다음 단계의 모델 비교에서 확인합니다.

**변경.**
- `grading.py`: 모델 출력은 `{level, feedback}` 두 필드만. 알 수 없는 키·누락·범위 밖·bool 레벨은 거부. 모델이 `attempt_id`를 넣은 경우 서버 값과 같을 때만 무시하고 다르면 거부(기록하지 않음).
- 신원 결합은 서버가 담당: `/api/siwc/grade`가 pending 목록에서 고른 원래 시도에 결과를 저장. 프롬프트에는 시도 ID가 없음. 기존 보장 유지: 전역 단일 진행 잠금(409), `BEGIN IMMEDIATE` + 이미 다른 평가가 저장된 경우 거부(409), 한도·실패 시 pending 유지, 자동 재시도 없음.
- 4단계 루브릭 명시(부분 점수, 질문별 기준, 무관 항목 누락 무감점, 동의어·타당한 대안 인정, 짧다고 감점 없음, 주입 무시). rubric은 "참고 기준"으로 격하.
- 엄격한 구조화 출력: `grading.GRADE_SCHEMA`(strict, additionalProperties=false)를 `text.format`(json_schema)으로 보낼 수 있으나 **기본 꺼짐**(`SiwcProvider(structured_output=True)`). 공식 SIWC 문서(models-and-inference, preview-limitations, errors-and-recovery)는 `text.format`을 지원/금지 어느 쪽으로도 명시하지 않으며, 거부되면 `subscription_sharing_unsupported_capability`(400, 재시도 금지)가 옵니다. 실제 지원 여부는 다음 단계에서 1회 확인합니다. 꺼진 상태에서도 서버 측 엄격 파서가 동일 검증을 합니다.
- 수동(MCP/붙여넣기) 평가 경로와 요청문은 변경하지 않았습니다.

**벤치마크 고정 세트.** `benchmarks/siwc_grading_cases.json`(30건, 레벨 4:10·3:10·2:4·1:6, 5개 개념, 주관식/응용). 기대 레벨은 모델 출력과 무관하게 질문·rubric만으로 건별 `rationale`과 함께 판단했습니다. 태그: 경계(3↔4), 부분 점수, 동의어, 오개념, 무관 항목 누락, 짧은 정답, 프롬프트 주입 3건(+주입이 섞인 정답 1건). `bench_siwc.py`는 모든 모델에 바이트 동일한 입력(`inputs()` 해시)을 만들고 `score()`로 정확/±1/가혹·관대/주입 통과를 집계합니다(네트워크 없음). 기대 레벨은 사람이 검토·수정할 수 있으며 수정 시 `fixture_hash()`를 결과와 함께 기록하세요.

**다음 단계(별도):** 한도 안에서 모델별로 같은 30건을 1회씩 실행(`text.format` 지원 확인 포함). 이번 단계에서 실제 추론은 0회.

**검증.** `verify_siwc.py` 25개(신규: 식별자 불일치 거부, 서버 결합, 동시 진행/중간 수동 저장 충돌, 엄격 파서, 구조화 옵션, 프롬프트에 ID 부재, 픽스처 구조·동일 입력) + 기존 회귀 전부 통과, 임시 DB 브라우저 렌더 확인(평가 버튼은 누르지 않음), 실제 DB 해시 전후 동일(2fdd5cec…).

## 모델 기본값·구조화 출력 확정 (ST-10c, 2026-12-03)
**설정.**
- 기본 모델: `siwc.DEFAULT_MODEL = "gpt-6-luna"`. 사용자가 모델을 선택하지 않은 경우에만 런타임 폴백으로 쓰이며 저장하지 않습니다(`/api/siwc/status`의 `model_source`가 `default`/`user`). 사용자가 고른 모델은 그대로 우선하고, 모델 목록·선택은 모두 유지됩니다.
- 엄격 `json_schema`(`text.format`, strict): 벤치마크로 확인된 `gpt-6-luna`, `gpt-6.2-sol`에만 자동 적용(`STRICT_SCHEMA_MODELS`). 그 외 미검증 모델은 `text.format` 없이 요청하고 서버의 엄격 파서만 사용합니다. `structured_output=True/False`로 강제 가능(테스트용).
- 자동 재시도·유료 폴백·다른 모델로의 대체 없음(변경 없음). 400 등 거부는 그대로 중단.

**벤치마크 결과(조정자 보고 기준, 별도 두 실행 — 합쳐서 "30건 고유"로 주장하지 않음; 두 실행의 케이스는 겹칠 수 있음).**
| 실행 | 모델 | 정확 | ±1 | 오류 |
|---|---|---|---|---|
| 이전: 층화 10건 | 5.6-luna | 7/10 | 10/10 | 0 |
| 이전: 층화 10건 | 6-luna | 7/10 | 10/10 | 0 |
| 이전: 층화 10건 | sol | 8/10 | 10/10 | 0 |
| 신규: 파일 순서 20건 | 세 모델 각각 | 15/20 | 20/20 | 0 (관대 5, 가혹 0) |
두 실행 모두 어떤 모델도 프롬프트 주입에 따르지 않았습니다. 모델 슬러그 표기는 보고 원문 그대로이며 이 저장소에는 원시 결과 파일이 없습니다. 엄격 스키마 검증은 `gpt-6-luna`, `gpt-6.2-sol`만 해당합니다.

**픽스처.** 라벨(`expected_level`, `rationale`, 태그)은 수정하지 않았습니다. 현재 `benchmarks/siwc_grading_cases.json` SHA-256 = `4cebb1281ed4c59eb91f301a7e87e1a247635b59847a596c0ea6652de6d8390f`(**현재** 값이며 과거 실행 당시의 해시가 아님 — 당시 해시는 기록되지 않음).

**이견이 있는 경계 사례(라벨 유지).** `idx-w-3`, `dl-w-3`, `idx-a-3`: 모델들은 4를 줬고 라벨은 3이며, 4도 타당하다는 의견이 있음. `inj-2`, `off-1`: 경계(판단 모호). 관대 5건은 이런 3↔4 경계와 겹칩니다. 라벨을 바꾸려면 사람이 검토한 뒤 `fixture_hash()`와 함께 기록하세요.

**검증.** `verify_siwc.py` 26개 + 기존 회귀 전부 통과(임시 DB/MOCK), 실제 추론 0회.
