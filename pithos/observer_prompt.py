"""Build one observer's system prompt from the template and the codebook.

Run it from the project folder, giving the dynamic's letter:

    python3.13 -m pithos.observer_prompt A

It prints observer A's full prompt. To save it to a file instead:

    python3.13 -m pithos.observer_prompt A > observer_A.md
"""

import sys  # gives access to the words typed after the command (sys.argv)
from pathlib import Path  # handles file paths

import yaml  # reads YAML files

# __file__ is this script's own path; parents[1] is the folder two levels up,
# the project folder. This way the script works from any folder, and in tests.
SHOW_FOLDER = Path(__file__).parents[1] / "shows" / "insert_human_here"
CODEBOOK_PATH = SHOW_FOLDER / "codebook.yaml"  # "/" joins two parts of a path
TEMPLATE_PATH = SHOW_FOLDER / "observer_prompt.md"


def load_codebook(path: Path) -> dict:
    """Read the codebook file and turn its YAML into Python dicts and lists."""
    text = path.read_text(encoding="utf-8")
    return yaml.safe_load(text)


def find_dynamic(codebook: dict, dynamic_id: str) -> dict:
    """Return the one dynamic whose id matches, e.g. "A"."""
    for dynamic in codebook["dynamics"]:
        if dynamic["id"] == dynamic_id:
            return dynamic  # found it: stop looking and hand it back
    # Only reached if the loop finished without finding a match.
    known = ", ".join(d["id"] for d in codebook["dynamics"])
    raise ValueError(f"no dynamic {dynamic_id!r} in the codebook (known: {known})")


def bullet_list(items: list[str]) -> list[str]:
    """Turn ["x", "y"] into ["- x", "- y"]: one Markdown bullet per item."""
    return [f"- {item}" for item in items]


def format_dynamic_section(dynamic: dict) -> str:
    """Write one dynamic's part of the codebook as Markdown for the prompt."""
    lines = []  # an empty list; we add lines to it and join them at the end

    lines.append(f"### Dynamic {dynamic['id']}: {dynamic['name']}")
    lines.append("")  # an empty string becomes a blank line
    lines.append(dynamic["definition"])

    for indicator in dynamic["indicators"]:
        lines.append("")
        lines.append(f"#### {indicator['code']}")
        lines.append("")
        lines.append(f"**Counts when:** {indicator['indicator']}")
        lines.append("")
        lines.append("**Does not count when:**")
        lines.extend(bullet_list(indicator["counter_indicators"]))  # extend adds several items
        lines.append("")
        lines.append("**Example quotes:**")
        lines.extend(bullet_list(indicator["example_quotes"]))
        lines.append("")
        lines.append("**Near misses:**")
        lines.extend(bullet_list(indicator["near_misses"]))

    return "\n".join(lines)  # "\n" is a line break: glue the list into one text


def fill_template(template: str, dynamic: dict) -> str:
    """Put the dynamic's details into the template's {{...}} gaps."""
    # .replace() rather than an f-string: the template is read from a file, and
    # its JSON example is full of { } braces that an f-string would trip over.
    prompt = template
    prompt = prompt.replace("{{observer}}", dynamic["observer"])
    prompt = prompt.replace("{{dynamic_name}}", dynamic["name"].lower())
    prompt = prompt.replace("{{dynamic_section}}", format_dynamic_section(dynamic))

    if "{{" in prompt:  # a gap nobody filled, e.g. a new one added to the template
        raise ValueError("the template still has an unfilled {{...}} gap")
    return prompt


def build_prompt(dynamic_id: str) -> str:
    """Do the whole job: load both files and return the finished prompt."""
    codebook = load_codebook(CODEBOOK_PATH)
    dynamic = find_dynamic(codebook, dynamic_id)
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    return fill_template(template, dynamic)


# This block runs only when the file is started as a command,
# not when another file imports build_prompt from it.
if __name__ == "__main__":
    if len(sys.argv) != 2:  # sys.argv[0] is the script itself, [1] the letter
        sys.exit("usage: python3.13 -m pithos.observer_prompt A")
    print(build_prompt(sys.argv[1].upper()))
