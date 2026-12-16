"""Talk to PTT over its official WebSocket gateway (the one term.ptt.cc uses)."""

import asyncio
import re
import time
import unicodedata

import websockets

from .screen import Screen

URL = "wss://ws.ptt.cc/bbs"
ORIGIN = "https://term.ptt.cc"

CTRL_P = "\x10"
CTRL_X = "\x18"
CTRL_Y = "\x19"
PAGE_UP = "\x1b[5~"


class PttError(Exception):
    pass


def to_big5(text: str) -> tuple[bytes, list[str]]:
    """Encode for PTT. Characters Big5 lacks fall back to their unaccented form, else '?'."""
    out, lost = bytearray(), []
    for ch in text:
        try:
            out += ch.encode("cp950")
            continue
        except UnicodeEncodeError:
            pass
        plain = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
        try:
            out += plain.encode("cp950")
            lost.append(f"{ch}→{plain}")
        except UnicodeEncodeError:
            out += b"?"
            lost.append(f"{ch}→?")
    return bytes(out), lost


# PTT keeps at most this many Big5 bytes of a title, category prefix included
# (observed 2026-12-16: "[iAPP] " + 37 bytes kept, the rest silently cut).
TITLE_MAX_BYTES = 44
DELETE_CONFIRM = ("Y/N", "確定刪除", "確定要刪除")


# Screens PTT may land on right after login (main menu, board lists, or a board).
LOGGED_IN = ("主功能表", "【分類看板】", "【看板列表】", "【我的最愛】", "文章列表")


def title_prefix(lines: list[str]) -> bytes:
    """The category prefix PTT pre-fills on the 標題： prompt, e.g. b'[iAPP] '."""
    for line in reversed(lines):
        if "標題：" in line:
            pre = line.split("標題：", 1)[1].strip()
            return pre.encode("cp950", "replace") + b" " if pre else b""
    return b""


def check_title(title: bytes, prefix: bytes = b"") -> None:
    total = len(prefix) + len(title)
    if total > TITLE_MAX_BYTES:
        raise PttError(
            f"標題太長：連分類前綴共 {total} bytes，PTT 只留 {TITLE_MAX_BYTES} bytes"
            f"（約 {(TITLE_MAX_BYTES - len(prefix)) // 2} 個中文字），會被截斷。請縮短後再發。")


_AID_CHARS ="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"


def aid_from_url(url: str) -> str:
    """M.1797389168.A.1E7 -> the 8-character article ID PTT uses for `#` jumps."""
    m = re.search(r"M\.(\d+)\.A\.([0-9A-F]{3})", url)
    if not m:
        raise PttError(f"網址裡找不到文章代碼：{url}")
    n = (int(m.group(1)) << 12) | int(m.group(2), 16)
    return "".join(_AID_CHARS[(n >> (6 * i)) & 63] for i in range(7, -1, -1))


def wrap_big5(body: bytes, width: int) -> list[bytes]:
    """Split Big5 lines wider than `width` columns (1 byte = 1 column) without
    cutting a double-byte character. Lines containing a URL are left whole."""
    out = []
    for line in body.split(b"\n"):
        if width <= 0 or len(line) <= width or b"http" in line:
            out.append(line)
            continue
        i, start = 0, 0
        while i < len(line):
            step = 2 if line[i] >= 0x81 and i + 1 < len(line) else 1
            if i + step - start > width:
                out.append(line[start:i])
                start = i
            i += step
        out.append(line[start:])
    return out


def _strip_telnet(data: bytes) -> bytes:
    """Drop telnet IAC negotiation; the gateway forwards it untouched."""
    out, i = bytearray(), 0
    while i < len(data):
        if data[i] != 0xFF:
            out.append(data[i]); i += 1
        elif i + 1 < len(data) and data[i + 1] == 0xFF:
            out.append(0xFF); i += 2
        elif i + 1 < len(data) and data[i + 1] == 0xFA:  # SB ... IAC SE
            end = data.find(b"\xff\xf0", i + 2)
            i = len(data) if end < 0 else end + 2
        elif i + 1 < len(data) and 0xFB <= data[i + 1] <= 0xFE:
            i += 3
        else:
            i += 2
    return bytes(out)


class Ptt:
    def __init__(self, log=None) -> None:
        self.screen = Screen()
        self.ws = None
        self.log = log or (lambda *_: None)
        self._reader = None
        self._changed = asyncio.Event()

    async def connect(self) -> None:
        self.ws = await websockets.connect(URL, origin=ORIGIN, max_size=None, open_timeout=20)
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        async for msg in self.ws:
            if isinstance(msg, str):
                msg = msg.encode("latin-1")
            self.screen.feed(_strip_telnet(msg))
            self._changed.set()

    async def close(self) -> None:
        if self.ws:
            await self.ws.close()
        if self._reader:
            self._reader.cancel()

    async def send(self, data: str | bytes) -> None:
        if isinstance(data, str):
            data = data.encode("cp950")
        await self.ws.send(data)

    async def settle(self, quiet: float = 0.4, limit: float = 8.0) -> str:
        """Wait until the screen stops changing for `quiet` seconds."""
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), quiet)
            except asyncio.TimeoutError:
                break
        return self.screen.text()

    async def wait_for(self, *needles: str, limit: float = 15.0) -> str:
        """Wait until one of `needles` is on screen; return the one found."""
        end = time.monotonic() + limit
        while time.monotonic() < end:
            text = self.screen.text()
            for n in needles:
                if n in text:
                    await self.settle(0.3, 3)
                    return n
            self._changed.clear()
            try:
                await asyncio.wait_for(self._changed.wait(), 0.5)
            except asyncio.TimeoutError:
                pass
        raise PttError(f"等不到畫面：{needles}\n--- 目前畫面 ---\n{self.screen.text()}")

    # ---- flows -------------------------------------------------------------

    async def login(self, user: str, password: str | None, kick_others: bool = False) -> None:
        await self.wait_for("請輸入代號", limit=30)
        await self.send(user.encode("ascii") + b"\r")
        for _ in range(15):
            hit = await self.wait_for(
                "請輸入您的密碼", "密碼不對", "請按任意鍵繼續", "重複登入",
                "錯誤嘗試", "尚未完成", "系統過載", "請勿頻繁登入", "登入太頻繁", "瀏覽 第", *LOGGED_IN, limit=30,
            )
            self.log("登入畫面：", hit)
            if hit == "瀏覽 第":  # a notice/article shown after login; leave the reader
                await self.send(b"q")
                await asyncio.sleep(0.6)
                continue
            if hit == "請輸入您的密碼":
                if password is None:
                    raise PttError("這個帳號需要密碼")
                await self.send(password.encode("ascii") + b"\r")
            elif hit in ("密碼不對", "系統過載", "請勿頻繁登入", "登入太頻繁"):
                raise PttError(f"登入失敗：{hit}")
            elif hit == "重複登入":
                await self.send(b"y\r" if kick_others else b"n\r")
            elif hit == "錯誤嘗試":
                await self.send(b"n\r")
            elif hit == "尚未完成":
                await self.send(b"q\r")
            elif hit == "請按任意鍵繼續":
                await self.send(b"\r")
            elif hit in LOGGED_IN:
                return
            await asyncio.sleep(0.3)
        raise PttError("登入流程沒有走到主功能表")

    async def enter_board(self, board: str) -> None:
        await self.send(b"s")
        await self.wait_for("看板名稱")
        await self.send(board.encode("ascii") + b"\r")
        for _ in range(5):
            hit = await self.wait_for(f"《{board}》", "請按任意鍵繼續", "找不到", limit=15)
            if hit == "找不到":
                raise PttError(f"找不到看板 {board}")
            if hit == "請按任意鍵繼續":
                await self.send(b"\r")
                await asyncio.sleep(0.5)
                continue
            if "文章列表" in self.screen.text() or "編號" in self.screen.text():
                return
            await asyncio.sleep(0.5)
        raise PttError(f"進不了 {board} 板的文章列表")

    async def post(self, category: str, title: str, body: str, dry_run: bool,
                   clear_lines: int = 80, wrap: int = 78) -> str:
        await self.send(CTRL_P)
        hit = await self.wait_for("種類", "標題", "無法發文", "沒有發文權限", "未通過", limit=15)
        if hit not in ("種類", "標題"):
            raise PttError(f"這個帳號在本板不能發文：{hit}\n{self.screen.text()}")
        if hit == "種類":
            await self.send(f"{category}\r")
            await self.wait_for("標題")
        title_bytes, lost = to_big5(title)
        prefix = title_prefix(self.screen.lines())
        check_title(title_bytes, prefix)
        await self.send(title_bytes + b"\r")
        await self.wait_for("編輯文章", limit=15)
        # The editor opens at line 1 with the board's template; ^Y deletes a line.
        # (^S is search in PTT's editor, so never use it to "go to top".)
        for _ in range(clear_lines):
            await self.send(CTRL_Y)
        await self.settle(0.5)
        body_bytes, lost2 = to_big5(body.rstrip("\n"))
        for line in wrap_big5(body_bytes, wrap):
            await self.send(line + b"\r")
            await asyncio.sleep(0.03)
        await self.settle(0.6)
        for _ in range(15):
            await self.send(PAGE_UP)
        preview = await self.settle(0.6)
        await self.send(CTRL_X)
        await self.wait_for("檔案處理", limit=10)
        if dry_run:
            await self.send(b"a\r")
            try:
                await self.wait_for("請按任意鍵繼續", limit=5)
                await self.send(b"\r")
            except PttError:
                pass
            await self.settle(0.8)
            full_title = (prefix + title_bytes).decode("cp950", "replace")
            return f"標題：{full_title}\n\n" + preview + ("\n\n無法以 Big5 表示、已替換：" + "、".join(lost + lost2) if lost + lost2 else "")
        await self.send(b"s\r")
        for _ in range(6):
            hit = await self.wait_for("簽名檔", "請按任意鍵繼續", "文章列表", "《", limit=15)
            if hit == "簽名檔":
                await self.send(b"0\r")
            elif hit == "請按任意鍵繼續":
                await self.send(b"\r")
            else:
                return "已送出"
            await asyncio.sleep(0.5)
        return "已送出（未確認回到文章列表）"

    async def delete(self, url_or_aid: str, expect: str) -> str:
        """Delete one of your own posts. `expect` must appear on the selected line."""
        aid = url_or_aid if url_or_aid.startswith("#") else "#" + aid_from_url(url_or_aid)
        await self.send(b"#")
        await self.wait_for("AID", "文章代碼", limit=10)
        await self.send(aid[1:].encode("ascii") + b"\r")
        await self.settle(0.8)
        cursor = [l for l in self.screen.lines() if l.lstrip().startswith(("●", ">"))]
        if not cursor or expect not in cursor[0]:
            raise PttError(f"游標所在的文章不是要刪的那篇，停手不刪。\n{self.screen.text()}")
        await self.send(b"d")
        # Wait for the real confirm prompt; the list footer always shows "(d)刪除".
        await self.wait_for(*DELETE_CONFIRM, limit=10)
        await self.send(b"y\r")
        await self.settle(1.0)
        if "請按任意鍵繼續" in self.screen.text():
            await self.send(b"\r")
            await self.settle(0.6)
        return f"已刪除 {aid}"

    async def logout(self) -> None:
        for _ in range(8):
            await self.send("\x1b[D")  # left arrow backs out a level
            await asyncio.sleep(0.4)
            if "主功能表" in self.screen.text() or "【分類看板】" in self.screen.text():
                break
        await self.send(b"g\r")
        try:
            await self.wait_for("離開", "確定", limit=5)
            await self.send(b"y\r")
            await self.settle(0.8)
        except PttError:
            pass
