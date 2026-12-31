"""Materialize an explicit public package set, excluding host state."""
import argparse
import re
import shutil
from pathlib import Path

EXTRA = {"agent-browser", "ark-cua", "reverse-engineer-anything",
         "ui-ux-pro-max", "volc-search"}
IGNORE = shutil.ignore_patterns(".git", ".env", ".env.*", "*.pem", "*.key", ".ssh",
                                ".npmrc", ".netrc", ".DS_Store", ".venv", "node_modules",
                                "__pycache__", "*.pyc", "*.pyo", ".pytest_cache", ".mypy_cache")


def restrict_cua_entry(path):
    """Set the trigger on the staged copy and guard direct skill selection."""
    front, body = path.read_text(encoding="utf-8").split("\n---\n", 1)
    description = (
        "Operates a Volcengine AgentPlan cloud desktop (CUA, 云电脑, 云桌面) only when "
        "the user explicitly requests it for the current task. Handles desktop access, "
        "apps, files, commands, allocation, login sync, credentials and MCP. "
        "Use local tools by default, including when a local operation fails."
    )
    rule = (
        "Before any CLI call, check that the user explicitly requested CUA or a cloud "
        "desktop for this step. Otherwise stay local and skip even availability checks. "
        "A previous session, saved login or local error does not authorize cloud access."
    )
    front, count = re.subn(
        r"^description: [^\s>|].*$", "description: " + description, front, flags=re.MULTILINE
    )
    if (
        count != 1
        or "name: ark-cua" not in front.splitlines()
        or not body.lstrip().startswith("# ")
    ):
        raise ValueError("Review the updated ark-cua entry before staging")
    if rule not in body:
        heading, _, rest = body.lstrip().partition("\n")
        body = f"\n{heading}\n\n{rule}\n{rest}"
    path.write_text(front + "\n---\n" + body, encoding="utf-8")


def stage(source, destination):
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    standard = readme.split("## 不在 ", 1)[0]
    names = set(re.findall(r"^(?:- \[?|\| )`([a-z0-9-]+)`", standard, re.M))
    names.remove("cowork-improve")  # Control plane only, never an evaluation tool.
    if len(names) != 62 or names & EXTRA:
        raise ValueError("Review the public skill list after a standard inventory change")
    names.update(EXTRA)
    for name in names:
        if not (source / name / "SKILL.md").is_file():
            raise FileNotFoundError(name)
    destination.mkdir()
    for name in sorted(names):
        target = destination / name
        shutil.copytree((source / name).resolve(strict=True), target, ignore=IGNORE, symlinks=True)
        if any(path.is_symlink() for path in target.rglob("*")):
            raise ValueError(f"Unexpected link inside {name}")

    # Publish only the reviewed upstream template, never a local environment file.
    template = Path(__file__).resolve().parents[1] / "openclaw-skills/ppt-master/.env.example"
    shutil.copyfile(template, destination / "ppt-master/.env.example")

    restrict_cua_entry(destination / "ark-cua/SKILL.md")

    # Upstream OfficeCLI only declares the executable in prose.
    header = destination / "officecli/SKILL.md"
    text = header.read_text(encoding="utf-8")
    front, body = text.split("\n---\n", 1)
    if not re.search(r"^metadata:", front, re.M):
        front += '\nmetadata: {"openclaw":{"requires":{"bins":["officecli"]}}}'
        header.write_text(front + "\n---\n" + body, encoding="utf-8")
    print(f"Staged {len(names)} public skills")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--source", type=Path, default=Path.home() / ".agents/skills")
    args = parser.parse_args()
    stage(args.source, args.destination)
