#!/usr/bin/python3
"""Publish the public site from main or smoke, keeping its URLs stable."""
import argparse
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile


def git(repo, *args):
    return subprocess.run(
        ["git", "--git-dir", str(repo), *args], check=True, stdout=subprocess.PIPE,
    ).stdout


def stage_public_site(repo, revision, stage):
    root = f"{revision}:frontend" if git(repo, "ls-tree", revision, "frontend") else revision
    archive = git(repo, "archive", root, "index.html", "assets")
    stage.mkdir(mode=0o755)
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        for entry in files:
            path = PurePosixPath(entry.name)
            if (path.is_absolute() or ".." in path.parts or not path.parts
                    or (path != PurePosixPath("index.html") and path.parts[0] != "assets")
                    or not (entry.isfile() or entry.isdir())):
                raise ValueError(f"Unexpected archive entry: {entry.name}")
            output = stage.joinpath(*path.parts)
            if entry.isdir():
                output.mkdir(parents=True, exist_ok=True)
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(files.extractfile(entry).read())
    for path in ("index.html", "assets/css/styles.css", "assets/js/main.js",
                 "assets/js/content.js", "assets/logo.svg"):
        if (stage / path).stat().st_size == 0:
            raise ValueError(f"Empty required file: {path}")
    json.loads((stage / "assets/faq-data.json").read_text(encoding="utf-8"))


def publish(branch):
    root = Path("/srv/www/intersophia-deploy") / branch
    repo = root / "repo.git"
    current = root / "current"
    if not repo.exists():
        git(repo, "init", "--bare", "--quiet")
    git(repo, "fetch", "--quiet", "--no-tags", "--depth=1",
        "https://github.com/OtisRed/Intersophia.git", f"refs/heads/{branch}")
    revision = git(repo, "rev-parse", "FETCH_HEAD").decode().strip()
    if current.is_symlink() and current.readlink() == Path(revision):
        print(f"{branch} already serves {revision}")
        return

    release = root / revision
    if not release.exists():
        with tempfile.TemporaryDirectory(dir=root, prefix="pending-") as scratch:
            stage = Path(scratch) / "site"
            stage_public_site(repo, revision, stage)
            meta = stage / ".well-known"
            meta.mkdir()
            (meta / "intersophia-release").write_text(f"{branch} {revision}\n", encoding="ascii")
            stage.rename(release)

    with tempfile.TemporaryDirectory(dir=root, prefix="switch-") as scratch:
        link = Path(scratch) / "current"
        link.symlink_to(revision)
        os.replace(link, current)
    print(f"{branch} now serves {revision}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("branch", choices=("main", "smoke"), nargs="?", default="smoke")
    publish(parser.parse_args().branch)
