"""Searchable dictionary (ST-06). Pure functions over in-memory content: no DB access, no AI calls.
Entry text is reused from content.LESSONS / content.THEORY (single source of truth, same as the theory step)."""
import re
import unicodedata

from content import LESSONS, THEORY, DICTIONARY_META

RECENT_LIMIT = 10
PAGE_SIZE = 20
MAX_QUERY = 100

def _norm(text):
    """Case/width/whitespace/punctuation-insensitive form for matching (keeps Hangul and ASCII alphanumerics)."""
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    return re.sub(r"[^0-9a-z가-힣]+", "", text)

def build_entries(lessons=None, theory=None, meta=None):
    lessons, theory, meta = lessons or LESSONS, theory or THEORY, meta or DICTIONARY_META
    entries = []
    for order, l in enumerate(lessons):
        m = meta.get(l["id"], {})
        entries.append(dict(id=l["id"], title=l["title"], en=m.get("en", ""), abbr=list(m.get("abbr", [])),
                            aliases=list(m.get("aliases", [])), category=l["category"],
                            added=m.get("added", "1970-01-01"), order=order,
                            summary=theory[l["id"]].get('presentation', {}).get('definition', theory[l["id"]]["summary"])))
    return entries

ENTRIES = build_entries()

def _terms(e):
    return [e["title"], e["en"], *e["abbr"], *e["aliases"], e["category"]]

def _score(e, q):
    """0 = no match; higher is better: exact term > prefix > substring."""
    best = 0
    for t in _terms(e):
        n = _norm(t)
        if not n:
            continue
        if n == q: best = max(best, 3)
        elif n.startswith(q): best = max(best, 2)
        elif q in n: best = max(best, 1)
    return best

def categories(entries=None):
    entries = ENTRIES if entries is None else entries
    names = sorted({e["category"] for e in entries})
    return [{"name": n, "count": sum(e["category"] == n for e in entries)} for n in names]

def _public(e):
    return {k: e[k] for k in ("id", "title", "en", "abbr", "category", "added", "summary")}

def search(category=None, q="", page=1, entries=None, page_size=PAGE_SIZE, recent_limit=RECENT_LIMIT):
    """Default (no category, no query): the `recent_limit` most recent entries, no paging.
    Otherwise: filtered/ranked results paginated by `page_size`. Lists carry only the summary (detail is lazy)."""
    entries = ENTRIES if entries is None else entries
    if not isinstance(q, str) or len(q) > MAX_QUERY:
        raise ValueError("검색어는 %d자 이하여야 합니다." % MAX_QUERY)
    if type(page) is not int or page < 1:
        raise ValueError("페이지는 1 이상의 정수여야 합니다.")
    cats = {e["category"] for e in entries}
    if category and category not in cats:
        raise ValueError("알 수 없는 분야입니다.")
    nq = _norm(q)
    if q.strip() and not nq:
        raise ValueError("검색어에 글자나 숫자를 포함해 주세요.")
    recency = lambda e: (e["added"], e["order"])
    pool = [e for e in entries if not category or e["category"] == category]
    if nq:
        pool.sort(key=recency, reverse=True)            # newest first among equal scores
        scores = {e["id"]: _score(e, nq) for e in pool}
        pool = sorted((e for e in pool if scores[e["id"]]), key=lambda e: -scores[e["id"]])  # stable
        mode = "search"
    elif category:
        pool.sort(key=recency, reverse=True)
        mode = "category"
    else:
        pool.sort(key=recency, reverse=True)
        pool = pool[:recent_limit]
        mode = "recent"
    total = len(pool)
    if mode == "recent":
        pages, page, items = 1, 1, pool
    else:
        pages = max(1, -(-total // page_size))
        page = min(page, pages)
        items = pool[(page - 1) * page_size: page * page_size]
    return {"mode": mode, "category": category or None, "q": q.strip(), "page": page, "pages": pages,
            "page_size": page_size, "total": total, "categories": categories(entries),
            "items": [_public(e) for e in items]}

def detail(entry_id, entries=None, theory=None, lessons=None):
    entries = ENTRIES if entries is None else entries
    theory = THEORY if theory is None else theory
    e = next((x for x in entries if x["id"] == entry_id), None)
    if not e:
        raise ValueError("알 수 없는 사전 항목입니다.")
    lesson = next((l for l in (lessons or LESSONS) if l["id"] == entry_id), None)
    return {**_public(e), "aliases": e["aliases"], "note": lesson["note"] if lesson else "", **theory[entry_id]}
