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


def test_title_length_check():
    import pytest
    from pttpost.client import PttError, check_title, title_prefix
    prefix = title_prefix(["", "標題：[iAPP] "])
    assert prefix == b"[iAPP] "
    check_title("BibleDiary 聖經日記：靈修筆記".encode("cp950"), prefix)
    with pytest.raises(PttError):
        check_title("BibleDiary 聖經日記：加密靈修筆記、經文桌布與和合本朗讀".encode("cp950"), prefix)
    assert title_prefix(["標題："]) == b""


def test_delete_confirm_not_in_list_footer():
    from pttpost.client import DELETE_CONFIRM
    footer = "文章列表  (^P)發表 (y)回應 (X)推文 (d)刪除 (→)閱讀 (b)進板 (←)離開 (h)說明"
    assert not any(n in footer for n in DELETE_CONFIRM)
