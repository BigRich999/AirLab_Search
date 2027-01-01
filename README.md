# 🌫️ AirLab Search — 대기환경 연구동향 데일리

**웹: https://bigrich999.github.io/AirLab_Search/**

대기·환경 학술지 28종, 🎯 연구 초점 전용 화학공학·촉매·에너지 학술지 19종(배가스·탈질·탈황·VOC 처리·CO2 포집·전환 논문만 수신), arXiv 프리프린트에서 매일 논문을 골라 **전문(가능한 경우)을 읽고** 요약해 웹사이트에 누적합니다. 같은 내용을 Gmail로도 보냅니다.

- 학술지 목록: `config/journals.yaml` (2027-01, 전남대 도서관 구독 목록 전수 검토로 34종 추가 — ScienceDirect·ACS 구독지 중심)
- 전문 확보: 무료 공개본(arXiv·Copernicus·Nature OA 등) + Elsevier 공식 API(`ELSEVIER_API_KEY`·`ELSEVIER_INSTTOKEN`). 아이디·비밀번호 로그인이나 스크래핑은 하지 않습니다.

**🎯 연구 초점 우선 노출**: 대기오염물질 · 오염물질 저감 · 탄소저감(CO2 포집·전환·저장) · 폐가스(배가스) 저감 — `config/keywords.yaml`의 `focus` 트랙으로 판별해 가산점(+6)을 주고 목록·발간 순위 맨 앞에 둡니다. (실측: 4주간 22편, 하루 약 1편)

**ScienceDirect 원문**: J. Clean. Prod. · Atmos. Environ. · Environ. Pollut. 등 Elsevier 논문에는 "🏛️ ScienceDirect (전남대 계정)" 링크가 붙습니다. sciencedirect.com에서 전남대 이메일 계정으로 로그인한 상태에서 열면 원문·PDF를 볼 수 있습니다(교외에서는 최초 1회 교내망에서 로그인해 원격 접속 활성화). 자동화는 로그인하지 않으며 계정 정보는 저장소에 두지 않습니다.

| 단계 | 담당 | 시각 (KST) | 비용 |
|---|---|---|---|
| 수집·필터·서지·DOI·원문 링크 → `raw/D.json` | GitHub Actions (`collect.yml`) | 매일 22:07 | 무료 |
| 요약·순위·동향 브리핑 → `notes/D.json` → 웹·메일 파일 | Claude 예약 작업 (`RUNBOOK.md`) | 매일 23:00 | Pro 플랜 사용량 (API 키 불필요) |
| 메일 발송 (Gmail SMTP) | GitHub Actions (`send-mail.yml`) | 발간 push 2분 뒤 | 무료 |

실측 분량(2026-11-09~12-06, 4주): 하루 신규 약 45편 → **필터 통과 평균 10.5편**(중앙값 10, 최대 24, 평일 13·주말 4) + 프리프린트 1~2편.

## 웹 기능
- **데일리**: 날짜별 발간호. 헤드라인, 연구 흐름, AI Watch, 정독 추천(상세), 함께 볼 논문, 프리프린트, 서지만 수록
  - 모든 논문에 제목 · 저자 · 학술지(발행처) · IF · 게재일 · **DOI** · 🔓 무료 원문 / 🏛️ 기관 구독 / 🔒 구독 필요 · 인용 복사
  - 분류·학술지·무료 원문 필터, `#날짜/n번호` 링크로 특정 논문 바로가기
- **동향**: 주간 추이 차트, 부상 키워드(최근 4주 vs 이전 12주), 상위 키워드, AI 기법, 학술지 분포, 주간·월간 브리핑
- **누적 검색**: 전체 기간 제목·저자·학술지·키워드 검색 (`/` 키)
- **📘 용어집**: 논문마다 뽑은 핵심 개념(한국어·영어·정의·그 논문에서의 역할)을 누적. 용어별 관련 논문 바로가기 (`G` 키)
- **📌 내 서재**: 카드의 "☆ 서재에 담기"로 모은 논문, 읽기 상태(읽을 것/읽는 중/읽음)·메모, BibTeX·RIS·CSV 내보내기와 JSON 백업 (`L` 키, 이 브라우저에만 저장)
- **대학원생 학습 항목**: 카드에 🔭 연구 공백 · 📘 핵심 개념 · 💬 토론 질문(랩미팅·저널클럽용), 주간·월간 브리핑에 연구 공백 → 아이디어 사전 점검(신규성·근거·실현 가능성)
- 키보드: ← → 날짜 이동, `T` 동향, `D` 데일리, `/` 검색, `G` 용어집, `L` 내 서재

## 구조
```
config/      journals.yaml(학술지·ISSN·IF) keywords.yaml(필터) settings.yaml access.yaml(원문 접근)
atd/         수집기 (collect · backfill · abstracts · download)
raw/D.json   수집 결과 (서지·링크, 초록 본문은 저장하지 않음)
notes/D.json Claude가 쓴 요약
data/        웹 데이터: D.json(발간호) index.json catalog.json trends.json weekly/ monthly/
email/       발송한 메일 (html·txt·제목)
state/       중복 방지 목록, 동향 기준선(backfill.jsonl)
build_day.py · build_index.py · build_email.py · index.html · RUNBOOK.md
```

## 메일 발송 설정 (필수)
Settings → Secrets and variables → Actions → **Secrets** 탭에 등록 (저장소 파일에는 절대 적지 않음)

| Secret | 값 |
|---|---|
| `GMAIL_USER` | 발송할 Gmail 주소 (발송 전용 계정 권장) |
| `GMAIL_APP_PASSWORD` | 그 계정의 앱 비밀번호 16자리 (2단계 인증 필요 · myaccount.google.com/apppasswords) |
| `MAIL_TO` | 받는 사람, 쉼표로 구분 (예: `a@gmail.com, b@jnu.ac.kr`) |
| `MAIL_BCC` | (선택) 숨은 참조, 쉼표로 구분 |

수신자 추가·변경은 `MAIL_TO`/`MAIL_BCC` 값만 고치면 다음 발송부터 적용됩니다. 시험 발송: Actions → "메일 발송" → Run workflow → date `2026-12-07`, force `true`.
앱 비밀번호가 유출되면 Google 계정 → 보안 → 앱 비밀번호에서 즉시 폐기하고 새로 만들어 Secret을 덮어쓰세요.

## 설정 (선택)
Settings → Secrets and variables → Actions
- Variable `OPENALEX_MAILTO`: 본인 이메일 (OpenAlex·Unpaywall 예절, 무료 PDF 탐색)
- Secret `OPENALEX_API_KEY`: 무료 키(openalex.org/settings/api-key). 없으면 Crossref로 수집
- Variable `INSTITUTION_PROXY_PREFIX`: 도서관 프록시 접두어 → 🏛️ 기관 구독 링크
- Secret `ELSEVIER_API_KEY`·`SPRINGER_API_KEY`: 초록 보강 (나중에 추가)

## 로컬 사용
```bash
pip install -r requirements.txt
python -m atd.cli collect --dry-run            # 오늘 필터 결과 미리보기
python -m atd.cli download --date 2026-12-07   # 그날 논문 원문 PDF 받기 (무료본 → 출판사 API → 링크 안내)
python -m http.server 8000                     # 웹 미리보기 → http://localhost:8000
```
