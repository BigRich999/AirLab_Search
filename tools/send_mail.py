"""발간 메일 발송 (GitHub Actions 전용, Gmail SMTP + 앱 비밀번호)

사용법:
  python3 tools/send_mail.py                 # 아직 안 보낸 최근 3일 발간분을 찾아 발송
  python3 tools/send_mail.py --date D        # 특정 날짜 발송 (이미 보냈으면 건너뜀)
  python3 tools/send_mail.py --date D --force  # 이미 보냈어도 다시 발송
  python3 tools/send_mail.py --dry-run       # 실제 발송 없이 대상·제목만 확인

환경변수 (GitHub Secrets — 저장소 파일에는 절대 적지 않음):
  GMAIL_USER          발송 계정 (예: sender@gmail.com)
  GMAIL_APP_PASSWORD  그 계정의 Google 앱 비밀번호 (16자리)
  MAIL_TO             받는 사람, 쉼표로 구분
  MAIL_BCC            (선택) 숨은 참조, 쉼표로 구분

발송 기록은 state/mail_sent.json 에 날짜·시각·수신자 수만 남깁니다(주소는 남기지 않음).
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import smtplib
import ssl
import sys
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

KST = dt.timezone(dt.timedelta(hours=9))
STATE = "state/mail_sent.json"


def addrs(name):
    return [a.strip() for a in re.split(r"[,;\s]+", os.getenv(name, "")) if a.strip()]


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except FileNotFoundError:
        return {}


def pending_dates(state, days=3):
    today = dt.datetime.now(KST).date()
    out = []
    for f in sorted(glob.glob("email/20??-??-??.html")):
        d = os.path.basename(f)[:10]
        if d in state:
            continue
        if (today - dt.date.fromisoformat(d)).days <= days:
            out.append(d)
    return out


def build(date, sender, to):
    subject = open(f"email/{date}.subject.txt", encoding="utf-8").read().strip()
    html = open(f"email/{date}.html", encoding="utf-8").read()
    text = open(f"email/{date}.txt", encoding="utf-8").read()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = Address("AirLab Search (자동 발송)", addr_spec=sender)
    msg["To"] = ", ".join(to)
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="airlab-search.local")
    msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    return msg, subject


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    state = load_state()
    dates = [a.date] if a.date else pending_dates(state)
    if a.date and a.date in state and not a.force:
        print(f"[mail] {a.date} 이미 발송됨 ({state[a.date]['sentAt']}) — 다시 보내려면 --force")
        return 0
    dates = [d for d in dates if os.path.exists(f"email/{d}.html")]
    if not dates:
        print("[mail] 보낼 발간분 없음")
        return 0

    sender, pw = os.getenv("GMAIL_USER", "").strip(), os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "")
    to, bcc = addrs("MAIL_TO"), addrs("MAIL_BCC")
    if not a.dry_run and not (sender and pw and to):
        print("::error::GMAIL_USER / GMAIL_APP_PASSWORD / MAIL_TO Secrets 가 등록되지 않았습니다.")
        return 1

    for d in dates:
        msg, subject = build(d, sender or "sender@example.com", to or ["recipient@example.com"])
        n = len(to) + len(bcc)
        if a.dry_run:
            print(f"[mail] (dry-run) {d} · 수신 {n}명 · {subject} · html {len(msg.as_bytes()):,} bytes")
            continue
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=60) as s:
            s.login(sender, pw)
            s.send_message(msg, from_addr=sender, to_addrs=to + bcc)  # BCC는 헤더에 넣지 않음
        state[d] = {"sentAt": dt.datetime.now(KST).isoformat(timespec="minutes"), "recipients": n}
        print(f"[mail] 발송 완료 {d} · 수신 {n}명 · {subject}")

    if not a.dry_run:
        os.makedirs("state", exist_ok=True)
        json.dump(state, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
