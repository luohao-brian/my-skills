"""Capture one confirmed foreground window and keep native Recordly telemetry."""

import argparse
import contextlib
import json
import re
import select
import shutil
import subprocess as sp
import time
from pathlib import Path


class Recorder:
    def __init__(self):
        self.p = sp.Popen(["recordly", "serve"], stdin=sp.PIPE, stdout=sp.PIPE)
        self.cur = 0
        self.msg(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "product-demo-video", "version": "1"},
            },
        )
        self.msg("notifications/initialized", {}, True)

    def msg(self, method, params, note=False):
        self.cur += 1
        v = {"jsonrpc": "2.0", "method": method, "params": params}
        if not note:
            v["id"] = self.cur
        self.p.stdin.write((json.dumps(v) + "\n").encode())
        self.p.stdin.flush()
        if note:
            return
        while True:
            if not select.select([self.p.stdout], [], [], 32)[0]:
                raise TimeoutError(method)
            m = json.loads(self.p.stdout.readline())
            if m.get("id") == self.cur:
                break
        if "error" in m:
            raise RuntimeError(m["error"])
        return m["result"]

    def call(self, name, **args):
        result = self.msg("tools/call", {"name": name, "arguments": args})
        if result.get("isError"):
            raise RuntimeError(result["content"][0]["text"][:320])
        return json.loads(result["content"][0]["text"])

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(timeout=4)
        except sp.TimeoutExpired:
            self.p.terminate()


@contextlib.contextmanager
def capture(dest, application, window, pid, title, limit=240):
    """Run approved actions in the caller. Never pick another foreground window."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.name or any(dest.parent.glob(dest.name + ".*")):
        raise FileExistsError(dest)
    with contextlib.closing(Recorder()) as rec:
        windows = rec.call("list_windows", application=application, background=False)
        matches = [
            w
            for w in windows
            if w["id"] == window and w["pid"] == pid and re.search(title, w["title"])
        ]
        if len(matches) != 1:
            raise RuntimeError("Reconfirm application, window id, pid and title")
        data = rec.call(
            "start_recording",
            id=window,
            pid=pid,
            title=dest.name,
            background=False,
            microphone=False,
            systemAudio=False,
            webcam=False,
            maxSeconds=limit,
        )
        rid = data["recordingId"]
        try:
            status = rec.call("recording_status", recordingId=rid)
            print("Recording", dest.name, status.get("state"), flush=True)
            yield time.monotonic()
        finally:
            result = rec.call("stop_recording", recordingId=rid)
            Path(str(dest) + ".take.json").write_text(
                json.dumps(result, ensure_ascii=False)
            )
            src = Path(result["videoPath"])
            shutil.copy2(src, str(dest) + ".mp4")
            points = list(src.parent.glob(src.stem + "*.cursor.json"))
            if len(points) != 1:
                raise RuntimeError(
                    "Expected one native cursor sidecar. Kept original recording."
                )
            shutil.copy2(points[0], str(dest) + ".cursor.json")
            # Preserve the stopped revision before the editor can autosave it.
            name = result["name"]
            if Path(name).name != name or not name.endswith(".recordly"):
                raise RuntimeError("Expected a Recordly project filename")
            project = src.parent / "Projects" / name
            shutil.copy2(project, str(dest) + ".recordly")
            print("Saved", dest.name, result.get("durationMs"), "ms", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dest", type=Path)
    for flag in ("application", "title", "window", "pid", "seconds"):
        p.add_argument(
            "--" + flag,
            required=True,
            type=str if flag in ("application", "title") else int,
        )
    args = vars(p.parse_args())
    seconds = args.pop("seconds")
    if not 1 <= seconds <= 220:
        p.error("Use 1-220 seconds per take")
    with capture(**args):
        time.sleep(seconds)
