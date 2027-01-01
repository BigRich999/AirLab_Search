"""raw/D.json(서지·링크, 수집기 작성) + notes/D.json(요약, Claude 작성) → data/D.json (웹·메일 원본)

사용법: python3 build_day.py 2026-12-07

서지 정보(제목·저자·학술지·발행처·DOI·링크)는 raw에서 그대로 가져오므로 요약 작성자가 옮겨 적다 틀릴 일이 없다.
notes에 없는 논문은 '서지만'(titleOnly)으로 실린다.
"""
import datetime
import json
import sys

import yaml

CATS = ["AI×대기환경", "대기환경", "AI×환경(벤치마킹)"]
BASIS = {"fulltext", "abstract", "title", "web"}
REQ_DETAIL = ["oneLiner", "question", "dataMethod", "findings", "benchmark"]
KST = datetime.timezone(datetime.timedelta(hours=9))


def fail(msg):
    print(f"[build_day] 오류: {msg}")
    sys.exit(1)


def check_extras(pid, n):
    """대학원생 학습용 선택 필드: concepts(핵심 개념)·gap(연구 공백)·discuss(토론 질문)"""
    cs = n.get("concepts")
    if cs is not None:
        if not isinstance(cs, list) or len(cs) > 3:
            fail(f"{pid}: concepts 는 0~3개 목록")
        for c in cs:
            if not isinstance(c, dict) or not c.get("term") or not c.get("def"):
                fail(f"{pid}: concepts 항목에는 term·def 가 필요합니다 (ko·why 선택)")
            if len(c["def"]) > 220:
                fail(f"{pid}: concepts '{c['term']}' 정의는 220자 이내")
    if n.get("gap") is not None and not isinstance(n["gap"], str):
        fail(f"{pid}: gap 은 문자열")
    ds = n.get("discuss")
    if ds is not None and (not isinstance(ds, list) or len(ds) > 2 or not all(isinstance(x, str) and x for x in ds)):
        fail(f"{pid}: discuss 는 1~2개 문자열 목록")


def main(day):
    settings = yaml.safe_load(open("config/settings.yaml", encoding="utf-8"))
    pub = settings["publish"]
    raw = json.load(open(f"raw/{day}.json", encoding="utf-8"))
    try:
        notes = json.load(open(f"notes/{day}.json", encoding="utf-8"))
    except FileNotFoundError:
        fail(f"notes/{day}.json 이 없습니다")

    if notes.get("date") != day:
        fail("notes.date 가 발간일과 다릅니다")
    if not notes.get("headline"):
        fail("headline 이 비었습니다")
    nitems = notes.get("items") or {}
    ids = {p["id"] for p in raw["items"]}
    unknown = set(nitems) - ids
    if unknown:
        fail(f"raw에 없는 id: {sorted(unknown)[:5]} (id는 raw/{day}.json 의 값을 그대로 쓰세요)")

    ranks = []
    for pid, n in nitems.items():
        for k in REQ_DETAIL:
            if not n.get(k):
                fail(f"{pid}: '{k}' 누락")
        if not isinstance(n["findings"], list) or not 1 <= len(n["findings"]) <= 4:
            fail(f"{pid}: findings 는 1~4개 목록")
        if n.get("basis", "abstract") not in BASIS:
            fail(f"{pid}: basis 는 fulltext|abstract|web|title")
        if "rank" in n:
            ranks.append(n["rank"])
        check_extras(pid, n)
    if len(ranks) != len(set(ranks)):
        fail("rank 중복")
    if len(nitems) > pub["max_detailed"]:
        fail(f"상세 요약은 최대 {pub['max_detailed']}편")

    items = []
    for p in raw["items"]:
        n = nitems.get(p["id"])
        it = {
            "id": p["id"], "category": p["category"], "preprint": bool(p.get("preprint")),
            "title": p["title"], "authors": p.get("authors") or [], "journal": p.get("journal"),
            "journalAbbr": p.get("journal_abbr"), "publisher": p.get("publisher"), "jif": p.get("jif"),
            "pubDate": p.get("pub_date"), "created": (p.get("created") or "")[:10] or None,
            "doi": p.get("doi") or None, "doiUrl": p.get("doi_url") or p.get("url"), "url": p.get("url"),
            "pdfUrl": p.get("pdf_url"), "oaLanding": p.get("oa_landing"), "proxyUrl": p.get("proxy_url"),
            "subUrl": p.get("sub_url"), "subLabel": p.get("sub_label"),
            "focus": bool(p.get("focus")), "termsFocus": p.get("terms_focus", []),
            "isOA": bool(p.get("is_oa")), "hasAbstract": bool(p.get("has_abstract")),
            "score": p.get("score"), "termsAtmos": p.get("terms_atmos", []), "termsAi": p.get("terms_ai", []),
            "titleOnly": n is None,
        }
        if n:
            it["rank"] = n.get("rank")
            it["summary"] = {k: n.get(k) for k in
                             ["oneLiner", "question", "dataMethod", "findings", "limitations", "aiMethod",
                              "benchmark", "basis"]}
            it["summary"]["basis"] = n.get("basis", "abstract")
            if n.get("concepts"):
                it["concepts"] = [{k: c.get(k) for k in ("term", "ko", "def", "why") if c.get(k)} for c in n["concepts"]]
            if n.get("gap"):
                it["summary"]["gap"] = n["gap"]
            if n.get("discuss"):
                it["summary"]["discuss"] = n["discuss"]
            it["tags"] = [t.lower() for t in (n.get("tags") or [])][:6]
        items.append(it)

    big = 10 ** 6
    items.sort(key=lambda x: (x["titleOnly"], x["preprint"], x.get("rank") or big, not x["focus"],
                              CATS.index(x["category"]), -(x["score"] or 0)))
    for i, it in enumerate(items, 1):
        it["n"] = i
    detailed = [x for x in items if not x["titleOnly"]]
    off = [(x["n"], x.get("rank")) for x in detailed if x.get("rank") and x["rank"] != x["n"]]
    if off:
        print(f"[build_day] 경고: rank와 웹 번호(n)가 다릅니다 {off[:5]} — 학술지 1..k, 프리프린트 k+1.. 순으로 매기세요")
    for x in detailed[: pub["featured"]]:
        if not x["preprint"]:
            x["featured"] = True

    out = {
        "date": day,
        "window": raw.get("window", ""),
        "source": raw.get("source", ""),
        "generatedAt": datetime.datetime.now(KST).isoformat(timespec="minutes"),
        "headline": notes["headline"],
        "trends": notes.get("trends", [])[:5],
        "aiWatch": notes.get("aiWatch", ""),
        "counts": {
            "journals": sum(1 for x in items if not x["preprint"]),
            "preprints": sum(1 for x in items if x["preprint"]),
            "detailed": len(detailed),
            "titleOnly": sum(1 for x in items if x["titleOnly"]),
            "fetchedNew": raw.get("counts", {}).get("fetchedNew"),
            "byCategory": {c: sum(1 for x in items if x["category"] == c and not x["preprint"]) for c in CATS},
            "focus": sum(1 for x in items if x["focus"]),
            "fulltext": sum(1 for x in detailed if x["summary"].get("basis") == "fulltext"),
        },
        "access": raw.get("access", {}),
        "items": items,
    }
    json.dump(out, open(f"data/{day}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"[build_day] data/{day}.json — 수록 {len(items)}편 (상세 {len(detailed)}, 서지만 {out['counts']['titleOnly']})")


if __name__ == "__main__":
    main(sys.argv[1])
