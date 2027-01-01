"""논문 수집: OpenAlex(학술지 화이트리스트) + arXiv(프리프린트)."""
import os
import re
import time
import datetime as dt
import xml.etree.ElementTree as ET

import requests

OPENALEX = "https://api.openalex.org/works"
ARXIV = "https://export.arxiv.org/api/query"
CROSSREF = "https://api.crossref.org/works"
UA = {"User-Agent": "atmos-trend-daily/0.1 (research digest; GitHub Actions)"}


def _get(url, params, tries=4):
    for i in range(tries):
        r = requests.get(url, params=params, headers=UA, timeout=60)
        if r.status_code == 200:
            return r
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(2 ** i * 3)
            continue
        r.raise_for_status()
    r.raise_for_status()


def _abstract(inv):
    """OpenAlex abstract_inverted_index → 평문."""
    if not inv:
        return ""
    pos = []
    for word, idxs in inv.items():
        for i in idxs:
            pos.append((i, word))
    return " ".join(w for _, w in sorted(pos))


def normalize_openalex(w, issn_to_journal):
    src = ((w.get("primary_location") or {}).get("source") or {})
    issns = src.get("issn") or []
    journal = None
    for s in issns + [src.get("issn_l")]:
        if s in issn_to_journal:
            journal = issn_to_journal[s]
            break
    doi = (w.get("doi") or "").replace("https://doi.org/", "")
    authors = [a["author"]["display_name"] for a in (w.get("authorships") or []) if a.get("author")]
    kws = [k.get("display_name", "") for k in (w.get("keywords") or [])]
    topic = (w.get("primary_topic") or {}).get("display_name", "")
    return {
        "id": w["id"].rsplit("/", 1)[-1],
        "doi": doi,
        "url": w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") or w["id"],
        "title": (w.get("title") or "").strip(),
        "abstract": _abstract(w.get("abstract_inverted_index")),
        "authors": authors,
        "journal": journal["name"] if journal else src.get("display_name", ""),
        "journal_abbr": journal["abbr"] if journal else src.get("display_name", ""),
        "publisher": journal.get("publisher", "") if journal else (src.get("host_organization_name") or ""),
        "journal_weight": journal.get("weight", 0.5) if journal else 0.3,
        "jif": journal.get("jif") if journal else None,
        "strict": journal.get("strict", False) if journal else True,
        "focus_only": journal.get("focus_only", False) if journal else False,
        "pub_date": w.get("publication_date"),
        "created": w.get("created_date"),
        "type": w.get("type"),
        "is_oa": (w.get("open_access") or {}).get("is_oa", False) or bool(journal and journal.get("oa")),
        "oa_url": (w.get("open_access") or {}).get("oa_url"),
        "keywords": kws,
        "topic": topic,
        "cited_by": w.get("cited_by_count", 0),
        "source": "openalex",
        "preprint": False,
    }


def fetch_openalex(journals, settings, today=None, fixture=None, until=None, lookback=None):
    """화이트리스트 학술지의 최근 lookback_days 출판 논문 전체를 가져온다."""
    issn_to_journal = {}
    for j in journals["journals"]:
        for s in j["issn"]:
            issn_to_journal[s] = j

    if fixture:  # 오프라인 테스트용
        import json
        with open(fixture, encoding="utf-8") as f:
            results = json.load(f)["results"]
        return [normalize_openalex(w, issn_to_journal) for w in results]

    c = settings["collect"]
    today = today or dt.date.today()
    start = today - dt.timedelta(days=lookback or c["lookback_days"])
    issn_filter = "|".join(issn_to_journal.keys())
    params = {
        "filter": f"primary_location.source.issn:{issn_filter},"
                  f"from_publication_date:{start.isoformat()},type:article|review|letter",
        "per_page": c["per_page"],
        "cursor": "*",
        "select": "id,doi,title,publication_date,created_date,type,authorships,primary_location,"
                  "abstract_inverted_index,open_access,keywords,primary_topic,cited_by_count",
    }
    if until:  # 백필 시 구간 상한
        params["filter"] += f",to_publication_date:{until.isoformat()}"
    key = os.getenv("OPENALEX_API_KEY")
    if key:
        params["api_key"] = key
    if c.get("mailto"):
        params["mailto"] = c["mailto"]

    out = []
    for _ in range(c["max_pages"]):
        data = _get(OPENALEX, params).json()
        out += [normalize_openalex(w, issn_to_journal) for w in data["results"]]
        nxt = data["meta"].get("next_cursor")
        if not nxt or not data["results"]:
            break
        params["cursor"] = nxt
    return out


def fetch_arxiv(journals, today=None):
    cfg = journals.get("preprints", {}).get("arxiv", {})
    if not cfg.get("enabled"):
        return []
    q = " OR ".join(f"cat:{c}" for c in cfg["categories"])
    r = _get(ARXIV, {"search_query": q, "sortBy": "submittedDate", "sortOrder": "descending",
                     "max_results": cfg.get("max_results", 100)})
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(r.text)
    out = []
    for e in root.findall("a:entry", ns):
        aid = e.find("a:id", ns).text.rsplit("/", 1)[-1]
        out.append({
            "id": "arXiv:" + re.sub(r"v\d+$", "", aid),
            "doi": "",
            "url": "https://arxiv.org/abs/" + re.sub(r"v\d+$", "", aid),
            "title": " ".join(e.find("a:title", ns).text.split()),
            "abstract": " ".join(e.find("a:summary", ns).text.split()),
            "authors": [a.find("a:name", ns).text for a in e.findall("a:author", ns)],
            "journal": "arXiv (preprint)",
            "journal_abbr": "arXiv",
            "publisher": "Cornell University",
            "journal_weight": 0.2,
            "jif": None,
            "pub_date": e.find("a:published", ns).text[:10],
            "type": "preprint",
            "is_oa": True,
            "oa_url": e.find("a:id", ns).text,
            "keywords": [],
            "topic": "",
            "cited_by": 0,
            "source": "arxiv",
            "preprint": True,
        })
    return out


def _strip_jats(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    t = re.sub(r"^\s*(abstract|summary)\s*", "", t.strip(), flags=re.I)
    return " ".join(t.split())


def _cr_date(item):
    for k in ("published-online", "published-print", "published", "issued", "created"):
        parts = (item.get(k) or {}).get("date-parts") or [[]]
        if parts and parts[0] and parts[0][0]:
            p = parts[0] + [1, 1]
            return f"{p[0]:04d}-{p[1]:02d}-{p[2]:02d}"
    return None


def fetch_crossref(journals, settings, today=None, until=None, lookback=None, quiet=False):
    """Crossref 백업 수집 (API 키 불필요). 학술지별 최근 등록(created) DOI 조회."""
    c = settings["collect"]
    today = today or dt.date.today()
    start = today - dt.timedelta(days=lookback or c["lookback_days"])
    rng = f",from-created-date:{start.isoformat()}"
    if until:
        rng += f",until-created-date:{until.isoformat()}"
    out = []
    for j in journals["journals"]:
        params = {
            "filter": ",".join(f"issn:{x}" for x in j["issn"]) + rng + ",type:journal-article",
            "rows": 200, "sort": "created", "order": "desc", "cursor": "*",
            "select": "DOI,title,author,abstract,published-online,published-print,issued,created,URL,subject",
        }
        if c.get("mailto"):
            params["mailto"] = c["mailto"]
        items = []
        try:  # 대형 학술지(하루 수십 편)도 빠짐없이: cursor 페이지 넘김 (max_pages 상한)
            for _ in range(c.get("max_pages", 15)):
                msg = _get(CROSSREF, params).json()["message"]
                items += msg["items"]
                if len(msg["items"]) < params["rows"] or not msg.get("next-cursor"):
                    break
                params["cursor"] = msg["next-cursor"]
                time.sleep(0.3)
        except Exception as e:
            print(f"  [crossref] {j['abbr']} failed: {e}")
            if not items:
                continue
        for it in items:
            doi = it["DOI"].lower()
            out.append({
                "id": doi, "doi": doi, "url": f"https://doi.org/{doi}",
                "title": " ".join(_strip_jats((it.get("title") or [""])[0]).split()),
                "abstract": _strip_jats(it.get("abstract")),
                "authors": [f"{a.get('given', '')} {a.get('family', '')}".strip()
                            for a in it.get("author", [])],
                "journal": j["name"], "journal_abbr": j["abbr"], "publisher": j.get("publisher", ""),
                "journal_weight": j.get("weight", 0.5), "jif": j.get("jif"),
                "strict": j.get("strict", False), "focus_only": j.get("focus_only", False),
                "pub_date": _cr_date(it), "type": "article",
                "created": ((it.get("created") or {}).get("date-time") or "")[:10] or None,
                "is_oa": bool(j.get("oa")), "oa_url": None, "keywords": it.get("subject", []),
                "topic": "", "cited_by": 0, "source": "crossref", "preprint": False,
            })
        if not quiet:
            print(f"  [crossref] {j['abbr']}: {len(items)}")
        time.sleep(0.5)
    return out
