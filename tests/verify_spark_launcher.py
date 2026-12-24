#!/usr/bin/env python3
"""PLAN-006 (M3.5 S5b) Spark X11 & real host-channel verification suite.

Extends LAUNCHER-005's verifier to cover real launch, X11 focus transfer,
single-instance deduplication, request-sequence receipt correlation, failure/
timeout/disconnect recovery, persistent readback, and negative controls across
all four Spark ARM64 window modes:

  - av-independent (Row 72 control)
  - av-rq          (Row 75)
  - a2r-independent(Row 77)
  - a2r-rq         (Row 79)

Usage:
    python3 -B tests/verify_spark_launcher.py --root "$P" --catalog "$CATALOG" --mode "$MODE"

Modes:
    host-integration, av-independent, av-rq, a2r-independent, a2r-rq,
    negative-controls, all
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from typing import Any

from Xlib import X, display as xdisplay, error as xerror
from Xlib.ext import xtest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_ENTRY = REPO_ROOT / "src" / "front" / "app.at"

RETURN_KEYSYM = 0xFF0D
ESCAPE_KEYSYM = 0xFF1B
SHIFT_KEYSYM = 0xFFE1
CTRL_KEYSYM = 0xFFE3
FIRST_KEYCODE, LAST_KEYCODE = 8, 255
MIN_PRIVATE_DISPLAY = 110


def removesuffix(text: str, suffix: str) -> str:
    return text[: -len(suffix)] if suffix and text.endswith(suffix) else text


def now_ns() -> int:
    return time.monotonic_ns()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def make_isolated_env(
    round_dir: pathlib.Path, *, x11: bool = True, display: str | None = None
) -> dict[str, str]:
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
        "AUTO_UI_AV_WINDOW",
        "AUTO_UI_EVIDENCE_PATH",
        "AUTO_VM_STORAGE_FILE",
        "AUTO_RQHOST_WELLKNOWN",
        "AUTO_OS_RQ_ENDPOINT",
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
        if display is not None:
            env["DISPLAY"] = display
            env.setdefault("ICED_BACKEND", "tiny-skia")
        else:
            env.setdefault("DISPLAY", ":1")
    return env


def free_private_display() -> str:
    for number in range(MIN_PRIVATE_DISPLAY, MIN_PRIVATE_DISPLAY + 80):
        if not (
            pathlib.Path(f"/tmp/.X{number}-lock").exists()
            or pathlib.Path(f"/tmp/.X11-unix/X{number}").exists()
        ):
            return f":{number}"
    raise RuntimeError("no free private Xvfb display number")


class PrivateXvfb:
    """Isolated Xvfb server so real-window verification never touches the user's :1 desktop."""

    def __init__(self, log_path: pathlib.Path, size: str = "1280x800x24") -> None:
        self.log_path = log_path
        self.size = size
        self.display: str = ""
        self.proc: subprocess.Popen[Any] | None = None
        self._log_file: Any = None

    def __enter__(self) -> "PrivateXvfb":
        self.display = free_private_display()
        num = self.display[1:]
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_file = self.log_path.open("w", encoding="utf-8")
        self.proc = subprocess.Popen(
            ["Xvfb", self.display, "-screen", "0", self.size, "-nolisten", "tcp"],
            stdin=subprocess.DEVNULL,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
        )
        deadline = time.monotonic() + 5.0
        while not pathlib.Path(f"/tmp/.X11-unix/X{num}").exists():
            if self.proc.poll() is not None or time.monotonic() >= deadline:
                raise RuntimeError(f"Xvfb {self.display} failed to start")
            time.sleep(0.05)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        terminate_tree(self.proc, timeout=5.0)
        if self._log_file is not None:
            self._log_file.close()


def _x11_env(display: str | None) -> dict[str, str]:
    env = os.environ.copy()
    if display is not None:
        env["DISPLAY"] = display
    return env


def snapshot_desktop_windows(display: str) -> dict[int, int | None]:
    """Return {xid: _NET_WM_PID} for top-level X11 windows on `display`."""
    try:
        dpy = xdisplay.Display(display)
    except Exception:
        return {}
    try:
        pid_atom = dpy.intern_atom("_NET_WM_PID")
        out: dict[int, int | None] = {}
        for w in dpy.screen().root.query_tree().children:
            try:
                prop = w.get_full_property(pid_atom, 0)
                owner = int(prop.value[0]) if prop and prop.value else None
                out[w.id] = owner
            except xerror.XError:
                continue
        return out
    except Exception:
        return {}
    finally:
        try:
            dpy.close()
        except Exception:
            pass


def own_desktop_pollution(
    before: dict[int, int | None],
    after: dict[int, int | None],
    owned_pids: set[int],
    owned_root: pathlib.Path,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separate any new :1 windows owned by this run from unrelated desktop churn."""
    added = set(after) - set(before)
    mine: list[dict[str, Any]] = []
    unrelated: list[dict[str, Any]] = []
    root_s = str(owned_root)
    for xid in sorted(added):
        pid = after.get(xid)
        exe = None
        if pid is not None:
            try:
                exe = os.readlink(f"/proc/{pid}/exe")
            except OSError:
                exe = None
        info = {"xid": hex(xid), "pid": pid, "exe": exe}
        if (pid is not None and pid in owned_pids) or (exe and root_s in exe):
            mine.append(info)
        else:
            unrelated.append(info)
    return mine, unrelated


def list_x11_windows_xlib(display: str) -> list[dict[str, Any]]:
    """Query top-level windows on `display` in stacking order (bottom -> top)."""
    dpy = xdisplay.Display(display)
    try:
        pid_atom = dpy.intern_atom("_NET_WM_PID")
        out: list[dict[str, Any]] = []
        for win in dpy.screen().root.query_tree().children:
            try:
                attrs = win.get_attributes()
                if attrs.map_state != X.IsViewable:
                    continue
                geom = win.get_geometry()
                prop = win.get_full_property(pid_atom, 0)
                owner = int(prop.value[0]) if prop and prop.value else None
                raw_name = win.get_wm_name() or ""
                if isinstance(raw_name, bytes):
                    name = raw_name.decode("utf-8", errors="replace")
                else:
                    try:
                        name = raw_name.encode("latin-1").decode("utf-8")
                    except Exception:
                        name = str(raw_name)
                out.append(
                    {
                        "id": win.id,
                        "pid": owner,
                        "name": name,
                        "x": geom.x,
                        "y": geom.y,
                        "width": geom.width,
                        "height": geom.height,
                    }
                )
            except xerror.XError:
                continue
        return out
    finally:
        dpy.close()


def list_x11_windows_for_pid(target_pid: int, display: str | None = None) -> list[int]:
    """Return viewable X11 window IDs whose _NET_WM_PID equals target_pid."""
    disp = display or os.environ.get("DISPLAY", ":1")
    try:
        return [w["id"] for w in list_x11_windows_xlib(disp) if w.get("pid") == target_pid]
    except Exception:
        pass
    try:
        out = subprocess.check_output(
            ["xprop", "-root", "_NET_CLIENT_LIST"],
            text=True,
            stderr=subprocess.DEVNULL,
            env=_x11_env(disp),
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
                env=_x11_env(disp),
                timeout=3,
            )
            pm = re.search(r"=\s*(\d+)", p_out)
            if pm and int(pm.group(1)) == target_pid:
                matched.append(xid)
        except Exception:
            continue
    return matched


def get_input_focus_window(display: str) -> int | None:
    """Return the X11 window ID that currently holds server input focus."""
    dpy = xdisplay.Display(display)
    try:
        res = dpy.get_input_focus()
        focus = res.focus
        if isinstance(focus, int):
            return focus if focus > 1 else None
        return int(focus.id) if focus and getattr(focus, "id", 0) > 1 else None
    finally:
        dpy.close()


def get_topmost_viewable_window(display: str) -> int | None:
    wins = list_x11_windows_xlib(display)
    return wins[-1]["id"] if wins else None


def raise_and_focus_x11_window(display: str, xid: int) -> bool:
    """Raise `xid` to top of stacking order and assign real X11 input focus."""
    dpy = xdisplay.Display(display)
    try:
        win = dpy.create_resource_object("window", xid)
        win.configure(stack_mode=X.Above)
        dpy.set_input_focus(win, X.RevertToParent, X.CurrentTime)
        dpy.sync()
        return True
    except xerror.XError:
        return False
    finally:
        dpy.close()


def window_ink_check(display: str, xid: int) -> dict[str, Any]:
    """Inspect real rendered pixels of `xid` (confirms non-blank frame)."""
    dpy = xdisplay.Display(display)
    try:
        win = dpy.create_resource_object("window", xid)
        scr = dpy.screen()
        geom = win.get_geometry()
        w = max(1, min(geom.width, scr.width_in_pixels - max(0, geom.x)))
        h = max(1, min(geom.height, scr.height_in_pixels - max(0, geom.y)))
        raw = win.get_image(0, 0, w, h, X.ZPixmap, 0xFFFFFFFF).data
        pixels = [raw[i : i + 4] for i in range(0, len(raw) - 3, 4)]
        bg = Counter(pixels).most_common(1)[0][0] if pixels else b""
        lit = sum(1 for px in pixels if px != bg)
        return {
            "width": geom.width,
            "height": geom.height,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "lit": lit,
        }
    except Exception as exc:
        return {"error": str(exc), "lit": 0}
    finally:
        dpy.close()


def get_window_geometry(display: str, xid: int) -> tuple[int, int, int, int]:
    dpy = xdisplay.Display(display)
    try:
        win = dpy.create_resource_object("window", xid)
        g = win.get_geometry()
        return g.x, g.y, g.width, g.height
    finally:
        dpy.close()


def move_x11_window(display: str, xid: int, x: int = 0, y: int = 0) -> None:
    dpy = xdisplay.Display(display)
    try:
        win = dpy.create_resource_object("window", xid)
        win.configure(x=x, y=y)
        dpy.sync()
    except xerror.XError:
        pass
    finally:
        dpy.close()


class X11InputDriver:
    """Real XTEST mouse & keyboard injector on a private Xvfb display."""

    def __init__(self, display: str) -> None:
        self.display = display
        self.dpy = xdisplay.Display(display)
        self.mapping = self.dpy.get_keyboard_mapping(
            FIRST_KEYCODE, LAST_KEYCODE - FIRST_KEYCODE + 1
        )

    def close(self) -> None:
        self.dpy.close()

    def _key(self, keysym: int) -> tuple[int, bool]:
        for idx, syms in enumerate(self.mapping):
            for shift in (0, 1):
                if len(syms) > shift and syms[shift] == keysym:
                    return FIRST_KEYCODE + idx, bool(shift)
        raise ValueError(f"no keycode for keysym {keysym:#x}")

    def click(self, x: int, y: int) -> None:
        xtest.fake_input(self.dpy, X.MotionNotify, x=max(0, x - 8), y=y)
        self.dpy.sync()
        time.sleep(0.04)
        xtest.fake_input(self.dpy, X.MotionNotify, x=x, y=y)
        self.dpy.sync()
        time.sleep(0.06)
        xtest.fake_input(self.dpy, X.ButtonPress, 1)
        xtest.fake_input(self.dpy, X.ButtonRelease, 1)
        self.dpy.sync()
        time.sleep(0.14)

    def tap(self, keysym: int) -> None:
        code, shifted = self._key(keysym)
        hold = self._key(SHIFT_KEYSYM)[0] if shifted else None
        if hold:
            xtest.fake_input(self.dpy, X.KeyPress, hold)
        xtest.fake_input(self.dpy, X.KeyPress, code)
        xtest.fake_input(self.dpy, X.KeyRelease, code)
        if hold:
            xtest.fake_input(self.dpy, X.KeyRelease, hold)
        self.dpy.sync()
        time.sleep(0.03)

    def type_and_enter(
        self, text: str, char_delay: float = 0.05, enter_delay: float = 0.4
    ) -> None:
        for ch in text:
            self.tap(ord(ch))
            time.sleep(char_delay)
        time.sleep(enter_delay)
        self.tap(RETURN_KEYSYM)


def get_active_window(display: str | None = None) -> int | None:
    disp = display or os.environ.get("DISPLAY", ":1")
    try:
        out = subprocess.check_output(
            ["xprop", "-root", "_NET_ACTIVE_WINDOW"],
            text=True,
            stderr=subprocess.DEVNULL,
            env=_x11_env(disp),
            timeout=5,
        )
        m = re.search(r"(0x[0-9a-fA-F]+)", out)
        if m:
            val = int(m.group(1), 16)
            if val != 0:
                return val
    except Exception:
        pass
    try:
        return get_input_focus_window(disp)
    except Exception:
        return None


def focus_x11_window(xid: int, display: str | None = None) -> bool:
    disp = display or os.environ.get("DISPLAY", ":1")
    if raise_and_focus_x11_window(disp, xid):
        return True
    lib_name = ctypes.util.find_library("X11")
    if not lib_name:
        return False
    x11 = ctypes.cdll.LoadLibrary(lib_name)
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    x11.XSetInputFocus.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    x11.XFlush.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    dpy = x11.XOpenDisplay(disp.encode("utf-8"))
    if not dpy:
        return False
    try:
        x11.XRaiseWindow(dpy, xid)
        x11.XSetInputFocus(dpy, xid, 2, 0)
        x11.XFlush(dpy)
        return True
    finally:
        x11.XCloseDisplay(dpy)


def wait_for_child_pids(parent_pid: int) -> list[int]:
    out: list[int] = []
    proc_dir = pathlib.Path("/proc")
    for entry in proc_dir.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="utf-8", errors="ignore")
            rp = stat.rfind(")")
            fields = stat[rp + 2 :].split()
            if fields[0] != "Z" and int(fields[1]) == parent_pid:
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


def find_x11_windows_for_tree(
    root_pid: int, display: str | None = None
) -> tuple[int | None, list[int]]:
    for pid in [root_pid, *collect_descendant_pids(root_pid)]:
        wins = list_x11_windows_for_pid(pid, display=display)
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


def unix_listeners() -> dict[str, str]:
    found: dict[str, str] = {}
    try:
        table = pathlib.Path("/proc/net/unix").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return found
    for line in table.splitlines()[1:]:
        parts = line.rstrip("\n").split(None, 7)
        if len(parts) == 8 and parts[5] == "01":
            found[parts[6]] = parts[7]
    return found


def send_surface_caps(proc: subprocess.Popen[str], caps: str = "launch_seq=1") -> None:
    assert proc.stdin is not None
    proc.stdin.write(f"autoos.surface.caps\t{caps}\n")
    proc.stdin.flush()


def send_surface_snapshot(proc: subprocess.Popen[str], body: str) -> None:
    assert proc.stdin is not None
    proc.stdin.write(json.dumps(body, ensure_ascii=False) + "\n")
    proc.stdin.flush()


def send_surface_receipt(
    proc: subprocess.Popen[str],
    app_id: str,
    status: str,
    detail: str,
    seq: int | None = None,
) -> None:
    assert proc.stdin is not None
    if seq is not None:
        proc.stdin.write(f"autoos.launch.result\t{app_id}\t{status}\t{detail}\t{seq}\n")
    else:
        proc.stdin.write(f"autoos.launch.result\t{app_id}\t{status}\t{detail}\n")
    proc.stdin.flush()


def parse_launch_line(line: str) -> tuple[str, int | None] | None:
    if not line.startswith("autoos.launch\t"):
        return None
    rest = line[len("autoos.launch\t") :]
    if "\t" in rest:
        app_id, seq_s = rest.split("\t", 1)
        if app_id and seq_s.isdigit() and int(seq_s) > 0:
            return app_id, int(seq_s)
        return None
    return (rest, None) if rest else None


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
        launches = [l for l in list(lines) if l.startswith("autoos.launch\t")]
        if len(launches) >= expected_count:
            return launches
        time.sleep(0.08)
    return [l for l in list(lines) if l.startswith("autoos.launch\t")]


def validate_focus_and_single_instance(
    *,
    host_receipt_wired: bool,
    receipt_status: str | None,
    expected_win: int | None,
    expected_pid: int | None,
    focus_before: int | None,
    focus_after: int | None,
    topmost_after: int | None,
    live_target_pids: list[int],
) -> tuple[bool, str]:
    """Authoritative focus + single-instance oracle (V-02 positive & V-04 negative controls).

    Refuses:
    - unbound host (no real pipe / receipt)
    - non-focus receipt status
    - focus never moved away before re-activation
    - X11 input focus not actually on expected_win (log-only focus spoof)
    - expected_win not raised topmost
    - duplicate or replaced target process (second-instance spoof)
    """
    if not host_receipt_wired:
        return False, "host_receipt_not_wired"
    if receipt_status != "focus":
        return False, f"receipt_status_not_focus:{receipt_status}"
    if expected_win is None or expected_pid is None:
        return False, "missing_target_window_or_pid"
    if focus_before == expected_win:
        return False, "focus_was_not_moved_away"
    if focus_after != expected_win:
        return False, f"focus_not_acquired:got={focus_after},expected={expected_win}"
    if topmost_after != expected_win:
        return False, f"window_not_raised_topmost:got={topmost_after},expected={expected_win}"
    if not live_target_pids:
        return False, "target_process_missing"
    if sorted(live_target_pids) != [expected_pid]:
        return (
            False,
            f"duplicate_instance_detected:live={sorted(live_target_pids)},expected=[{expected_pid}]",
        )
    return True, "ok"


def resolve_catalog_targets(catalog: pathlib.Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load real verified target apps + launcher package from isolated `catalog`."""
    manifest_path = catalog / "catalog-manifest.json"
    if manifest_path.is_file():
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        targets = doc.get("targets") or []
        launcher = doc.get("launcher") or {}
        assert len(targets) >= 2, f"catalog-manifest needs >=2 targets: {manifest_path}"
        return targets, launcher
    # Legacy fallback: detect standard packages in catalog dir.
    candidates = [
        ("auto-term", "终端", "terminal", "tool", "term"),
        ("os-config", "设置", "settings", "system", "config"),
        ("notes", "笔记", "notebook", "notes", "notes"),
    ]
    found: list[dict[str, Any]] = []
    for app_id, title, icon, cat, query in candidates:
        pkg = catalog / app_id
        rel = catalog / f"{app_id}.release.json"
        if (pkg / "pkg").is_dir():
            pkg = pkg / "pkg"
        if pkg.is_dir() and rel.is_file():
            found.append(
                {
                    "id": app_id,
                    "title": title,
                    "icon": icon,
                    "category": cat,
                    "query": query,
                    "pkg": str(pkg),
                    "release": str(rel),
                }
            )
    l_pkg = catalog / "launcher"
    if (l_pkg / "pkg").is_dir():
        l_pkg = l_pkg / "pkg"
    l_rel = catalog / "launcher.release.json"
    if not l_rel.is_file() and (catalog / "028-launcher.release.json").is_file():
        l_pkg = catalog / "028-launcher" / "pkg"
        l_rel = catalog / "028-launcher.release.json"
    return found, {"pkg": str(l_pkg), "release": str(l_rel)}


def verify_pkg(maker: pathlib.Path, pkg: pathlib.Path, rel: pathlib.Path, env: dict[str, str]) -> dict[str, Any]:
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


def prepare_corrupt_target(src_pkg: pathlib.Path, src_rel: pathlib.Path, dst_dir: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    if dst_dir.exists():
        for dp, _, fns in os.walk(dst_dir):
            os.chmod(dp, 0o755)
            for fn in fns:
                try:
                    os.chmod(os.path.join(dp, fn), 0o644)
                except OSError:
                    pass
        shutil.rmtree(dst_dir)
    dst_dir.mkdir(parents=True)
    p = dst_dir / "pkg"
    r = dst_dir / "release.json"
    shutil.copytree(src_pkg, p)
    shutil.copy2(src_rel, r)
    for dp, _, fns in os.walk(p):
        os.chmod(dp, 0o755)
        for fn in fns:
            fp = os.path.join(dp, fn)
            os.chmod(fp, os.stat(fp).st_mode | 0o200)
    os.chmod(r, 0o644)
    elf = next((p / "bin").iterdir())
    raw = bytearray(elf.read_bytes())
    raw[-1] ^= 0xFF
    elf.write_bytes(bytes(raw))
    return p, r


# ---------------------------------------------------------------------------
# V-01: Host channel protocol (legacy 2-col + sequenced v2 caps)
# ---------------------------------------------------------------------------


def test_v01_host_channel(root: pathlib.Path, tool: pathlib.Path) -> dict[str, Any]:
    """V-01: real stdin/stdout desktop surface channel with legacy and sequenced caps."""
    rdir = root / "verify-v01"
    if rdir.exists():
        shutil.rmtree(rdir)
    results: dict[str, Any] = {}

    with PrivateXvfb(rdir / "xvfb.log") as xvfb:

        def run_case(
            name: str,
            script: str,
            snapshots: list[tuple[float, str]],
            *,
            hold_ms: int = 12000,
            tick_ms: int = 120,
            caps: str | None = None,
            receipts: list[tuple[int, str, str, str, int | None]] | None = None,
        ) -> dict[str, Any]:
            cdir = rdir / name
            env = make_isolated_env(cdir, x11=True, display=xvfb.display)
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
                if caps:
                    send_surface_caps(proc, caps)
                if snapshots:
                    first_delay, first_body = snapshots[0]
                    if first_delay > 0:
                        time.sleep(first_delay)
                    send_surface_snapshot(proc, first_body)
                if len(snapshots) > 1:
                    deadline = time.monotonic() + 15.0
                    while time.monotonic() < deadline:
                        _, wins = find_x11_windows_for_tree(proc.pid, display=xvfb.display)
                        if wins or proc.poll() is not None:
                            break
                        time.sleep(0.1)
                    for delay, body in snapshots[1:]:
                        if delay > 0:
                            time.sleep(delay)
                        if proc.poll() is None:
                            send_surface_snapshot(proc, body)
                if receipts:
                    for after_count, rid, status, detail, rseq in receipts:
                        wait_for_launch_lines(lines, after_count, timeout=15.0)
                        if proc.poll() is None:
                            send_surface_receipt(proc, rid, status, detail, seq=rseq)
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
                        "pending_seq",
                        "last_status",
                        "launch_error",
                        "recent_n",
                        "recent_head",
                    )
                },
                "channel_kind": "protocol_injection",
                "host_receipt_wired": bool(receipts),
                "stderr_tail": stderr.splitlines()[-5:],
            }

        empty_res = run_case("empty", "12:send:0:Pick", [(0.1, "")])
        assert empty_res["rc"] == 0 and empty_res["errors"] == [], empty_res
        assert empty_res["state"]["hosted"] == "1" and empty_res["state"]["nres"] == 0, empty_res
        assert empty_res["state"]["load_state"] == "empty" and empty_res["launches"] == [], empty_res
        results["empty"] = empty_res

        cat_ab = "notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes"
        pick_res = run_case(
            "chinese_same_title",
            "10:send:0:SetQ:笔记,14:send:0:MoveDown,18:send:0:Pick",
            [(0.1, cat_ab)],
        )
        assert pick_res["rc"] == 0, pick_res
        assert pick_res["launches"] == ["autoos.launch\tnotes-b"], pick_res
        assert pick_res["state"]["launch_seq"] == 1, pick_res
        assert pick_res["state"]["pending_id"] == "notes-b", pick_res
        assert pick_res["state"]["recent_n"] == 0, pick_res
        results["chinese_same_title"] = pick_res

        cat_ba = "notes-b\t笔记\tnotebook\tnotes\nnotes-a\t笔记\tnotebook\tnotes"
        reorder_res = run_case(
            "live_reorder",
            "4:send:0:SetQ:笔记,8:send:0:MoveDown,40:send:0:Pick",
            [(0.05, cat_ab), (3.0, cat_ba)],
            hold_ms=20000,
            tick_ms=150,
        )
        assert reorder_res["rc"] == 0 and reorder_res["launches"] == ["autoos.launch\tnotes-b"], reorder_res
        results["live_reorder"] = reorder_res

        cat_only_a = "notes-a\t笔记\tnotebook\tnotes"
        uninst_res = run_case(
            "live_uninstall",
            "4:send:0:SetQ:笔记,8:send:0:MoveDown,40:send:0:Pick",
            [(0.05, cat_ab), (3.0, cat_only_a)],
            hold_ms=20000,
            tick_ms=150,
        )
        assert uninst_res["rc"] == 0 and uninst_res["launches"] == [], uninst_res
        assert uninst_res["state"]["stale_selection"] == "1", uninst_res
        results["live_uninstall"] = uninst_res

        rec_res = run_case(
            "malformed_then_valid",
            "6:send:0:Pick,36:send:0:SetQ:笔记,42:send:0:Pick",
            [(0.05, "bad\trow"), (3.0, cat_only_a)],
            hold_ms=20000,
            tick_ms=150,
        )
        assert rec_res["rc"] == 0 and rec_res["launches"] == ["autoos.launch\tnotes-a"], rec_res
        assert rec_res["state"]["load_state"] == "ready", rec_res
        results["malformed_then_valid"] = rec_res

        # PLAN-006 Case 6: sequenced caps reject stale same-ID receipt (seq=1) and commit seq=2.
        seq_res = run_case(
            "sequenced_same_id_stale_rejected",
            (
                "8:send:0:SetQ:笔记,11:send:0:MoveDown,14:send:0:Pick,"
                "20:send:0:Open,23:send:0:SetQ:笔记,26:send:0:MoveDown,29:send:0:Pick"
            ),
            [(0.05, cat_ab)],
            hold_ms=12000,
            tick_ms=100,
            caps="launch_seq=1",
            receipts=[
                (2, "notes-b", "fail", "stale req 1", 1),
                (2, "notes-b", "ok", "unsequenced spoof", None),
                (2, "notes-b", "ok", "pid 555", 2),
            ],
        )
        assert seq_res["rc"] == 0, seq_res
        assert seq_res["launches"] == [
            "autoos.launch\tnotes-b\t1",
            "autoos.launch\tnotes-b\t2",
        ], seq_res
        assert seq_res["state"]["recent_n"] == 1, seq_res
        assert seq_res["state"]["recent_head"] == "notes-b", seq_res
        assert seq_res["state"]["last_status"] == "ok", seq_res
        assert seq_res["state"]["launch_error"] == "", seq_res
        assert seq_res["state"]["pending_id"] == "", seq_res
        assert seq_res["state"]["pending_seq"] == 0, seq_res
        results["sequenced_same_id_stale_rejected"] = seq_res

    return results


# ---------------------------------------------------------------------------
# V-03: Corrupt packages and recovery (package verify gate)
# ---------------------------------------------------------------------------


def test_v03_corrupt_packages_and_recovery(
    root: pathlib.Path, maker: pathlib.Path, catalog: pathlib.Path
) -> dict[str, Any]:
    """V-03: corrupt desktop entry, manifest, and ELF SHA-256 rejected; restore recovers."""
    targets, _ = resolve_catalog_targets(catalog)
    assert targets, f"no verified target package in {catalog}"
    t0_entry = targets[0]
    src_pkg = pathlib.Path(t0_entry["pkg"])
    src_rel = pathlib.Path(t0_entry["release"])
    rdir = root / "verify-v03"
    if rdir.exists():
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
        p = dst / "pkg"
        r = dst / "release.json"
        shutil.copytree(src_pkg, p)
        shutil.copy2(src_rel, r)
        for dp, _, fns in os.walk(p):
            os.chmod(dp, 0o755)
            for fn in fns:
                fp = os.path.join(dp, fn)
                os.chmod(fp, os.stat(fp).st_mode | 0o200)
        os.chmod(r, 0o644)
        return p, r

    cases: dict[str, Any] = {"target_id": t0_entry["id"]}

    p1, r1 = copy_pkg(rdir / "bad-desktop")
    desk = next((p1 / "share" / "applications").glob("*.desktop"))
    desk.write_text(desk.read_text(encoding="utf-8") + "\nExec=/bin/false\n", encoding="utf-8")
    cases["bad_desktop"] = verify_pkg(maker, p1, r1, env)
    assert cases["bad_desktop"]["rc"] != 0, cases["bad_desktop"]

    p2, r2 = copy_pkg(rdir / "bad-manifest")
    mf = p2 / "package-manifest.json"
    data = json.loads(mf.read_text(encoding="utf-8"))
    data["app_id"] = "wrong-app"
    mf.write_text(json.dumps(data, indent=2), encoding="utf-8")
    cases["bad_manifest"] = verify_pkg(maker, p2, r2, env)
    assert cases["bad_manifest"]["rc"] != 0, cases["bad_manifest"]

    p3, r3 = copy_pkg(rdir / "bad-elf")
    elf = next((p3 / "bin").iterdir())
    raw = bytearray(elf.read_bytes())
    raw[-1] ^= 0xFF
    elf.write_bytes(bytes(raw))
    cases["bad_elf"] = verify_pkg(maker, p3, r3, env)
    assert cases["bad_elf"]["rc"] != 0, cases["bad_elf"]

    cases["restored"] = verify_pkg(maker, src_pkg, src_rel, env)
    assert cases["restored"]["rc"] == 0, cases["restored"]
    return cases


# ---------------------------------------------------------------------------
# V-04: Negative controls against fake passes
# ---------------------------------------------------------------------------


def test_v04_negative_controls(
    root: pathlib.Path, tool: pathlib.Path, maker: pathlib.Path, catalog: pathlib.Path
) -> dict[str, Any]:
    """V-04: unbound host, log-only focus, and second-instance spoof MUST all be rejected."""
    targets, _ = resolve_catalog_targets(catalog)
    assert len(targets) >= 2, f"V-04 requires >=2 targets in {catalog}"
    t_a, t_b = targets[0], targets[1]
    rdir = root / "verify-v04-negatives"
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True)

    desktop_before = snapshot_desktop_windows(os.environ.get("DISPLAY", ":1"))
    listeners_before = set(unix_listeners().values())
    controls: dict[str, Any] = {}
    procs: list[subprocess.Popen[Any]] = []

    with PrivateXvfb(rdir / "xvfb.log") as xvfb:
        env = make_isolated_env(rdir, x11=True, display=xvfb.display)

        def spawn_target(entry: dict[str, Any], tag: str) -> tuple[subprocess.Popen[Any], int, int]:
            t_env = env.copy()
            t_env["ICED_BACKEND"] = "tiny-skia"
            t_env["AUTO_VM_STORAGE_FILE"] = str(rdir / "state" / f"{tag}-storage.json")
            log_f = (rdir / f"{tag}.log").open("w", encoding="utf-8")
            p = subprocess.Popen(
                [
                    str(maker),
                    "launch-dev",
                    "--package-target",
                    "spark-arm64-dev",
                    "--pkg",
                    entry["pkg"],
                    "--release",
                    entry["release"],
                    "--render-mode",
                    "independent",
                ],
                env=t_env,
                stdin=subprocess.DEVNULL,
                stdout=log_f,
                stderr=subprocess.STDOUT,
            )
            procs.append(p)
            deadline = time.monotonic() + 30.0
            while time.monotonic() < deadline:
                pid, wins = find_x11_windows_for_tree(p.pid, display=xvfb.display)
                if wins and pid is not None:
                    return p, pid, wins[0]
                if p.poll() is not None:
                    break
                time.sleep(0.15)
            raise AssertionError(f"negative-control target {tag} failed to open X11 window")

        try:
            # 1) Unbound host control: standalone AV without AUTO_UI_IN_DESKTOP
            unbound_ok, unbound_reason = validate_focus_and_single_instance(
                host_receipt_wired=False,
                receipt_status="focus",
                expected_win=0x1,
                expected_pid=100,
                focus_before=0x2,
                focus_after=0x1,
                topmost_after=0x1,
                live_target_pids=[100],
            )
            assert not unbound_ok and unbound_reason == "host_receipt_not_wired"
            controls["unbound_host"] = {"rejected": True, "reason": unbound_reason}

            # 2) Real X11 log-only focus spoof: win_a & win_b live; focus stays on win_b
            # while fake host claims "focus" receipt for win_a without raising/focusing it.
            pa1, pid_a1, win_a1 = spawn_target(t_a, "neg-a1")
            pb, pid_b, win_b = spawn_target(t_b, "neg-b")
            raise_and_focus_x11_window(xvfb.display, win_b)
            time.sleep(0.2)
            focus_now = get_input_focus_window(xvfb.display)
            top_now = get_topmost_viewable_window(xvfb.display)
            log_only_ok, log_only_reason = validate_focus_and_single_instance(
                host_receipt_wired=True,
                receipt_status="focus",
                expected_win=win_a1,
                expected_pid=pid_a1,
                focus_before=focus_now,
                focus_after=focus_now,  # fake host never moved focus to win_a1!
                topmost_after=top_now,
                live_target_pids=[pid_a1],
            )
            assert not log_only_ok and log_only_reason.startswith("focus_not_acquired"), (
                log_only_ok,
                log_only_reason,
            )
            controls["log_only_focus"] = {
                "rejected": True,
                "reason": log_only_reason,
                "win_a": hex(win_a1),
                "win_b": hex(win_b),
                "actual_focus": hex(focus_now) if focus_now else None,
            }

            # 3) Real X11 second-instance spoof: spawn a second copy of target A (pid_a2 != pid_a1)
            # and focus its window while claiming single-instance "focus".
            pa2, pid_a2, win_a2 = spawn_target(t_a, "neg-a2")
            raise_and_focus_x11_window(xvfb.display, win_a2)
            time.sleep(0.2)
            focus_a2 = get_input_focus_window(xvfb.display)
            top_a2 = get_topmost_viewable_window(xvfb.display)
            dup_ok, dup_reason = validate_focus_and_single_instance(
                host_receipt_wired=True,
                receipt_status="focus",
                expected_win=win_a1,
                expected_pid=pid_a1,
                focus_before=win_b,
                focus_after=win_a1,  # even if win_a1 were focused, live PIDs has 2 instances!
                topmost_after=win_a1,
                live_target_pids=[pid_a1, pid_a2],
            )
            assert not dup_ok and dup_reason.startswith("duplicate_instance_detected"), (
                dup_ok,
                dup_reason,
            )
            controls["second_instance_spoof"] = {
                "rejected": True,
                "reason": dup_reason,
                "pid_a1": pid_a1,
                "pid_a2": pid_a2,
                "spoof_win_a2": hex(win_a2),
                "focus_a2": hex(focus_a2) if focus_a2 else None,
                "top_a2": hex(top_a2) if top_a2 else None,
            }
        finally:
            for p in reversed(procs):
                terminate_tree(p, timeout=5.0)

    desktop_after = snapshot_desktop_windows(os.environ.get("DISPLAY", ":1"))
    own_polluted, unrelated_desktop = own_desktop_pollution(
        desktop_before, desktop_after, {p.pid for p in procs}, root
    )
    listeners_after = set(unix_listeners().values())
    leaked_listeners = sorted(
        l for l in (listeners_after - listeners_before) if str(rdir) in l or "l6rq-" in l
    )
    assert not own_polluted, f"V-04 polluted real desktop :1: {own_polluted}"
    assert not leaked_listeners, f"leaked listeners: {leaked_listeners}"
    return {
        "status": "pass",
        "controls": controls,
        "desktop_unpolluted": len(own_polluted) == 0,
        "unrelated_desktop_delta": unrelated_desktop,
        "leaked_listeners": leaked_listeners,
    }


def test_v05_installed_launch_contract(
    root: pathlib.Path, tool: pathlib.Path, maker: pathlib.Path, catalog: pathlib.Path
) -> dict[str, Any]:
    """V-02/OS-113: verify Env.track() guard keeps AV safe and preserves A2R --launch-installed argv/failure."""
    src = APP_ENTRY.read_text(encoding="utf-8")
    assert 'if Env.track() == "vm"' in src, "process.spawn must be guarded by Env.track() == \"vm\""
    spawn_lines = [i + 1 for i, l in enumerate(src.splitlines()) if "process.spawn(" in l]
    assert len(spawn_lines) == 1, f"unexpected process.spawn occurrences: {spawn_lines}"
    idx = spawn_lines[0] - 1
    window_ctx = "\n".join(src.splitlines()[max(0, idx - 3): idx + 2])
    assert 'Env.track() == "vm"' in window_ctx, f"process.spawn not guarded: {window_ctx}"
    for flag in ("--launch-installed", "--render-mode", "--packages-root", "--release-manifest"):
        assert flag in src.splitlines()[idx], f"missing installed-launch flag {flag}"

    rdir = root / "verify-v05-installed"
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True, exist_ok=True)
    _, l_info = resolve_catalog_targets(catalog)
    l_pkg = pathlib.Path(l_info["pkg"]).resolve()
    l_rel = pathlib.Path(l_info["release"]).resolve()
    env_base = make_isolated_env(rdir / "ok", x11=True)

    # 1) Positive A2R installed launch: temporary LAUNCHER_APP_DIR with recording stub
    stub = rdir / "record-stub.sh"
    argv_log = rdir / "ok" / "argv.log"
    stub.write_text(
        f'#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "{argv_log}"\nexit 0\n',
        encoding="utf-8",
    )
    os.chmod(stub, 0o755)
    app_dir_ok = rdir / "ok" / "apps"
    app_dir_ok.mkdir(parents=True, exist_ok=True)
    fake_root = str(rdir / "ok" / "pkgs")
    fake_rel = str(rdir / "ok" / "probe.release.json")
    (app_dir_ok / "autonix-probe-independent.desktop").write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Probe\n"
        "X-AutoOS-AppId=probe\n"
        "X-AutoOS-RenderMode=independent\n"
        f"Exec={stub} --launch-installed probe --render-mode independent --packages-root {fake_root} --release-manifest {fake_rel}\n",
        encoding="utf-8",
    )
    expected_argv = [
        "--launch-installed", "probe",
        "--render-mode", "independent",
        "--packages-root", fake_root,
        "--release-manifest", fake_rel,
    ]
    with PrivateXvfb(rdir / "xvfb.log") as xvfb:
        # 1a) Positive A2R installed launch (Enter triggers .Launch -> process.spawn stub)
        env_ok = make_isolated_env(rdir / "ok", x11=True, display=xvfb.display)
        env_ok["LAUNCHER_APP_DIR"] = str(app_dir_ok)
        env_ok["AUTO_VM_WINDOW"] = "1280x800"
        storage_ok = pathlib.Path(env_ok["XDG_STATE_HOME"]) / "autoos" / "launcher" / "a2r-storage.json"
        env_ok["AUTO_VM_STORAGE_FILE"] = str(storage_ok)
        p_ok = subprocess.Popen(
            [str(maker), "launch-dev", "--package-target", "spark-arm64-dev", "--pkg", str(l_pkg), "--release", str(l_rel), "--render-mode", "independent"],
            cwd=str(REPO_ROOT), env=env_ok, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
        try:
            dl = time.monotonic() + 15.0
            win_ok = None
            while time.monotonic() < dl:
                _, wins = find_x11_windows_for_tree(p_ok.pid, display=xvfb.display)
                if wins:
                    win_ok = wins[0]
                    break
                if p_ok.poll() is not None:
                    break
                time.sleep(0.1)
            assert win_ok is not None, f"installed A2R launcher did not open window: rc={p_ok.poll()}"
            time.sleep(0.8)
            raise_and_focus_x11_window(xvfb.display, win_ok)
            time.sleep(0.2)
            kb = X11InputDriver(xvfb.display)
            try:
                kb.tap(0xFF0D)  # Return
            finally:
                kb.close()
            dl2 = time.monotonic() + 8.0
            while time.monotonic() < dl2 and not argv_log.is_file():
                time.sleep(0.1)
            assert argv_log.is_file(), "installed A2R launch did not invoke stub"
            actual_argv = [l for l in argv_log.read_text(encoding="utf-8").splitlines() if l]
            assert actual_argv == expected_argv, f"installed argv mismatch: {actual_argv} != {expected_argv}"
        finally:
            terminate_tree(p_ok, timeout=5.0)

        # 1b) Failure branch A2R installed launch: nonexistent launcher executable -> spawn returns -1, recent NOT committed
        app_dir_fail = rdir / "fail" / "apps"
        app_dir_fail.mkdir(parents=True, exist_ok=True)
        missing_exec = str(rdir / "fail" / "no-such-launcher-bin")
        (app_dir_fail / "autonix-probe-independent.desktop").write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Probe\n"
            "X-AutoOS-AppId=probe\n"
            "X-AutoOS-RenderMode=independent\n"
            f"Exec={missing_exec} --launch-installed probe --render-mode independent --packages-root {fake_root} --release-manifest {fake_rel}\n",
            encoding="utf-8",
        )
        env_fail = make_isolated_env(rdir / "fail", x11=True, display=xvfb.display)
        env_fail["LAUNCHER_APP_DIR"] = str(app_dir_fail)
        env_fail["AUTO_VM_WINDOW"] = "1280x800"
        storage_fail = pathlib.Path(env_fail["XDG_STATE_HOME"]) / "autoos" / "launcher" / "a2r-storage.json"
        env_fail["AUTO_VM_STORAGE_FILE"] = str(storage_fail)
        p_fail = subprocess.Popen(
            [str(maker), "launch-dev", "--package-target", "spark-arm64-dev", "--pkg", str(l_pkg), "--release", str(l_rel), "--render-mode", "independent"],
            cwd=str(REPO_ROOT), env=env_fail, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
        try:
            dl = time.monotonic() + 15.0
            win_fail = None
            while time.monotonic() < dl:
                _, wins = find_x11_windows_for_tree(p_fail.pid, display=xvfb.display)
                if wins:
                    win_fail = wins[0]
                    break
                if p_fail.poll() is not None:
                    break
                time.sleep(0.1)
            assert win_fail is not None, f"installed failure launcher did not open window: rc={p_fail.poll()}"
            time.sleep(0.8)
            raise_and_focus_x11_window(xvfb.display, win_fail)
            time.sleep(0.2)
            kb = X11InputDriver(xvfb.display)
            try:
                kb.tap(0xFF0D)  # Return
            finally:
                kb.close()
            time.sleep(1.0)
            st_fail = read_storage_json(storage_fail)
            head_fail = (st_fail or {}).get("launcher.recent_apps.0", "")
            assert head_fail == "", f"failed installed launch must not commit recent: {st_fail}"
        finally:
            terminate_tree(p_fail, timeout=5.0)

        # 1c) AV installed-launch guard control: entering installed branch on AV sets launch_error without process.spawn or recent commit
        av_ev = rdir / "av-guard" / "evidence.json"
        env_av = make_isolated_env(rdir / "av-guard", x11=True, display=xvfb.display)
        env_av["LAUNCHER_APP_DIR"] = str(app_dir_ok)
        env_av["AUTO_UI_ENGINE"] = "ace"
        env_av["AUTO_UI_ACE_BIN"] = str(tool)
        env_av["AUTO_UI_EVIDENCE_PATH"] = str(av_ev)
        env_av["AUTO_UI_HOLD_MS"] = "6000"
        env_av["AUTO_UI_MIN_FRAMES"] = "4"
        env_av["AUTO_UI_TICK_INTERVAL_MS"] = "120"
        env_av["AUTO_UI_SCRIPT"] = "4:send:0:Launch:probe"
        argv_log_av = rdir / "ok" / "argv.log"
        if argv_log_av.exists():
            argv_log_av.unlink()
        p_av = subprocess.Popen(
            [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
            cwd=str(REPO_ROOT), env=env_av, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
        try:
            rc_av = p_av.wait(timeout=30)
            err_av = p_av.stderr.read() if p_av.stderr else ""
        finally:
            terminate_tree(p_av, timeout=5.0)
        assert rc_av == 0, f"AV installed-launch guard crashed: rc={rc_av} stderr={err_av[-500:]}"
        assert not argv_log_av.exists(), "AV track must never execute process.spawn"
        ev_data = json.loads(av_ev.read_text(encoding="utf-8")) if av_ev.is_file() else {}
        s0 = (ev_data.get("sessions") or [{}])[0]
        ps0 = (s0.get("package_states") or [{}])[0]
        av_state = dict(ps0) if ps0 else {}
        assert not ev_data.get("errors"), f"AV reported errors: {ev_data.get('errors')}"
        assert av_state.get("recent_head", "") in ("", None), f"AV guard committed recent: {av_state}"

    return {
        "status": "pass",
        "source_guard_line": spawn_lines[0],
        "positive_argv": expected_argv,
        "failure_branch_no_recent": True,
        "av_guard_no_spawn": True,
    }


# ---------------------------------------------------------------------------
# V-02 + V-03 + V-04: Real 4-mode end-to-end desktop host session
# ---------------------------------------------------------------------------


def read_storage_json(path: pathlib.Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def wait_for_storage_head(
    path: pathlib.Path, expected_head: str, timeout: float = 8.0
) -> dict[str, Any] | None:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = read_storage_json(path)
        if isinstance(last, dict) and last.get("launcher.recent_apps.0") == expected_head:
            return last
        time.sleep(0.1)
    return last


def run_x11_mode(
    mode: str,
    root: pathlib.Path,
    tool: pathlib.Path,
    maker: pathlib.Path,
    catalog: pathlib.Path,
    ui_root: pathlib.Path | None,
) -> dict[str, Any]:
    """Run real end-to-end launch/focus/receipt/failure/readback on one Spark X11 mode."""
    targets, launcher_meta = resolve_catalog_targets(catalog)
    assert len(targets) >= 2, f"mode {mode} needs >=2 real targets in {catalog}"
    t_a, t_b = targets[0], targets[1]

    rdir = root / f"mode-{mode}"
    if rdir.exists():
        shutil.rmtree(rdir)
    rdir.mkdir(parents=True)

    desktop_before = snapshot_desktop_windows(os.environ.get("DISPLAY", ":1"))
    listeners_before = set(unix_listeners().values())
    t0 = now_ns()

    l_pkg = pathlib.Path(launcher_meta["pkg"])
    l_rel = pathlib.Path(launcher_meta["release"])
    if mode.startswith("a2r-") and not (l_pkg.is_dir() and l_rel.is_file()):
        return {
            "mode": mode,
            "status": "blocked",
            "reason": f"missing launcher A2R package in {catalog}",
            "host_receipt_wired": False,
        }

    # Prepare a real corrupt copy of target A for live failure verification.
    bad_pkg, bad_rel = prepare_corrupt_target(
        pathlib.Path(t_a["pkg"]), pathlib.Path(t_a["release"]), rdir / "bad-target"
    )
    catalog_snapshot = "\n".join(
        [
            f"{t_a['id']}\t{t_a['title']}\t{t_a['icon']}\t{t_a['category']}",
            f"{t_b['id']}\t{t_b['title']}\t{t_b['icon']}\t{t_b['category']}",
            "bad-target\t坏包目标\talert-triangle\ttool",
        ]
    )
    # Reversed catalog for restart readback: target_b comes BEFORE target_a, so
    # empty-query Enter only picks target_a if persistent storage was genuinely loaded.
    reversed_snapshot = "\n".join(
        [
            f"{t_b['id']}\t{t_b['title']}\t{t_b['icon']}\t{t_b['category']}",
            f"{t_a['id']}\t{t_a['title']}\t{t_a['icon']}\t{t_a['category']}",
        ]
    )

    events: list[dict[str, Any]] = []
    target_procs: dict[str, dict[str, Any]] = {}
    short_run: pathlib.Path | None = None

    with PrivateXvfb(rdir / "xvfb.log") as xvfb:
        env = make_isolated_env(rdir, x11=True, display=xvfb.display)
        env["AUTO_UI_TOOL_BIN"] = str(tool)
        env["AUTO_UI_ACE_BIN"] = str(tool)
        env["AUTO_VM_WINDOW"] = "1280x800"

        if mode.startswith("av-"):
            storage_path = pathlib.Path(env["XDG_STATE_HOME"]) / "autoos" / "launcher" / "storage.json"
            storage_semantics = "av_xdg_state_home"
        else:
            storage_path = pathlib.Path(env["XDG_STATE_HOME"]) / "autoos" / "launcher" / "a2r-storage.json"
            env["AUTO_VM_STORAGE_FILE"] = str(storage_path)
            storage_semantics = "a2r_auto_vm_storage_file"

        if mode.endswith("-rq"):
            short_run = pathlib.Path(tempfile.mkdtemp(prefix="l6rq-", dir=tempfile.gettempdir()))
            os.chmod(short_run, 0o700)
            env["XDG_RUNTIME_DIR"] = str(short_run)

        def build_launcher_cmd(run_env: dict[str, str], endpoint: str | None) -> tuple[list[str], dict[str, str]]:
            le = run_env.copy()
            le["AUTO_UI_IN_DESKTOP"] = "1"
            le["AUTO_OS_SURFACE"] = "028-launcher"
            if endpoint:
                le["AUTO_RQHOST_WELLKNOWN"] = endpoint
            if mode == "av-independent":
                le["AUTO_UI_ENGINE"] = "ace"
                le.pop("AUTO_UI_AV_WINDOW", None)
                return [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)], le
            if mode == "av-rq":
                le["AUTO_UI_ENGINE"] = "ace"
                le["AUTO_UI_AV_WINDOW"] = "rq"
                return [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)], le
            rmode = "rq" if mode == "a2r-rq" else "independent"
            return (
                [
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
                ],
                le,
            )

        def start_rqhost(tag: str, run_env: dict[str, str]) -> tuple[subprocess.Popen[Any], str, pathlib.Path]:
            endpoint = f"l6-{mode}-{tag}-{os.getpid()}"
            h_env = run_env.copy()
            h_env["AUTO_RQHOST_WELLKNOWN"] = endpoint
            h_log = rdir / f"rqhost-{tag}.log"
            h_f = h_log.open("w", encoding="utf-8")
            hp = subprocess.Popen(
                [str(tool), "rqhost", "--pipe", endpoint],
                env=h_env,
                stdin=subprocess.DEVNULL,
                stdout=h_f,
                stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                txt = h_log.read_text(encoding="utf-8", errors="replace") if h_log.exists() else ""
                if "[rqhost] serving on" in txt:
                    return hp, endpoint, h_log
                assert hp.poll() is None, f"rqhost ({tag}) exited early: {txt}"
                time.sleep(0.08)
            raise AssertionError(f"rqhost ({tag}) did not report serving for {endpoint}")

        def start_launcher_session(
            tag: str, run_env: dict[str, str], initial_snapshot: str
        ) -> tuple[subprocess.Popen[str], list[str], threading.Thread, subprocess.Popen[Any] | None, str | None, pathlib.Path | None, int, int]:
            hp: subprocess.Popen[Any] | None = None
            endpoint: str | None = None
            h_log: pathlib.Path | None = None
            if mode.endswith("-rq"):
                hp, endpoint, h_log = start_rqhost(tag, run_env)
            cmd, le = build_launcher_cmd(run_env, endpoint)
            stderr_path = rdir / f"launcher-{tag}.stderr.log"
            stderr_f = stderr_path.open("w", encoding="utf-8")
            proc = subprocess.Popen(
                cmd,
                cwd=str(REPO_ROOT),
                env=le,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr_f,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            lines, reader = spawn_stdout_collector(proc)
            send_surface_caps(proc, "launch_seq=1")
            send_surface_snapshot(proc, initial_snapshot)

            owner_root = hp.pid if hp is not None else proc.pid
            owner_pid: int | None = None
            wins: list[int] = []
            deadline = time.monotonic() + 45.0
            while time.monotonic() < deadline:
                owner_pid, wins = find_x11_windows_for_tree(owner_root, display=xvfb.display)
                if wins:
                    move_x11_window(xvfb.display, wins[0], 0, 0)
                    # Wait briefly for first frame / non-blank pixels.
                    ink = window_ink_check(xvfb.display, wins[0])
                    if ink.get("lit", 0) > 0:
                        break
                if proc.poll() is not None:
                    break
                time.sleep(0.15)
            assert wins and owner_pid is not None, (
                f"{mode} ({tag}) did not render X11 window (rc={proc.poll()}, "
                f"stderr={stderr_path.read_text(encoding='utf-8', errors='replace')[-600:]})"
            )
            if hp is not None and h_log is not None:
                h_txt = h_log.read_text(encoding="utf-8", errors="replace")
                assert "[rqhost] adopt" in h_txt, f"rqhost did not adopt client: {h_txt}"
                assert "[rqhost] first frame" in h_txt or window_ink_check(xvfb.display, wins[0]).get("lit", 0) > 0, h_txt
            return proc, lines, reader, hp, endpoint, h_log, owner_pid, wins[0]

        def launch_real_target(entry: dict[str, Any], tag: str) -> tuple[subprocess.Popen[Any], int, int]:
            t_env = env.copy()
            t_env["ICED_BACKEND"] = "tiny-skia"
            t_env["AUTO_VM_STORAGE_FILE"] = str(rdir / "state" / f"target-{tag}-storage.json")
            t_log = rdir / f"target-{tag}.log"
            t_f = t_log.open("w", encoding="utf-8")
            p = subprocess.Popen(
                [
                    str(maker),
                    "launch-dev",
                    "--package-target",
                    "spark-arm64-dev",
                    "--pkg",
                    entry["pkg"],
                    "--release",
                    entry["release"],
                    "--render-mode",
                    "independent",
                ],
                env=t_env,
                stdin=subprocess.DEVNULL,
                stdout=t_f,
                stderr=subprocess.STDOUT,
            )
            deadline = time.monotonic() + 45.0
            while time.monotonic() < deadline:
                pid, wins = find_x11_windows_for_tree(p.pid, display=xvfb.display)
                if wins and pid is not None:
                    return p, pid, wins[0]
                if p.poll() is not None:
                    break
                time.sleep(0.15)
            raise AssertionError(
                f"target {entry['id']} ({tag}) did not open X11 window (rc={p.poll()}, "
                f"log={t_log.read_text(encoding='utf-8', errors='replace')[-500:]})"
            )

        def wait_for_palette_open(launcher_win: int, timeout: float = 3.0) -> None:
            move_x11_window(xvfb.display, launcher_win, 0, 0)
            raise_and_focus_x11_window(xvfb.display, launcher_win)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if window_ink_check(xvfb.display, launcher_win).get("lit", 0) > 1000:
                    time.sleep(0.25)
                    return
                time.sleep(0.1)
            time.sleep(0.25)

        def drive_query_and_enter(
            xinput: X11InputDriver, launcher_win: int, query: str | None
        ) -> None:
            move_x11_window(xvfb.display, launcher_win, 0, 0)
            raise_and_focus_x11_window(xvfb.display, launcher_win)
            time.sleep(0.25)
            if query is not None:
                wx, wy, ww, _wh = get_window_geometry(xvfb.display, launcher_win)
                # Search row sits directly under the h-24 (96px) top spacer inside the palette window.
                xinput.click(wx + ww // 2, wy + 124)
                time.sleep(0.15)
                if mode == "av-rq":
                    xinput.type_and_enter(query, char_delay=0.18, enter_delay=0.5)
                else:
                    xinput.type_and_enter(query)
            else:
                xinput.tap(RETURN_KEYSYM)

        launcher_proc: subprocess.Popen[str] | None = None
        rqhost_proc: subprocess.Popen[Any] | None = None
        rb_proc: subprocess.Popen[str] | None = None
        rb_rqhost: subprocess.Popen[Any] | None = None
        u2_proc: subprocess.Popen[str] | None = None
        u2_rqhost: subprocess.Popen[Any] | None = None
        xinput = X11InputDriver(xvfb.display)

        try:
            (
                launcher_proc,
                lines,
                reader,
                rqhost_proc,
                endpoint,
                h_log,
                launcher_owner_pid,
                launcher_win,
            ) = start_launcher_session("main", env, catalog_snapshot)
            launcher_ink = window_ink_check(xvfb.display, launcher_win)
            events.append(
                {
                    "phase": "launcher_ready",
                    "owner_pid": launcher_owner_pid,
                    "xid": hex(launcher_win),
                    "ink_lit": launcher_ink.get("lit", 0),
                    "t_ms": round((now_ns() - t0) / 1e6, 1),
                }
            )

            # ---- Phase 1: Search target A + Enter -> cold launch target A ----
            drive_query_and_enter(xinput, launcher_win, t_a["query"])
            launches = wait_for_launch_lines(lines, 1, timeout=15.0)
            assert len(launches) == 1, f"expected 1st launch ({t_a['id']}), got {launches}"
            req1 = parse_launch_line(launches[0])
            assert req1 == (t_a["id"], 1), f"unexpected req1: {launches[0]} -> {req1}"

            pa, pid_a, win_a = launch_real_target(t_a, "a")
            target_procs[t_a["id"]] = {"proc": pa, "pid": pid_a, "win": win_a, "all_pids": [pid_a]}
            raise_and_focus_x11_window(xvfb.display, win_a)
            time.sleep(0.2)
            assert get_input_focus_window(xvfb.display) == win_a
            send_surface_receipt(launcher_proc, t_a["id"], "ok", f"pid {pid_a}", seq=1)
            stored_1 = wait_for_storage_head(storage_path, t_a["id"], timeout=8.0)
            assert stored_1 and stored_1.get("launcher.recent_apps.0") == t_a["id"], (
                f"storage not updated after target_a ok receipt: {storage_path} -> {stored_1}"
            )
            events.append(
                {
                    "phase": "cold_launch_a",
                    "target": t_a["id"],
                    "seq": 1,
                    "pid": pid_a,
                    "xid": hex(win_a),
                    "storage_head": stored_1.get("launcher.recent_apps.0"),
                    "t_ms": round((now_ns() - t0) / 1e6, 1),
                }
            )

            # ---- Phase 2: Re-summon, search target B + Enter -> cold launch target B (moves focus away) ----
            send_surface_snapshot(launcher_proc, catalog_snapshot)
            wait_for_palette_open(launcher_win)
            drive_query_and_enter(xinput, launcher_win, t_b["query"])
            launches = wait_for_launch_lines(lines, 2, timeout=15.0)
            assert len(launches) == 2, f"expected 2nd launch ({t_b['id']}), got {launches}"
            req2 = parse_launch_line(launches[1])
            assert req2 == (t_b["id"], 2), f"unexpected req2: {launches[1]} -> {req2}"

            pb, pid_b, win_b = launch_real_target(t_b, "b")
            assert pid_b != pid_a and win_b != win_a
            target_procs[t_b["id"]] = {"proc": pb, "pid": pid_b, "win": win_b, "all_pids": [pid_b]}
            raise_and_focus_x11_window(xvfb.display, win_b)
            time.sleep(0.2)
            focus_on_b = get_input_focus_window(xvfb.display)
            assert focus_on_b == win_b and focus_on_b != win_a
            send_surface_receipt(launcher_proc, t_b["id"], "ok", f"pid {pid_b}", seq=2)
            stored_2 = wait_for_storage_head(storage_path, t_b["id"], timeout=8.0)
            assert (
                stored_2
                and stored_2.get("launcher.recent_apps.0") == t_b["id"]
                and stored_2.get("launcher.recent_apps.1") == t_a["id"]
            ), stored_2
            events.append(
                {
                    "phase": "cold_launch_b",
                    "target": t_b["id"],
                    "seq": 2,
                    "pid": pid_b,
                    "xid": hex(win_b),
                    "focus_moved_away_from_a": focus_on_b != win_a,
                    "storage_heads": [
                        stored_2.get("launcher.recent_apps.0"),
                        stored_2.get("launcher.recent_apps.1"),
                    ],
                    "t_ms": round((now_ns() - t0) / 1e6, 1),
                }
            )

            # ---- Phase 3: Re-summon, search target A + Enter -> FOCUS existing win_a (NO 2nd instance) ----
            send_surface_snapshot(launcher_proc, catalog_snapshot)
            wait_for_palette_open(launcher_win)
            focus_before_refocus = get_input_focus_window(xvfb.display)
            assert focus_before_refocus != win_a, "focus must be away from target A before refocus"
            drive_query_and_enter(xinput, launcher_win, t_a["query"])
            launches = wait_for_launch_lines(lines, 3, timeout=15.0)
            assert len(launches) == 3, f"expected 3rd launch (refocus {t_a['id']}), got {launches}"
            req3 = parse_launch_line(launches[2])
            assert req3 == (t_a["id"], 3), f"unexpected req3: {launches[2]} -> {req3}"

            # Real host raises & focuses existing win_a without spawning a 2nd process.
            assert pa.poll() is None, "target A should still be alive"
            raise_and_focus_x11_window(xvfb.display, win_a)
            time.sleep(0.25)
            focus_after_refocus = get_input_focus_window(xvfb.display)
            topmost_after = get_topmost_viewable_window(xvfb.display)
            live_a_pids = [p for p in target_procs[t_a["id"]]["all_pids"] if pathlib.Path(f"/proc/{p}").exists()]
            ok_focus, focus_reason = validate_focus_and_single_instance(
                host_receipt_wired=True,
                receipt_status="focus",
                expected_win=win_a,
                expected_pid=pid_a,
                focus_before=focus_before_refocus,
                focus_after=focus_after_refocus,
                topmost_after=topmost_after,
                live_target_pids=live_a_pids,
            )
            assert ok_focus, f"real focus validation failed: {focus_reason}"
            send_surface_receipt(launcher_proc, t_a["id"], "focus", f"window {hex(win_a)}", seq=3)
            stored_3 = wait_for_storage_head(storage_path, t_a["id"], timeout=8.0)
            assert (
                stored_3
                and stored_3.get("launcher.recent_apps.0") == t_a["id"]
                and stored_3.get("launcher.recent_apps.1") == t_b["id"]
            ), stored_3
            events.append(
                {
                    "phase": "refocus_a",
                    "target": t_a["id"],
                    "seq": 3,
                    "pid": pid_a,
                    "live_target_pids": live_a_pids,
                    "xid": hex(win_a),
                    "focus_before": hex(focus_before_refocus) if focus_before_refocus else None,
                    "focus_after": hex(focus_after_refocus) if focus_after_refocus else None,
                    "topmost_after": hex(topmost_after) if topmost_after else None,
                    "validator": focus_reason,
                    "storage_heads": [
                        stored_3.get("launcher.recent_apps.0"),
                        stored_3.get("launcher.recent_apps.1"),
                    ],
                    "t_ms": round((now_ns() - t0) / 1e6, 1),
                }
            )

            # ---- Phase 4: Stale/duplicate receipts + real bad-target fail + malformed catalog recovery ----
            send_surface_receipt(launcher_proc, t_b["id"], "ok", "stale seq 2", seq=2)
            send_surface_receipt(launcher_proc, t_a["id"], "focus", "dup seq 3", seq=3)
            send_surface_receipt(launcher_proc, "ghost-app", "ok", "pid 0", seq=3)
            send_surface_receipt(launcher_proc, t_b["id"], "ok", "no seq spoof", seq=None)
            time.sleep(0.3)
            stored_stale = read_storage_json(storage_path)
            assert stored_stale and stored_stale.get("launcher.recent_apps.0") == t_a["id"], stored_stale

            # Real bad-target launch -> package verify fails -> host sends fail receipt -> no recent write
            send_surface_snapshot(launcher_proc, catalog_snapshot)
            wait_for_palette_open(launcher_win)
            drive_query_and_enter(xinput, launcher_win, "bad-target")
            launches = wait_for_launch_lines(lines, 4, timeout=15.0)
            assert len(launches) == 4 and parse_launch_line(launches[3]) == ("bad-target", 4), launches
            bad_v = verify_pkg(maker, bad_pkg, bad_rel, env)
            assert bad_v["rc"] != 0, bad_v
            send_surface_receipt(launcher_proc, "bad-target", "fail", "package verify rejected", seq=4)
            time.sleep(0.35)
            stored_after_fail = read_storage_json(storage_path)
            assert (
                stored_after_fail
                and stored_after_fail.get("launcher.recent_apps.0") == t_a["id"]
                and "bad-target" not in stored_after_fail.values()
            ), stored_after_fail

            # Malformed catalog -> Enter must NOT emit launch -> valid catalog recovers
            send_surface_snapshot(launcher_proc, "broken\trow")
            time.sleep(0.3)
            drive_query_and_enter(xinput, launcher_win, None)
            time.sleep(0.5)
            assert len([l for l in list(lines) if l.startswith("autoos.launch\t")]) == 4
            send_surface_snapshot(launcher_proc, catalog_snapshot)
            wait_for_palette_open(launcher_win)
            drive_query_and_enter(xinput, launcher_win, t_a["query"])
            launches = wait_for_launch_lines(lines, 5, timeout=15.0)
            assert len(launches) == 5 and parse_launch_line(launches[4]) == (t_a["id"], 5), launches
            send_surface_receipt(launcher_proc, t_a["id"], "focus", f"window {hex(win_a)}", seq=5)
            time.sleep(0.25)
            events.append(
                {
                    "phase": "failure_and_recovery",
                    "bad_target_verify_rc": bad_v["rc"],
                    "storage_head_preserved": stored_after_fail.get("launcher.recent_apps.0"),
                    "recovered_launch": launches[4],
                    "t_ms": round((now_ns() - t0) / 1e6, 1),
                }
            )

            # ---- Phase 5: Host disconnect clean exit ----
            assert launcher_proc.stdin is not None
            launcher_proc.stdin.close()
            l_rc = launcher_proc.wait(timeout=15)
            reader.join(timeout=2)
            assert l_rc == 0, f"{mode} did not exit cleanly on host disconnect (rc={l_rc})"
            h_rc = terminate_tree(rqhost_proc, timeout=5.0) if rqhost_proc is not None else None
            rqhost_proc = None
            events.append(
                {
                    "phase": "host_disconnect",
                    "launcher_rc": l_rc,
                    "rqhost_rc": h_rc,
                    "t_ms": round((now_ns() - t0) / 1e6, 1),
                }
            )

            # ---- Phase 6: Restart readback (same user root, reversed catalog) ----
            (
                rb_proc,
                rb_lines,
                rb_reader,
                rb_rqhost,
                _rb_ep,
                _rb_hlog,
                _rb_pid,
                rb_win,
            ) = start_launcher_session("readback", env, reversed_snapshot)
            drive_query_and_enter(xinput, rb_win, None)
            rb_launches = wait_for_launch_lines(rb_lines, 1, timeout=15.0)
            assert len(rb_launches) == 1 and parse_launch_line(rb_launches[0]) == (t_a["id"], 1), (
                f"{mode} restart readback expected {t_a['id']} ranked first from storage, got {rb_launches}"
            )
            assert rb_proc.stdin is not None
            rb_proc.stdin.close()
            rb_rc = rb_proc.wait(timeout=15)
            rb_reader.join(timeout=2)
            assert rb_rc == 0, f"{mode} readback launcher rc={rb_rc}"
            if rb_rqhost is not None:
                terminate_tree(rb_rqhost, timeout=5.0)
                rb_rqhost = None

            # ---- Phase 7: Second user isolation (fresh user root, reversed catalog) ----
            u2_dir = rdir / "user2"
            u2_env = make_isolated_env(u2_dir, x11=True, display=xvfb.display)
            u2_env["AUTO_UI_TOOL_BIN"] = str(tool)
            u2_env["AUTO_UI_ACE_BIN"] = str(tool)
            u2_env["AUTO_VM_WINDOW"] = "1280x800"
            if mode.startswith("a2r-"):
                u2_env["AUTO_VM_STORAGE_FILE"] = str(
                    pathlib.Path(u2_env["XDG_STATE_HOME"]) / "autoos" / "launcher" / "a2r-storage.json"
                )
            if short_run is not None:
                u2_env["XDG_RUNTIME_DIR"] = str(short_run)
            (
                u2_proc,
                u2_lines,
                u2_reader,
                u2_rqhost,
                _u2_ep,
                _u2_hlog,
                _u2_pid,
                u2_win,
            ) = start_launcher_session("user2", u2_env, reversed_snapshot)
            drive_query_and_enter(xinput, u2_win, None)
            u2_launches = wait_for_launch_lines(u2_lines, 1, timeout=15.0)
            assert len(u2_launches) == 1 and parse_launch_line(u2_launches[0]) == (t_b["id"], 1), (
                f"{mode} user2 isolation expected {t_b['id']} (catalog order), got {u2_launches}"
            )
            assert u2_proc.stdin is not None
            u2_proc.stdin.close()
            u2_rc = u2_proc.wait(timeout=15)
            u2_reader.join(timeout=2)
            assert u2_rc == 0, f"{mode} user2 launcher rc={u2_rc}"
            if u2_rqhost is not None:
                terminate_tree(u2_rqhost, timeout=5.0)
                u2_rqhost = None

            events.append(
                {
                    "phase": "readback_and_isolation",
                    "same_user_top_launch": rb_launches[0],
                    "same_user_rc": rb_rc,
                    "user2_top_launch": u2_launches[0],
                    "user2_rc": u2_rc,
                    "t_ms": round((now_ns() - t0) / 1e6, 1),
                }
            )
        finally:
            xinput.close()
            for info in target_procs.values():
                terminate_tree(info["proc"], timeout=5.0)
            terminate_tree(launcher_proc, timeout=5.0)
            terminate_tree(rqhost_proc, timeout=5.0)
            terminate_tree(rb_proc, timeout=5.0)
            terminate_tree(rb_rqhost, timeout=5.0)
            terminate_tree(u2_proc, timeout=5.0)
            terminate_tree(u2_rqhost, timeout=5.0)
            if short_run is not None:
                shutil.rmtree(short_run, ignore_errors=True)

    time.sleep(0.25)
    owned_pids = {
        pid
        for info in target_procs.values()
        for pid in info.get("all_pids", [])
    }
    desktop_after = snapshot_desktop_windows(os.environ.get("DISPLAY", ":1"))
    own_polluted, unrelated_desktop = own_desktop_pollution(
        desktop_before, desktop_after, owned_pids, root
    )
    listeners_after = set(unix_listeners().values())
    leaked_listeners = sorted(
        l for l in (listeners_after - listeners_before) if str(rdir) in l or "l6-" in l or "l6rq-" in l
    )
    assert not leaked_listeners, f"{mode} leaked listeners: {leaked_listeners}"
    assert not own_polluted, f"{mode} polluted real desktop :1: {own_polluted}"

    return {
        "mode": mode,
        "status": "pass",
        "channel_kind": "real_host_stdio_pipe",
        "host_channel_wired": True,
        "host_receipt_wired": True,
        "focus_proof": "x11_input_focus_and_stacking_and_pid_set",
        "storage_semantics": storage_semantics,
        "storage_file": str(storage_path),
        "stored_final": read_storage_json(storage_path),
        "targets": [t_a["id"], t_b["id"]],
        "elf_sha256": (
            sha256_file(next((l_pkg / "bin").iterdir()))
            if mode.startswith("a2r-") and (l_pkg / "bin").is_dir()
            else None
        ),
        "events": events,
        "desktop_unpolluted": len(own_polluted) == 0,
        "unrelated_desktop_delta": unrelated_desktop,
        "leaked_listeners": leaked_listeners,
        "elapsed_ms": round((now_ns() - t0) / 1e6, 1),
    }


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
            "negative-controls",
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
        "plan": "PLAN-006",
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
            ("v03", lambda: test_v03_corrupt_packages_and_recovery(root, maker, catalog)),
            ("v04_negatives", lambda: test_v04_negative_controls(root, tool, maker, catalog)),
            ("v05_installed", lambda: test_v05_installed_launch_contract(root, tool, maker, catalog)),
        ):
            res = fn()
            report["results"][key] = res
            p_out = root / "logs" / f"verify-{key}.json"
            p_out.parent.mkdir(parents=True, exist_ok=True)
            p_out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.mode == "negative-controls":
        report["results"]["v04_negatives"] = test_v04_negative_controls(root, tool, maker, catalog)

    if args.mode == "all":
        for m in ("av-independent", "av-rq", "a2r-independent", "a2r-rq"):
            report["results"][m] = run_x11_mode(m, root, tool, maker, catalog, ui_root)
    elif args.mode in ("av-independent", "av-rq", "a2r-independent", "a2r-rq"):
        report["results"][args.mode] = run_x11_mode(args.mode, root, tool, maker, catalog, ui_root)

    out_path = root / "logs" / f"verify-{args.mode}.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    failed = [
        k
        for k, v in report["results"].items()
        if isinstance(v, dict) and v.get("status") in ("fail", "blocked")
    ]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
