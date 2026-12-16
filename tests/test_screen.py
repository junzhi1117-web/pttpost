from pttpost.client import _strip_telnet, to_big5
from pttpost.screen import Screen


def test_big5_text_and_cursor():
    s = Screen()
    s.feed(b"\x1b[2J\x1b[3;5H" + "主功能表".encode("cp950"))
    assert s.lines()[2] == "    主功能表"


def test_erase_line_and_split_escape():
    s = Screen()
    s.feed(b"hello world\r\x1b")
    s.feed(b"[Kbye")
    assert s.lines()[0] == "bye"


def test_strip_telnet():
    assert _strip_telnet(b"\xff\xfb\x01ab\xff\xfa\x18\x01\xff\xf0c") == b"abc"


def test_to_big5_fallback():
    raw, lost = to_big5("Bíblia 聖經")
    assert raw.decode("cp950") == "Biblia 聖經"
    assert lost == ["í→i"]


def test_wrap_big5_keeps_characters_whole():
    from pttpost.client import wrap_big5
    raw = ("中" * 50).encode("cp950")
    lines = wrap_big5(raw, 79)
    assert [len(x) for x in lines] == [78, 22]
    assert b"".join(lines).decode("cp950") == "中" * 50
    url = b"see https://example.com/" + b"a" * 100
    assert wrap_big5(url, 78) == [url]
