"""수집 단계 (GitHub Actions에서 실행, API 키·LLM 불필요).

  python -m atd.cli collect  [--date YYYY-MM-DD] [--no-arxiv] [--dry-run]
      → raw/D.json 에 필터 통과 논문(서지·DOI·원문 링크·초록)을 누적. 같은 날 여러 번 실행해도 합쳐짐.
  python -m atd.cli backfill --weeks 12 [--date YYYY-MM-DD]
      → 과거 N주 필터 통과 논문의 가벼운 기록을 state/backfill.jsonl 에 적재 (동향 기준선용)
  python -m atd.cli download --date YYYY-MM-DD | --doi DOI ...
      → 원문 PDF 내려받기 (로컬 PC 전용)
"""
import argparse
import datetime as dt
import json
import os
import sys

from . import RAW, STATE, DATA
from .config import load_all
from . import sources, filtering, access

KST = dt.timezone(dt.timedelta(hours=9))
SEEN = STATE / "seen_ids.txt"
STATEF = RAW / "_state.json"

KEEP = ["id", "category", "score", "score_atmos", "score_ai", "terms_atmos", "terms_ai", "title", "authors",
        "journal", "journal_abbr", "publisher", "jif", "pub_date", "created", "doi", "doi_url", "url",
        "pdf_url", "oa_landing", "proxy_url", "sub_url", "sub_label", "is_oa", "has_abstract", "abstract_source",
        "preprint", "source", "focus", "score_focus", "terms_focus"]
# 초록 본문은 공개 저장소에 저장하지 않음 (출판사 저작물 재배포 방지).
# 발간 시 `python -m atd.cli abstracts --date D` 로 .cache/ (Git 제외)에 다시 받아 요약에 사용.


def now_kst():
    return dt.datetime.now(KST)


def _key(p):
    return (p.get("doi") or p["id"]).lower()


def load_seen():
    if not SEEN.exists():
        return set()
    return {l.strip() for l in SEEN.read_text(encoding="utf-8").splitlines() if l.strip()}


def add_seen(papers):
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    with open(SEEN, "a", encoding="utf-8") as f:
        for p in papers:
            f.write(_key(p) + "\n")


def unseen(papers, seen):
    out, local = [], set()
    for p in papers:
        k = _key(p)
        if k in seen or k in local:
            continue
        local.add(k)
        out.append(p)
    return out


def fetch_all(journals, settings, day, args, until=None, lookback=None):
    mode = settings["collect"].get("source", "auto")
    if mode == "auto":
        mode = "openalex" if os.getenv("OPENALEX_API_KEY") else "crossref"
    got, used = [], []
    if mode in ("openalex", "both"):
        try:
            oa = sources.fetch_openalex(journals, settings, day, until=until, lookback=lookback)
            got += oa
            used.append(f"OpenAlex({len(oa)})")
        except Exception as e:  # noqa: BLE001
            print(f"[collect] openalex failed: {e} → Crossref로 대체")
            mode = "crossref"
    if mode in ("crossref", "both"):
        cr = sources.fetch_crossref(journals, settings, day, until=until, lookback=lookback, quiet=True)
        got += cr
        used.append(f"Crossref({len(cr)})")
    if not getattr(args, "no_arxiv", False) and until is None:
        try:
            ax = sources.fetch_arxiv(journals, day)
            got += ax
            used.append(f"arXiv({len(ax)})")
        except Exception as e:  # noqa: BLE001
            print(f"[collect] arxiv failed: {e}")
    # 새로 추가한 학술지는 추가일(since) 이후 등록분만 — 첫 수집 때 지난 2주치가 한꺼번에 몰리지 않도록
    since = {j["abbr"]: str(j["since"]) for j in journals["journals"] if j.get("since")}
    if since:
        got = [p for p in got if not (p.get("journal_abbr") in since and
                                      (p.get("created") or p.get("pub_date") or "9999") < since[p["journal_abbr"]])]
    return got, used


def run_collect(args):
    journals, keywords, settings = load_all()
    t = now_kst()
    day = dt.date.fromisoformat(args.date) if args.date else t.date()
    got, used = fetch_all(journals, settings, day, args)
    seen = load_seen()
    new = unseen(got, seen)
    acc = access.load_access()
    access.enrich_abstracts(new, acc)
    kept = filtering.classify(new, keywords, settings["collect"]["min_total_score"])
    jk = [p for p in kept if not p.get("preprint")]
    pk = [p for p in kept if p.get("preprint")][: settings["collect"].get("max_preprints", 10)]
    print(f"[collect] {day} fetched={len(got)} new={len(new)} passed: journals={len(jk)} preprints={len(pk)} via {used}")
    if args.dry_run:
        for p in jk + pk:
            print(f"  {p['score']:5.1f} {p['category']:<14} {p['journal_abbr']:<16} {p['title'][:80]}")
        return
    access.attach_links(jk + pk, acc)
    for p in jk + pk:
        p["has_abstract"] = bool(p.get("abstract"))

    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / f"{day.isoformat()}.json"
    raw = json.load(open(path, encoding="utf-8")) if path.exists() else {
        "date": day.isoformat(), "status": "collecting", "source": "", "runs": [], "items": []}
    have = {_key(p) for p in raw["items"]}
    add = [{k: p.get(k) for k in KEEP} for p in jk + pk if _key(p) not in have]
    raw["items"] += add
    raw["items"].sort(key=lambda p: (bool(p.get("preprint")), not p.get("focus"),
                                     filtering.CATS.index(p["category"]), -p["score"]))
    raw["runs"].append({"at": t.isoformat(timespec="minutes"), "fetched": len(got), "new": len(new),
                        "added": len(add), "via": used})
    raw["source"] = " + ".join(sorted({u.split("(")[0] for r in raw["runs"] for u in r["via"]}))
    first = raw["runs"][0]["at"]
    prev = None
    if STATEF.exists():
        prev = json.load(open(STATEF, encoding="utf-8")).get("lastRunAt")
    raw.setdefault("window", f"{(prev or first)[:16].replace('T', ' ')} ~ ")
    raw["window"] = raw["window"].split(" ~ ")[0] + f" ~ {t:%Y-%m-%d %H:%M} (KST, 신규 등록 기준)"
    raw["counts"] = {
        "fetchedNew": sum(r["new"] for r in raw["runs"]),
        "journals": sum(1 for p in raw["items"] if not p.get("preprint")),
        "preprints": sum(1 for p in raw["items"] if p.get("preprint")),
        "noAbstract": sum(1 for p in raw["items"] if not p.get("has_abstract")),
        "focus": sum(1 for p in raw["items"] if p.get("focus")),
    }
    raw["access"] = access.status(acc)
    raw["generatedAt"] = t.isoformat(timespec="minutes")
    json.dump(raw, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    add_seen(new)
    json.dump({"lastRunAt": t.isoformat(timespec="minutes"), "lastDate": day.isoformat(),
               "lastFetched": len(got), "lastAdded": len(add), "via": used},
              open(STATEF, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[done] {path} (+{len(add)}, total {len(raw['items'])})")


def run_backfill(args):
    """과거 N주 필터 통과 논문의 가벼운 기록 (요약 없음) → 동향 비교 기준선."""
    journals, keywords, settings = load_all()
    end = dt.date.fromisoformat(args.date) if args.date else now_kst().date() - dt.timedelta(days=15)
    seen = load_seen()
    out = STATE / "backfill.jsonl"
    total = 0
    with open(out, "a", encoding="utf-8") as f:
        for w in range(args.weeks, 0, -1):
            wend = end - dt.timedelta(weeks=w - 1)
            got, _ = fetch_all(journals, settings, wend, args, until=wend, lookback=6)
            new = unseen(got, seen)
            kept = filtering.classify(new, keywords, settings["collect"]["min_total_score"])
            for p in kept:
                f.write(json.dumps({
                    "date": (p.get("created") or p.get("pub_date") or wend.isoformat())[:10],
                    "category": p["category"], "journal_abbr": p["journal_abbr"], "title": p["title"],
                    "doi": p.get("doi"), "terms_atmos": p["terms_atmos"], "terms_ai": p["terms_ai"],
                    "focus": p.get("focus", False), "terms_focus": p.get("terms_focus", []),
                }, ensure_ascii=False) + "\n")
            add_seen(new)
            seen |= {_key(p) for p in new}
            total += len(kept)
            print(f"[backfill] week ending {wend}: fetched {len(got)}, new {len(new)}, kept {len(kept)}")
    print(f"[done] backfill {args.weeks} weeks, {total} papers → {out}")


def run_abstracts(args):
    """raw/D.json 논문의 초록을 다시 받아 .cache/abstracts/D.json 에 저장 (Git 제외, 요약 작업용)."""
    import re
    import time
    import requests
    from . import ROOT
    day = args.date or now_kst().date().isoformat()
    raw = json.load(open(RAW / f"{day}.json", encoding="utf-8"))
    out_dir = ROOT / ".cache" / "abstracts"
    out_dir.mkdir(parents=True, exist_ok=True)
    acc = access.load_access()
    res, ok = {}, 0
    for p in raw["items"]:
        ab = ""
        try:
            if p.get("preprint") and p["id"].startswith("arXiv:"):
                r = requests.get(sources.ARXIV, params={"id_list": p["id"].split(":", 1)[1]},
                                 headers=sources.UA, timeout=30)
                m = re.search(r"<summary>(.*?)</summary>", r.text, re.S)
                ab = " ".join(m.group(1).split()) if m else ""
            elif p.get("doi"):
                r = requests.get(f"https://api.crossref.org/works/{p['doi']}", headers=sources.UA, timeout=30)
                if r.status_code == 200:
                    ab = sources._strip_jats(r.json()["message"].get("abstract"))
                if not ab:  # 출판사 API 키가 있으면 보강
                    q = {"doi": p["doi"], "abstract": ""}
                    access.enrich_abstracts([q], acc)
                    ab = q.get("abstract", "")
        except Exception as e:  # noqa: BLE001
            print(f"  [abstracts] {p.get('doi') or p['id']}: {e}")
        res[p["id"]] = ab
        ok += bool(ab)
        time.sleep(0.2)
    path = out_dir / f"{day}.json"
    json.dump(res, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[done] {path} — 초록 확보 {ok}/{len(res)}편 (나머지는 제목 기반 또는 웹 검색 보강)")


def run_fulltext(args):
    """raw/D.json 논문의 전문(본문 텍스트)을 .cache/fulltext/D/ 에 저장 (Git 제외, 요약 근거 전용·게시 금지).

    경로: ① Elsevier Article Retrieval API(ELSEVIER_API_KEY + 캠퍼스 밖이면 ELSEVIER_INSTTOKEN, 기관 구독 권한)
          ② 무료 공개본 PDF(pdf_url, arXiv) → pdftotext   ③ 무료 공개 랜딩 HTML(oa_landing) → 태그 제거
    비밀번호 로그인·사이트 스크래핑은 하지 않는다. 실패한 논문은 _status.json 에 남겨 WebFetch 보강 대상으로 쓴다.
    """
    import html as _html
    import re
    import subprocess
    import tempfile
    import time
    import requests
    from . import ROOT
    day = args.date or now_kst().date().isoformat()
    raw = json.load(open(RAW / f"{day}.json", encoding="utf-8"))
    out_dir = ROOT / ".cache" / "fulltext" / day
    out_dir.mkdir(parents=True, exist_ok=True)
    MIN = 6000  # 이보다 짧으면 초록·메타데이터만 온 것으로 본다

    def pdf_text(url):
        r = requests.get(url, headers=sources.UA, timeout=90)
        if r.status_code != 200 or not r.content[:5] == b"%PDF-":
            return ""
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(r.content)
            f.flush()
            return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True,
                                  timeout=120).stdout

    def html_text(url):
        r = requests.get(url, headers=sources.UA, timeout=60)
        if r.status_code != 200:
            return ""
        t = re.sub(r"(?is)<(script|style|nav|header|footer)[^>]*>.*?</\1>", " ", r.text)
        return _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)))

    def elsevier(doi):
        key = os.getenv("ELSEVIER_API_KEY")
        if not key:
            return ""
        h = {"X-ELS-APIKey": key, "Accept": "text/plain", **sources.UA}
        if os.getenv("ELSEVIER_INSTTOKEN"):
            h["X-ELS-Insttoken"] = os.environ["ELSEVIER_INSTTOKEN"]
        r = requests.get(f"https://api.elsevier.com/content/article/doi/{doi}", headers=h, timeout=60)
        return r.text if r.status_code == 200 else ""

    status = {}
    for p in raw["items"]:
        pid, doi, txt, via, err = p["id"], p.get("doi") or "", "", "", ""
        tries = []
        if doi.startswith("10.1016/"):
            tries.append(("elsevier-api", lambda: elsevier(doi)))
        if pid.startswith("arXiv:"):
            tries.append(("arxiv-pdf", lambda: pdf_text(f"https://arxiv.org/pdf/{pid.split(':', 1)[1]}")))
        if p.get("pdf_url"):
            tries.append(("oa-pdf", lambda: pdf_text(p["pdf_url"])))
        m = re.match(r"10\.5194/([a-z]+)-(\d+)-(\d+)-(\d{4})$", doi)
        if m:  # Copernicus(EGU) 오픈액세스: DOI → PDF 주소 규칙
            j, v, pg, y = m.groups()
            tries.append(("copernicus-pdf", lambda: pdf_text(
                f"https://{j}.copernicus.org/articles/{v}/{pg}/{y}/{doi.split('/', 1)[1]}.pdf")))
        if doi.startswith("10.1038/") and p.get("is_oa"):
            tries.append(("nature-pdf", lambda: pdf_text(f"https://www.nature.com/articles/{doi.split('/', 1)[1]}.pdf")))
        if p.get("oa_landing"):
            tries.append(("oa-html", lambda: html_text(p["oa_landing"])))
        for name, fn in tries:
            try:
                t = fn() or ""
            except Exception as e:  # noqa: BLE001
                t, err = "", f"{name}: {type(e).__name__}"
            if len(t) >= MIN:
                txt, via = t, name
                break
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", pid)
        if txt:
            (out_dir / f"{safe}.txt").write_text(txt, encoding="utf-8")
        oa = bool(p.get("pdf_url") or p.get("oa_landing") or p.get("is_oa"))
        status[pid] = {"ok": bool(txt), "via": via, "chars": len(txt), "file": f"{safe}.txt" if txt else None,
                       "oa": oa, "publisher": p.get("publisher"), "doi_url": p.get("doi_url"),
                       "pdf_url": p.get("pdf_url"), "oa_landing": p.get("oa_landing"), "error": err}
        time.sleep(0.3)
    json.dump(status, open(out_dir / "_status.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = sum(v["ok"] for v in status.values())
    miss = [k for k, v in status.items() if not v["ok"]]
    print(f"[done] {out_dir} — 전문 확보 {ok}/{len(status)}편")
    for k in miss:
        v = status[k]
        print(f"  [미확보] {k} ({v['publisher']}, {'무료 공개' if v['oa'] else '구독'}) {v['error']}")


def run_download(args):
    acc = access.load_access()
    if args.doi:
        targets = [{"id": d, "doi": d.lower(), "url": access.doi_url(d)} for d in args.doi]
    else:
        day = args.date or now_kst().date().isoformat()
        src = DATA / f"{day}.json"
        src = src if src.exists() else RAW / f"{day}.json"
        targets = json.load(open(src, encoding="utf-8"))["items"]
        targets = [{**p, "pdf_url": p.get("pdf_url") or p.get("pdfUrl"), "id": p.get("id") or p.get("doi")}
                   for p in targets]
    print(f"[download] {len(targets)} papers → {acc.get('download_dir', 'downloads')}/")
    for p in targets:
        how, where = access.download(p, acc)
        print(f"  {how:<9} {p.get('doi') or p['id']}  {where}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="atd")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--date")
    c.add_argument("--no-arxiv", action="store_true")
    c.add_argument("--dry-run", action="store_true")
    b = sub.add_parser("backfill")
    b.add_argument("--weeks", type=int, default=12)
    b.add_argument("--date")
    b.add_argument("--no-arxiv", action="store_true", default=True)
    a = sub.add_parser("abstracts")
    a.add_argument("--date")
    ft = sub.add_parser("fulltext")
    ft.add_argument("--date")
    d = sub.add_parser("download")
    d.add_argument("--doi", nargs="+")
    d.add_argument("--date")
    args = ap.parse_args(argv)
    {"collect": run_collect, "backfill": run_backfill, "abstracts": run_abstracts, "fulltext": run_fulltext, "download": run_download}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
