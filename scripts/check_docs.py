#!/usr/bin/env python3
"""Validate documentation links, anchors, fences, and removed-doc references."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_FENCES = {"json", "mermaid"}


def slug(text: str) -> str:
    cleaned = re.sub(r"[^\w\s\-]", "", text.strip().lower(), flags=re.UNICODE)
    return cleaned.replace(" ", "-")


def main() -> int:
    files = sorted(ROOT.glob("docs/**/*.md")) + [ROOT / "README.md"]
    texts = {path: path.read_text(encoding="utf-8") for path in files}
    anchors: dict[Path, set[str]] = {
        path.resolve(): {
            slug(match.group(1))
            for line in text.splitlines()
            if (match := re.match(r"^#{1,6}\s+(.*)$", line))
        }
        for path, text in texts.items()
    }
    errors: list[str] = []
    fences: dict[str, int] = {}

    for path, text in texts.items():
        in_fence = False
        language = ""
        start = 0
        for lineno, line in enumerate(text.splitlines(), 1):
            if line.startswith("```"):
                if not in_fence:
                    in_fence = True
                    language = line[3:].strip() or "plain"
                    start = lineno
                else:
                    in_fence = False
                    fences[language] = fences.get(language, 0) + 1
                    if language not in ALLOWED_FENCES:
                        errors.append(
                            f"FENCE {path.relative_to(ROOT)}:{start} language={language}"
                        )
        if in_fence:
            errors.append(f"UNBALANCED {path.relative_to(ROOT)}:{start}")
        if "backend.md" in text or "transparency.md" in text:
            errors.append(f"REMOVED_DOC_REF {path.relative_to(ROOT)}")

        for match in re.finditer(r"\]\(([^)]+)\)", text):
            target = match.group(1).split()[0]
            if target.startswith(("http", "mailto:")):
                continue
            file_part, _, fragment = target.partition("#")
            if file_part:
                resolved = (path.parent / file_part).resolve()
            else:
                resolved = path.resolve()
            if not resolved.exists():
                errors.append(f"LINK {path.relative_to(ROOT)} -> {target}")
            elif (
                fragment
                and resolved.suffix == ".md"
                and fragment not in anchors.get(resolved, set())
            ):
                errors.append(f"ANCHOR {path.relative_to(ROOT)} -> {target}")

    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"OK: {len(files)} file, fences={fences}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
