# 매일 발간 런북 (자동 실행용)

이 파일은 **매일 23:00 KST(실제 시작 22:57)** Claude 예약 작업이 따르는 절차입니다.
역할 분담: **수집·필터·서지·링크 = GitHub Actions(무료, 22:07)** / **요약·발간 파일 작성 = Claude 예약 작업(Pro 플랜 사용량)** / **메일 발송 = GitHub Actions(`send-mail.yml`, push 후 자동)**. API 키는 쓰지 않습니다.

## 0. 날짜
- 발간일 D = 오늘(KST, `TZ=Asia/Seoul date +%F`).
- `data/D.json`이 이미 있으면 다시 만들어 덮어씁니다(재실행 안전). 다른 날짜의 `data/`·`raw/`·`notes/` 파일은 수정하지 않습니다.
- **밀린 날 처리**: 최근 3일 안에 `raw/X.json`은 있는데 `data/X.json`이 없는 날짜 X가 있으면, D보다 먼저 X부터 같은 절차로 발간합니다(메일은 X마다 따로 보냄). 논문은 날마다 다르므로 빠뜨리지 않습니다.

## 1. 수집 확인
- GitHub Actions `collect.yml`이 매일 22:07에 `raw/D.json`을 만들어 커밋합니다.
- **발간 작업 시작 시 수집을 한 번 직접 실행합니다**: GitHub MCP `actions_run_trigger`(method=run_workflow, owner=BigRich999, repo=AirLab_Search, workflow_id=collect.yml, ref=main) → 약 3분 뒤 `git pull`. 22:07 예약이 늦어져도 최신분을 합치기 위함입니다(같은 날 여러 번 실행해도 `raw/D.json`에 합쳐짐). 트리거가 실패하면 있는 파일로 진행합니다.
- 출판사·Crossref·OpenAlex 사이트를 셸로 직접 긁지 않습니다(수집은 Actions의 일).
- `raw/D.json` 구조: `date`, `window`, `source`, `runs[]`, `counts`(fetchedNew·journals·preprints·noAbstract), `access`, `items[]`.
  - `items[]`: `id`, `category`(AI×대기환경 | 대기환경 | AI×환경(벤치마킹)), `focus`(🎯 연구 초점: 저감·폐가스·탄소저감), `terms_focus`, `score`, `terms_atmos`, `terms_ai`, `title`, `authors`, `journal`, `journal_abbr`, `publisher`, `jif`, `pub_date`, `created`, `doi`, `doi_url`, `pdf_url`, `proxy_url`, `is_oa`, `has_abstract`, `preprint`.
- `raw/D.json`이 **없으면** 발간을 중단하고 `raw/_state.json`의 `lastRunAt`과 함께 원인을 알림으로 보냅니다(사실을 지어내지 않음). 수동 재수집: GitHub → Actions → "논문 수집" → Run workflow.
- `items`가 **비어 있으면**(주말 등) 짧은 헤드라인("오늘은 필터를 통과한 신규 논문이 없습니다")으로 발간하고 메일도 보냅니다.

## 2. 원문(전문) 확보 — 가능한 모든 논문은 전문을 읽고 분석
요약·핵심 개념·연구 공백·토론 질문은 **논문 전문을 읽고** 씁니다. 전문을 못 구한 논문만 초록 → 제목 순으로 내려갑니다.
전문·초록은 공개 저장소에 저장·게시하지 않습니다(출판사 저작물). `.cache/`(Git 제외)에만 두고 요약의 근거로만 씁니다.

1. `python3 -m atd.cli fulltext --date D` → `.cache/fulltext/D/<id>.txt` + `_status.json`(논문별 성공 여부·경로)
   - Elsevier(10.1016/): Elsevier Article Retrieval API. 환경 변수 `ELSEVIER_API_KEY`(dev.elsevier.com, 전남대 이메일로 발급)와 캠퍼스 밖 인증용 `ELSEVIER_INSTTOKEN`(전남대 도서관 발급)이 있어야 하며, 구독 권한이 있는 논문만 전문이 옵니다.
   - Elsevier 키는 이 예약 작업의 프롬프트로 주어질 때만 씁니다: 셸에서 `export ELSEVIER_API_KEY=…`(토큰도 같으면 `ELSEVIER_INSTTOKEN`) 후 실행하고, 그 값을 파일·커밋·출력·알림 어디에도 남기지 않습니다. 주어지지 않았으면 Elsevier는 건너뜁니다(GitHub Secrets의 키는 22:07 수집 단계의 필터용 초록 보강에만 쓰임).
   - arXiv·Copernicus(ACP/AMT)·Springer Nature OA 등 무료 공개본: PDF/HTML을 받아 텍스트로 변환(Copernicus·Nature는 DOI로 PDF 주소를 만듦).
   - 이 단계는 실행 환경의 네트워크 허용 도메인에 api.elsevier.com, arxiv.org, *.copernicus.org, nature.com, link.springer.com 이 있어야 동작합니다. 막혀 있으면 0편이어도 정상 — 다음 단계로 진행합니다.
2. 1단계에서 못 받은 **무료 공개(🔓) 논문**은 WebFetch로 전문을 읽습니다: `_status.json`의 `pdf_url` → `oa_landing` → `doi_url` 순(Copernicus는 DOI 주소가 전문 HTML). arXiv는 `https://arxiv.org/abs/<id>` 의 HTML 전문 링크. 한 편당 한 번씩, 실패하면 넘어갑니다.
3. 전문을 못 구한 논문: `python3 -m atd.cli abstracts --date D`(초록) → 초록도 없으면 WebSearch로 제목(따옴표) 검색, **검색 결과에 나온 주소만** WebFetch(최대 10편).
4. `basis`: 전문을 읽었으면 `"fulltext"`, 초록이면 `"abstract"`, 웹 공개 초록이면 `"web"`, 아무것도 없으면 `"title"`.

금지: ScienceDirect·ACS 등 구독 사이트에 아이디·비밀번호로 로그인하거나 페이지를 자동으로 긁지 않습니다(보안, 출판사 약관·대학 구독 계약 위반 시 학교 전체 접속 차단 위험). 구독 논문의 전문은 출판사 공식 API(기관 토큰)로만 받습니다. ACS 논문은 공식 경로가 없어 초록·제목 기반입니다.

## 3. 선정·순위
- 학술지 논문은 **전편 상세 요약**합니다(상한 `config/settings.yaml`의 `publish.max_detailed` = 30편). 30편을 넘으면 점수(`score`)와 관련도 순으로 30편만 요약하고 나머지는 notes에 넣지 않습니다(자동으로 '서지만' 수록).
- 프리프린트(`preprint: true`)도 요약합니다(상한 안에서).
- `rank`: **학술지 논문에 1부터** 중요도 순으로 매기고, **프리프린트는 그 다음 번호**를 이어 붙입니다. 이렇게 하면 웹의 번호 `#n` = `rank`가 됩니다.
  - **연구 초점 최우선**: 연구자의 분야는 **대기오염물질, 오염물질 저감, 탄소저감(CO2 포집·전환·저장 등), 폐가스(배가스) 저감**입니다. raw의 `focus: true`(🎯) 논문을 **항상 맨 앞 순위**에 둡니다. `focus`가 false여도 내용상 이 분야(예: 촉매·흡착·SCR·탈황·VOC 처리·CO2 포집, 배출 저감 효과 평가)면 focus 논문 바로 다음에 둡니다.
  - 그다음 중요도: 대기오염물질 연구로서의 의미 35%, 방법·데이터의 새로움 25%, AI×대기환경 20%, 학술지 영향력 20%. 상위 5편이 "정독 추천"이 됩니다.
  - focus 논문의 `benchmark`에는 저감 효율·운전 조건·내구성·비용 등 **현장 적용 관점의 시사점**을 씁니다. headline·trends에도 focus 논문이 있으면 첫 항목에 "🎯 연구 초점"으로 적습니다.

## 4. 요약 작성 — `notes/D.json`
```json
{
  "date": "YYYY-MM-DD",
  "headline": "그날 논문들의 흐름을 한 문장으로 (60~90자)",
  "trends": ["눈에 띄는 연구 흐름 3~5개. 근거 논문 번호를 [n]으로 표기"],
  "aiWatch": "AI 기법 활용에서 주목할 점 1~2문장 (해당 논문 없으면 빈 문자열)",
  "items": {
    "<raw의 id 그대로>": {
      "rank": 1,
      "oneLiner": "핵심 한 문장 (80자 이내)",
      "question": "연구 질문·목적",
      "dataMethod": "사용 데이터·관측·모델·실험·분석 방법",
      "findings": ["핵심 결과 2~3개 (수치는 근거에 있는 것만)"],
      "limitations": "근거에서 드러나는 한계 (없으면 '초록상 언급 없음')",
      "aiMethod": "AI/ML 기법과 역할 (없으면 '해당 없음')",
      "benchmark": "벤치마킹 포인트: 대기환경 논문은 내 연구에 줄 시사점, AI 논문은 따라 해 볼 데이터 구성·모델·검증 설계",
      "tags": ["영어 소문자 3~6개 (예: pm2.5, source apportionment, lstm)"],
      "basis": "fulltext | abstract | web | title",
      "concepts": [{"term": "영어 용어", "ko": "한국어 용어", "def": "교과서 수준 정의 1~2문장 (220자 이내)", "why": "이 논문에서 그 개념이 하는 역할 (선택)"}],
      "gap": "근거에서 드러나는 연구 공백·후속 연구 질문 1~2문장 (선택)",
      "discuss": ["랩미팅·저널클럽에서 던져 볼 토론 질문 1~2개 (선택)"]
    }
  }
}
```
작성 원칙
- `basis: "fulltext"`이면 본문(방법·결과·토의·결론)을 근거로 씁니다: `dataMethod`에 자료 기간·지점·모델 설정·실험 조건, `findings`에 본문 표·그림에서 확인한 핵심 수치, `limitations`에 저자가 토의에서 밝힌 한계, `gap`에 저자가 제시한 후속 과제를 씁니다. 본문 문장을 옮기지 않고 새로 씁니다.
- 한국어로 쓰고, 전문용어는 처음 나올 때 `한국어(영어)`로 병기합니다. 예: 2차 유기 에어로졸(SOA).
- **근거에 있는 사실·수치만** 씁니다. 초록 문장을 그대로 옮기지 않고 새로 씁니다.
- `basis: "title"`이면 결과를 지어내지 않습니다: `findings: ["초록 미제공 — 결과는 원문 확인 필요"]`, `question`·`dataMethod`는 제목에서 드러나는 범위만 "제목상 ~로 보임"처럼 씁니다.
- 서지 정보(제목·저자·학술지·DOI)는 notes에 적지 않습니다. `build_day.py`가 raw에서 그대로 가져옵니다.
- 기존 발간분(`notes/*.json`)의 문체·분량을 참고합니다.

대학원생 학습용 항목 (`concepts`·`gap`·`discuss`, 선택이지만 상세 요약 논문에는 가능한 한 채움)
- `concepts`(📘 핵심 개념, 0~3개): 그 논문을 읽는 데 꼭 필요한 전공 개념. 측정·모델·통계·공정 용어(예: XCO2, WRF-Chem, SCR, PMF, 매개 분석). `def`는 논문 내용이 아닌 **일반 전공 지식**(교과서 수준)으로 쓰므로 basis=title이어도 씁니다. 논문 결과를 `def`에 섞지 않습니다. `why`는 제목·초록에서 드러나는 범위만(basis=title이면 "~로 보임").
  - 이미 용어집(`data/glossary.json`)에 있는 용어는 `term`을 같은 철자로 쓰면 누적됩니다. 너무 흔한 말(air pollution, machine learning 등)은 넣지 않습니다.
- `gap`(🔭 연구 공백): 초록이 밝힌 한계·미해결 질문에서만 씁니다. **basis=title이면 넣지 않습니다**(지어내지 않음).
- `discuss`(💬 토론 질문): 방법·해석·내 연구(저감·탄소저감) 적용에 대해 생각해 볼 열린 질문. 사실 주장을 담지 않으므로 basis=title이어도 쓸 수 있습니다.

## 5. 일요일·매월 1일 브리핑 (해당 날만)
- 먼저 `python3 build_day.py D && python3 build_index.py`로 `data/trends.json`을 최신화합니다.
- **일요일**: `data/weekly/YYYY-Www.json`(그 주 월~일). **매월 1일**: `data/monthly/YYYY-MM.json`(직전 달).
- 근거: 해당 기간 `data/*.json`의 요약 + `data/trends.json`(부상 키워드·AI 기법·학술지 분포).
```json
{
  "period": "week | month", "from": "YYYY-MM-DD", "to": "YYYY-MM-DD", "publishedOn": "D",
  "summary": "기간 전체 동향 3~4문장",
  "hotTopics": ["부상 주제와 근거 (논문 제목 또는 키워드 배율)"],
  "aiMethods": "AI 기법 활용 경향과 벤치마킹 포인트",
  "readingList": [{"date": "발간일", "n": 3, "title": "논문 제목", "why": "읽어야 할 이유"}],
  "nextActions": ["내 연구(대기환경)에 적용해 볼 아이디어 1~3개"],
  "ideas": [{"title": "아이디어 한 줄", "gap": "근거 논문에서 드러난 공백", "refs": [{"date": "YYYY-MM-DD", "n": 2}],
             "novelty": "높음|보통|낮음", "grounding": "직접 근거|간접 근거|근거 부족", "feasibility": "가능|조건부 가능|어려움",
             "note": "검증 메모: 필요한 데이터·실험·설계, 먼저 확인할 점"}]
}
```
- `ideas`(🔭 연구 공백 → 아이디어 사전 점검, 2~3개): 그 기간 논문의 `gap`·한계·nextActions에서 출발한 연구 아이디어를 세 축(신규성·이론/선행 근거·실현 가능성)의 **정해진 낱말**로만 평가합니다(숫자 점수 금지). 신규성은 이 사이트 수록 범위에서만 본 판단이므로 과장하지 말고, 근거 논문이 초록 미확보면 grounding을 "간접 근거" 이하로 둡니다. `refs`는 실제 발간호의 날짜·번호만 씁니다.

## 6. 빌드
1. `python3 build_day.py D` — notes 검증 후 raw와 합쳐 `data/D.json` 생성 (오류 메시지대로 notes를 고쳐 다시 실행)
2. `python3 build_index.py` — 전체 검증, `data/index.json`·`data/catalog.json`·`data/trends.json` 갱신
3. `python3 build_email.py D` — `email/D.html`, `email/D.txt`, `email/D.subject.txt`

## 7. 게시
- `git add data notes email && git commit -m "AirLab 데일리: D 발간"` → `git pull --rebase` → `git push origin main`(거부되면 pull --rebase 후 최대 3회).
- 2분쯤 뒤 GitHub MCP `actions_list`(list_workflow_runs)로 이 커밋 이후 `pages-build-deployment`가 success인지 확인(최대 3회, 2분 간격). github.io는 WebFetch·curl로 확인하지 않습니다.

## 8. 안내 메일 — GitHub Actions가 자동 발송 (Claude는 보내지 않음)
- 7단계 push에 `email/D.html`이 포함되면 `.github/workflows/send-mail.yml`이 자동 실행되어, Pages 반영을 2분 기다린 뒤 Gmail SMTP로 발송합니다.
- 발송 계정·앱 비밀번호·수신자는 GitHub Secrets(`GMAIL_USER`, `GMAIL_APP_PASSWORD`, `MAIL_TO`, 선택 `MAIL_BCC`)에만 있습니다. 예약 작업은 이 값을 읽거나 다루지 않으며, Gmail 도구로 메일을 보내지 않습니다.
- 발송 기록: `state/mail_sent.json`(날짜·시각·수신자 수). 같은 날짜는 한 번만 보냅니다. 재발송은 Actions → "메일 발송" → Run workflow(date, force=true).
- 메일 파일은 손으로 다시 쓰지 않습니다(`build_email.py` 생성물 그대로, 웹과 항상 일치).

## 9. 실패 처리
- push가 끝내 거부: 메일도 발송되지 않으므로(Actions가 push로 동작) 원인을 알림으로 보냅니다. 다음 실행에서 밀린 날짜로 다시 발간됩니다.
- Pages 배포 실패: 알림으로 알림(메일은 Actions가 그대로 발송).
- 플랜 사용 한도 등으로 요약을 다 못 하면: 완성된 만큼만 notes에 넣고(나머지는 자동 '서지만') 발간을 끝냅니다. 다음 날 다시 요약하지 않습니다.
- 정상 발간이면 알림은 보내지 않습니다(Actions 메일이 그 역할). 마지막에 무엇을 했는지 3줄로 요약합니다.
