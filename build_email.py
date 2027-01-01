"""웹과 같은 data/D.json·같은 파스텔 디자인으로 안내 메일을 만든다.

사용법: python3 build_email.py 2026-12-07
출력:  email/D.html (htmlBody), email/D.txt (텍스트 대체본), email/D.subject.txt (제목)
"""
import datetime
import glob
import html
import json
import os
import re
import sys

SITE = "https://bigrich999.github.io/AirLab_Search/"

CAT = {  # index.html 팔레트와 동일
    "AI×대기환경": ("#7c55c4", "#f0e9fc"),
    "대기환경": ("#3f72c4", "#e5eefd"),
    "AI×환경(벤치마킹)": ("#a8740f", "#fff1d6"),
    "프리프린트": ("#0f8aa6", "#e3f4f7"),
}
INK, INK2, INK3 = "#2f2b3a", "#5d586b", "#9a94a8"
RULE, BG, PAPER = "#eee8f5", "#f6f8fc", "#ffffff"
ACCENT, ACCENT_SOFT = "#2f7fb8", "#e3f0fa"
MINT, MINT_SOFT = "#2f8f67", "#e2f5ec"
FONT = "-apple-system,BlinkMacSystemFont,'Apple SD Gothic Neo','Noto Sans KR','Malgun Gothic',sans-serif"
HERO = "background:#e3f0fa;background-image:linear-gradient(120deg,#e3f0fa 0%,#f0e9fc 50%,#e2f5ec 100%)"
WEEK = "월화수목금토일"


def e(s):
    return html.escape(str(s or ""), quote=True)


def link(date, n=None):
    return f"{SITE}#{date}" + (f"/n{n}" if n else "")


FOCUS_CHIP = ('<span style="display:inline-block;font-size:12px;font-weight:800;border-radius:999px;'
              'padding:2px 10px;background:#fde9e4;color:#c4553f">🎯 연구 초점</span> ')


def chip(c):
    ink, bg = CAT.get(c, (INK2, "#f3eefa"))
    return (f'<span style="display:inline-block;font-size:12px;font-weight:700;border-radius:999px;'
            f'padding:2px 10px;background:{bg};color:{ink}">{e(c)}</span>')


def authors(it, n=6):
    a = it.get("authors") or []
    if not a:
        return "저자 정보 없음"
    return ", ".join(a[:n]) + (f" 외 {len(a) - n}명" if len(a) > n else "")


def venue(it):
    pub = f" ({it['publisher']})" if it.get("publisher") else ""
    jif = f" · IF {it['jif']}" if it.get("jif") else ""
    pd_, cr = it.get("pubDate") or "", it.get("created") or ""
    date = f" · 온라인 {cr} (권호 {pd_[:7]})" if pd_ and cr and pd_ > cr else (f" · {pd_ or cr}" if (pd_ or cr) else "")
    return f"<i>{e(it.get('journal'))}</i>{e(pub)}{e(jif)}{e(date)}"


def links_html(it):
    s = "color:{c};text-decoration:none;font-weight:700"
    out = []
    if it.get("doi"):
        out.append(f'<a href="https://doi.org/{e(it["doi"])}" style="{s.format(c=ACCENT)}">DOI {e(it["doi"])}</a>')
    else:
        out.append(f'<a href="{e(it.get("url"))}" style="{s.format(c=ACCENT)}">원문 페이지</a>')
    if it.get("pdfUrl"):
        out.append(f'<a href="{e(it["pdfUrl"])}" style="{s.format(c=MINT)}">🔓 PDF</a>')
    elif it.get("oaLanding"):
        out.append(f'<a href="{e(it["oaLanding"])}" style="{s.format(c=MINT)}">🔓 무료 공개본</a>')
    elif it.get("isOA"):
        out.append(f'<span style="color:{MINT}">🔓 오픈액세스</span>')
    if it.get("subUrl"):
        out.append(f'<a href="{e(it["subUrl"])}" style="{s.format(c="#a8740f")}">{e(it.get("subLabel") or "🏛️ 기관 구독")}</a>')
    if it.get("proxyUrl"):
        out.append(f'<a href="{e(it["proxyUrl"])}" style="{s.format(c=INK2)}">🏛️ 기관 구독</a>')
    if not (it.get("pdfUrl") or it.get("oaLanding") or it.get("isOA") or it.get("proxyUrl") or it.get("subUrl")):
        out.append(f'<span style="color:{INK3}">🔒 구독 필요</span>')
    return " &nbsp;·&nbsp; ".join(out)


def biblio(it):
    return (f'<div style="font-size:13px;line-height:1.6;color:{INK2};margin-top:6px">👥 {e(authors(it))}</div>'
            f'<div style="font-size:13px;line-height:1.6;color:{INK2}">📰 {venue(it)}</div>'
            f'<div style="font-size:13px;line-height:1.6;margin-top:2px">🔗 {links_html(it)}</div>')


def build(date):
    d = json.load(open(f"data/{date}.json", encoding="utf-8"))
    items = d["items"]
    feat = [x for x in items if x.get("featured")]
    rest = [x for x in items if not x.get("featured") and not x["titleOnly"] and not x["preprint"]]
    pre = [x for x in items if x["preprint"] and not x["titleOnly"]]
    tonly = [x for x in items if x["titleOnly"]]
    y, m, dd = map(int, date.split("-"))
    wk = WEEK[datetime.date(y, m, dd).weekday()]
    c = d["counts"]

    trends = "".join(f'<li style="margin:4px 0">{e(t)}</li>' for t in d.get("trends", []))
    aiw = (f'<div style="margin-top:10px;padding:10px 14px;background:#f0e9fc;border-radius:12px;font-size:14px;'
           f'line-height:1.6;color:{INK2}"><b style="color:#7c55c4">🤖 AI Watch</b> {e(d["aiWatch"])}</div>'
           if d.get("aiWatch") else "")

    feat_html = ""
    for it in feat:
        s = it["summary"]
        finds = "".join(f'<li style="margin:3px 0">{e(f)}</li>' for f in s["findings"][:3])
        basis = (f'<div style="font-size:12px;color:{INK3};margin-top:8px">⚠️ 초록 미제공 — 제목·공개 정보 기반 요약</div>'
                 if s.get("basis") == "title" else
                 f'<div style="font-size:12px;color:{MINT};margin-top:8px">📄 논문 전문을 읽고 작성한 요약</div>'
                 if s.get("basis") == "fulltext" else "")
        feat_html += f'''
<tr><td style="padding:0 0 14px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};border:1px solid {RULE};border-radius:18px;border-collapse:separate">
<tr><td style="height:6px;border-radius:18px 18px 0 0;{HERO};font-size:0;line-height:0">&nbsp;</td></tr>
<tr><td style="padding:16px 20px 16px">
  {FOCUS_CHIP if it.get("focus") else ""}{chip(it["category"])} <span style="font-size:12px;color:{INK3}">#{it["n"]}</span>
  <div style="font-size:17px;font-weight:800;line-height:1.45;color:{INK};margin-top:6px"><a href="{link(date, it["n"])}" style="color:{INK};text-decoration:none">{e(it["title"])}</a></div>
  {biblio(it)}
  <div style="margin-top:12px;padding:10px 14px;background:{ACCENT_SOFT};border-radius:12px;font-size:14.5px;line-height:1.65;color:{INK}"><b style="color:{ACCENT}">한 줄 요약</b> {e(s["oneLiner"])}</div>
  <ul style="margin:10px 0 0;padding-left:18px;font-size:14px;line-height:1.6;color:{INK2}">{finds}</ul>
  <div style="margin-top:8px;font-size:13.5px;line-height:1.6;color:{INK2}"><b style="color:{MINT}">💡 벤치마킹</b> {e(s["benchmark"])}</div>
  {f'<div style="margin-top:6px;font-size:13.5px;line-height:1.6;color:{INK2}"><b style="color:#7c55c4">🔭 연구 공백</b> {e(s["gap"])}</div>' if s.get("gap") else ""}
  {basis}
</td></tr></table>
</td></tr>'''

    def row(it):
        s = it.get("summary") or {}
        return f'''
<tr><td style="padding:12px 0;border-top:1px dashed #e0d8ec">
  {FOCUS_CHIP if it.get("focus") else ""}{chip("프리프린트" if it["preprint"] else it["category"])} <span style="font-size:12px;color:{INK3}">#{it["n"]}</span>
  <div style="margin-top:4px;font-size:15px;font-weight:800;line-height:1.5;color:{INK}"><a href="{link(date, it["n"])}" style="color:{INK};text-decoration:none">{e(it["title"])}</a></div>
  {biblio(it)}
  <div style="font-size:13.5px;line-height:1.6;color:{INK};margin-top:6px">💬 {e(s.get("oneLiner", ""))}</div>
</td></tr>'''

    def block(title, rows):
        if not rows:
            return ""
        return f'''
<tr><td style="padding:4px 0 14px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};border:1px solid {RULE};border-radius:18px;border-collapse:separate"><tr><td style="padding:14px 20px 6px">
  <div style="font-size:13px;font-weight:700;color:{INK3};padding-bottom:4px">{title}</div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(row(x) for x in rows)}</table>
</td></tr></table></td></tr>'''

    tonly_html = ""
    if tonly:
        lis = "".join(f'<li style="margin:4px 0"><a href="https://doi.org/{e(x["doi"])}" style="color:{INK2}">{e(x["title"])}</a> '
                      f'<span style="color:{INK3}">— {e(x.get("journalAbbr"))}</span></li>' for x in tonly[:20])
        tonly_html = (f'<tr><td style="padding:0 0 14px;font-size:13px;color:{INK2}"><b>서지만 수록 {len(tonly)}편</b>'
                      f'<ul style="padding-left:18px;margin:6px 0">{lis}</ul></td></tr>')

    concepts, seen = [], set()
    for it in items:
        for cc in it.get("concepts") or []:
            k = cc["term"].lower()
            if k not in seen:
                seen.add(k)
                concepts.append((cc, it["n"]))
    concept_html = ""
    if concepts:
        lis = "".join(
            f'<li style="margin:5px 0"><b style="color:{INK}">{e(cc.get("ko") or cc["term"])}</b>'
            f'{(" (" + e(cc["term"]) + ")") if cc.get("ko") else ""} — {e(cc["def"])} '
            f'<a href="{link(date, n)}" style="color:{ACCENT};text-decoration:none">#{n}</a></li>'
            for cc, n in concepts[:8])
        concept_html = f'''
<tr><td style="padding:0 0 14px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f0e9fc;border-radius:18px"><tr><td style="padding:16px 20px">
  <div style="font-size:13px;font-weight:800;color:#7c55c4">📘 오늘의 핵심 개념 — 전공 용어 익히기</div>
  <ul style="padding-left:18px;margin:8px 0 0;font-size:14px;line-height:1.6;color:{INK2}">{lis}</ul>
  <a href="{SITE}#glossary" style="display:inline-block;margin-top:8px;color:#7c55c4;font-weight:700;font-size:13px;text-decoration:none">누적 용어집 보기 →</a>
</td></tr></table></td></tr>'''

    brief_html = ""
    if datetime.date(y, m, dd).weekday() == 6 or dd == 1:
        for kind, label in (("weekly", "이번 주 동향 브리핑"), ("monthly", "지난달 동향 브리핑")):
            fs = sorted(glob.glob(f"data/{kind}/*.json"))
            if fs:
                b = json.load(open(fs[-1], encoding="utf-8"))
                if b.get("publishedOn") == date:
                    hot = "".join(f'<li style="margin:3px 0">{e(h)}</li>' for h in b.get("hotTopics", []))
                    brief_html += f'''
<tr><td style="padding:0 0 14px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{MINT_SOFT};border-radius:18px"><tr><td style="padding:16px 20px">
  <div style="font-size:13px;font-weight:800;color:{MINT}">📈 {label} ({e(b["from"])} ~ {e(b["to"])})</div>
  <div style="font-size:14.5px;line-height:1.7;color:{INK};margin-top:6px">{e(b["summary"])}</div>
  <ul style="padding-left:18px;margin:8px 0 0;font-size:14px;line-height:1.6;color:{INK2}">{hot}</ul>
  <a href="{SITE}#trends" style="display:inline-block;margin-top:10px;color:{MINT};font-weight:700;font-size:13px;text-decoration:none">웹에서 동향 차트 보기 →</a>
</td></tr></table></td></tr>'''

    body = f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:{BG}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{BG};font-family:{FONT}"><tr><td align="center" style="padding:20px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:660px">
<tr><td style="{HERO};border-radius:20px;padding:22px 24px">
  <div style="font-size:11px;letter-spacing:2px;color:{ACCENT};font-family:ui-monospace,monospace">AIRLAB SEARCH · DAILY</div>
  <div style="font-size:27px;font-weight:900;color:{INK};letter-spacing:-.5px;margin-top:2px">대기환경 <span style="color:{ACCENT}">연구동향</span> 데일리</div>
  <div style="font-size:13px;color:{INK2};margin-top:4px">{y}년 {m}월 {dd}일 ({wk}) · {("🎯 연구 초점 " + str(c.get("focus", 0)) + "편 · ") if c.get("focus") else ""}학술지 {c["journals"]}편 · 프리프린트 {c["preprints"]}편 · 상세 요약 {c["detailed"]}편</div>
</td></tr>
<tr><td style="padding:14px 0">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};border:1px solid {RULE};border-radius:18px;border-collapse:separate"><tr><td style="padding:18px 22px">
  <div style="font-size:12px;color:{INK3};font-family:ui-monospace,monospace">수집: {e(d.get("window"))} · {e(d.get("source"))}</div>
  <div style="font-size:19px;font-weight:900;line-height:1.5;color:{INK};margin:6px 0 10px">{e(d["headline"])}</div>
  <ul style="padding-left:18px;margin:0;font-size:14px;line-height:1.65;color:{INK2}">{trends}</ul>
  {aiw}
  <a href="{link(date)}" style="display:inline-block;margin-top:14px;background:{ACCENT};color:#fff;text-decoration:none;font-weight:700;font-size:15px;padding:11px 22px;border-radius:999px">웹에서 전체 보기 →</a>
</td></tr></table></td></tr>
{brief_html}
<tr><td style="font-size:13px;font-weight:700;color:{INK3};padding:4px 2px 10px">⭐ 정독 추천</td></tr>
{feat_html}
{concept_html}
{block("📚 함께 볼 논문", rest)}
{block("📝 프리프린트 (동료심사 전)", pre)}
{tonly_html}
<tr><td style="font-size:12px;line-height:1.7;color:{INK3};padding:4px 6px 20px">
  이 메일은 자동 발간되었으며 웹과 같은 데이터로 만들어집니다. 요약은 전문·초록·공개 정보 기반 AI 생성 결과이므로 인용 전 원문을 확인하세요.<br>
  매일 밤 11시경 발간 · 🔓 무료 공개본 · 🏛️ ScienceDirect: sciencedirect.com에서 전남대 계정으로 로그인한 뒤 링크를 열면 원문 열람 · 🔒 구독 필요
</td></tr>
</table></td></tr></table></body></html>'''

    lines = [f"[AirLab Daily] {m}월 {dd}일 ({wk})", d["headline"], "", f"웹에서 보기: {link(date)}", ""]
    lines += [f"- {t}" for t in d.get("trends", [])]
    lines += ["", "■ 정독 추천"]
    for it in feat:
        lines += [f"#{it['n']} {it['title']}", f"  {authors(it, 3)} / {it.get('journal')} ({it.get('publisher')})",
                  f"  DOI: https://doi.org/{it['doi']}" if it.get("doi") else f"  {it.get('url')}",
                  f"  요약: {it['summary']['oneLiner']}", ""]
    if concepts:
        lines.append("■ 오늘의 핵심 개념")
        lines += [f"- {cc.get('ko') or cc['term']} ({cc['term']}): {cc['def']} [#{n}]" for cc, n in concepts[:8]]
        lines.append("")
    lines.append("■ 함께 볼 논문 · 프리프린트")
    for it in rest + pre:
        lines.append(f"#{it['n']} {it['title']} — {it.get('journalAbbr')} "
                     + (f"https://doi.org/{it['doi']}" if it.get("doi") else it.get("url", "")))
    if tonly:
        lines += ["", f"■ 서지만 수록 {len(tonly)}편 (웹 참조)"]
    short = re.split(r"[,，;—]", d["headline"])[0].strip()
    subject = f"[AirLab Daily] {m}월 {dd}일 ({wk}) — {short[:60]} · {c['journals'] + c['preprints']}편"

    os.makedirs("email", exist_ok=True)
    open(f"email/{date}.html", "w", encoding="utf-8").write(body)
    open(f"email/{date}.txt", "w", encoding="utf-8").write("\n".join(lines))
    open(f"email/{date}.subject.txt", "w", encoding="utf-8").write(subject)
    print(subject)
    print(f"email/{date}.html ({len(body):,} bytes)")


if __name__ == "__main__":
    build(sys.argv[1])
