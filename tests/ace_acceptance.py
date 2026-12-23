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


def default_min_frames(win_value: int) -> int:
    return win_value if os.name == "nt" else min(win_value, 4)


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
    # AV storage persists under the user state dir; keep each case to its own root.
    (tmp_dir / "state").mkdir()
    try:
        env = os.environ.copy()
        env["XDG_STATE_HOME"] = str(tmp_dir / "state")
        env["AUTO_UI_ENGINE"] = engine
        env["AUTO_UI_ACE_BIN"] = str(tool)
        env["AUTO_UI_EVIDENCE_PATH"] = str(ev_path)
        env["AUTO_UI_HOLD_MS"] = str(hold_ms)
        env["AUTO_UI_MIN_FRAMES"] = str(default_min_frames(min_frames))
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
        storage_file = tmp_dir / "state" / "autoos" / "launcher" / "storage.json"
        if ev is not None:
            ev["_storage_json"] = (
                json.loads(storage_file.read_text(encoding="utf-8"))
                if storage_file.is_file()
                else None
            )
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

    def test_05_hosted_malformed_duplicate_and_recovery(self) -> None:
        """Bad/dup/CR snapshots error and block launch; valid recovers.
        Note: literal empty "" hosted catalog is tested via the real surface_client
        stdin pipe in tests/verify_spark_launcher.py (AUTO_UI_SCRIPT strips empty args).
        """
        for label, bad_payload in (
            ("cols", "only-two\tcols"),
            ("dup", "app-a\t笔记\tnotebook\tnotes\napp-a\t笔记\tnotebook\tnotes"),
            ("empty_id", "\t笔记\tnotebook\tnotes"),
            ("cr", "app-a\t笔记\r\tnotebook\tnotes"),
        ):
            with self.subTest(case=label):
                _, ev_bad = run_ace_launcher(
                    script=f"4:send:0:HostSnapshot:{bad_payload},8:send:0:Pick",
                    hold_ms=10000,
                    min_frames=4,
                    tick_ms=80,
                )
                st_bad = inst_states(ev_bad)
                self.assertEqual(st_bad["load_state"], "error", st_bad)
                self.assertEqual(st_bad["nres"], 0, st_bad)
                self.assertEqual(st_bad["launch_seq"], 0, st_bad)
                self.assertEqual(st_bad["__desktop_cmd"], "", st_bad)

        # Valid snapshot after malformed recovers cleanly.
        _, ev_rec = run_ace_launcher(
            script=(
                "4:send:0:HostSnapshot:broken\tline,"
                "8:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes,"
                "12:send:0:SetQ:笔记,15:send:0:MoveDown,18:send:0:Pick"
            ),
            hold_ms=12000,
            min_frames=4,
            tick_ms=90,
        )
        st_rec = inst_states(ev_rec)
        self.assertEqual(st_rec["load_state"], "ready", st_rec)
        self.assertEqual(st_rec["launch_seq"], 1, st_rec)
        self.assertEqual(st_rec["__desktop_cmd"], "launch\tnotes-b", st_rec)

    def test_06_live_reorder_uninstall_blocks_stale_launch(self) -> None:
        """Same-title apps keep identity on reorder; uninstalling selected blocks Pick."""
        # Reorder keeps notes-b selected.
        _, ev_reord = run_ace_launcher(
            script=(
                "4:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes,"
                "8:send:0:SetQ:笔记,11:send:0:MoveDown,"
                "14:send:0:HostSnapshot:notes-b\t笔记\tnotebook\tnotes\nnotes-a\t笔记\tnotebook\tnotes,"
                "18:send:0:Pick"
            ),
            hold_ms=12000,
            min_frames=4,
            tick_ms=90,
        )
        st_reord = inst_states(ev_reord)
        self.assertEqual(st_reord["launch_seq"], 1, st_reord)
        self.assertEqual(st_reord["__desktop_cmd"], "launch\tnotes-b", st_reord)

        # Uninstalling selected notes-b sets stale_selection and blocks Pick.
        _, ev_rm = run_ace_launcher(
            script=(
                "4:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes,"
                "8:send:0:SetQ:笔记,11:send:0:MoveDown,"
                "14:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes,"
                "18:send:0:Pick"
            ),
            hold_ms=12000,
            min_frames=4,
            tick_ms=90,
        )
        st_rm = inst_states(ev_rm)
        self.assertEqual(st_rm["stale_selection"], "1", st_rm)
        self.assertEqual(st_rm["launch_seq"], 0, st_rm)
        self.assertEqual(st_rm["__desktop_cmd"], "", st_rm)
        self.assertEqual(st_rm["load_error"], "selected item removed", st_rm)

    # ---- LAUNCHER-005: receipt-driven history and catalog refresh ----
    # Hosted apps launches stage history as pending; only a host receipt
    # (`id|status|detail`, status ok|focus|fail) commits it.

    def _hosted_pick(self, extra: str, hold_ms: int = 3200) -> dict:
        """Hosted snapshot -> select notes-b -> Pick -> follow-up events in `extra`."""
        script = (
            "4:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes,"
            "8:send:0:SetQ:笔记,11:send:0:MoveDown,14:send:0:Pick," + extra
        )
        _, ev = run_ace_launcher(
            script=script, hold_ms=hold_ms, min_frames=3, tick_ms=60
        )
        return inst_states(ev)

    def test_07_history_waits_for_host_receipt(self) -> None:
        """Hosted Launch sends the intent but records nothing until ok arrives."""
        st = self._hosted_pick("")
        self.assertEqual(st["launch_seq"], 1, st)
        self.assertEqual(st["__desktop_cmd"], "launch\tnotes-b", st)
        self.assertEqual(st["pending_id"], "notes-b", st)
        self.assertEqual(st["recent_n"], 0, st)
        self.assertEqual(st["last_status"], "", st)

        # ok commits once; a duplicate receipt is a no-op.
        st = self._hosted_pick("20:send:0:LaunchResult:notes-b|ok|pid 1,26:send:0:LaunchResult:notes-b|ok|pid 1")
        self.assertEqual(st["recent_n"], 1, st)
        self.assertEqual(st["recent_head"], "notes-b", st)
        self.assertEqual(st["last_status"], "ok", st)
        self.assertEqual(st["pending_id"], "", st)

    def test_08_focus_commits_and_fail_does_not(self) -> None:
        """focus counts as a successful activation; fail leaves history empty."""
        st = self._hosted_pick("20:send:0:LaunchResult:notes-b|focus|window 0x1")
        self.assertEqual(st["recent_n"], 1, st)
        self.assertEqual(st["recent_head"], "notes-b", st)
        self.assertEqual(st["last_status"], "focus", st)

        st = self._hosted_pick("20:send:0:LaunchResult:notes-b|fail|package verify rejected")
        self.assertEqual(st["recent_n"], 0, st)
        self.assertEqual(st["last_status"], "fail", st)
        self.assertEqual(st["launch_error"], "package verify rejected", st)
        self.assertEqual(st["pending_id"], "", st)

    def test_09_stale_and_unknown_receipts_ignored(self) -> None:
        """Another id, an unknown status or a missing separator never touch history."""
        st = self._hosted_pick(
            "20:send:0:LaunchResult:notes-a|ok|pid 9,"
            "26:send:0:LaunchResult:notes-b|maybe|x,"
            "32:send:0:LaunchResult:nosep,"
            "38:send:0:LaunchResult:notes-b|ok|pid 1",
            hold_ms=5000,
        )
        # Nothing committed by the ignored receipts; the genuine one still lands.
        self.assertEqual(st["recent_n"], 1, st)
        self.assertEqual(st["recent_head"], "notes-b", st)
        self.assertEqual(st["last_status"], "ok", st)

    def test_10_catalog_refresh_prunes_uninstalled_recent(self) -> None:
        """A snapshot without the recorded app drops it from recent history."""
        st = self._hosted_pick(
            "20:send:0:LaunchResult:notes-b|ok|pid 1,"
            "26:send:0:Open,"
            "32:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes",
            hold_ms=5000,
        )
        self.assertEqual(st["recent_n"], 0, st)
        self.assertEqual(st["recent_head"], "", st)
        self.assertEqual(st["load_state"], "ready", st)

    def test_11_catalog_refresh_keeps_installed_recent(self) -> None:
        """A snapshot that still lists the app keeps the record."""
        st = self._hosted_pick(
            "20:send:0:LaunchResult:notes-b|ok|pid 1,"
            "26:send:0:Open,"
            "32:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes",
            hold_ms=5000,
        )
        self.assertEqual(st["recent_n"], 1, st)
        self.assertEqual(st["recent_head"], "notes-b", st)

    def test_12_independent_mode_keeps_immediate_history(self) -> None:
        """Without a host (hosted=0) history is still written at launch time."""
        _, ev = run_ace_launcher(
            script="2:send:0:Open,4:send:0:SetQ:music,8:send:0:Pick",
            hold_ms=3200,
            min_frames=3,
            tick_ms=60,
        )
        st = inst_states(ev)
        self.assertEqual(st["hosted"], "0", st)
        self.assertEqual(st["pending_id"], "", st)
        self.assertEqual(st["recent_n"], 1, st)
        self.assertNotEqual(st["recent_head"], "", st)

    # ---- PLAN-006: same-ID stale seq rejection, timeout/retry, IME guard, pruned storage ----

    def test_13_same_id_stale_seq_receipt_rejected(self) -> None:
        """Stale/zero/malformed seq receipts for the SAME app ID never satisfy a newer launch."""
        # Issue request #1 for notes-b, then re-open and issue request #2 for notes-b.
        st = self._hosted_pick(
            "18:send:0:Open,21:send:0:SetQ:笔记,24:send:0:MoveDown,27:send:0:Pick,"
            "31:send:0:LaunchResult:notes-b|fail|stale fail|1,"
            "34:send:0:LaunchResult:notes-b|ok|stale pid|1,"
            "37:send:0:LaunchResult:notes-b|ok|zero seq|0,"
            "40:send:0:LaunchResult:notes-b|ok|bad seq|abc",
            hold_ms=4200,
        )
        self.assertEqual(st["launch_seq"], 2, st)
        self.assertEqual(st["pending_id"], "notes-b", st)
        self.assertEqual(st["pending_seq"], 2, st)
        self.assertEqual(st["recent_n"], 0, st)
        self.assertEqual(st["last_status"], "", st)
        self.assertEqual(st["launch_error"], "", st)

        # Matching seq #2 commits cleanly.
        st_ok = self._hosted_pick(
            "18:send:0:Open,21:send:0:SetQ:笔记,24:send:0:MoveDown,27:send:0:Pick,"
            "31:send:0:LaunchResult:notes-b|fail|stale fail|1,"
            "35:send:0:LaunchResult:notes-b|ok|pid 200|2",
            hold_ms=4200,
        )
        self.assertEqual(st_ok["recent_n"], 1, st_ok)
        self.assertEqual(st_ok["recent_head"], "notes-b", st_ok)
        self.assertEqual(st_ok["last_status"], "ok", st_ok)
        self.assertEqual(st_ok["launch_error"], "", st_ok)
        self.assertEqual(st_ok["pending_id"], "", st_ok)
        self.assertEqual(st_ok["pending_seq"], 0, st_ok)

    def test_14_launch_timeout_and_retry_recovery(self) -> None:
        """Pending receipt timeout clears pending without writing recent; retry succeeds."""
        st = self._hosted_pick(
            "18:send:0:LaunchTimeout:seq=99,"
            "22:send:0:LaunchTimeout:seq=1,"
            "26:send:0:LaunchResult:notes-b|ok|late after timeout|1",
            hold_ms=3600,
        )
        self.assertEqual(st["last_status"], "timeout", st)
        self.assertEqual(st["launch_error"], "launch receipt timeout", st)
        self.assertEqual(st["pending_id"], "", st)
        self.assertEqual(st["pending_seq"], 0, st)
        self.assertEqual(st["recent_n"], 0, st)

        st_retry = self._hosted_pick(
            "18:send:0:LaunchTimeout:seq=1,"
            "22:send:0:Open,25:send:0:SetQ:笔记,28:send:0:MoveDown,31:send:0:Pick,"
            "35:send:0:LaunchResult:notes-b|ok|pid 300|2",
            hold_ms=4200,
        )
        self.assertEqual(st_retry["launch_seq"], 2, st_retry)
        self.assertEqual(st_retry["last_status"], "ok", st_retry)
        self.assertEqual(st_retry["launch_error"], "", st_retry)
        self.assertEqual(st_retry["recent_n"], 1, st_retry)
        self.assertEqual(st_retry["recent_head"], "notes-b", st_retry)

    def test_15_ime_composing_blocks_enter_dispatch(self) -> None:
        """IME composition suppresses Pick dispatch; clearing composition allows dispatch."""
        _, ev_blocked = run_ace_launcher(
            script=(
                "4:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes,"
                "8:send:0:SetQ:笔记,11:send:0:MoveDown,14:send:0:SetImeComposing:on,17:send:0:Pick"
            ),
            hold_ms=3200,
            min_frames=3,
            tick_ms=60,
        )
        st_blocked = inst_states(ev_blocked)
        self.assertEqual(st_blocked["launch_seq"], 0, st_blocked)
        self.assertEqual(st_blocked["__desktop_cmd"], "", st_blocked)
        self.assertEqual(st_blocked["pending_id"], "", st_blocked)

        _, ev_ok = run_ace_launcher(
            script=(
                "4:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes,"
                "8:send:0:SetQ:笔记,11:send:0:MoveDown,14:send:0:SetImeComposing:on,17:send:0:Pick,"
                "20:send:0:SetImeComposing:off,23:send:0:Pick"
            ),
            hold_ms=3500,
            min_frames=3,
            tick_ms=60,
        )
        st_ok = inst_states(ev_ok)
        self.assertEqual(st_ok["launch_seq"], 1, st_ok)
        self.assertEqual(st_ok["__desktop_cmd"], "launch\tnotes-b", st_ok)
        self.assertEqual(st_ok["pending_id"], "notes-b", st_ok)
        self.assertEqual(st_ok["pending_seq"], 1, st_ok)

    def test_16_pruned_recent_persists_to_storage(self) -> None:
        """Pruning an uninstalled app from recent writes the updated slots to storage."""
        _, ev = run_ace_launcher(
            script=(
                "4:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes\nnotes-b\t笔记\tnotebook\tnotes,"
                "8:send:0:SetQ:笔记,11:send:0:MoveDown,14:send:0:Pick,"
                "18:send:0:LaunchResult:notes-b|ok|pid 1|1,"
                "22:send:0:Open,"
                "26:send:0:HostSnapshot:notes-a\t笔记\tnotebook\tnotes"
            ),
            hold_ms=3800,
            min_frames=3,
            tick_ms=60,
        )
        assert ev is not None
        st = inst_states(ev)
        self.assertEqual(st["recent_n"], 0, st)
        self.assertEqual(st["recent_head"], "", st)
        stored = ev.get("_storage_json")
        self.assertIsInstance(stored, dict, ev)
        self.assertEqual(stored.get("launcher.recent_apps.0"), "", stored)


if __name__ == "__main__":
    unittest.main(verbosity=2)
