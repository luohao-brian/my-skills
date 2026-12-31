"""Verify a transferred Recordly project and bind a private copy to local media."""

import json
import shutil
from pathlib import Path

from inspect_take import read, require, sha


def transferred(prefix):
    project = Path(prefix + ".recordly")
    if not project.exists() and not project.is_symlink():
        return prefix
    video = Path(prefix + ".mp4")
    cursor = Path(prefix + ".cursor.json")
    receipt = Path(prefix + ".take.json")
    files = (project, receipt, video, cursor)
    require(
        all(f.is_file() and not f.is_symlink() for f in files), "Missing native files"
    )
    take, doc = read(receipt), read(project)
    require(
        take["state"] == "completed"
        and take["revision"] == sha(project)
        and doc["videoPath"] == take["videoPath"]
        and doc["editor"].get("showCursor") is not False,
        "Check transfer, project revision and separate pointer",
    )
    samples = read(cursor)
    if isinstance(samples, dict):
        require(samples.get("version") == 2, "Unknown Recordly telemetry version")
        samples = samples.get("samples")
    require(isinstance(samples, list) and samples, "Missing pointer samples")
    # Match Recordly isRecordedCursorVisible when the track has no transitions.
    require(all(isinstance(q, dict) for q in samples), "Malformed pointer sample")
    if not any("cursorVisible" in q for q in samples):
        for q in samples:
            q["cursorVisible"] = True
    require(
        all(isinstance(q.get("cursorVisible"), bool) for q in samples),
        "Ambiguous pointer visibility",
    )
    local = Path(prefix).parent / ".local" / Path(prefix).name
    manifest = {p.name: sha(p) for p in files}
    key = local / "source.json"
    if key.is_file():
        require(read(key) == manifest, "Use a new take name for changed sources")
    else:
        local.mkdir(parents=True, exist_ok=False)
    media = (local / "source.mp4").absolute()
    name = "source.recordly"
    take["videoPath"] = doc["videoPath"] = str(media)
    take["name"] = name
    derived = {
        local / "source.take.json": take,
        local / "Projects" / name: doc,
        local / "source.cursor.json": samples,
        Path(str(media) + ".cursor.json"): samples,
    }
    if not key.exists():
        (local / "Projects").mkdir()
        shutil.copyfile(video, media)
        for file, value in {**derived, key: manifest}.items():
            with file.open("x") as dest:
                json.dump(value, dest, ensure_ascii=False)
    require(
        sha(media) == manifest[video.name]
        and all(read(file) == value for file, value in derived.items()),
        "Staged recording changed",
    )
    return str(local / "source")
