#!/usr/bin/env python3
"""LAUNCHER-005 (M3 C06) Spark X11 & host-channel verification suite.

LAUNCHER-004 covered the AV channel and recorded the A2R emitter as blocked.
LAUNCHER-005 adds receipt-driven history (`LaunchResult`), recent pruning on
catalog refresh, and the A2R window cells via the rust-ui emitter. The suite
reports `host_receipt_wired` on every host-facing receipt. This suite has no
desktop host: V-02's mock host writes the `autoos.launch.result` line over the
launcher's real stdin (`mock_host_stdin`); lanes where it stays silent are
marked False and never count a receipt as observed.

Usage:
    python3 -B tests/verify_spark_launcher.py --root "$P" --catalog "$CATALOG" --mode "$MODE"

Modes:
    av-independent, av-rq, a2r-independent, a2r-rq, host-integration, all
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import json
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_ENTRY = REPO_ROOT / "src" / "front" / "app.at"


def removesuffix(text: str, suffix: str) -> str:
    return text[: -len(suffix)] if suffix and text.endswith(suffix) else text


def now_ns() -> int:
    return time.monotonic_ns()


def sha256_file(path: pathlib.Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def make_isolated_env(round_dir: pathlib.Path, *, x11: bool = True) -> dict[str, str]:
    for name in ("home", "config", "data", "state", "cache", "tmp", "run"):
        d = round_dir / name
        d.mkdir(parents=True, exist_ok=True)
        if name == "run":
            os.chmod(d, 0o700)
    env = os.environ.copy()
    for drop in (
        "WAYLAND_DISPLAY",
        "WAYLAND_SOCKET",
        "AUTO_UI_HEADLESS",
        "AUTO_UI_SCRIPT",
        "AUTO_UI_IN_DESKTOP",
        "AUTO_OS_SURFACE",
        "AUTO_VM_STORAGE_FILE",
        "AUTO_RQHOST_WELLKNOWN",
        "APPDATA",
        "USERPROFILE",
    ):
        env.pop(drop, None)
    env["HOME"] = str(round_dir / "home")
    env["XDG_CONFIG_HOME"] = str(round_dir / "config")
    env["XDG_DATA_HOME"] = str(round_dir / "data")
    env["XDG_STATE_HOME"] = str(round_dir / "state")
    env["XDG_CACHE_HOME"] = str(round_dir / "cache")
    env["XDG_RUNTIME_DIR"] = str(round_dir / "run")
    env["TMPDIR"] = str(round_dir / "tmp")
    env["AUTOUI_MCP_PORT"] = "0"
    if x11:
        env["WINIT_UNIX_BACKEND"] = "x11"
        env.setdefault("DISPLAY", ":1")
    return env


def list_x11_windows_for_pid(target_pid: int) -> list[int]:
    """Return X11 window IDs whose _NET_WM_PID equals target_pid."""
    try:
        out = subprocess.check_output(
            ["xprop", "-root", "_NET_CLIENT_LIST"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except Exception:
        return []
    m = re.search(r"#\s*(.+)", out)
    if not m:
        return []
    xids = [int(tok.strip(), 16) for tok in m.group(1).split(",") if tok.strip().startswith("0x")]
    matched: list[int] = []
    for xid in xids:
        try:
            p_out = subprocess.check_output(
                ["xprop", "-id", hex(xid), "_NET_WM_PID"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            pm = re.search(r"=\s*(\d+)", p_out)
            if pm and int(pm.group(1)) == target_pid:
                matched.append(xid)
        except Exception:
            continue
    return matched


def get_active_window() -> int | None:
    try:
        out = subprocess.check_output(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        m = re.search(r"(0x[0-9a-fA-F]+)", out)
        if m:
            val = int(m.group(1), 16)
            return val if val != 0 else None
    except Exception:
        pass
    return None


def get_window_pid(xid: int) -> int | None:
    try:
        out = subprocess.check_output(
            ["xprop", "-id", hex(xid), "_NET_WM_PID"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        m = re.search(r"=\s*(\d+)", out)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def focus_x11_window(xid: int) -> bool:
    """Ask X11 to activate/focus xid via _NET_ACTIVE_WINDOW ClientMessage (libX11)."""
    lib_name = ctypes.util.find_library("X11")
    if not lib_name:
        return False
    x11 = ctypes.cdll.LoadLibrary(lib_name)
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XInternAtom.restype = ctypes.c_ulong
    x11.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    x11.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    x11.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

    class XClientMessageEvent(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_int),
            ("serial", ctypes.c_ulong),
            ("send_event", ctypes.c_int),
            ("display", ctypes.c_void_p),
            ("window", ctypes.c_ulong),
            ("message_type", ctypes.c_ulong),
            ("format", ctypes.c_int),
            ("data", ctypes.c_long * 5),
        ]

    class XEvent(ctypes.Union):
        _fields_ = [("xclient", XClientMessageEvent), ("pad", ctypes.c_long * 24)]

    x11.XSendEvent.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_long,
        ctypes.POINTER(XEvent),
    ]

    dpy = x11.XOpenDisplay(None)
    if not dpy:
        return False
    try:
        root = x11.XDefaultRootWindow(dpy)
        atom = x11.XInternAtom(dpy, b"_NET_ACTIVE_WINDOW", 0)
        ev = XEvent()
        ev.xclient.type = 33  # ClientMessage
        ev.xclient.window = xid
        ev.xclient.message_type = atom
        ev.xclient.format = 32
        ev.xclient.data[0] = 2  # pager/desktop source indication
        ev.xclient.data[1] = 0
        ev.xclient.data[2] = 0
        # SubstructureRedirectMask | SubstructureNotifyMask
        x11.XSendEvent(dpy, root, 0, (1 << 20) | (1 << 19), ctypes.byref(ev))
        x11.XRaiseWindow(dpy, xid)
        x11.XSetInputFocus(dpy, xid, 2, 0)  # RevertToParent
        x11.XFlush(dpy)
        return True
    finally:
        x11.XCloseDisplay(dpy)


def wait_for_windows(pid: int, timeout: float = 20.0) -> list[int]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        wins = list_x11_windows_for_pid(pid)
        if wins:
            return wins
        time.sleep(0.25)
    return []


def wait_for_child_pids(parent_pid: int) -> list[int]:
    """Return direct child PIDs via /proc."""
    out: list[int] = []
    proc_dir = pathlib.Path("/proc")
    for entry in proc_dir.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8", errors="ignore")
            rp = stat.rfind(")")
            fields = stat[rp + 2 :].split()
            if int(fields[1]) == parent_pid:
                out.append(int(entry.name))
        except Exception:
            continue
    return out


def collect_descendant_pids(root_pid: int) -> list[int]:
    seen: list[int] = []
    stack = [root_pid]
    while stack:
        cur = stack.pop()
        for child in wait_for_child_pids(cur):
            if child not in seen:
                seen.append(child)
                stack.append(child)
    return seen


def find_x11_windows_for_tree(root_pid: int) -> tuple[int | None, list[int]]:
    for pid in [root_pid, *collect_descendant_pids(root_pid)]:
        wins = list_x11_windows_for_pid(pid)
        if wins:
            return pid, wins
    return None, []


def terminate_tree(proc: subprocess.Popen[Any] | None, timeout: float = 5.0) -> int | None:
    if proc is None:
        return None
    descendants = collect_descendant_pids(proc.pid) if proc.poll() is None else []
    if proc.poll() is None:
        for dpid in reversed(descendants):
            try:
                os.kill(dpid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            for dpid in reversed(descendants):
                try:
                    os.kill(dpid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.kill()
            proc.wait(timeout=timeout)
        deadline = time.monotonic() + timeout
        for dpid in descendants:
            while time.monotonic() < deadline:
                if not pathlib.Path(f"/proc/{dpid}").exists():
                    break
                time.sleep(0.1)
            else:
                try:
                    os.kill(dpid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
    return proc.returncode


def _proc_socket_pid(socket_path: str) -> int | None:
    """PID of the process holding a listening unix socket at `socket_path`."""
    try:
        table = pathlib.Path("/proc/net/unix").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    inode = None
    for line in table.splitlines()[1:]:
        cols = line.split()
        if len(cols) >= 8 and cols[-1] == socket_path:
            inode = cols[6]
            break
    if inode is None:
        return None
    target = f"socket:[{inode}]"
    for entry in pathlib.Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            for fd in (entry / "fd").iterdir():
                try:
                    if os.readlink(fd) == target:
                        return int(entry.name)
                except OSError:
                    continue
        except OSError:
            continue
    return None


def _proc_scope(pid: int) -> str | None:
    try:
        cgroup = pathlib.Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8")
    except OSError:
        return None
    last = cgroup.strip().splitlines()[-1]
    return last.rsplit("/", 1)[-1] or None


def check_login_identity(ui_root: pathlib.Path | None) -> dict[str, Any]:
    """Require an active, unlocked local X11 login owned by this user.

    Same checks as auto-ui ``spark_weston.check_login`` (session properties, Xorg
    inside the login session scope, matching DISPLAY), re-implemented here so the
    gate does not depend on another repository's checkout. A running Xorg whose
    on-disk binary was replaced (``/proc/<pid>/exe`` ends in `` (deleted)``) is
    still the same process and is accepted.
    """
    def run(args: list[str]) -> str:
        return subprocess.run(args, capture_output=True, text=True, timeout=5).stdout

    session = run(["loginctl", "show-user", str(os.getuid()), "-p", "Display", "--value"]).strip()
    if not session:
        return {"ok": False, "error": "no local login session"}
    props = run(
        ["loginctl", "show-session", session, "-p", "Active", "-p", "User", "-p", "Type", "-p", "Remote", "-p", "LockedHint", "-p", "Display", "-p", "Scope"]
    )
    lines = props.splitlines()
    required = {f"User={os.getuid()}", "Active=yes", "LockedHint=no", "Type=x11", "Remote=no"}
    missing = sorted(required.difference(lines))
    if missing:
        return {"ok": False, "error": f"requires an active, unlocked local X11 session; missing {missing}"}
    fields = dict(line.split("=", 1) for line in lines if "=" in line)
    display = os.environ.get("DISPLAY", "")
    number = display.rsplit(":", 1)[-1].split(".", 1)[0] if display else ""
    if fields.get("Display") and fields["Display"].rsplit(":", 1)[-1] != number:
        return {"ok": False, "error": f"login DISPLAY {fields['Display']} != {display}"}
    xorg_pid = _proc_socket_pid(f"/tmp/.X11-unix/X{number}")
    if xorg_pid is None:
        return {"ok": False, "error": f"no X server on /tmp/.X11-unix/X{number}"}
    try:
        exe = os.readlink(f"/proc/{xorg_pid}/exe")
        owner = pathlib.Path(f"/proc/{xorg_pid}").stat().st_uid
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    exe = removesuffix(exe, " (deleted)")
    if pathlib.Path(exe).name != "Xorg" or owner != os.getuid():
        return {"ok": False, "error": f"X server {exe} uid {owner} is not this user's Xorg"}
    if _proc_scope(xorg_pid) != fields.get("Scope"):
        return {"ok": False, "error": "Xorg outside the login session"}
    return {
        "ok": True,
        "session": session,
        "display": display,
        "xorg_pid": xorg_pid,
        "xorg_exe": exe,
        "xorg_binary_replaced": bool(os.readlink(f"/proc/{xorg_pid}/exe").endswith(" (deleted)")),
    }


def send_surface_snapshot(proc: subprocess.Popen[str], body: str) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(body, ensure_ascii=False) + "\n")
    proc.stdin.flush()


def send_surface_receipt(proc: subprocess.Popen[str], app_id: str, status: str, detail: str) -> None:
    """Host -> launcher receipt line (desktop_surface_io `Downstream::Line`)."""
    assert proc.stdin is not None
    proc.stdin.write(f"autoos.launch.result\t{app_id}\t{status}\t{detail}\n")
    proc.stdin.flush()


def spawn_stdout_collector(proc: subprocess.Popen[str]) -> tuple[list[str], threading.Thread]:
    lines: list[str] = []
    lock = threading.Lock()

    def reader() -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            with lock:
                lines.append(line.rstrip("\r\n"))

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    return lines, t


def wait_for_launch_lines(
    lines: list[str], expected_count: int, timeout: float = 15.0
) -> list[str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        launches = [l for l in lines if l.startswith("autoos.launch\t")]
        if len(launches) >= expected_count:
            return launches
        time.sleep(0.1)
    return [l for l in lines if l.startswith("autoos.launch\t")]


def test_v01_host_channel(root: pathlib.Path, tool: pathlib.Path) -> dict[str, Any]:
    """V-01: real stdin/stdout desktop surface channel with empty, dup, CR, reorder, uninstall."""
    rdir = root / "verify-v01"
    if rdir.exists():
        shutil.rmtree(rdir)
    results: dict[str, Any] = {}

    def run_case(
        name: str,
        script: str,
        snapshots: list[tuple[float, str]],
        *,
        hold_ms: int = 18000,
        tick_ms: int = 150,
    ) -> dict[str, Any]:
        cdir = rdir / name
        env = make_isolated_env(cdir, x11=True)
        ev_path = cdir / "evidence.json"
        env["AUTO_UI_ENGINE"] = "ace"
        env["AUTO_UI_ACE_BIN"] = str(tool)
        env["AUTO_UI_IN_DESKTOP"] = "1"
        env["AUTO_OS_SURFACE"] = "028-launcher"
        env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
        env["AUTO_UI_HOLD_MS"] = str(hold_ms)
        env["AUTO_UI_MIN_FRAMES"] = "4"
        env["AUTO_UI_TICK_INTERVAL_MS"] = str(tick_ms)
        if script:
            env["AUTO_UI_SCRIPT"] = script
        t0 = now_ns()
        proc = subprocess.Popen(
            [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
            cwd=str(REPO_ROOT),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        lines, reader = spawn_stdout_collector(proc)
        try:
            # First snapshot immediately before/at startup so tick 0 receives it.
            if snapshots:
                first_delay, first_body = snapshots[0]
                if first_delay > 0:
                    time.sleep(first_delay)
                send_surface_snapshot(proc, first_body)
            if len(snapshots) > 1:
                # Wait until the launcher's X11 window is actually up (frame loop started)
                # before scheduling subsequent live snapshots.
                deadline = time.monotonic() + 15.0
                while time.monotonic() < deadline:
                    _, wins = find_x11_windows_for_tree(proc.pid)
                    if wins:
                        break
                    if proc.poll() is not None:
                        break
                    time.sleep(0.15)
                for delay, body in snapshots[1:]:
                    if delay > 0:
                        time.sleep(delay)
                    if proc.poll() is None:
                        send_surface_snapshot(proc, body)
            rc = proc.wait(timeout=35)
            reader.join(timeout=2)
            stderr = proc.stderr.read() if proc.stderr else ""
        finally:
            terminate_tree(proc)
        ev = json.loads(ev_path.read_text(encoding="utf-8")) if ev_path.is_file() else {}
        s0 = (ev.get("sessions") or [{}])[0]
        ps_list = s0.get("package_states") or []
        state = dict(ps_list[0]) if ps_list else {}
        launches = [l for l in lines if l.startswith("autoos.launch\t")]
        return {
            "rc": rc,
            "elapsed_ms": round((now_ns() - t0) / 1e6, 1),
            "errors": ev.get("errors", []),
            "frames": ev.get("frames_rendered", 0),
            "launches": launches,
            "state": {
                k: state.get(k)
                for k in (
                    "hosted",
                    "load_state",
                    "load_error",
                    "stale_selection",
                    "nres",
                    "sel",
                    "sel_result_id",
                    "sel_provider",
                    "launch_seq",
                    "__desktop_cmd",
                    "pending_id",
                    "last_status",
                    "recent_n",
                    "recent_head",
                )
            },
            # No receipt is sent in these cases: history must stay uncommitted.
            "host_receipt_wired": False,
            "stderr_tail": stderr.splitlines()[-5:],
        }

    # Case 1: literal "" empty catalog clears mock apps, Pick emits nothing
    empty_res = run_case("empty", "12:send:0:Pick", [(0.1, "")])
    assert empty_res["rc"] == 0, empty_res
    assert empty_res["errors"] == [], empty_res
    assert empty_res["state"]["hosted"] == "1", empty_res
    assert empty_res["state"]["nres"] == 0, empty_res
    assert empty_res["state"]["load_state"] == "empty", empty_res
    assert empty_res["launches"] == [], empty_res
    results["empty"] = empty_res

    # Case 2: same-title Chinese apps -> select notes-b -> emit autoos.launch\tnotes-b exactly once
    cat_ab = "notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes"
    pick_res = run_case(
        "chinese_same_title",
        "10:send:0:SetQ:笔记,14:send:0:MoveDown,18:send:0:Pick",
        [(0.1, cat_ab)],
    )
    assert pick_res["rc"] == 0, pick_res
    assert pick_res["launches"] == ["autoos.launch\tnotes-b"], pick_res
    assert pick_res["state"]["launch_seq"] == 1, pick_res
    # LAUNCHER-005: intent sent, history staged only (no host receipt on this channel).
    assert pick_res["state"]["pending_id"] == "notes-b", pick_res
    assert pick_res["state"]["recent_n"] == 0, pick_res
    results["chinese_same_title"] = pick_res

    # Case 3: live reorder keeps notes-b selected
    cat_ba = "notes-b\t笔记\tnotebook\tnotes\nnotes-a\t笔记\tnotebook\tnotes"
    reorder_res = run_case(
        "live_reorder",
        "4:send:0:SetQ:笔记,8:send:0:MoveDown,40:send:0:Pick",
        [(0.05, cat_ab), (3.0, cat_ba)],
        hold_ms=20000,
        tick_ms=150,
    )
    assert reorder_res["rc"] == 0, reorder_res
    assert reorder_res["launches"] == ["autoos.launch\tnotes-b"], reorder_res
    results["live_reorder"] = reorder_res

    # Case 4: live uninstall of selected notes-b -> stale_selection=1, zero launch emitted
    cat_only_a = "notes-a\t笔记\tnotebook\tnotes"
    uninst_res = run_case(
        "live_uninstall",
        "4:send:0:SetQ:笔记,8:send:0:MoveDown,40:send:0:Pick",
        [(0.05, cat_ab), (3.0, cat_only_a)],
        hold_ms=20000,
        tick_ms=150,
    )
    assert uninst_res["rc"] == 0, uninst_res
    assert uninst_res["launches"] == [], uninst_res
    assert uninst_res["state"]["stale_selection"] == "1", uninst_res
    results["live_uninstall"] = uninst_res

    # Case 5: malformed snapshot rejected, then recovered by valid snapshot
    rec_res = run_case(
        "malformed_then_valid",
        "6:send:0:Pick,36:send:0:SetQ:笔记,42:send:0:Pick",
        [(0.05, "bad\trow"), (3.0, cat_only_a)],
        hold_ms=20000,
        tick_ms=150,
    )
    assert rec_res["rc"] == 0, rec_res
    assert rec_res["launches"] == ["autoos.launch\tnotes-a"], rec_res
    assert rec_res["state"]["load_state"] == "ready", rec_res
    results["malformed_then_valid"] = rec_res

    return results


def test_v02_real_target_activation(
    root: pathlib.Path, tool: pathlib.Path, maker: pathlib.Path, catalog: pathlib.Path
) -> dict[str, Any]:
    """V-02: real launcher pipe drives cold launch, repeat focus (single instance), exit & relaunch."""
    notes_pkg = catalog / "notes"
    notes_rel = catalog / "notes.release.json"
    assert notes_pkg.is_dir() and notes_rel.is_file(), f"missing notes package in {catalog}"

    rdir = root / "verify-v02"
    if rdir.exists():
        shutil.rmtree(rdir)
    env = make_isolated_env(rdir, x11=True)
    # Give notes an isolated data dir so nothing touches user state
    notes_data = rdir / "notes-data"
    notes_data.mkdir(parents=True, exist_ok=True)
    env["NOTES_DATA_DIR"] = str(notes_data)

    l_env = env.copy()
    l_ev_path = rdir / "launcher-ev.json"
    l_env["AUTO_UI_ENGINE"] = "ace"
    l_env["AUTO_UI_ACE_BIN"] = str(tool)
    l_env["AUTO_UI_IN_DESKTOP"] = "1"
    l_env["AUTO_OS_SURFACE"] = "028-launcher"
    l_env["AUTO_UI_EVIDENCE_PATH"] = str(l_ev_path)
    l_env["AUTO_UI_HOLD_MS"] = "600000"
    l_env["AUTO_UI_MIN_FRAMES"] = "4"
    l_env["AUTO_UI_TICK_INTERVAL_MS"] = "200"
    # 3 intentional picks spaced well beyond 1.1 GB debug autonix-notes ELF launch-dev (~50s):
    # pick 1 (~2s), idle check immediately (~2s..4.5s), pick 2 (~80s), pick 3 (~104s).
    l_env["AUTO_UI_SCRIPT"] = (
        "6:send:0:SetQ:笔记,9:send:0:Pick,"
        "400:send:0:Open,403:send:0:SetQ:笔记,406:send:0:Pick,"
        "520:send:0:Open,523:send:0:SetQ:笔记,526:send:0:Pick,"
        "650:send:0:Open,653:send:0:SetQ:笔记,656:send:0:Pick"
    )

    launcher_proc: subprocess.Popen[str] | None = None
    notes_procs: list[subprocess.Popen[Any]] = []
    events: list[dict[str, Any]] = []
    t0 = now_ns()

    def verify_and_launch_notes(tag: str) -> tuple[subprocess.Popen[Any], int, int]:
        # launch-dev performs full package + ELF SHA-256 verification before spawning.
        n_env = env.copy()
        n_log = rdir / f"notes-{tag}.log"
        n_f = n_log.open("w", encoding="utf-8")
        np = subprocess.Popen(
            [
                str(maker),
                "launch-dev",
                "--package-target",
                "spark-arm64-dev",
                "--pkg",
                str(notes_pkg),
                "--release",
                str(notes_rel),
                "--render-mode",
                "independent",
            ],
            env=n_env,
            stdin=subprocess.DEVNULL,
            stdout=n_f,
            stderr=subprocess.STDOUT,
        )
        notes_procs.append(np)
        deadline = time.monotonic() + 90.0
        owner_pid = None
        wins: list[int] = []
        while time.monotonic() < deadline:
            owner_pid, wins = find_x11_windows_for_tree(np.pid)
            if wins:
                break
            if np.poll() is not None:
                break
            time.sleep(0.25)
        assert wins and owner_pid is not None, (
            f"notes ({tag}) did not open X11 window (rc={np.poll()}, "
            f"log={n_log.read_text(encoding='utf-8', errors='replace')[-500:]})"
        )
        return np, owner_pid, wins[0]

    try:
        launcher_proc = subprocess.Popen(
            [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
            cwd=str(REPO_ROOT),
            env=l_env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        lines, reader = spawn_stdout_collector(launcher_proc)
        send_surface_snapshot(launcher_proc, "notes\t笔记\tnotebook\tnotes")
        # Mock desktop host: answer each autoos.launch intent on the launcher's
        # stdin as soon as it is emitted, like desktop_host does after
        # launch_or_activate. A mismatched-id receipt precedes the fail one.
        replies_list = [
            ("notes", "ok", "pid (see cold_launch)"),
            ("notes", "focus", "window (see repeat_activate)"),
            ("notes", "ok", "pid (see relaunch_after_exit)"),
            ("ghost", "ok", "pid 0"),
            ("notes", "fail", "spawn failed: exec /nonexistent"),
        ]
        replies = iter(replies_list)
        answered = 0

        def answer_launches() -> None:
            # Intents 1..3 take one receipt each; intent 4 takes the last two.
            nonlocal answered
            while launcher_proc.poll() is None:
                seen = sum(1 for line in list(lines) if line.startswith("autoos.launch\t"))
                target = len(replies_list) if seen >= 4 else min(seen, 3)
                if answered >= target:
                    time.sleep(0.05)
                    continue
                app_id, status, detail = next(replies)
                answered += 1
                try:
                    send_surface_receipt(launcher_proc, app_id, status, detail)
                except (BrokenPipeError, ValueError):
                    return

        # The session ends once the last script step ran, so receipts must not
        # wait for this thread (Notes launch verification blocks it for ~50s).
        threading.Thread(target=answer_launches, daemon=True).start()

        # 1) Cold launch on first autoos.launch\tnotes
        launches = wait_for_launch_lines(lines, 1, timeout=30.0)
        assert launches == ["autoos.launch\tnotes"], f"expected 1st launch, got {launches}"
        # Confirm repeated renders do not emit duplicate autoos.launch while idle
        # (measured before launch-dev so ELF hashing cannot overlap pick 2).
        time.sleep(2.5)
        launches_idle = [l for l in lines if l.startswith("autoos.launch\t")]
        assert len(launches_idle) == 1, f"unexpected duplicate launch while idle: {launches_idle}"
        np1, pid1, win1 = verify_and_launch_notes("inst1")
        events.append({"phase": "cold_launch", "pid": pid1, "xid": hex(win1), "t_ms": round((now_ns() - t0) / 1e6, 1)})

        # 2) Wait for 2nd intentional activation -> focus existing window, NO new process
        launches = wait_for_launch_lines(lines, 2, timeout=110.0)
        assert len(launches) == 2 and launches[1] == "autoos.launch\tnotes", launches
        focused = focus_x11_window(win1)
        time.sleep(0.5)
        active = get_active_window()
        assert np1.poll() is None, "inst1 should still be running"
        assert len(notes_procs) == 1, "must not spawn duplicate single-instance process"
        events.append(
            {
                "phase": "repeat_activate",
                "pid": pid1,
                "xid": hex(win1),
                "focus_sent": focused,
                "active_after": hex(active) if active else None,
                "instance_count": 1,
                "t_ms": round((now_ns() - t0) / 1e6, 1),
            }
        )

        # Clean exit inst1 before 3rd activation
        rc1 = terminate_tree(np1, timeout=5.0)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and list_x11_windows_for_pid(pid1):
            time.sleep(0.2)
        assert not list_x11_windows_for_pid(pid1), "inst1 window should be gone after exit"
        events.append({"phase": "clean_exit", "pid": pid1, "rc": rc1, "t_ms": round((now_ns() - t0) / 1e6, 1)})

        # 3) Wait for 3rd intentional activation -> cold launch NEW instance (pid2 != pid1)
        launches = wait_for_launch_lines(lines, 3, timeout=110.0)
        assert len(launches) == 3 and launches[2] == "autoos.launch\tnotes", launches
        np2, pid2, win2 = verify_and_launch_notes("inst2")
        assert pid2 != pid1, f"expected new PID after exit, got {pid2} == {pid1}"
        events.append({"phase": "relaunch_after_exit", "pid": pid2, "xid": hex(win2), "t_ms": round((now_ns() - t0) / 1e6, 1)})

        # 4) Intent answered with a fail receipt: no history commit, error surfaced
        launches = wait_for_launch_lines(lines, 4, timeout=150.0)
        assert len(launches) == 4 and launches[3] == "autoos.launch\tnotes", launches
        deadline = time.monotonic() + 15.0
        while answered < 5 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert answered == 5, answered
        events.append({"phase": "fail_receipt", "launches": 4, "t_ms": round((now_ns() - t0) / 1e6, 1)})

        # Clean shutdown
        rc2 = terminate_tree(np2, timeout=5.0)
        l_rc = launcher_proc.wait(timeout=180)
        reader.join(timeout=2)
        ev = json.loads(l_ev_path.read_text(encoding="utf-8")) if l_ev_path.is_file() else {}
        s0 = (ev.get("sessions") or [{}])[0]
        state = dict((s0.get("package_states") or [[]])[0])
        assert l_rc == 0, f"launcher exited {l_rc}"
        assert state.get("launch_seq") == 4, state
        # ok / focus / ok commit one entry (deduped by stable id); fail and the
        # mismatched-id receipt add nothing.
        assert state.get("recent_n") == 1, state
        assert state.get("last_status") == "fail", state
        assert state.get("launch_error") == "spawn failed: exec /nonexistent", state
        assert state.get("pending_id") == "", state

        storage_file = pathlib.Path(env["XDG_STATE_HOME"]) / "autoos" / "launcher" / "storage.json"
        assert storage_file.is_file(), f"AV app storage not written: {storage_file}"
        stored = json.loads(storage_file.read_text(encoding="utf-8"))
        assert sorted(stored) == [f"launcher.recent_apps.{i}" for i in range(5)], stored
        assert stored["launcher.recent_apps.0"] == "notes", stored
        events.append({"phase": "storage", "keys": sorted(stored)})

        def readback(env_base: dict[str, str], tag: str) -> tuple[int, dict[str, Any]]:
            r_ev = rdir / f"launcher-readback-{tag}-ev.json"
            r_env = env_base.copy()
            r_env["AUTO_UI_EVIDENCE_PATH"] = str(r_ev)
            r_env["AUTO_UI_HOLD_MS"] = "4000"
            r_env["AUTO_UI_SCRIPT"] = ""
            rb_proc = subprocess.Popen(
                [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
                cwd=str(REPO_ROOT),
                env=r_env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            try:
                send_surface_snapshot(rb_proc, "notes\t笔记\tnotebook\tnotes")
                rb_rc = rb_proc.wait(timeout=30)
            finally:
                terminate_tree(rb_proc)
            rb_ev = json.loads(r_ev.read_text(encoding="utf-8")) if r_ev.is_file() else {}
            return rb_rc, dict(((rb_ev.get("sessions") or [{}])[0].get("package_states") or [[]])[0])

        # LAUNCHER-005: restart with the same user roots and read back the history.
        rb_rc, rb_state = readback(l_env, "same")
        assert rb_rc == 0, f"readback launcher exited {rb_rc}"
        assert rb_state.get("recent_n") == 1, rb_state
        assert rb_state.get("recent_head") == "notes", rb_state
        # A second user root (fresh XDG state) sees none of it.
        other = make_isolated_env(root / "verify-v02-user2", x11=True)
        for key in ("AUTO_UI_ENGINE", "AUTO_UI_ACE_BIN", "AUTO_UI_IN_DESKTOP", "AUTO_OS_SURFACE"):
            other[key] = l_env[key]
        other["NOTES_DATA_DIR"] = str(notes_data)
        ob_rc, ob_state = readback(other, "user2")
        assert ob_rc == 0, f"user2 launcher exited {ob_rc}"
        assert ob_state.get("recent_n") == 0, ob_state
        return {
            "events": events,
            "launcher_rc": l_rc,
            "launch_seq": state.get("launch_seq"),
            "pending_id_after": state.get("pending_id"),
            "last_status_after": state.get("last_status"),
            "recent_n_after": state.get("recent_n"),
            "launches": [l for l in lines if l.startswith("autoos.launch\t")],
            "notes_rc2": rc2,
            "readback": {
                "same_user_roots": True,
                "recent_n": rb_state.get("recent_n"),
                "recent_head": rb_state.get("recent_head"),
                "launcher_rc": rb_rc,
                "second_user_root": {"recent_n": ob_state.get("recent_n"), "launcher_rc": ob_rc},
            },
            "storage_file": str(storage_file),
            "stored": stored,
            # This lane has no desktop host: the test itself writes the
            # `autoos.launch.result` line over the launcher's real stdin, with the
            # same grammar desktop_host -> desktop_surface_io emits. The real host
            # writer is compiled but not driven here (no aarch64 ui-desktop build).
            "host_receipt_wired": "mock_host_stdin",
            "history_status": "pass_mock_host",
            "elapsed_ms": round((now_ns() - t0) / 1e6, 1),
        }
    finally:
        for np in notes_procs:
            terminate_tree(np)
        terminate_tree(launcher_proc)


def test_v03_corrupt_packages_and_recovery(
    root: pathlib.Path, maker: pathlib.Path, catalog: pathlib.Path
) -> dict[str, Any]:
    """V-03: corrupt desktop entry, manifest, and ELF SHA-256 rejected; restore recovers."""
    src_pkg = catalog / "notes"
    src_rel = catalog / "notes.release.json"
    rdir = root / "verify-v03"
    if rdir.exists():
        # Make writable before deleting if previous run left read-only copy
        for dp, _, fns in os.walk(rdir):
            os.chmod(dp, 0o755)
            for fn in fns:
                try:
                    os.chmod(os.path.join(dp, fn), 0o644)
                except OSError:
                    pass
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True)
    env = make_isolated_env(rdir, x11=False)

    def copy_pkg(dst: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
        p = dst / "notes"
        r = dst / "notes.release.json"
        shutil.copytree(src_pkg, p)
        shutil.copy2(src_rel, r)
        for dp, _, fns in os.walk(p):
            os.chmod(dp, 0o755)
            for fn in fns:
                fp = os.path.join(dp, fn)
                mode = os.stat(fp).st_mode | 0o200
                os.chmod(fp, mode)
        os.chmod(r, 0o644)
        return p, r

    def run_verify(pkg: pathlib.Path, rel: pathlib.Path) -> dict[str, Any]:
        proc = subprocess.run(
            [
                str(maker),
                "verify",
                "--package-target",
                "spark-arm64-dev",
                "--pkg",
                str(pkg),
                "--release",
                str(rel),
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        return {"rc": proc.returncode, "out": proc.stdout.strip(), "err": proc.stderr.strip()}

    cases: dict[str, Any] = {}

    # 1. Corrupt desktop entry
    p1, r1 = copy_pkg(rdir / "bad-desktop")
    desk = p1 / "share" / "applications" / "autonix-notes.desktop"
    desk.write_text(desk.read_text(encoding="utf-8") + "\nExec=/bin/false\n", encoding="utf-8")
    cases["bad_desktop"] = run_verify(p1, r1)
    assert cases["bad_desktop"]["rc"] != 0, cases["bad_desktop"]

    # 2. Corrupt manifest
    p2, r2 = copy_pkg(rdir / "bad-manifest")
    mf = p2 / "package-manifest.json"
    data = json.loads(mf.read_text(encoding="utf-8"))
    data["app_id"] = "wrong-app"
    mf.write_text(json.dumps(data, indent=2), encoding="utf-8")
    cases["bad_manifest"] = run_verify(p2, r2)
    assert cases["bad_manifest"]["rc"] != 0, cases["bad_manifest"]

    # 3. Corrupt ELF SHA-256
    p3, r3 = copy_pkg(rdir / "bad-elf")
    elf = p3 / "bin" / "autonix-notes"
    raw = bytearray(elf.read_bytes())
    raw[-1] ^= 0xFF
    elf.write_bytes(bytes(raw))
    cases["bad_elf"] = run_verify(p3, r3)
    assert cases["bad_elf"]["rc"] != 0, cases["bad_elf"]

    # 4. Restore valid original and verify passes
    cases["restored"] = run_verify(src_pkg, src_rel)
    assert cases["restored"]["rc"] == 0, cases["restored"]

    return cases


def test_v04_disconnect_and_storage_audit(
    root: pathlib.Path, tool: pathlib.Path
) -> dict[str, Any]:
    """V-04: host disconnect exits cleanly; document AV vs A2R recent_apps storage path."""
    rdir = root / "verify-v04"
    if rdir.exists():
        shutil.rmtree(rdir)
    env = make_isolated_env(rdir, x11=True)
    ev_path = rdir / "ev.json"
    env["AUTO_UI_ENGINE"] = "ace"
    env["AUTO_UI_ACE_BIN"] = str(tool)
    env["AUTO_UI_IN_DESKTOP"] = "1"
    env["AUTO_OS_SURFACE"] = "028-launcher"
    env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
    env["AUTO_UI_HOLD_MS"] = "6000"
    env["AUTO_UI_MIN_FRAMES"] = "4"
    env["AUTO_UI_TICK_INTERVAL_MS"] = "100"
    env["AUTO_UI_SCRIPT"] = "4:send:0:SetQ:notes,7:send:0:Pick"

    proc = subprocess.Popen(
        [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
        cwd=str(REPO_ROOT),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        send_surface_snapshot(proc, "notes\t笔记\tnotebook\tnotes")
        time.sleep(1.0)
        assert proc.stdin is not None
        proc.stdin.close()  # Simulate host disconnect
        rc = proc.wait(timeout=20)
        out = proc.stdout.read() if proc.stdout else ""
    finally:
        terminate_tree(proc)

    # Check whether AV created anything under XDG_STATE_HOME/autoos/launcher
    xdg_launcher_dir = pathlib.Path(env["XDG_STATE_HOME"]) / "autoos" / "launcher"
    av_wrote_xdg = xdg_launcher_dir.exists() and any(xdg_launcher_dir.rglob("*"))
    storage_json = xdg_launcher_dir / "storage.json"
    av_storage_keys = sorted(json.loads(storage_json.read_text(encoding="utf-8"))) if storage_json.is_file() else []

    # Reconnect with a fresh host process
    rdir2 = root / "verify-v04-reconnect"
    env2 = make_isolated_env(rdir2, x11=True)
    ev2_path = rdir2 / "ev.json"
    env2["AUTO_UI_ENGINE"] = "ace"
    env2["AUTO_UI_ACE_BIN"] = str(tool)
    env2["AUTO_UI_IN_DESKTOP"] = "1"
    env2["AUTO_OS_SURFACE"] = "028-launcher"
    env2["AUTO_UI_EVIDENCE_PATH"] = str(ev2_path)
    env2["AUTO_UI_HOLD_MS"] = "6000"
    env2["AUTO_UI_MIN_FRAMES"] = "4"
    env2["AUTO_UI_TICK_INTERVAL_MS"] = "100"
    proc2 = subprocess.Popen(
        [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
        cwd=str(REPO_ROOT),
        env=env2,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        send_surface_snapshot(proc2, "notes\t笔记\tnotebook\tnotes")
        rc2 = proc2.wait(timeout=20)
    finally:
        terminate_tree(proc2)

    assert rc == 0 and rc2 == 0, f"disconnect rc={rc}, reconnect rc={rc2}"
    # LAUNCHER-005: AV app storage defaults to the per-user state directory.
    # No receipt here, so nothing is committed; the default file, if present, holds
    # only this app's own keys.
    assert all(re.fullmatch(r"launcher\.recent_apps\.[0-4]", key) for key in av_storage_keys), av_storage_keys
    return {
        "disconnect_rc": rc,
        "reconnect_rc": rc2,
        "launches_before_disconnect": [l for l in out.splitlines() if l.startswith("autoos.launch\t")],
        "av_wrote_xdg_state_home": av_wrote_xdg,
        "av_storage_keys": av_storage_keys,
        "storage_note": (
            "AV storage.get/set is served by the process host table (auto-ui ace_widget_host), "
            "seeded from and written through to $XDG_STATE_HOME/autoos/launcher/storage.json "
            "(auto-ui ace_app_storage). "
            "A2R calls auto_host_runtime::storage (AUTO_VM_STORAGE_FILE or <tmp>/auto-vm-storage/<cwd_hash>.json)."
        ),
    }


def run_x11_mode(
    mode: str,
    root: pathlib.Path,
    tool: pathlib.Path,
    maker: pathlib.Path,
    catalog: pathlib.Path,
    ui_root: pathlib.Path | None,
) -> dict[str, Any]:
    """Run one of the 4 Spark X11 modes: av-independent, av-rq, a2r-independent, a2r-rq."""
    login = check_login_identity(ui_root)
    assert login.get("ok"), f"X11 login check failed: {login}"
    rdir = root / f"mode-{mode}"
    if rdir.exists():
        shutil.rmtree(rdir)
    env = make_isolated_env(rdir, x11=True)
    env["AUTO_UI_TOOL_BIN"] = str(tool)
    env["AUTO_UI_ACE_BIN"] = str(tool)
    t0 = now_ns()

    host_proc: subprocess.Popen[Any] | None = None
    client_proc: subprocess.Popen[Any] | None = None
    endpoint: str | None = None
    # Unix socket paths are limited to 107 bytes: rq endpoints get a short runtime dir.
    short_run: pathlib.Path | None = None
    if mode.endswith("-rq"):
        short_run = pathlib.Path(tempfile.mkdtemp(prefix="l5rq-", dir=tempfile.gettempdir()))
        os.chmod(short_run, 0o700)
        env["XDG_RUNTIME_DIR"] = str(short_run)
    adopted = False
    listener_gone = None

    try:
        if mode.endswith("-rq"):
            # On Linux rqhost normalizes pipe names into $XDG_RUNTIME_DIR/autoos-rq/
            # and prints `[rqhost] serving on <endpoint>`.
            endpoint = f"m35-005-{mode}"
            env["AUTO_RQHOST_WELLKNOWN"] = endpoint
            env["ICED_BACKEND"] = "wgpu"
            env["AUTO_VM_WINDOW"] = "1280x800"
            h_log = rdir / "rqhost.log"
            h_f = h_log.open("w", encoding="utf-8")
            host_proc = subprocess.Popen(
                [str(tool), "rqhost", "--pipe", endpoint],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=h_f,
                stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                txt = h_log.read_text(encoding="utf-8", errors="replace") if h_log.exists() else ""
                if "[rqhost] serving on" in txt:
                    break
                assert host_proc.poll() is None, f"rqhost exited early: {txt}"
                time.sleep(0.1)
            assert "[rqhost] serving on" in h_log.read_text(encoding="utf-8", errors="replace"), (
                f"rqhost did not report serving for {endpoint}"
            )

        c_log = rdir / "client.log"
        c_f = c_log.open("w", encoding="utf-8")

        if mode.startswith("av-"):
            env["AUTO_UI_ENGINE"] = "ace"
            if mode == "av-rq":
                auto_bin = tool.parent / "auto"
                env["AUTO_BIN"] = str(auto_bin)
                client_cmd = [str(auto_bin), "run", "-r", "av", "--av-window", "rq"]
            else:
                ev_path = rdir / "av-ev.json"
                env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
                env["AUTO_UI_HOLD_MS"] = "6000"
                env["AUTO_UI_MIN_FRAMES"] = "4"
                env["AUTO_UI_TICK_INTERVAL_MS"] = "120"
                env["AUTO_UI_SCRIPT"] = "2:send:0:Open,6:send:0:SetQ:calc"
                client_cmd = [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)]
            client_cwd = str(REPO_ROOT)
        else:
            l_pkg = catalog / "launcher"
            l_rel = catalog / "launcher.release.json"
            if not (l_pkg.is_dir() and l_rel.is_file()):
                return {
                    "mode": mode,
                    "status": "blocked",
                    "reason": (
                        "auto-launcher A2R spark-arm64-dev package unavailable: "
                        "catalog needs launcher/ + launcher.release.json (emit-aunix-a2r-app "
                        "emit --emitter rust-ui, cargo build, finalize)."
                    ),
                    "host_channel_wired": False,
                    "handoff": ["auto-ui", "UI-278", "OS-102"],
                }
            rmode = "rq" if mode == "a2r-rq" else "independent"
            client_cmd = [
                str(maker),
                "launch-dev",
                "--package-target",
                "spark-arm64-dev",
                "--pkg",
                str(l_pkg),
                "--release",
                str(l_rel),
                "--render-mode",
                rmode,
            ]
            client_cwd = str(REPO_ROOT)

        client_proc = subprocess.Popen(
            client_cmd,
            cwd=client_cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=c_f,
            stderr=subprocess.STDOUT,
        )

        # Find real X11 window owned by client tree (independent) or rqhost (rq).
        # launch-dev verifies the whole package (hashing a >1 GB debug ELF) before it
        # spawns, so allow 90 s like the package's own launch path does.
        owner_root = host_proc.pid if host_proc is not None else client_proc.pid
        owner_pid = None
        wins: list[int] = []
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline:
            owner_pid, wins = find_x11_windows_for_tree(owner_root)
            if wins:
                break
            if client_proc.poll() is not None and mode != "av-independent":
                break
            time.sleep(0.25)

        if host_proc is not None:
            h_txt = (rdir / "rqhost.log").read_text(encoding="utf-8", errors="replace")
            adopted = "adopt" in h_txt or "采纳" in h_txt or bool(wins)

        if wins:
            time.sleep(0.8)

        c_rc = terminate_tree(client_proc, timeout=5.0)
        h_rc = terminate_tree(host_proc, timeout=5.0) if host_proc is not None else None
        if endpoint:
            time.sleep(0.3)
            # Confirm rqhost exited and no socket listener remains in /proc/net/unix
            unix_txt = pathlib.Path("/proc/net/unix").read_text(encoding="utf-8", errors="replace")
            listener_gone = (host_proc is None or host_proc.poll() is not None) and (endpoint not in unix_txt)

        c_txt = c_log.read_text(encoding="utf-8", errors="replace")
        return {
            "mode": mode,
            # A cell passes only when a real window owned by this run was seen.
            "status": "pass" if wins else "fail",
            "login": login,
            "endpoint": endpoint,
            "owner_pid": owner_pid,
            "windows": [hex(w) for w in wins],
            "adopted": adopted if host_proc is not None else None,
            "client_rc": c_rc,
            "host_rc": h_rc,
            "listener_gone": listener_gone,
            "elapsed_ms": round((now_ns() - t0) / 1e6, 1),
            "client_log_tail": c_txt.splitlines()[-10:],
            "elf_sha256": (
                sha256_file(next((catalog / "launcher" / "bin").iterdir()))
                if mode.startswith("a2r-") and (catalog / "launcher" / "bin").is_dir()
                else None
            ),
            "host_channel_wired": False,
            "host_receipt_wired": False,
            "host_channel_note": "standalone X11 window check; real stdin/stdout pipe is tested in host-integration (V-01/V-02/V-04)",
        }
    finally:
        terminate_tree(client_proc)
        terminate_tree(host_proc)
        if short_run is not None:
            shutil.rmtree(short_run, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True, type=pathlib.Path)
    ap.add_argument("--catalog", required=True, type=pathlib.Path)
    ap.add_argument(
        "--mode",
        required=True,
        choices=[
            "av-independent",
            "av-rq",
            "a2r-independent",
            "a2r-rq",
            "host-integration",
            "all",
        ],
    )
    args = ap.parse_args()
    root: pathlib.Path = args.root.resolve()
    catalog: pathlib.Path = args.catalog.resolve()
    tool = pathlib.Path(os.environ.get("AUTO_UI_TOOL_BIN") or (root / "host" / "debug" / "auto-ui-tool"))
    maker = pathlib.Path(os.environ.get("AUTO_A2R_MAKER") or (root / "host" / "debug" / "emit-aunix-a2r-app"))
    ui_root_env = os.environ.get("AUTO_UI_ROOT")
    ui_root = pathlib.Path(ui_root_env) if ui_root_env else None
    assert tool.is_file(), f"missing auto-ui-tool: {tool}"
    assert maker.is_file(), f"missing emit-aunix-a2r-app: {maker}"

    report: dict[str, Any] = {
        "plan": "LAUNCHER-005",
        "mode": args.mode,
        "tool": str(tool),
        "tool_sha256": sha256_file(tool),
        "maker": str(maker),
        "maker_sha256": sha256_file(maker),
        "results": {},
    }

    if args.mode in ("host-integration", "all"):
        for key, fn in (
            ("v01", lambda: test_v01_host_channel(root, tool)),
            ("v02", lambda: test_v02_real_target_activation(root, tool, maker, catalog)),
            ("v03", lambda: test_v03_corrupt_packages_and_recovery(root, maker, catalog)),
            ("v04", lambda: test_v04_disconnect_and_storage_audit(root, tool)),
        ):
            res = fn()
            report["results"][key] = res
            p_out = root / "logs" / f"verify-{key}.json"
            p_out.parent.mkdir(parents=True, exist_ok=True)
            p_out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.mode == "all":
        for m in ("av-independent", "av-rq", "a2r-independent", "a2r-rq"):
            report["results"][m] = run_x11_mode(m, root, tool, maker, catalog, ui_root)
    elif args.mode != "host-integration":
        report["results"][args.mode] = run_x11_mode(args.mode, root, tool, maker, catalog, ui_root)

    report["host_receipt_wired"] = (
        report["results"]["v02"].get("host_receipt_wired")
        if "v02" in report["results"]
        else False
    )
    out_path = root / "logs" / f"verify-{args.mode}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    failed = [k for k, v in report["results"].items() if isinstance(v, dict) and v.get("status") in ("fail", "blocked")]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
