"""Download and install the latest portable Agent Router release."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

API = "https://api.github.com/repos/yuleis/agent-router/releases?per_page=20"


def latest_asset() -> tuple[str, str]:
    request = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json", "User-Agent": "agent-router-updater"})
    with urllib.request.urlopen(request, timeout=30) as response:
        releases = json.load(response)
    wanted = "agent-router-windows-x64-" if os.name == "nt" else "agent-router-macos-"
    for release in releases:
        if release.get("draft"):
            continue
        for asset in release.get("assets", []):
            if str(asset.get("name", "")).startswith(wanted) and str(asset.get("name", "")).endswith(".zip"):
                return release.get("tag_name", "latest"), asset["browser_download_url"]
    raise RuntimeError(f"latest release has no {wanted}")


def install(target: Path) -> str:
    tag, url = latest_asset()
    target = target.resolve()
    with tempfile.TemporaryDirectory(prefix="agent-router-update-") as temp:
        archive = Path(temp) / "release.zip"
        urllib.request.urlretrieve(url, archive)
        unpack = Path(temp) / "unpack"
        unpack.mkdir()
        with zipfile.ZipFile(archive) as package:
            package.extractall(unpack)
        for source in unpack.iterdir():
            destination = target / source.name
            if source.name in {"agent-router-update.exe", "agent-router-update"} and destination.exists():
                continue
            if source.is_dir():
                shutil.copytree(source, destination, dirs_exist_ok=True)
            else:
                shutil.copy2(source, destination)
    return tag


def main() -> int:
    parser = argparse.ArgumentParser(description="Update Agent Router from GitHub Releases")
    parser.add_argument("--install-dir", type=Path, default=Path(sys.executable).resolve().parent)
    parser.add_argument("--check", action="store_true", help="only print the latest release")
    args = parser.parse_args()
    tag, _ = latest_asset()
    if args.check:
        print(tag)
        return 0
    print(f"Downloading {tag}...")
    print(f"Updated {install(args.install_dir)} in {args.install_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
