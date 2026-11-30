from helpers import clamp, slug


def test_slug():
    assert slug("A B") == "a-b"


def test_clamp():
    assert clamp(5, 0, 3) == 3
    assert clamp(-1, 0, 3) == 0
