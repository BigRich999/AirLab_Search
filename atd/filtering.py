"""키워드 트랙 점수화 및 분류."""
import re

CATS = ["AI×대기환경", "대기환경", "AI×환경(벤치마킹)"]


def compile_tracks(keywords):
    tracks = {}
    for name, tr in keywords["tracks"].items():
        tracks[name] = {
            "label": tr["label"],
            "min": tr["min_score"],
            "terms": [(t["t"], re.compile(rf"(?<!\w)(?:{t['t']})(?!\w)", re.I), t["w"],
                       t.get("anchor", False)) for t in tr["terms"]],
        }
    excl = [re.compile(p, re.I) for p in keywords.get("exclude_title", [])]
    return tracks, excl, keywords.get("title_weight", 3)


def _canon(pattern, m):
    """매칭된 실제 문자열을 소문자로 정리해 동향 집계에 사용."""
    return m.group(0).lower().strip()


def score(paper, tracks, title_w):
    title = paper["title"] or ""
    body = " ".join([paper.get("abstract") or "", " ".join(paper.get("keywords") or [])])
    res = {}
    for name, tr in tracks.items():
        s, hits, anchor = 0.0, set(), False
        for pat, rx, w, anc in tr["terms"]:
            mt = rx.search(title)
            mb = rx.search(body)
            if mt:
                s += w * title_w
                hits.add(_canon(pat, mt))
            if mb:
                s += w
                hits.add(_canon(pat, mb))
            if anc and (mt or mb):
                anchor = True
        res[name] = (round(s, 2), sorted(hits), anchor)
    return res


def classify(papers, keywords, min_total=2.0):
    tracks, excl, title_w = compile_tracks(keywords)
    strict = keywords.get("strict", {})
    kept = []
    for p in papers:
        if not p["title"] or any(x.search(p["title"]) for x in excl):
            continue
        sc = score(p, tracks, title_w)
        a, ai = sc["atmos"][0], sc["ai"][0]
        fo = sc["focus"][0] if "focus" in sc else 0.0
        fo_anchor = sc["focus"][2] if "focus" in sc else False
        # 'low-carbon', 'net-zero' 같은 약한 용어만으로는 연구 초점으로 보지 않음 (기술 용어 anchor 또는 점수 4 이상)
        is_focus = "focus" in tracks and fo >= tracks["focus"]["min"] and (fo_anchor or fo >= 4)
        air = a + fo  # 저감·탄소 용어도 대기 관련성으로 인정
        if p.get("focus_only") and not is_focus:
            continue  # 화학공학·촉매·에너지 학술지: 배가스·탈질·탈황·VOC 처리·CO2 포집 등 연구 초점 논문만
        if p.get("strict"):
            is_a = air >= strict.get("atmos_min", 3) and (
                sc["atmos"][2] or fo_anchor or not strict.get("require_anchor"))
            is_ai = ai >= strict.get("ai_min", 4)
        else:
            is_a, is_ai = air >= tracks["atmos"]["min"], ai >= tracks["ai"]["min"]
        if is_a and is_ai:
            cat = CATS[0]
        elif is_a:
            cat = CATS[1]
        elif is_ai:
            cat = CATS[2]
        else:
            continue
        total = air + ai + (3 if cat == CATS[0] else 0) + 2 * p.get("journal_weight", 0.5)
        if is_focus:
            total += keywords.get("focus_bonus", 6)
        if total < min_total:
            continue
        p.update({
            "category": cat, "focus": is_focus,
            "score_atmos": a, "score_ai": ai, "score_focus": fo, "score": round(total, 2),
            "terms_atmos": sc["atmos"][1], "terms_ai": sc["ai"][1],
            "terms_focus": sc["focus"][1] if "focus" in sc else [],
        })
        kept.append(p)
    # 정렬: 카테고리 우선순위 → 점수
    kept.sort(key=lambda p: (not p["focus"], CATS.index(p["category"]), -p["score"]))
    return kept


def select_by_quota(papers, quota, max_total):
    """분류별 쿼터로 요약 대상 선정. 남는 자리는 점수순으로 재배분. (선정, 초과) 반환."""
    chosen, rest = [], []
    for cat in CATS:
        items = [p for p in papers if p["category"] == cat]
        q = quota.get(cat, 0)
        chosen += items[:q]
        rest += items[q:]
    room = max_total - len(chosen)
    if room > 0:
        rest.sort(key=lambda p: -p["score"])
        chosen += rest[:room]
        rest = rest[room:]
    if len(chosen) > max_total:
        chosen.sort(key=lambda p: -p["score"])
        rest = chosen[max_total:] + rest
        chosen = chosen[:max_total]
    key = lambda p: (not p.get("focus"), CATS.index(p["category"]), -p["score"])
    return sorted(chosen, key=key), sorted(rest, key=key)
