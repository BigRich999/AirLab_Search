"""원문 접근: DOI 링크, OA PDF(Unpaywall), 기관 프록시, 출판사 공식 API(초록 보강·PDF).

설계 원칙 (config/access.yaml 상단 참조)
- 공식 API 키 또는 기관 프록시만 사용한다. 비밀번호 자동 로그인·약관 자동 동의·스크래핑은 하지 않는다.
- 키가 없는 항목은 조용히 건너뛴다 (나중에 키만 등록하면 활성화).
"""
import os
import re
import time
import urllib.parse
from pathlib import Path

import requests
import yaml

from . import CONFIG, ROOT

UA = {"User-Agent": "airlab-search/0.2 (research digest)"}


def load_access():
    path = CONFIG / "access.yaml"
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _env(names):
    vals = {n: os.getenv(n, "").strip() for n in names or []}
    return vals if all(vals.values()) else None


def _active(cfg):
    return bool(cfg and cfg.get("enabled") and (not cfg.get("env") or _env(cfg["env"])))


def status(acc=None):
    """어떤 접근 경로가 활성화됐는지 요약 (로그·다이제스트 하단 표기용)."""
    acc = acc or load_access()
    out = {"unpaywall": bool(acc.get("unpaywall", {}).get("enabled") and _email()),
           "institution_proxy": _active(acc.get("institution_proxy"))}
    for sub in acc.get("subscriptions") or []:
        out[sub["name"]] = bool(sub.get("enabled"))
    for k, v in (acc.get("publishers") or {}).items():
        out[k] = _active(v) and bool(v.get("env"))
    return out


def _email():
    return os.getenv("UNPAYWALL_EMAIL") or os.getenv("OPENALEX_MAILTO") or ""


def doi_url(doi):
    return f"https://doi.org/{doi}" if doi else ""


def proxy_url(url, acc):
    cfg = acc.get("institution_proxy")
    if not (_active(cfg) and url):
        return None
    prefix = os.environ["INSTITUTION_PROXY_PREFIX"]
    # 'login?url=' 형식은 원본 URL을 그대로, 그 외에는 그대로 이어붙임
    return prefix + (urllib.parse.quote(url, safe=":/") if prefix.endswith("=") else url)


def subscription_for(doi, acc):
    for sub in acc.get("subscriptions") or []:
        if sub.get("enabled") and any(doi.startswith(x) for x in sub.get("doi_prefixes", [])):
            return sub
    return None


def _publisher_for(doi, acc):
    for name, cfg in (acc.get("publishers") or {}).items():
        if any(doi.startswith(p) for p in cfg.get("doi_prefixes", [])):
            return name, cfg
    return None, None


# ── OA 탐색 ────────────────────────────────────────────────────────────────
def unpaywall(doi):
    email = _email()
    if not (doi and email):
        return None
    try:
        r = requests.get(f"https://api.unpaywall.org/v2/{doi}", params={"email": email},
                         headers=UA, timeout=20)
        if r.status_code != 200:
            return None
        loc = r.json().get("best_oa_location") or {}
        return {"pdf": loc.get("url_for_pdf"), "landing": loc.get("url"),
                "version": loc.get("version"), "license": loc.get("license")}
    except requests.RequestException:
        return None


# ── 출판사 API: 초록 보강 ──────────────────────────────────────────────────
def _elsevier_abstract(doi):
    """ScienceDirect Article Retrieval → (없으면) Scopus Abstract Retrieval 순으로 초록 조회."""
    h = {"X-ELS-APIKey": os.environ["ELSEVIER_API_KEY"], "Accept": "application/json", **UA}
    if os.getenv("ELSEVIER_INSTTOKEN"):
        h["X-ELS-Insttoken"] = os.environ["ELSEVIER_INSTTOKEN"]
    for url, root in ((f"https://api.elsevier.com/content/article/doi/{doi}", "full-text-retrieval-response"),
                      (f"https://api.elsevier.com/content/abstract/doi/{doi}", "abstracts-retrieval-response")):
        r = requests.get(url, headers=h, params={"view": "META_ABS"} if "article" in url else None, timeout=30)
        if r.status_code == 200:
            ab = (r.json().get(root, {}).get("coredata", {}) or {}).get("dc:description")
            if ab:
                return ab
    return None


def _springer_abstract(doi):
    r = requests.get("https://api.springernature.com/meta/v2/json",
                     params={"q": f"doi:{doi}", "api_key": os.environ["SPRINGER_API_KEY"]},
                     headers=UA, timeout=30)
    if r.status_code != 200:
        return None
    recs = r.json().get("records") or []
    ab = recs[0].get("abstract") if recs else None
    if isinstance(ab, dict):
        ab = " ".join(str(v) for v in ab.values())
    return ab


ABSTRACT_FETCHERS = {"elsevier": _elsevier_abstract, "springer_nature": _springer_abstract}


def enrich_abstracts(papers, acc=None, limit=400):
    """초록이 비어 있는 논문을 출판사 공식 API로 보강 (키가 있는 출판사만)."""
    acc = acc or load_access()
    n = 0
    for p in papers:
        if p.get("abstract") or not p.get("doi") or n >= limit:
            continue
        name, cfg = _publisher_for(p["doi"], acc)
        if not (name in ABSTRACT_FETCHERS and _active(cfg) and "abstract" in cfg.get("provides", [])):
            continue
        try:
            ab = ABSTRACT_FETCHERS[name](p["doi"])
        except (requests.RequestException, ValueError, KeyError):
            ab = None
        if ab:
            p["abstract"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", ab)).strip()
            p["abstract_source"] = name
            n += 1
        time.sleep(0.2)
    if n:
        print(f"[access] abstracts enriched: {n}")
    return papers


# ── 링크 부여 ─────────────────────────────────────────────────────────────
def attach_links(papers, acc=None, use_unpaywall=True):
    """각 논문에 doi_url / pdf_url / proxy_url 부여."""
    acc = acc or load_access()
    uw = use_unpaywall and acc.get("unpaywall", {}).get("enabled") and _email()
    for p in papers:
        p["doi_url"] = doi_url(p.get("doi")) or p.get("url")
        if p.get("preprint") and p["id"].startswith("arXiv:"):
            p["pdf_url"] = "https://arxiv.org/pdf/" + p["id"].split(":", 1)[1]
            continue
        pdf = p.get("pdf_url") or None
        oa = p.get("oa_url")
        if oa and oa.lower().endswith(".pdf"):
            pdf = oa
        if not pdf and uw:
            u = unpaywall(p.get("doi"))
            if u:
                pdf = u.get("pdf")
                p["oa_landing"] = u.get("landing")
                if u.get("pdf") or u.get("landing"):
                    p["is_oa"] = True
            time.sleep(0.1)
        p["pdf_url"] = pdf
        p["proxy_url"] = proxy_url(p["doi_url"], acc) if not p.get("is_oa") else None
        sub = subscription_for(p.get("doi") or "", acc)
        if sub and not p.get("is_oa"):
            p["sub_url"] = sub["url"].format(doi=p["doi"])
            p["sub_label"] = sub["label"]
    return papers


# ── 다운로드 (로컬 실행 전용) ─────────────────────────────────────────────
def _wiley_pdf(doi):
    r = requests.get(f"https://api.wiley.com/onlinelibrary/tdm/v1/articles/{urllib.parse.quote(doi, safe='')}",
                     headers={"Wiley-TDM-Client-Token": os.environ["WILEY_TDM_TOKEN"], **UA},
                     timeout=60, allow_redirects=True)
    return r.content if r.status_code == 200 and r.content[:4] == b"%PDF" else None


def _elsevier_pdf(doi):
    h = {"X-ELS-APIKey": os.environ["ELSEVIER_API_KEY"], "Accept": "application/pdf", **UA}
    if os.getenv("ELSEVIER_INSTTOKEN"):
        h["X-ELS-Insttoken"] = os.environ["ELSEVIER_INSTTOKEN"]
    r = requests.get(f"https://api.elsevier.com/content/article/doi/{doi}", headers=h, timeout=60)
    return r.content if r.status_code == 200 and r.content[:4] == b"%PDF" else None


PDF_FETCHERS = {"wiley": _wiley_pdf, "elsevier": _elsevier_pdf}


def _safe(name):
    return re.sub(r"[^\w.-]+", "_", name)[:120]


def download(paper, acc=None, out_dir=None):
    """OA PDF → 출판사 API(키 있을 때) 순으로 시도. 실패 시 열람 링크를 반환."""
    acc = acc or load_access()
    out = Path(out_dir or ROOT / acc.get("download_dir", "downloads"))
    out.mkdir(parents=True, exist_ok=True)
    doi = paper.get("doi", "")
    fname = out / (_safe(doi or paper["id"]) + ".pdf")
    if fname.exists():
        return "exists", str(fname)

    urls = [paper.get("pdf_url")]
    if not paper.get("pdf_url"):
        u = unpaywall(doi)
        if u:
            urls.append(u.get("pdf"))
    for url in filter(None, urls):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                fname.write_bytes(r.content)
                return "oa", str(fname)
        except requests.RequestException:
            pass

    name, cfg = _publisher_for(doi, acc)
    if name in PDF_FETCHERS and _active(cfg) and "fulltext" in cfg.get("provides", []):
        try:
            data = PDF_FETCHERS[name](doi)
        except requests.RequestException:
            data = None
        if data:
            fname.write_bytes(data)
            return name, str(fname)

    link = proxy_url(doi_url(doi), acc) or doi_url(doi) or paper.get("url")
    sub = subscription_for(doi, acc)
    if sub:
        return "manual", f"{link}  ← {sub['howto']}"
    return "manual", link
