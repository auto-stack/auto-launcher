# LAUNCHER-004 — 交付报告（M3.5 S5b · C06）

- **计划**：[LAUNCHER-004](../plans/archive/004-m35-spark-launcher.md)（7/7，`archived`）
- **仓库 / 分支**：`/home/zpm/autostack/auto-launcher` · `main`
- **基线提交**：`da5c76914f051e9b6d72ff3f27367fea19dfa46a`
- **实施提交**：`b8428cb1d7f67c37304ae711fbec4e7d656d7fe3`（代码与验证）、`f30e584ee8`（检查点）、`c04b934f83a614f878537be531b56335d2486b6`（解锁 X11 实窗与 A2R blocked 回执）、`6fd3249e5ed2a12c0eddf994ba81d8d4bdf4b57b`（SD-01 与回执修复）
- **独立复审**：[plan-004.md](../reviews/plan-004.md) — 轮次 1 `needs_fix`（F-01～F-05），轮次 2 **`pass`**（0 项阻断）
- **规范沉淀**：[spark-desktop-activation.md](../specs/launcher/spark-desktop-activation.md)（`SD-01`）

## 1. 交付改动

1. **`src/front/app.at`**：
   - 收紧 `HostSnapshot`：区分托管空目录（`hosted="1"` 且 `""` → `load_state="empty"`、清列表与选中态）与畸形/冲突快照（缺列/多列、`\r`、空/含空格 ID、空标题、重复 ID → `load_state="error"`、`stale_selection="1"`、清列表拒发，后续合法快照恢复）。
   - 在线刷新按 `(provider_id, result_id)` 保留选中项；卸载原选中项时置 `stale_selection="1"`、`load_error="selected item removed"` 并阻止 `Pick`/`Launch` 发旧命令。
   - `ApplyFilter` 空态清空 `sel_provider`/`sel_target`/`actions_open`；`ClickGrid` 对齐 `apps_admit`/`ql_admit`；`Launch` 增加宿主目录成员与控制字符校验。
2. **`tests/ace_acceptance.py`**：保留 Windows `min_frames`（`os.name == "nt"`），Linux 取事件驱动 `<=4`；新增 `test_05_hosted_malformed_duplicate_and_recovery` 与 `test_06_live_reorder_uninstall_blocks_stale_launch`。
3. **`tests/verify_spark_launcher.py`**：覆盖 `V-01`～`V-04` 与四格模式（`av-independent`、`av-rq`、`a2r-independent`、`a2r-rq`），修复 `rqhost` 就绪判定（`[rqhost] serving on` + `/proc/net/unix` 监听回收）、修正独立窗 `host_channel_wired: false` 并分阶段落盘 JSON 回执。

## 2. 验证结果

### 工具链（离线锁定镜像）

基于与 `auto-ui` 锁一致的 `git archive` 镜像构建 ARM64 ELF64 工具（直接对 `auto-lang` master 构建因 `rustix 1.1.6` 拒 `--locked`，与 `NOTES-009` 同源）：

- `auto-ui-tool`：`6d54b3283a1795815ce642a0892f26bc55818a235aaecd908a669aeb5bfc2aec`
- `emit-aunix-a2r-app`：`0995759d56d60dbb48586ed70c754818baf7ac60a8d1377e8c25bfe58d719814`
- `auto`：`93cf7dd952a2c3075e5898c7f7c7fbd631091a2912633597f800903d2098a12c`

### 实际测试汇总

| 项目 | 结果 | 关键证据 |
|---|---|---|
| `tests/ace_acceptance.py` | **7/7 PASS**（`76.212s`） | `logs/ace_acceptance_final.log` |
| `V-01`（5 场景） | **5/5 PASS** | `empty`（`frames=5`）、`chinese_same_title`（`frames=7`，`launch\tnotes-b`）、`live_reorder`（`frames=9`，`launch\tnotes-b`）、`live_uninstall`（`frames=8`，`stale=1`、`launch_seq=0`）、`malformed_then_valid`（`frames=10`，恢复 `launch\tnotes-a`），均 `errors=[]` |
| `V-02`（真实 `autonix-notes`） | **PASS** | `verify-v02/launcher-ev.json`（`frames=108`、`errors=[]`、`launch_seq=3`、`__desktop_cmd="launch\tnotes"`），冷启 → 2.5s 空闲不重发 → 再次激活聚焦单实例 → 退出后重开新 PID；`notes-inst1.log`/`notes-inst2.log` |
| `V-03`（坏包拒绝与恢复） | **PASS** | `logs/verify-v03.json`：`bad_desktop`/`bad_manifest`/`bad_elf` 均 `rc=1` 并带精确原因；`restored` `rc=0` 输出 `auto.app/1` 清单 |
| `V-04`（断连/重连与历史边界） | **PASS** | `verify-v04/ev.json`（`frames=4`、`errors=[]`、`launch_seq=1`），退出 0 无残留；实测 AV 未默认写入 `$XDG_STATE_HOME/autoos/launcher/` |
| `av-independent`（Spark X11 解锁） | **PASS** | `logs/verify-av-independent.json`：`owner_pid=651996`、`windows=["0x6000004"]`、`4982.0ms`、`host_channel_wired=false` |
| `av-rq`（Spark X11 解锁） | **PASS** | `logs/verify-av-rq.json`：`endpoint="m35-004-av-rq"`、`owner_pid=652320`、`windows=["0x6200004"]`、`adopted=true`、`listener_gone=true`、`7298.1ms`、`host_channel_wired=false` |
| `a2r-independent` / `a2r-rq` | **blocked（跨仓）** | `logs/verify-a2r-independent.json`、`logs/verify-a2r-rq.json`（见下表移交） |

## 3. 跨仓移交与未决边界

| 责任方 | 事项 | 复验入口 / 依据 |
|---|---|---|
| `auto-ui` / `UI-278` | `--emitter auto` 报 ``button `` references missing ACE handler `PickCat` `` 且未回落；`--emitter rust-ui` 生成 `src/main.rs:465`（`used[best]=1` E0308）、`src/main.rs:615`（`PickCat(c)` E0308）及 `src/main.rs:526` `HostSnapshot` 7 处错误（`__at_len(&Vec<String>)`、`line.split("\t".to_string())`、`__at_len(&Split)`、`4×E0608 parts[0..3]`）；且生成 A2R 二进制未接 `surface_client` | 解决后重跑 `tests/verify_spark_launcher.py --mode a2r-independent/a2r-rq` |
| `auto-ui` / `auto-os` | `desktop_surface_io.rs` 缺宿主→Launcher 启动成功/失败结果反馈通道 | 见 [SD-01](../specs/launcher/spark-desktop-activation.md#3-已验证能力与跨仓阻断) |
| `auto-ui` / `auto-os` | `launcher.recent_apps.0..4` 在 AV 走内存 `.__st_<key>`，在 A2R 走 `auto_host_runtime::storage`，均未默认接 `$XDG_STATE_HOME/autoos/launcher/` | 按 C06 绑定后重跑 V-04 |
| `OS-102` | x64 B05 `linux_pkg.rs` 原安装消费门禁未改动，由 Aunix Wayland 现场验收 | `auto-os/host/desktop/src/linux_pkg.rs` |
| `auto-os` / `S5b` | Explorer/AutoTerm 实包尚未接入 Launcher 启动联调（本轮真目标以已验 `autonix-notes` 实跑） | 各产品包就绪后增量复验 |

## 4. 清理与约束

- 未推送远端，未修改 `auto-os/apps/*` 子模块指针，未触碰同机并行计划目录。
- 仓外材料 `/home/zpm/autostack/plan-artifacts/plan-004/auto-launcher` 已按受控流程清理（`src/` 锁镜像在清理前迁至后续活跃计划隔离目录），回收收据登记于 `/home/zpm/autostack/plan-artifacts/.retention/policy.json`。
