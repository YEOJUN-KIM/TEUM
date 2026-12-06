# SIWC registration lifecycle — ST-SIWC-REGISTRATION-LIFECYCLE-20261206

## Root cause (confirmed in code) vs hypothesis
**Confirmed defects (source + synthetic tests):**
1. `app/siwc.py` kept the issued `client_id` only in memory and persisted it at the very end of `_finish_login` (after exchange, ID-token verify, scope check, store save). Any failure after the callback (HTTP/TLS/network error, bad token JSON, ID-token/JWKS failure, store write failure) threw away a registration the user had *already consented to*; the next click sent `client_id=dynamic_agent_client` again => a new client + new "Developer Study POC" grant mail. Official docs (sign-in page): "retain the issued client_id", "if code exchange returns invalid_grant ... start a fresh authorization with the issued client ID retained".
2. `WindowsCredentialStore._read/load` turned *every* failure (access denied, API error, missing chunk, corrupt JSON) into `None` == "no registration" => silent re-registration, and a following save could overwrite the unreadable record.
3. `host_id` was regenerated on every attempt until a fully successful login (docs: persist it before first sign-in).
4. Cancel / new-login vs in-flight exchange race: cancel only worked while `state_name=="waiting"`, which is still true during the exchange; the handler later forced `done` and stored tokens after the user cancelled; `stage` was overwritten after cancel.
5. "saved" was never read back; a save the next process could not read looked like a silent "disconnected" with no error. Diagnostics lived only in memory (lost on UI reload/restart).
6. Token response hardening: non-dict JSON, missing/non-string id_token, bad `expires_in`, non-JSON JWKS raised unclassified exceptions.

**Hypothesis (NOT verified, cannot be without live data/credential access):** that the user's 6 "Developer Study POC" grants were produced by defect 1 (or 2). The code path reproduces exactly that signature (several registrations before a success; consent mail at callback time though the UI shows nothing) but the real failing stage (TLS/network, store) for the user's machine is unconfirmed. The extra "POC1" grant is consistent with the separate standalone POC using its own Credential Manager service name (deliberately separate environment: `StudyPOC-DESKTOP-SIWC-POC-20261206/v1`), but I do not claim which client maps to which grant. Not claimed resolved.

## Exact registration behaviour now
- Registration identity is a separate atomic record (`<service>/reg`, single CredWrite) distinct from the legacy chunked session record (`<service>/n`, `c<i>`, unchanged layout => rollback-compatible).
- `start_login`: resolve registration (reg record, else legacy session record). Verifiably none => persist `host_id` (+read-back) BEFORE the browser URL is returned; if the store is unreadable/unwritable/corrupt => fail closed with Korean guidance, no listener, no URL, no registration, no overwrite.
- First-time: `client_id=dynamic_agent_client`, `agent_name_hint="틈 (Teum)"` (docs: actual app name, display metadata, user may edit; sent only on first registration; existing clients are never renamed).
- Callback with state validated: issued `client_id` regex-validated (never `dynamic_agent_client`) and persisted BEFORE the code exchange. Failures afterwards keep it; retries/restarts reuse it (registration count stays 1). A save failure at this point stops before exchange with an explicit "do not retry until the store is fixed" message.
- Success: session saved, read back, registration marked confirmed. Corrupt old session + valid registration => login allowed (tokens unusable anyway); unreadable store => blocked.
- Cancel/supersede during in-flight exchange: nothing stored, state stays `cancelled`, registration kept. ID-token signature/iss/aud/exp/nonce, PKCE, state, scope checks unchanged.
- Sanitized last-login outcome (state, failed stage, error class, Korean message; no URL/code/state/token/email) persisted atomically to `siwc_last_login.json` next to the DB; shown after UI reload/restart. `status()` never raises; reports `storage_state` (ok/missing/corrupt/unavailable) and `registration` (none/pending/registered/unreadable); `connected` only from the real store.
- No automatic grant cleanup, no revoke, no credential deletion, no hard-coded client id, no live-store access.

## Changes
`app/siwc.py`, `app/static/app.js` (diagnostic/storage/registration lines), `tests/verify_siwc_registration.py` (new, 27 tests), `desktop/desktop_selftest.py` (native GUI scenarios for unavailable/corrupt store), this report.

## Tests (all synthetic: fake win32cred injected, MockTransport, no browser, no real store)
- `verify_siwc_registration.py` 27/27 (fake Credential Manager with fault injection; provider mock issues a new client per registration; fresh-process simulation; legacy formats; atomic single-write registration; provider success + local persistence failure; read-back failure; in-flight cancel/supersede; stale/wrong state; invalid client ids; bad expires_in; diagnostics sanitized/surviving restart).
- Existing: `verify_siwc` 26/26, `verify_siwc_callback` 14/14, `verify_desktop` 24/24, `verify_tutor` 20/20, `verify_settings` 7/7. `verify_refill` has 1 pre-existing error (missing `data/catalog.seed.json` after the layout migration; unrelated).
- Negative control: with the old "id kept only in memory" behaviour the same scenario registers 2 clients after one failure + 3 retries instead of 1.
- Packaged frozen GUI self-test (candidate c): `all_pass: true`, incl. new `siwc_store_unavailable_*` / `siwc_store_corrupt_*` (Korean guidance shown, 0 writes, no URL opened, no listener). Screenshots: `desktop/build/selftest_regfixc/siwc-store-*.png`.
- Existing legacy tests created throwaway-named Credential Manager entries before; the new tests never touch the real store.

## Candidate
`desktop/dist-regfix20261206c/StudyDesktop/StudyDesktop.exe` (built with the existing POC venv). `dist-regfix20261206b` is an earlier build of the same code without the new self-test scenario (can be ignored). `desktop/dist`, `dist-authfix`, `dist-authcallback` untouched; no process restarted; no Git mutation. Web path = same `app/siwc.py`.

## Migration / rollback
Additive: reads legacy single record, copies registration into `<svc>/reg`, never edits/deletes the legacy record. Rollback to old code: session record layout is unchanged (old code still reads it); the extra `reg` credential and `siwc_last_login.json` are ignored. Caveat: a first-time registration that failed before success exists only in `reg`, which old code ignores (it would register again, as it always did). The session record write is still multi-credential (non-atomic) — mitigated by the separate atomic registration and by read-back; a torn session record now reports `corrupt` instead of being silently treated as absent.

## Residual risks / not done
- Unconfirmed registration with a persistent audience mismatch would be reused (reported as an ID-token error each time); no automated reset (deliberate: no cleanup without the user).
- The docs describe one registration per ChatGPT account; the app still models a single account. `id_token_hint`/`login_hint` not added.
- A callback that arrives after the 300 s timeout is not accepted (registration then lost for that consent) — unchanged.
- Discarded tokens of a cancelled in-flight exchange are not revoked server-side.
- `siwc_last_login.json` is a new file in the data dir (check backup/portable scope if relevant).
- Independent Codex read-only review was NOT performed (worker-start is NO-GO); Skill `security-review` (built-in) was applied inline to the changed files: no exploitable finding (state is validated before anything is persisted; client_id regex-validated; diagnostics contain only fixed Korean text + exception type names; HTML pages use fixed strings).

## Remaining user verification (single step, no new grant)
After installing the candidate, use the app's connect button once only if you intend to; no action is required to verify the code. A non-secret way to learn the real failure: the app now shows "실패 지점/분류" for the last attempt (class e.g. `network:ConnectError`, `store:unavailable`) — if a failure shows up, report that class. Do not delete any existing grant.
