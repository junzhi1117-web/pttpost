"""Read PTT through its public web front end (www.ptt.cc). No login needed."""

import html
import re
import time
import urllib.parse
import urllib.request

BASE = "https://www.ptt.cc"
UA = "pttpost (+https://github.com/junzhi1117-web/pttpost)"


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"Cookie": "over18=1", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", errors="replace")


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def _parse_list(page: str) -> tuple[list[dict], str | None]:
    # Pinned posts sit after r-list-sep; keep them but mark them.
    sep = page.find('class="r-list-sep"')
    items = []
    for m in re.finditer(r'<div class="r-ent">(.*?)<div class="mark">(.*?)</div>', page, re.S):
        block = m.group(1)
        a = re.search(r'<a href="([^"]+)">(.*?)</a>', block, re.S)
        items.append({
            "title": _text(a.group(2)) if a else _text(re.search(r'<div class="title">(.*?)</div>', block, re.S).group(1)),
            "url": BASE + a.group(1) if a else None,
            "push": _text((re.search(r'<div class="nrec">(.*?)</div>', block, re.S) or [None, ""])[1]),
            "date": _text((re.search(r'<div class="date">(.*?)</div>', block, re.S) or [None, ""])[1]),
            "author": _text((re.search(r'<div class="author">(.*?)</div>', block, re.S) or [None, ""])[1]),
            "pinned": sep >= 0 and m.start() > sep,
        })
    prev = re.search(r'<a class="btn wide" href="([^"]+)">&lsaquo; 上頁</a>', page)
    return items, (BASE + prev.group(1)) if prev else None


def list_board(board: str, pages: int = 1, pinned: bool = False) -> list[dict]:
    url, out = f"{BASE}/bbs/{board}/index.html", []
    for i in range(pages):
        items, url = _parse_list(_get(url))
        out = [x for x in items if pinned or not x["pinned"]] + out
        if not url:
            break
        if i + 1 < pages:
            time.sleep(0.5)
    return out


def search_board(board: str, query: str, pages: int = 1) -> list[dict]:
    """PTT web search: plain words, plus `author:ID`, `thread:標題`, `recommend:N`."""
    out = []
    for p in range(1, pages + 1):
        url = f"{BASE}/bbs/{board}/search?" + urllib.parse.urlencode({"q": query, "page": p})
        try:
            items, _ = _parse_list(_get(url))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                break
            raise
        if not items:
            break
        out += [x for x in items if not x["pinned"]]
        time.sleep(0.5)
    return out


def read_article(url: str) -> dict:
    page = _get(url)
    main = re.search(r'<div id="main-content" class="bbs-screen bbs-content">(.*?)<div id="article-polling"', page, re.S)
    if not main:
        raise ValueError(f"讀不到文章：{url}")
    raw = main.group(1)
    meta = dict(re.findall(r'<span class="article-meta-tag">(.*?)</span><span class="article-meta-value">(.*?)</span>', raw))
    pushes = [
        {"tag": _text(t), "user": _text(u), "content": _text(c).lstrip(": ").strip(), "time": _text(ts)}
        for t, u, c, ts in re.findall(
            r'<div class="push"><span class="[^"]*push-tag">(.*?)</span><span class="[^"]*push-userid">(.*?)</span>'
            r'<span class="[^"]*push-content">(.*?)</span><span class="push-ipdatetime">(.*?)</span>', raw, re.S)
    ]
    body = re.sub(r'<div class="article-metaline(?:-right)?">.*?</div>', "", raw, flags=re.S)
    body = re.sub(r'<div class="push">.*', "", body, flags=re.S)
    body = _text(body.split('<span class="f2">※ 發信站')[0])
    return {
        "url": url,
        "author": html.unescape(meta.get("作者", "")),
        "board": html.unescape(meta.get("看板", "")),
        "title": html.unescape(meta.get("標題", "")),
        "time": html.unescape(meta.get("時間", "")),
        "body": body.rstrip("- \n"),
        "pushes": pushes,
        "push_count": {k: sum(p["tag"] == k for p in pushes) for k in ("推", "→", "噓")},
    }
