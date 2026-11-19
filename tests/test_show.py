from pathlib import Path

import pytest

from pithos.show import load_show


SHOWS = Path(__file__).parents[1] / "shows"


def test_demo_show_loads() -> None:
    show = load_show(SHOWS / "demo")

    assert show.title == "Before the Start: In the FaustWorks Foyer"
    assert [beat.id for beat in show.beats] == [
        "welcome", "announcement", "labelling_task", "refusal_question", "collection"
    ]
    assert show.beats[0].deadline == 480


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


def test_show_rejects_unknown_speaker(tmp_path: Path) -> None:
    (tmp_path / "world.md").write_text("World", encoding="utf-8")
    (tmp_path / "show.yaml").write_text(
        """\
title: Broken
actors: [host]
beats:
  - id: first
    deadline: 5
    goal: First
    default_cues:
      - {speak: Hello, by: stranger}
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="by must be one of show.actors"):
        load_show(tmp_path)


def test_show_rejects_cue_after_beat_end(tmp_path: Path) -> None:
    (tmp_path / "world.md").write_text("World", encoding="utf-8")
    (tmp_path / "show.yaml").write_text(
        """title: Broken
beats:
  - id: first
    deadline: 5
    goal: First
  - id: second
    deadline: 10
    goal: Second
    default_cues:
      - {speak: Too late, at: 5}
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="less than the beat length"):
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
