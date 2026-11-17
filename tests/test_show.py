from pathlib import Path

import pytest

from pithos.show import load_show


SHOWS = Path(__file__).parents[1] / "shows"


def test_demo_show_loads() -> None:
    show = load_show(SHOWS / "demo")

    assert show.title == "The House Remembers"
    assert [beat.id for beat in show.beats] == ["arrival", "the_letter", "departure"]
    assert show.beats[0].deadline == 10


def test_show_rejects_non_increasing_deadlines(tmp_path: Path) -> None:
    (tmp_path / "world.md").write_text("World", encoding="utf-8")
    (tmp_path / "show.yaml").write_text(
        """\
title: Broken
beats:
  - {id: first, deadline: 5, goal: First}
  - {id: second, deadline: 5, goal: Second}
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="strictly increasing"):
        load_show(tmp_path)


def test_show_rejects_missing_sound(tmp_path: Path) -> None:
    (tmp_path / "world.md").write_text("World", encoding="utf-8")
    (tmp_path / "show.yaml").write_text(
        """\
title: Broken
beats:
  - id: first
    deadline: 5
    goal: First
    default_cues:
      - sound: missing.wav
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="sound file does not exist"):
        load_show(tmp_path)
