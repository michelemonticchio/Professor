"""Test sul troncamento della cronologia della chat di materia."""
from professore.models import ChatMessage
from professore.teaching.chat import _trim_history


def msgs(n):
    return [ChatMessage(role="user" if i % 2 == 0 else "assistant", content=f"m{i}") for i in range(n)]


def test_nessun_troncamento_sotto_il_limite():
    out = _trim_history(msgs(4), max_messages=20)
    assert [m["content"] for m in out] == ["m0", "m1", "m2", "m3"]


def test_tronca_alle_ultime_n():
    out = _trim_history(msgs(25), max_messages=20)
    assert len(out) == 20
    assert out[0]["content"] == "m5"
    assert out[-1]["content"] == "m24"


def test_converte_nel_formato_api():
    out = _trim_history(msgs(2), max_messages=20)
    assert out == [{"role": "user", "content": "m0"}, {"role": "assistant", "content": "m1"}]
