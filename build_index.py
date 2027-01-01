"""data/*.json 검증 + 웹용 집계 파일 생성

  data/index.json   날짜 목록·헤드라인·분류별 편수, 주간/월간 브리핑 목록
  data/catalog.json 누적 전체 논문 (검색용, 가벼운 형식) — 발간분 + 백필 기준선
  data/trends.json  주간 추이, 상위·부상 키워드, AI 기법, 학술지 분포
  data/glossary.json 발간호 concepts(핵심 개념)를 모은 누적 용어집
"""
import collections
import datetime as dt
import glob
import json
import os
import re

import yaml

CATS = ["AI×대기환경", "대기환경", "AI×환경(벤치마킹)"]
KST = dt.timezone(dt.timedelta(hours=9))
CFG = yaml.safe_load(open("config/settings.yaml", encoding="utf-8"))["trends"]


def _norm(t):
    t = re.sub(r"\s+", " ", (t or "").lower().strip())
    t = re.sub(r"^pm ?(2\.5|10|1)$", r"pm\1", t)
    if t.endswith("gases"):
        return t[:-2]
    if len(t) > 4 and t.endswith("s") and not t.endswith(("ss", "sis", "us", "gas")):
        t = t[:-1]
    return t


SYN = {_norm(k): _norm(v) for k, v in (CFG.get("synonyms") or {}).items()}
IGNORE = {_norm(x) for x in CFG.get("ignore_terms") or []}


def norm(t):
    t = _norm(t)
    for _ in range(3):
        t = SYN.get(t, t)
    return t


def week_of(d):
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def eff_date(rec, fallback):
    ref = rec.get("created") or rec.get("pubDate") or rec.get("date")
    try:
        d = dt.date.fromisoformat(ref[:10]) if ref else fallback
    except ValueError:
        d = fallback
    return min(d, fallback) if fallback else d


def check_day(f, d):
    assert d.get("date") and d.get("headline"), f
    for it in d["items"]:
        for k in ("id", "title", "category", "journal", "n"):
            assert it.get(k) not in (None, ""), (f, it.get("id"), k)
        assert it["category"] in CATS, (f, it["id"], it["category"])
        assert it.get("authors") is not None, (f, it["id"], "authors")
        assert it.get("doi") or it.get("url"), (f, it["id"], "doi/url")
        if not it["titleOnly"]:
            s = it["summary"]
            for k in ("oneLiner", "question", "dataMethod", "findings", "benchmark"):
                assert s.get(k), (f, it["id"], k)


NOVELTY = {"높음", "보통", "낮음"}
GROUNDING = {"직접 근거", "간접 근거", "근거 부족"}
FEASIBILITY = {"가능", "조건부 가능", "어려움"}


def check_brief(f, b):
    for k in ("period", "from", "to", "summary", "hotTopics"):
        assert b.get(k), (f, k)
    for i, x in enumerate(b.get("ideas") or []):
        for k in ("title", "gap", "refs"):
            assert x.get(k), (f, "ideas", i, k)
        assert x.get("novelty") in NOVELTY, (f, "ideas", i, "novelty", sorted(NOVELTY))
        assert x.get("grounding") in GROUNDING, (f, "ideas", i, "grounding", sorted(GROUNDING))
        assert x.get("feasibility") in FEASIBILITY, (f, "ideas", i, "feasibility", sorted(FEASIBILITY))
        for r in x["refs"]:
            assert r.get("date") and r.get("n"), (f, "ideas", i, "refs")


def gkey(term):
    return re.sub(r"[^0-9a-z가-힣.+]+", " ", (term or "").lower()).strip()


def main():
    days = sorted(glob.glob("data/20??-??-??.json"), reverse=True)
    index_dates, catalog = [], []
    gloss = {}
    for f in days:
        d = json.load(open(f, encoding="utf-8"))
        check_day(f, d)
        dd = dt.date.fromisoformat(d["date"])
        index_dates.append({
            "date": d["date"], "headline": d["headline"], "counts": d["counts"],
            "top": [x["title"] for x in d["items"] if x.get("featured")][:3],
        })
        for it in d["items"]:
            for c in it.get("concepts") or []:
                g = gloss.setdefault(gkey(c["term"]), {"term": c["term"], "ko": c.get("ko", ""), "def": c["def"],
                                                       "first": d["date"], "papers": []})
                g["first"] = min(g["first"], d["date"])
                g["papers"].append({"d": d["date"], "n": it["n"], "t": it["title"], "why": c.get("why", ""),
                                    "f": 1 if it.get("focus") else 0})
            a = it.get("authors") or []
            catalog.append({
                "d": d["date"], "e": eff_date(it, dd).isoformat(), "n": it["n"], "c": it["category"],
                "x": it["preprint"], "j": it.get("journalAbbr"), "t": it["title"],
                "a": (a[0] + (" 외" if len(a) > 1 else "")) if a else "",
                "doi": it.get("doi"), "u": it.get("doiUrl"),
                "o": (it.get("summary") or {}).get("oneLiner", ""), "tg": it.get("tags", []),
                "tm": sorted({norm(t) for t in it.get("termsAtmos", []) + it.get("termsAi", []) + it.get("termsFocus", [])} - IGNORE),
                "f": 1 if it.get("focus") else 0, "tf": sorted({norm(t) for t in it.get("termsFocus", [])}),
                "ta": sorted({norm(t) for t in it.get("termsAi", [])} - IGNORE),
                "cn": [c["term"] for c in it.get("concepts") or []],
                **({"i": it["id"]} if it["id"] != it.get("doi") else {}),
                "p": 1,
            })
    published = {c["doi"] for c in catalog if c.get("doi")}
    if os.path.exists("state/backfill.jsonl"):
        for line in open("state/backfill.jsonl", encoding="utf-8"):
            if not line.strip():
                continue
            b = json.loads(line)
            if b.get("doi") in published:
                continue
            catalog.append({
                "d": None, "e": b["date"], "c": b["category"], "x": False, "j": b["journal_abbr"],
                "t": b["title"], "a": "", "doi": b.get("doi"),
                "u": f"https://doi.org/{b['doi']}" if b.get("doi") else None, "o": "", "tg": [],
                "tm": sorted({norm(t) for t in b["terms_atmos"] + b["terms_ai"] + b.get("terms_focus", [])} - IGNORE),
                "f": 1 if b.get("focus") else 0, "tf": sorted({norm(t) for t in b.get("terms_focus", [])}),
                "ta": sorted({norm(t) for t in b["terms_ai"]} - IGNORE), "p": 0,
            })
    catalog.sort(key=lambda c: c["e"], reverse=True)

    # ── 동향 ──
    today = dt.datetime.now(KST).date()
    jp = [c for c in catalog if not c["x"]]
    wk_n = CFG["weeks_chart"]
    weeks = [week_of(today - dt.timedelta(weeks=i)) for i in range(wk_n - 1, -1, -1)]
    wcount = {w: collections.Counter() for w in weeks}
    for c in jp:
        w = week_of(dt.date.fromisoformat(c["e"]))
        if w in wcount:
            wcount[w][c["c"]] += 1
    rs = today - dt.timedelta(weeks=CFG["recent_weeks"])
    bs = rs - dt.timedelta(weeks=CFG["baseline_weeks"])
    recent = [c for c in jp if dt.date.fromisoformat(c["e"]) > rs]
    base = [c for c in jp if bs < dt.date.fromisoformat(c["e"]) <= rs]
    rc, bc = collections.Counter(), collections.Counter()
    for c in recent:
        rc.update(c["tm"])
    for c in base:
        bc.update(c["tm"])
    nr, nb = max(len(recent), 1), max(len(base), 1)
    emer = []
    for t, k in rc.items():
        if k >= 3:
            ratio = ((k + 1) / (nr + 1)) / ((bc.get(t, 0) + 1) / (nb + 1))
            emer.append({"term": t, "recent": k, "base": bc.get(t, 0), "ratio": round(ratio, 2)})
    emer.sort(key=lambda r: (-r["ratio"], -r["recent"]))
    trends = {
        "updated": dt.datetime.now(KST).isoformat(timespec="minutes"),
        "recentWeeks": CFG["recent_weeks"], "baselineWeeks": CFG["baseline_weeks"],
        "recentN": len(recent), "baseN": len(base),
        "weekly": [{"week": w, **{c: wcount[w].get(c, 0) for c in CATS}} for w in weeks],
        "topTerms": [{"term": t, "n": k} for t, k in rc.most_common(CFG["top_n"])],
        "emerging": emer[: CFG["top_n"]],
        "aiMethods": [{"term": t, "n": k} for t, k in
                      collections.Counter(t for c in recent for t in c["ta"]).most_common(12)],
        "journals": [{"j": j, "n": k} for j, k in collections.Counter(c["j"] for c in recent).most_common()],
        "categories": {c: sum(1 for x in recent if x["c"] == c) for c in CATS},
        "focusN": sum(1 for x in recent if x.get("f")),
        "focusTerms": [{"term": t, "n": k} for t, k in
                       collections.Counter(t for c in recent for t in c.get("tf", [])).most_common(12)],
    }

    briefs = {}
    for kind in ("weekly", "monthly"):
        lst = []
        for f in sorted(glob.glob(f"data/{kind}/*.json"), reverse=True):
            b = json.load(open(f, encoding="utf-8"))
            check_brief(f, b)
            lst.append({"id": os.path.basename(f)[:-5], "period": b["period"], "from": b["from"], "to": b["to"],
                        "summary": b["summary"], "ideas": len(b.get("ideas") or [])})
        briefs[kind] = lst

    idx = {"updated": dt.datetime.now(KST).isoformat(timespec="minutes"), "categories": CATS,
           "dates": index_dates, "weekly": briefs["weekly"], "monthly": briefs["monthly"],
           "totals": {"published": sum(1 for c in catalog if c["p"]), "catalog": len(catalog),
                      "days": len(index_dates)}}
    json.dump(idx, open("data/index.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(catalog, open("data/catalog.json", "w", encoding="utf-8"), ensure_ascii=False,
              separators=(",", ":"))
    json.dump(trends, open("data/trends.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    glist = sorted(gloss.values(), key=lambda g: g["term"].lower())
    for g in glist:
        g["papers"].sort(key=lambda p: p["d"], reverse=True)
    json.dump({"updated": idx["updated"], "terms": glist}, open("data/glossary.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"[build_index] 발간 {len(index_dates)}일, 누적 {len(catalog)}편 "
          f"(발간 {idx['totals']['published']}, 기준선 {len(catalog) - idx['totals']['published']}), "
          f"부상 키워드 {len(trends['emerging'])}개, 용어집 {len(glist)}개, 브리핑 주간 {len(briefs['weekly'])}·월간 {len(briefs['monthly'])}")


if __name__ == "__main__":
    main()
