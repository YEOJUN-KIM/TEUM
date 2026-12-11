# Third-party notices (TEUM / Study_Poc)

> 2026-12-11 점검 기준. 이 저장소는 아래 구성요소를 **소스로 재배포하지 않습니다.** Python 패키지는 `setup.cmd`가 PyPI에서 설치하고, Android 의존성은 Gradle 빌드 시 내려받습니다. 라이선스 표기는 설치된 패키지 메타데이터(`.venv`의 dist-info)에서 확인한 값입니다. 라이선스 전문(全文)은 각 패키지 배포본에 포함되어 있으며, **빌드된 APK나 번들을 재배포하는 경우** 각 라이선스의 고지 의무를 별도로 이행해야 합니다(아래 "미확정" 참고).

## Python 의존성 (`requirements.lock.txt`, 39개)

| 라이선스 (메타데이터 기준) | 패키지 |
|---|---|
| MIT | annotated-doc, annotated-types, anyio, attrs, fastapi, fsrs, h11, httpx-sse, jsonschema, jsonschema-specifications, mcp, mcp-types, pydantic, pydantic-core, pydantic-settings, PyJWT, referencing, rpds-py, truststore, typing-inspection |
| MIT-0 | cffi |
| BSD-3-Clause | click, httpcore, httpcore2, httpx, httpx2, idna, pycparser, python-dotenv, sse-starlette, starlette, uvicorn |
| Apache-2.0 | opentelemetry-api, python-multipart |
| Apache-2.0 OR BSD-3-Clause | cryptography |
| MPL-2.0 | certifi (Mozilla CA 번들, 파일 단위 카피레프트) |
| PSF | pywin32 (Windows 전용), typing_extensions (PSF-2.0) |

## Android 빌드 구성요소

| 구성요소 | 용도 | 라이선스 | 상태 |
|---|---|---|---|
| Chaquopy 17.2.0 (Gradle 플러그인) | APK 내 Python 실행 | MIT | 확인(2026-12-11): Maven Central의 17.2.0 POM `<license>`=MIT, chaquo.com/chaquopy/license/ "12.0.1부터 무료·오픈소스, 라이선스 제한 제거". APK에는 CPython(PSF)과 pip 패키지가 함께 들어가므로 APK 배포 시 각 고지 필요 |
| androidx.webkit 1.14.0 | WebView 보조 | Apache-2.0 | 확인(2026-12-11): dl.google.com Maven `webkit-1.14.0.pom` `<license>`=Apache Software License 2.0. APK 재배포 시 라이선스 고지 필요 |
| Gradle Wrapper (`gradle-wrapper.jar`, 저장소에 포함; 9.6.0 배포 지정) | 빌드 | Apache-2.0 | 확인(2026-12-11): gradle/gradle `v9.6.0` 태그의 LICENSE=Apache License 2.0. 저장소의 jar 바이너리 자체의 해시 대조는 하지 않음 |
| Android Gradle Plugin 9.5.0, Android SDK | 빌드 | Apache-2.0 / Android SDK 약관 | 빌드 도구이며 저장소에 포함되지 않음 |
| fsrs 6.3.4 (Chaquopy pip) | 복습 일정 | MIT | 위 표와 동일 |

위 3개 항목은 2026-12-11 공개 공식 자료(Maven Central/Google Maven POM, 공식 라이선스 페이지, 공식 저장소 태그)로 라이선스 종류를 확인했습니다. 소스 저장소 열람(포트폴리오) 목적에는 추가 고지 의무가 없고, 빌드된 APK를 배포할 때의 번들 고지 이행은 아직 수행하지 않았습니다.

## 글꼴·이미지

- 웹 UI는 시스템 글꼴 이름(Segoe UI, Malgun Gothic)만 지정하며 글꼴 파일을 포함하거나 외부에서 불러오지 않습니다.
- 앱 아이콘(`app/static/favicon.*`, `apple-touch-icon.png`, `android/app/src/main/res/mipmap-*`)은 프로젝트 소유자가 직접 제작했습니다(소유자 확인, 2026-12-11). 외부 아이콘 세트나 제3자 저작물은 사용하지 않았습니다. 이 확인은 소유자의 진술이며 저장소 기록으로 별도 검증되지 않았습니다.

## 학습 콘텐츠

학습 콘텐츠의 출처와 권리 상태는 [docs/CONTENT_SOURCES.md](docs/CONTENT_SOURCES.md)를 참고하세요.
