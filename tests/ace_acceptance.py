"""ACE acceptance tests for `028-launcher` (`D:/autostack/auto-launcher`).

Exercises the real `auto-ui-tool --internal-vm-exec-ace` single-file component
event lane for palette/grid mode switching, query filtering (`SetQ`), provider
health & admission (`SetAppsOk`, `SetAppsVer`, `RestoreProviders`), action
drawer (`OpenActions`/`Escape`), multi-instance isolation, and
`AUTO_UI_ENGINE=vm` refusal.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_ENTRY = REPO_ROOT / "src" / "front" / "app.at"
DEFAULT_TOOL = pathlib.Path(
    r"D:\autostack\plan-artifacts\plan-064\auto-os\build\debug\auto-ui-tool.exe"
)


def resolve_tool_bin() -> pathlib.Path:
    env_bin = os.environ.get("AUTO_UI_ACE_BIN") or os.environ.get("AUTO_UI_TOOL_BIN")
    if env_bin:
        p = pathlib.Path(env_bin)
        if not p.is_file():
            raise FileNotFoundError(f"AUTO_UI_ACE_BIN/AUTO_UI_TOOL_BIN not found: {p}")
        return p
    if DEFAULT_TOOL.is_file():
        return DEFAULT_TOOL
    raise FileNotFoundError(
        f"auto-ui-tool.exe not found at {DEFAULT_TOOL}; set AUTO_UI_ACE_BIN"
    )


def run_ace_launcher(
    *,
    script: str = "",
    instances: int = 1,
    hold_ms: int = 5000,
    min_frames: int = 25,
    tick_ms: int = 50,
    engine: str = "ace",
    expect_ok: bool = True,
) -> tuple[subprocess.CompletedProcess[str], dict | None]:
    tool = resolve_tool_bin()
    tmp_dir = pathlib.Path(tempfile.mkdtemp(prefix="auto-launcher-ace-"))
    ev_path = tmp_dir / "evidence.json"
    try:
        env = os.environ.copy()
        env["AUTO_UI_ENGINE"] = engine
        env["AUTO_UI_ACE_BIN"] = str(tool)
        env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
        env["AUTO_UI_HOLD_MS"] = str(hold_ms)
        env["AUTO_UI_MIN_FRAMES"] = str(min_frames)
        env["AUTO_UI_TICK_INTERVAL_MS"] = str(tick_ms)
        env["AUTO_UI_INSTANCES"] = str(instances)
        if script:
            env["AUTO_UI_SCRIPT"] = script
        else:
            env.pop("AUTO_UI_SCRIPT", None)

        res = subprocess.run(
            [str(tool), "--internal-vm-exec-ace", str(APP_ENTRY)],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        ev = (
            json.loads(ev_path.read_text(encoding="utf-8"))
            if ev_path.is_file()
            else None
        )
        if expect_ok:
            if res.returncode != 0:
                raise AssertionError(
                    f"auto-ui-tool exited {res.returncode}\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}"
                )
            if ev is None:
                raise AssertionError(f"missing evidence.json\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}")
            if ev.get("errors"):
                raise AssertionError(f"unexpected ACE errors: {ev['errors']}")
        return res, ev
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def inst_states(ev: dict, inst: int = 0) -> dict[str, object]:
    sessions = ev.get("sessions") or []
    if not sessions:
        raise AssertionError("evidence missing sessions")
    s0 = sessions[0]
    for key in ("component_states", "package_states"):
        arr = s0.get(key)
        if arr and inst < len(arr):
            return dict(arr[inst])
    if s0.get("instances") and inst < len(s0["instances"]):
        return dict(s0["instances"][inst].get("states", {}))
    raise AssertionError(f"missing states for instance {inst} in {list(s0.keys())}")


class LauncherAceAcceptanceTests(unittest.TestCase):
    def test_registry_snapshot_routes_repeated_picks(self) -> None:
        _, ev = run_ace_launcher(
            script=(
                "6:send:0:HostSnapshot:011-calculator\t计算器\tcalculator\ttool\n"
                "014-weather\t天气\tcloud\tweather,"
                "12:send:0:SetQ:calc,18:send:0:Pick,24:send:0:Open,"
                "27:send:0:SetQ:calc,32:send:0:Pick"
            ),
            hold_ms=29000,
            min_frames=40,
            tick_ms=110,
        )
        state = inst_states(ev)
        self.assertEqual(state["hosted"], "1")
        self.assertEqual(state["launch_seq"], 2)
        self.assertEqual(state["__desktop_cmd"], "launch\t011-calculator")
        self.assertEqual(state["last"], "011-calculator")

    def test_01_boot_query_filter_and_mode_switch(self) -> None:
        """Boot, SetQ('calc') filtering, and SwitchMode(palette <-> grid)."""
        _, ev = run_ace_launcher(
            script="2:send:0:Open,4:send:0:SetQ:calc,8:send:0:SwitchMode",
            hold_ms=5500,
            min_frames=25,
            tick_ms=50,
        )
        assert ev is not None
        st = inst_states(ev)
        self.assertEqual(st["visible"], "1")
        self.assertEqual(st["q"], "calc")
        self.assertEqual(st["mode"], "grid")
        self.assertGreater(int(st["nres"]), 0)

    def test_02_provider_health_admit_and_restore(self) -> None:
        """SetAppsOk('down') + SetAppsVer('bad') + RestoreProviders keeps state consistent."""
        _, ev_fail = run_ace_launcher(
            script="2:send:0:Open,4:send:0:SetAppsOk:down,6:send:0:SetAppsVer:bad",
            hold_ms=5500,
            min_frames=25,
            tick_ms=50,
        )
        assert ev_fail is not None
        st_fail = inst_states(ev_fail)
        self.assertEqual(st_fail["apps_ok"], "down")
        self.assertEqual(st_fail["apps_ver"], "bad")
        self.assertEqual(st_fail["apps_admit"], "0")

        _, ev_ok = run_ace_launcher(
            script="2:send:0:Open,4:send:0:SetAppsOk:down,8:send:0:RestoreProviders",
            hold_ms=5500,
            min_frames=25,
            tick_ms=50,
        )
        assert ev_ok is not None
        st_ok = inst_states(ev_ok)
        self.assertEqual(st_ok["apps_ok"], "1")
        self.assertEqual(st_ok["apps_admit"], "1")

    def test_03_actions_drawer_and_escape_close(self) -> None:
        """OpenActions opens drawer; Escape closes drawer before overlay."""
        _, ev = run_ace_launcher(
            script="2:send:0:Open,4:send:0:OpenActions,8:send:0:Escape",
            hold_ms=5500,
            min_frames=25,
            tick_ms=50,
        )
        assert ev is not None
        st = inst_states(ev)
        self.assertEqual(st["actions_open"], "0")
        self.assertEqual(st["visible"], "1")

    def test_04_multi_instance_isolation_and_vm_refused(self) -> None:
        """Two instances isolate q/mode state, and AUTO_UI_ENGINE=vm is rejected."""
        _, ev = run_ace_launcher(
            instances=2,
            script="2:send:0:Open,5:send:0:SetQ:music,8:send:0:SwitchMode",
            hold_ms=6000,
            min_frames=25,
            tick_ms=50,
        )
        assert ev is not None
        st0 = inst_states(ev, 0)
        st1 = inst_states(ev, 1)
        self.assertEqual(st0["q"], "music")
        self.assertEqual(st0["mode"], "grid")
        self.assertEqual(st1["q"], "")
        self.assertEqual(st1["mode"], "palette")

        res_vm, _ = run_ace_launcher(
            engine="vm",
            hold_ms=1000,
            min_frames=1,
            expect_ok=False,
        )
        self.assertNotEqual(res_vm.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
