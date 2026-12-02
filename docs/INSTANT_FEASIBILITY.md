# ST-10 — 공식 GPT Instant 연결 가능성 조사 (2026-12-02)

**판정: BLOCKED (미검증).** 로그인된 ChatGPT 호스트가 이 작업 환경에 없어 실제 Instant 채점·왕복 지연·사용량 차감은 측정하지 못했습니다. 로컬 MCP 서버·폴백은 검증했습니다. MCP 워커나 로컬 시험 클라이언트의 결과를 Instant 결과로 간주하지 않습니다.

## 1. 공식 문서로 확인한 사실 (문서 날짜는 대부분 미표기)

| 항목 | 확인 내용 | 출처 |
|---|---|---|
| ChatGPT가 MCP 서버를 쓰는 방법 | ChatGPT는 **원격** MCP 서버에 연결합니다("Can I connect to a local MCP server? Not directly"). 로컬 서버는 공개 HTTPS 엔드포인트, 개발용 터널 또는 Secure MCP Tunnel이 필요하고 엔드포인트에 `/mcp` 경로를 포함합니다. | [연결 가이드](https://developers.openai.com/plugins/deploy/connect-chatgpt), [도움말](https://help.openai.com/en/articles/12584461-developer-mode-and-mcp-apps-in-chatgpt) |
| 플랜 | 도움말 기준: 사용자 정의 MCP 서버·전체 MCP는 Business·Enterprise/Edu(웹). Pro는 Apps SDK 앱 제작과 읽기/가져오기 권한의 사용자 정의 MCP 연결. 모바일 불가. 조건은 바뀔 수 있어 사용 계정에서 확인해야 합니다. | 도움말 |
| 인증 | 서버 추가 시 OAuth 또는 인증 없음 선택, 위험 경고 승인 필요. | 연결 가이드 |
| 앱 UI → 대화 | UI(iframe)는 MCP Apps 브리지로 호스트와 통신합니다. `ui/message`(ChatGPT 별칭 `window.openai.sendFollowUpMessage({prompt})`)는 "ChatGPT에 컴포넌트가 작성한 메시지를 게시하도록 요청"합니다. | [UI 안내](https://developers.openai.com/plugins/build/chatgpt-ui), [Reference](https://developers.openai.com/plugins/reference) |
| 도구 호출 | `window.openai.callTool`로 위젯에서 다른 MCP 도구 호출 가능. 도구 가시성은 `_meta.ui.visibility`(model/app). | UI 안내 |
| 모델 선택·강제 | 조사한 페이지 어디에도 MCP 서버·앱이 **Instant를 지정/강제**하거나 모델 추론을 직접 요청(sampling)하는 방법은 **기술되어 있지 않습니다.** | 위 페이지들 |
| 독립(localhost) 웹앱 → ChatGPT 모델 | 문서화된 경로 없음. 이 앱의 독립 브라우저에는 `window.openai`가 없습니다(ST-03 실측). | RESULTS.md §8 |
| 사용량/과금 | 개발자 모드 커넥터·앱의 사용량 한도·과금·Instant 메시지 한도를 설명한 페이지를 찾지 못했습니다. | — |

## 2. 앱 → Instant 가능한 경로 (문서 기반 추정, 미검증)

1. **사용자가 ChatGPT 대화에서 시작**: 터널/원격으로 이 MCP 서버를 사용자 계정에 등록 → 대화에서 `study_pending` → 모델(사용자가 대화에서 고른 모델)이 평가 → `study_save_evaluation`. 서버는 어떤 모델이 호출했는지 확인할 수 없으므로 출처는 `mcp_client_unverified`입니다.
2. **MCP Apps UI**: 이 앱 화면을 ChatGPT iframe 위젯으로 만들고 `ui/message`로 평가 요청 메시지를 대화에 게시. 모델 응답 유발 여부, 사용자 클릭 필요 여부, 사용 모델은 문서에 명시되지 않아 **실제 계정에서 확인해야 합니다.**
3. 독립 localhost 앱이 사용자 조작 없이 Instant를 호출하는 문서화된 공식 경로는 찾지 못했습니다. 비공식 API·유료 API·인증 우회는 쓰지 않았습니다.

## 3. 실제로 실행한 검증 (`verify_instant.py`, 합성 임시 DB, 네트워크·AI·계정 없음)

- 공식 Python MCP SDK 클라이언트 stdio 왕복: `study_connection_check`(`instant_direct_call: "unavailable"`, `ai_request_sent: false`) → `study_pending` → `study_save_evaluation` → `study_history`, 출처 `mcp_client_unverified`.
- 지연(이 PC, 로컬 프로세스, 표본 소수): `study_pending` 읽기 중앙값 약 3.6ms(첫 호출 약 46ms), 저장+이력 재조회 약 42ms, 수동 가져오기 폴백 HTTP 약 44ms. **GPT↔MCP 왕복·모델 추론 시간이 아닙니다.** 원자료는 `instant-verification.json`.
- 로컬 폴백(주관식 "평가 요청문 복사 → JSON 붙여넣기")은 계정 없이 동작하며 출처는 `manual_import_unverified`.

## 4. 남은 간극 (BLOCKED 사유)

- 로그인된 ChatGPT 호스트 없음(Orca 브라우저는 로그아웃 상태였고 인증정보를 이동·우회하지 않음).
- 미측정: 실제 Instant 평가 품질, ChatGPT↔MCP 왕복 지연, Instant 메시지 한도·공유 사용량 차감, `ui/message`의 모델 응답 유발 여부, 터널/플랜 요건 충족 여부.
- 다음 단계(사용자 계정에서 직접): 플랜·권한 확인 → 터널 노출 여부 판단(이 앱은 인증·TLS가 없고 loopback 전제이므로 외부에 열기 전에 인증 계층을 먼저 설계) → 대화에서 Instant를 직접 선택해 평가 1건 → 사용량 화면 전후 비교.
