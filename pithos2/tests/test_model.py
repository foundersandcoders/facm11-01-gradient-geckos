from __future__ import annotations

from helpers import SCRIPT


def test_the_script_is_read_as_utf8_on_every_platform() -> None:
    texts = [row.text for row in SCRIPT.rows]

    assert not [text for text in texts if "â€" in text]
    assert any("–" in text for text in texts)
