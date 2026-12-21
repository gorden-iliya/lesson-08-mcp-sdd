"""Policy backend: the company policies are the *.md files in one folder."""
from pathlib import Path


def list_policies(policy_dir: Path) -> list[str]:
    return sorted(path.stem for path in policy_dir.glob("*.md"))


def get_policy(policy_dir: Path, name: str) -> dict:
    """Full text of one policy. Matches with or without .md, ignoring case."""
    wanted = name.strip().lower().removesuffix(".md")
    for path in policy_dir.glob("*.md"):
        if path.stem.lower() == wanted:
            return {"name": path.stem, "text": path.read_text(encoding="utf-8")}
    raise LookupError(f"No policy named '{name}'. Call list_policies to see the valid names.")
