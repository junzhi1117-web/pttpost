"""A tiny VT100 screen for PTT.

PTT speaks Big5 over a telnet-like stream. In a Big5 terminal every byte takes one
column, so the screen is kept as a grid of raw bytes and each row is decoded only
when read. Only the escape sequences PTT actually sends are handled.
"""

import re

ROWS, COLS = 24, 80
_CSI = re.compile(rb"\x1b\[([0-9;?]*)([A-Za-z@])")


def decode(raw: bytes) -> str:
    return raw.decode("cp950", errors="replace")


class Screen:
    def __init__(self) -> None:
        self.grid = [bytearray(b" " * COLS) for _ in range(ROWS)]
        self.row = 0
        self.col = 0
        self._pending = b""

    def _put(self, byte: int) -> None:
        if self.col >= COLS:
            self.col = 0
            self._newline()
        self.grid[self.row][self.col] = byte
        self.col += 1

    def _newline(self) -> None:
        if self.row == ROWS - 1:
            self.grid.pop(0)
            self.grid.append(bytearray(b" " * COLS))
        else:
            self.row += 1

    def _erase_line(self, mode: int) -> None:
        line = self.grid[self.row]
        if mode == 0:
            line[self.col:] = b" " * (COLS - self.col)
        elif mode == 1:
            line[: self.col + 1] = b" " * (self.col + 1)
        else:
            line[:] = b" " * COLS

    def _erase_display(self, mode: int) -> None:
        if mode == 2:
            self.grid = [bytearray(b" " * COLS) for _ in range(ROWS)]
            return
        self._erase_line(mode)
        rows = range(self.row + 1, ROWS) if mode == 0 else range(0, self.row)
        for r in rows:
            self.grid[r] = bytearray(b" " * COLS)

    def feed(self, data: bytes) -> None:
        data = self._pending + data
        self._pending = b""
        i = 0
        while i < len(data):
            b = data[i]
            if b == 0x1B:
                m = _CSI.match(data, i)
                if not m:
                    tail = data[i:]
                    if len(tail) < 16 and not re.search(rb"[A-Za-z@]", tail[1:]):
                        self._pending = tail  # sequence split across packets
                        return
                    i += 1
                    continue
                self._csi(m.group(1).decode(), m.group(2).decode())
                i = m.end()
                continue
            if b == 0x0D:
                self.col = 0
            elif b == 0x0A:
                self._newline()
            elif b == 0x08:
                self.col = max(0, self.col - 1)
            elif b >= 0x20:
                self._put(b)
            i += 1

    def _csi(self, params: str, cmd: str) -> None:
        nums = [int(p) if p.isdigit() else 0 for p in params.lstrip("?").split(";")] if params else []
        n = nums[0] if nums and nums[0] else 1
        if cmd in "Hf":
            r = (nums[0] if len(nums) > 0 and nums[0] else 1) - 1
            c = (nums[1] if len(nums) > 1 and nums[1] else 1) - 1
            self.row, self.col = min(max(r, 0), ROWS - 1), min(max(c, 0), COLS - 1)
        elif cmd == "K":
            self._erase_line(nums[0] if nums else 0)
        elif cmd == "J":
            self._erase_display(nums[0] if nums else 0)
        elif cmd == "A":
            self.row = max(0, self.row - n)
        elif cmd == "B":
            self.row = min(ROWS - 1, self.row + n)
        elif cmd == "C":
            self.col = min(COLS - 1, self.col + n)
        elif cmd == "D":
            self.col = max(0, self.col - n)
        # m (colors), h/l (modes), r (scroll region) and the rest are ignored.

    def lines(self) -> list[str]:
        return [decode(bytes(row)).rstrip() for row in self.grid]

    def text(self) -> str:
        return "\n".join(self.lines())
