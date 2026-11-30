#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check one application against a running isolated XR desktop."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("gtk", "qt", "peony", "browser", "x11"), required=True)
    parser.add_argument("--socket", required=True)
    parser.add_argument("--shellctl", required=True)
    parser.add_argument("--work", type=Path, required=True, help="new directory for this run")
    parser.add_argument("--match", required=True, help="full regex for app_id or title")
    parser.add_argument("--timeout", type=float, default=40)
    parser.add_argument("--observe-mapped", action="store_true",
                        help="emit a mapped event, then read 'close' on stdin before requesting closure")
    parser.add_argument("command", nargs=argparse.REMAINDER,
                        help="optional -- executable and arguments")
    args = parser.parse_args()
    selector = re.compile(args.match)
    work = args.work.resolve()
    work.mkdir(mode=0o700, parents=True, exist_ok=False)
    env = os.environ.copy()
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        parser.error("run in a private dbus-run-session")
    for name, folder in (("HOME", "home"), ("XDG_CONFIG_HOME", "config"),
                         ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache")):
        path = work / folder
        path.mkdir()
        env[name] = str(path)
    if args.case == "x11":
        if not env.get("DISPLAY"):
            parser.error("set DISPLAY to the isolated Xwayland display")
        env.update(QT_QPA_PLATFORM="xcb", GALLIUM_DRIVER="zink")
    else:
        if not env.get("WAYLAND_DISPLAY"):
            parser.error("set WAYLAND_DISPLAY to the isolated XR display")
        env.pop("DISPLAY", None)
        env.update(QT_QPA_PLATFORM="wayland", GDK_BACKEND="wayland", MOZ_ENABLE_WAYLAND="1")
    textfile = work / "Lumen-document.txt"
    textfile.write_text("Lumen XR application smoke\n", encoding="utf-8")
    (work / "page.html").write_text("<title>Lumen Browser Smoke</title><h1>Lumen XR</h1>", encoding="utf-8")
    (work / "browser-profile").mkdir()
    defaults = {
        "gtk": ["/usr/bin/pluma", str(textfile)],
        "qt": ["/usr/bin/kylin-calculator"],
        "peony": ["/usr/bin/peony", str(work)],
        "browser": ["/opt/apps/net.mozilla.firefox/firefox", "--no-remote", "--new-instance",
                    "--profile", str(work / "browser-profile"), (work / "page.html").as_uri()],
        "x11": ["/usr/bin/kylin-calculator"],
    }
    cmd = args.command or defaults[args.case]
    if cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        parser.error("missing executable after --")

    def request(kind, payload):
        result = subprocess.run([args.shellctl, "--socket", args.socket, "--request", kind,
                                 "--payload", json.dumps(payload)], check=True, capture_output=True,
                                text=True, timeout=7)
        msg = json.loads(result.stdout)
        if msg["type"] == "Error" or msg["payload"].get("success") is False:
            raise RuntimeError(str(msg))
        return msg["payload"]

    def identity(w):
        return w["window_server_generation"], w["surface_id"]

    def wait_snapshot(predicate, description):
        deadline = time.monotonic() + args.timeout
        snapshot = None
        while time.monotonic() < deadline:
            snapshot = request("GetSnapshot", {})
            result = predicate(snapshot)
            if result:
                return result, snapshot
            time.sleep(0.25)
        (work / "timeout-snapshot.json").write_text(json.dumps(snapshot, ensure_ascii=False) + "\n")
        raise RuntimeError("timed out waiting for " + description)

    before = request("GetSnapshot", {})
    baseline = {identity(w) for w in before["windows"]}
    def mapped(snap):
        active = [w for w in snap["windows"] if identity(w) not in baseline and w["mapped"]
                  and int(w.get("last_frame_id") or 0) > 0
                  and (selector.fullmatch(w["app_id"] or "") or selector.fullmatch(w["title"] or ""))]
        if args.case == "peony":
            warnings = [w for w in active if w["app_id"] == "peony" and w["title"] == "Warning"]
            if len(warnings) == 1:
                return warnings[0]
        if len(active) > 1:
            raise RuntimeError("ambiguous window match; supply a unique title or app_id")
        return active[0] if active else None

    with (work / "client.log").open("wb") as log:
        proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            def close_window(w):
                key = identity(w)
                result = request("WindowIntent", {"intent": "close", "surface_id": key[1],
                                                  "window_server_generation": key[0]})
                _, closed = wait_snapshot(lambda s: all(identity(x) != key for x in s["windows"]),
                                          "removal of the selected window")
                return result, closed

            w, opened = wait_snapshot(mapped, "the selected mapped window with a frame")
            closed_warning = args.case == "peony" and w["app_id"] == "peony" and w["title"] == "Warning"
            if closed_warning:
                close_window(w)
                w, opened = wait_snapshot(mapped, "the Peony main window with a frame")
            if args.observe_mapped:
                print("XR_SMOKE_MAPPED=" + json.dumps({"event": "mapped", "app_id": w["app_id"], "role": w["role"],
                                  "size": [w["width"], w["height"]], "first_frame": w["last_frame_id"]}),
                      flush=True)
                if sys.stdin.readline() != "close\n":
                    raise RuntimeError("FD observer did not complete its open-window measurement")
            result, closed = close_window(w)
            exit_mode = "natural"
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                exit_mode = "SIGTERM_after_window_removal"
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    exit_mode = "SIGKILL_after_window_removal"
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=3)
            stats = {name: closed["stats"].get(name, 0) - before["stats"].get(name, 0) for name in
                     ("shm_commits", "dmabuf_commits", "buffer_releases", "protocol_errors")}
            if not stats["dmabuf_commits"] and not stats["shm_commits"]:
                raise RuntimeError("no buffer commit recorded in the observation interval")
            if stats["protocol_errors"]:
                raise RuntimeError("provider reported protocol errors: " + str(stats))
            summary = {"case": args.case, "matched_app_id": w["app_id"], "role": w["role"],
                       "first_observed_frame": w["last_frame_id"], "size": [w["width"], w["height"]],
                       "removed": True, "session_counter_deltas": stats}
            summary["application_exit"] = {"mode": exit_mode, "returncode": proc.returncode}
            if args.case == "peony":
                summary["closed_warning"] = closed_warning
            (work / "private-snapshots.json").write_text(
                json.dumps([before, opened, result, closed], ensure_ascii=False) + "\n")
            print(("XR_SMOKE_RESULT=" if args.observe_mapped else "") + json.dumps(summary, ensure_ascii=False, sort_keys=True), flush=True)
        finally:
            # Single-instance apps can keep the original process alive after closing its window.
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


if __name__ == "__main__":
    main()
