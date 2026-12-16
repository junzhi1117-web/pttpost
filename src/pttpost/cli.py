"""pttpost: post an article to a PTT board from the command line."""

import argparse
import asyncio
import getpass
import json
import os
import sys

from . import web
from .client import Ptt, PttError


def _password(args) -> str:
    pw = os.environ.get("PTT_PASSWORD")
    return pw if pw else getpass.getpass(f"{args.user} 的 PTT 密碼：")


async def _probe(args) -> None:
    ptt = Ptt(log=print if args.verbose else None)
    await ptt.connect()
    try:
        await ptt.wait_for("請輸入代號", limit=30)
        print(ptt.screen.text())
        print("\n連線正常（PTT 已停用 guest 登入，看到上面的登入畫面就代表連線與 Big5 解碼都沒問題）")
    finally:
        await ptt.close()


async def _post(args) -> None:
    if not args.user:
        args.user = input("PTT 帳號：").strip()
    if not (args.user.isascii() and args.user.isalnum()):
        raise PttError(f"帳號「{args.user}」不是 PTT 帳號格式（只能是英文字母與數字）")
    with open(args.file, encoding="utf-8") as f:
        body = f.read()
    password = _password(args)
    ptt = Ptt(log=print if args.verbose else None)
    await ptt.connect()
    try:
        await ptt.login(args.user, password, kick_others=args.kick_others)
        await ptt.enter_board(args.board)
        result = await ptt.post(args.category, args.title, body, dry_run=args.dry_run)
        if args.dry_run:
            print("=== 試發：編輯器畫面（沒有送出，已放棄這篇）===")
        print(result)
        await ptt.logout()
    finally:
        await ptt.close()


def _print_items(items: list[dict], as_json: bool) -> None:
    if as_json:
        print(json.dumps(items, ensure_ascii=False, indent=1))
        return
    for x in items:
        pin = "📌" if x.get("pinned") else "  "
        print(f"{pin}{x['push']:>3} {x['date']:>5} {x['author']:<13} {x['title']}  {x['url'] or ''}")


def _web(args) -> None:
    if args.cmd == "list":
        _print_items(web.list_board(args.board, args.pages, args.pinned), args.json)
    elif args.cmd == "search":
        _print_items(web.search_board(args.board, args.query, args.pages), args.json)
    elif args.cmd == "read":
        a = web.read_article(args.url)
        if args.json:
            print(json.dumps(a, ensure_ascii=False, indent=1))
            return
        c = a["push_count"]
        print(f"{a['title']}\n作者 {a['author']}　{a['time']}　推 {c['推']} → {c['→']} 噓 {c['噓']}\n\n{a['body']}\n")
        for p in a["pushes"]:
            print(f"{p['tag']} {p['user']}: {p['content']}  {p['time']}")


def main() -> None:
    p = argparse.ArgumentParser(prog="pttpost", description="從終端機讀 PTT、在看板發文")
    sub = p.add_subparsers(dest="cmd", required=True)

    li = sub.add_parser("list", help="列出看板最新文章（網頁版，免登入）")
    li.add_argument("board")
    li.add_argument("--pages", type=int, default=1, help="往前讀幾頁（每頁約 20 篇）")
    li.add_argument("--pinned", action="store_true", help="包含置底文")
    li.add_argument("--json", action="store_true")

    se = sub.add_parser("search", help="看板內搜尋（支援 author:ID、thread:標題、recommend:N）")
    se.add_argument("board")
    se.add_argument("query")
    se.add_argument("--pages", type=int, default=1)
    se.add_argument("--json", action="store_true")

    rd = sub.add_parser("read", help="讀一篇文章與推文")
    rd.add_argument("url", help="文章網址，例如 https://www.ptt.cc/bbs/iOS/M.xxx.html")
    rd.add_argument("--json", action="store_true")

    pr = sub.add_parser("probe", help="連上 PTT 印出登入畫面（不需帳號，測試連線用）")
    pr.add_argument("-v", "--verbose", action="store_true")

    po = sub.add_parser("post", help="發一篇文章")
    po.add_argument("--user", default=os.environ.get("PTT_ID"),
                    help="PTT 帳號（或設 PTT_ID；都沒給就執行時詢問）；密碼從 PTT_PASSWORD 讀或執行時輸入")
    po.add_argument("--board", required=True, help="看板英文名稱，例如 iOS")
    po.add_argument("--category", default="", help="發文時的分類編號，例如 iOS 板的 iAPP 是 6；沒有分類就留空")
    po.add_argument("--title", required=True, help="標題（不含分類前綴）")
    po.add_argument("--file", required=True, help="內文檔案（UTF-8）")
    po.add_argument("--dry-run", action="store_true", help="打完內文後放棄，不送出；印出編輯器畫面給你檢查")
    po.add_argument("--kick-others", action="store_true", help="遇到重複登入時踢掉其他連線（預設不踢）")
    po.add_argument("-v", "--verbose", action="store_true")

    args = p.parse_args()
    if args.cmd in ("list", "search", "read"):
        _web(args)
        return
    try:
        asyncio.run(_probe(args) if args.cmd == "probe" else _post(args))
    except PttError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
