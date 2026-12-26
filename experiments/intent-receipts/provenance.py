"""Verify the relationship between the local study log and the portable Git export.

Read Git objects without modifying the repository. The public release scan
rejects two historical, host-specific path guard lines. For those two blobs
only we retain the original object IDs. Everything else is verified from Git.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess as sp

KIT = Path(__file__).resolve().parent
REPO = KIT.parents[1]
PREFIX = KIT.relative_to(REPO).as_posix() + "/"
EXCEPTIONS = {PREFIX + "protocol/generate.py", PREFIX + "rebuild.py"}


def git(*args, data=b""):
    return sp.check_output(["git", "-C", REPO, *args], input=data)


def object_id(kind, data):
    return git("hash-object", "--stdin", "-t", kind, data=data).decode().strip()


def tree_id(revision, old, folder=""):
    """Read each affected tree, in Git order, and substitute the documented old IDs."""
    content = bytearray()
    listing = git("ls-tree", "-z", revision + (":" + folder.rstrip("/") if folder else ""))
    for entry in listing.split(b"\0"):
        if not entry:
            continue
        flags, name = entry.split(b"\t", 1)
        mode, kind, oid = flags.split()
        path = folder + name.decode()
        if path in old:
            if kind != b"blob":
                raise ValueError("unexpected historical object")
            oid = old[path].encode()
        elif kind == b"tree" and any(k.startswith(path + "/") for k in old):
            oid = tree_id(revision, old, path + "/").encode()
        content.extend(mode.lstrip(b"0") + b" " + name + b"\0" + bytes.fromhex(oid.decode()))
    return object_id("tree", bytes(content))


def verify(base):
    records = json.loads((KIT / "records/provenance.json").read_bytes())
    previous = release_parent = base
    aliases = {}
    for record in records:
        raw = record["commit_body"].encode()
        study = record["study"]
        release = record["export"]
        old = record["original_blobs"]
        if not set(old) <= EXCEPTIONS:
            raise ValueError("unexpected substitution")
        tree, parent = raw.decode().splitlines()[:2]
        if (object_id("commit", raw) != study or parent != "parent " + previous
                or tree != "tree " + tree_id(release, old)):
            raise ValueError("historical tree or metadata mismatch")
        if git("rev-parse", release + "^").decode().strip() != release_parent:
            raise ValueError("unexpected release parent")
        previous, release_parent = study, release
        aliases[study] = release
    git("merge-base", "--is-ancestor", release_parent, "HEAD")
    if len(aliases) != 7 or records[-1]["original_blobs"]:
        raise ValueError("incomplete export")
    print("7 original local commit IDs match the documented export. Final source trees identical.")
    return aliases
