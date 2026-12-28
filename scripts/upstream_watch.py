"""Report newer stable Brave releases; never mutate source or open/approve PRs."""
from pathlib import Path
import json
import os
import re
import subprocess

REPOSITORY = "Horizon-Computers/Sunshine"
UPSTREAM = "brave/brave-browser"
VERSION_PATTERN = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}")


def version(value):
    if not isinstance(value, str) or not VERSION_PATTERN.fullmatch(value):
        raise ValueError("Invalid stable version format")
    return tuple(map(int, value.split(".")))


def pinned_version(path):
    matches = [
        line.partition("=")[2]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("BRAVE_VERSION=")
    ]
    if len(matches) != 1:
        raise ValueError("Expected exactly one BRAVE_VERSION")
    version(matches[0])
    return matches[0]


def gh_api(*args):
    return json.loads(subprocess.check_output(
        ["gh", "api", *args], text=True, timeout=60
    ))


def watch(path, api=gh_api):
    current = pinned_version(path)
    release = api(f"repos/{UPSTREAM}/releases/latest")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError("Expected a published stable release")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError("Unexpected Brave release tag")
    latest = tag[1:]
    if version(latest) <= version(current):
        return f"Brave {current} : aucune mise à jour plus récente ({latest})."
    title = f"Veille Brave : nouvelle release v{latest}"
    pages = api(f"repos/{REPOSITORY}/issues?state=all&per_page=100",
                "--paginate", "--slurp")
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError("Unexpected issues response")
    if any(item.get("title") == title and "pull_request" not in item
           for page in pages for item in page):
        return f"Release v{latest} déjà signalée."
    body = (
        f"Brave v{latest} est disponible (version épinglée : v{current}).\n\n"
        f"Source officielle : https://github.com/{UPSTREAM}/releases/tag/v{latest}\n\n"
        "À vérifier manuellement : notes de release, compatibilité Chromium, "
        "tests et mise à jour VERSION par PR revue. Aucune modification ni publication automatique."
    )
    created = api(f"repos/{REPOSITORY}/issues", "-X", "POST",
                  "-f", f"title={title}", "-f", f"body={body}")
    if not isinstance(created, dict) or not isinstance(created.get("number"), int):
        raise ValueError("Issue creation not confirmed")
    return f"Release v{latest} signalée (issue #{created['number']})."


def main():
    if os.environ.get("GITHUB_REPOSITORY") != REPOSITORY:
        raise SystemExit("Watch disabled outside the intended repository")
    message = watch(Path(__file__).resolve().parents[1] / "VERSION")
    print(message)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as file:
            file.write(message + "\n")


if __name__ == "__main__":
    main()
