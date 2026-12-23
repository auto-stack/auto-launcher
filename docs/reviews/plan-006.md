# LAUNCHER-006 — 独立终审记录（`review_scope: final` / T-05 / AC-04）

- **计划**：[PLAN-006](../plans/archive/006-m35-spark-launch-receipts.md) r1（M3.5 S5b · Launcher 三种窗口的真实启动、聚焦与回执）
- **仓库 / 分支**：`/home/zpm/autostack/auto-launcher` · `main`（跨仓依赖：`/home/zpm/autostack/.wt/launcher-006/auto-ui` · `launcher-006`）
- **基线提交**：`auto-launcher@784b32058d1d5661daff021762270721df2cec9d` · `auto-ui@278837b4289e7e36816cae65cad83d1be694f106`
- **审查提交（`reviewed_commit`）**：
  - `auto-launcher`：`eca9ce7c512ad87e922b3ec095ced98e1e7bdc94`（4 文件，`+1741 / -902`）
  - `auto-ui`：`9d24709ba9c155cffc5b3bc2cd850b52a4c86a7d`（12 文件，`+494 / -103`）
- **复审人**：独立只读终审子代理（`c2a32d84-6cb8-42be-a6ae-25b3cfd472b3`）— 未改文件、未执行构建、未开窗口
- **结论**：**`pass`**（0 项阻断发现，5 项低/非阻断观察）

## 跨仓基线与隔离卫生核查

- `auto-ui` 主检出（`/home/zpm/autostack/auto-ui`，`spark-desktop-parity`）与 `auto-os` 主检出（`/home/zpm/autostack/auto-os`，`spark-desktop-parity`）均未被本案修改；联合排期 `v06-m3-m35-execution.md` 未被修改。
- 独立 worktree 组 `/home/zpm/autostack/.wt/launcher-006/` 内含 **0 个符号链接**；隔离构件目录 `plan-artifacts/plan-006/auto-launcher/r1/` 中全部二进制与包摘要及时间戳早于或匹配冻结提交（`auto-ui-tool` `61f29f29…`、`emit-aunix-a2r-app` `cadc16b4…`、`028-launcher` ELF `30e34e00…`、`auto-term` ELF `ce5d47fa…`、`os-config` ELF `11237598…`），实测完成后零源码改动。
- 实测进程与私有 socket 均已回收（`ps` 与 `/proc/net/unix` 零残留）。

## AC-01～AC-05 证据映射

| AC | 状态 | 独立核查证据（`r1/` 原始记录与冻结提交） |
|---|---|---|
| **AC-01**（V-01） | **满足** | 逐跳核对 `desktop_host.rs` → `desktop_surface_io.rs`（`sync_channel(8)`、下行 `autoos.surface.caps\tlaunch_seq=1`、兼容 2 列/3 列 `autoos.launch` 并拒绝 `seq=0`/非数字/4 列/控制字符、回显可选第 5 列 `\t<seq>`）→ `desktop_surface_client.rs`（共享于 AV `ace_node_desktop/surface_client.rs`、A2R 独立窗 `devtools.rs`、A2R-RQ `headless.rs`+`client_runtime.rs` 及 `auto_ui_tool.rs` EOF 退出）。`AceNodeDesktopWindow::uses_generic_surface_client()` 覆写为 `false` 避免双泵。`verify-all.json` V-01 6/6 `rc=0`（新增 `sequenced_same_id_stale_rejected` `8.508s` 拒绝过期 `seq=1` fail 与无序号欺骗并提交 `seq=2`）；`ace-times.json` **17/17 PASS**（总 `99.276s`，零跳过，新增 `test_13..16` 为 `3.262s`～`7.960s` 均 ≤10.000s）；`auto-ui-runtime --lib` `desktop_surface` 3/3（`0.00s`）与 `scoped_commands_and_flat_rows` 1/1（`0.00s`）全过。 |
| **AC-02**（V-02） | **满足** | `tests/verify_spark_launcher.py` 使用私有 `Xvfb`、真实 XTEST 键鼠、双目标隔离真包（`auto-term`、`os-config`）与共享 X11 `GetInputFocus` + 窗口堆叠 topmost + 单实例活 PID 集合校验（`validate_focus_and_single_instance`）。`verify-all.json` 及各模式 `storage`/`rqhost-main.log` 证明四模式全过且 `host_receipt_wired=true`：<br>- 行 72 对照 `av-independent`（`48.471s`）：`auto-term` PID `3403622` 冷启→`os-config` 移焦→再次回车聚焦 `0x1000002 -> 0xa00002`（topmost `0xa00002`，活 PID `[3403622]`）→反序清单重开读回 `auto-term\t1`、`user2` 读回 `os-config\t1`；<br>- 行 75 `av-rq`（`56.459s`）：同证（PID `3405467` 复用，`rqhost` adopt + 首帧 + EOF `rc=0`）；<br>- 行 77 `a2r-independent`（`52.924s`）：同证（PID `3414228` 复用，`a2r-storage.json` 干净写入无多余双引号的 `"auto-term"`/`"os-config"`，`user2` 隔离）；<br>- 行 79 `a2r-rq`（`63.306s`）：同证（PID `3418925` 复用，`rqhost` adopt + 首帧 + EOF `rc=0`，`a2r-storage.json` 干净读回）。 |
| **AC-03**（V-03/04） | **满足** | `src/front/app.at` 核对 `pending_seq`、`LaunchTimeout`、`SetImeComposing`（阻塞 `Pick`/`Escape`）、`HostSnapshot` 仅实际裁剪时 `.CommitRecent()` 及错误横幅可见。`verify-all.json` V-03 坏包拒收 4/4（`bad_desktop`/`bad_manifest`/`bad_elf` `rc=1`，`restored` `rc=0`）；四模式 Phase 4～5 均核过过期/重复/幻影/无序号回执忽略、真实坏 ELF `bad-target` 失败不污染存储、畸形清单阻断与恢复、宿主断连 `rc=0`。V-04 负控 3/3 被共享校验器真实拒绝：`unbound_host`（`host_receipt_not_wired`）、`log_only_focus`（真实 X11 `win_a=0x200002` / `win_b=0x800002` / `actual_focus=0x800002` → `focus_not_acquired`）、`second_instance_spoof`（真实双 `auto-term` PID `[3402338, 3402901]` → `duplicate_instance_detected`）；全模式 `desktop_unpolluted=true`、`leaked_listeners=[]`。 |
| **AC-04** | **满足** | 本独立终审已逐项核对冻结提交、原始取证、哈希、被拒负控原件与仓库清洁度；无假通过、无跳过用例、无跨平台替代证据。 |
| **AC-05** | **待 T-06 merge** | `auto-ui/master` 落盘、`SD-01` 规范更新、`docs/reports/plan-006.md`、计划归档及专树/隔离材料清理。 |

## 发现（全部低 / 非阻断）

- **L-01（低 · `auto-ui` `devtools.rs:3033-3067`）**：`DevToolsWrapper::from_inner` 已初始化 `surface`，但 `run_app_with_task_devtools` 的 `.subscription(...)` 尚未挂接 `surface_poll_subscription`。`028-launcher` 走 `run_app_devtools` 不受影响；后续若引入异步初始化的桌面 surface 应用需补齐。
- **L-02（低 · `src/front/app.at:1980-2018`）**：`LaunchTimeout` 目前为消息驱动（`ace_acceptance.py::test_14` 已覆盖），运行态尚无内部墙钟自动定时派发；低风险在于用户再次打开并回车会递增 `launch_seq`/`pending_seq` 直接覆盖卡死请求并拒绝迟到旧回执。
- **L-03（低 · `tests/verify_spark_launcher.py:1579`）**：Phase 3 `live_a_pids` 检查测试宿主记录的 `target_procs[t_a["id"]]["all_pids"]` 存活集合，未额外扫描私有 Xvfb 上的 `/proc/*/exe`；在隔离自持测试宿主且 V-04 `second_instance_spoof` 实测双真 PID 拒收的前提下可接受。
- **L-04（低 · `src/front/app.at:469-475`）**：`.launch_error` 已在命令面板页脚渲染（`app.at:377-379`），九宫格模式页脚未重复展示；`.Open` 始终重置到面板模式，影响轻微。
- **L-05（低 · `auto-ui` `auto_ui_tool.rs:453`）**：`run_internal_vm_session_ace` 中 `accept_surface_receipt` 缺少 `#[cfg(feature = "ace-vue")]` 守卫（历史已有，默认工具特性下无害）。

## `SD-01` 评估与计划元数据确认

- `SD-01` 范围明确，T-06 应更新 `docs/specs/launcher/spark-desktop-activation.md` §1 与 §3，反映共享 `desktop_surface_client.rs`、`autoos.surface.caps\tlaunch_seq=1` 协商与四模式 `host_receipt_wired=true` 真实 X11 聚焦/单实例实测结果，并保持线上卸载刷新与目录传参交下游（`C06-A` / `OS-108`、`OS-109`）不变。
- 计划 frontmatter 已随本终审更新 `supersedes_spec_components: [docs/specs/launcher/spark-desktop-activation.md]`、`affects: [auto-launcher/launcher, auto-ui/desktop-surface]`。
