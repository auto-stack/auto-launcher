# spark-desktop-activation — Spark 桌面目录、意图去重、激活与故障恢复

状态：current-state（LAUNCHER-004 / LAUNCHER-005 / LAUNCHER-006 / M3.5 S5b 实测沉淀）。日期：2026-12-23。

## 职责与边界

在 [query-provider-core](query-provider-core.md) 之上约定 Spark ARM64 Linux 四种桌面承载模式（AV 独立窗、AV-RQ、A2R 独立窗、A2R-RQ）的宿主目录准入、稳定身份保持、重复激活意图去重、带序号回执关联、超时/失败与错件拒绝、真实 X11 聚焦与单实例核验、历史存储及跨仓边界。

## 1. 宿主目录快照与桌面通道（`HostSnapshot` / `LaunchResult`）

- **统一通道（AV 与 A2R）**：当 `AUTO_UI_IN_DESKTOP=1` 且 `AUTO_OS_SURFACE=028-launcher` 时启用 `auto-ui-runtime::ui::desktop_surface_client`（不依赖 `ace-bridge` 特性，由 AV 的 `ace_node_desktop/surface_client.rs`、A2R 独立窗 `devtools.rs` 与 A2R-RQ `headless.rs` + `client_runtime.rs` 共享；`AceNodeDesktopWindow::uses_generic_surface_client()` 返回 `false` 防止双泵）。宿主经 `stdin` 下行 JSON 引号转义的目录快照（每行 `id\ttitle\ticon\tcategory`），上行经 `stdout` 发射 `autoos.launch`。宿主关闭 `stdin`（EOF）时，桌面承载下的客户端干净退出（`rc=0`）。
- **能力协商与同 ID 序号关联（向后兼容）**：
  - 宿主在附着后优先下行 `autoos.surface.caps\tlaunch_seq=1`（老客户端自动忽略），通知客户端启用序号模式。
  - 启用 `launch_seq=1` 后，上行请求采用 3 列 `autoos.launch\t<id>\t<seq>`（`seq >= 1`），宿主校验并回显 5 列 `autoos.launch.result\t<id>\t<status>\t<detail>\t<seq>`，客户端转发 `LaunchResult("id|status|detail|seq")`；未协商该能力时退回既有 2 列请求与 3 列回执（`LaunchResult("id|status|detail")`）。
  - 一旦宿主协商 `launch_seq=1`，客户端对缺失序号的回执补 `|0` 守卫，应用侧 `pending_seq` 严格拒绝旧序号或 `0` 号回执，防止同 ID 迟到失败/成功覆盖新请求。
- **空目录与独立模式区分**：`hosted="1"` 时，字面空串 `""` 清空 mock 应用与快速链接，`load_state="empty"`、`nres=0`，清空 `sel_result_id` / `sel_provider` / `sel_target` / `actions_open`；独立模式（`hosted="0"`）保留调试样本。
- **畸形/冲突快照拒绝与恢复**：缺列或多列、包含 `\r`、空/纯空白或含空格 ID、空/纯空白标题、重复 ID 均整帧拒收，置 `load_state="error"`、`stale_selection="1"`、清空可启动项，禁止发射任何启动意图。下一个合法 `HostSnapshot` 自动清除错误并恢复。
- **卸载裁剪落盘**：合法 `HostSnapshot` 若修剪了已卸载应用的 `.recent` 槽位，仅在实际发生裁剪时调用 `.CommitRecent()` 同步写回持久化存储，避免为首次用户提前创建空存储文件。

## 2. 身份保持、过期选择、输入法守卫与意图去重

- **稳定身份**：同名中文或英文条目以 `(provider_id, result_id)` 区分；在线刷新且窗口可见时按该二元组重新定位选中项，换序不改变所选目标。
- **卸载与过期拒绝**：在线刷新若移除原已选 `apps` 项，立即置 `stale_selection="1"`、`load_error="selected item removed"` 并清空 `sel`/`sel_result_id`/`sel_provider`/`sel_target`/`actions_open`。`Pick` 与 `Launch` 均在 `stale_selection="1"` 或 `load_state="error"` 时直接返回；托管模式下 `Launch` 还校验目标 ID 仍存在于当前 `.apps_names`，拒绝任何控制字符。
- **输入法组合守卫**：`SetImeComposing`（兼容 `"on"/"off"` 与 `"1"/"0"`）开启期间，回车（`Pick`）与 `Escape` 不派发启动或关闭。
- **键鼠一致准入**：`ClickGrid` 与 `Pick`/`Launch` 共用 `apps_admit`/`ql_admit`。
- **重复激活去重与超时恢复**：`launch_seq` 仅在显式 `.Launch(name)` 中递增，`desktop_surface_client` 写出并刷新后推进已发序号。空闲重绘不重复发出 `autoos.launch`；用户再次有意选中并确认会递增 `launch_seq`/`pending_seq` 并再发一次意图，由宿主聚焦已运行单实例窗口或冷启新 PID。回执缺席时，`LaunchTimeout`（兼容 `"<seq>"` / `"seq=<seq>"`）仅对匹配当前 `pending_seq` 的在途请求清挂起、置 `launch_error="launch receipt timeout"` 且不写入 `.recent`，随后重试可恢复。

## 3. 已验证能力、聚焦证明标准与跨仓边界

### 聚焦与单实例证明准则（禁止以日志代证）

验证二次回车聚焦时，不得仅依据宿主 stdout/stderr 文本判断成功；必须联合核对：
1. 首次启动目标 A 后切换到目标 B，使 X11 活动焦点实际离开目标 A；
2. 再次从 Launcher 经真实键鼠输入查询并回车选择目标 A；
3. X11 `GetInputFocus` 回到目标 A 窗口、窗口堆叠顺序中目标 A 位于最前（topmost），且目标 A 存活进程集合仅为原单一 PID（未拉起第二实例）；
4. 负控验证（去掉宿主绑定 `unbound_host`、只记日志未移焦 `log_only_focus`、拉起第二实例冒充聚焦 `second_instance_spoof`）必须被同一校验器明确拒绝。

| 维度 | 状态 | 依据 / 移交 |
|---|---|---|
| AV 独立窗对照（OS-105 行 72） | **已验证（`host_receipt_wired=true`）** | `verify_spark_launcher.py --mode av-independent`（私有 `Xvfb` + XTEST，`48.471s`）：双目标真包 `auto-term`/`os-config` 冷启 → 移焦 → 再次回车真 X11 聚焦与单实例 PID 去重 → 坏目标失败不污染存储 → 畸形快照恢复 → 宿主断连 `rc=0` → 反序清单重开读回（`$XDG_STATE_HOME/autoos/launcher/storage.json`）与 `user2` 隔离，`:1` 零污染、零残留监听 |
| AV-RQ（OS-105 行 75） | **已验证（`host_receipt_wired=true`）** | `verify_spark_launcher.py --mode av-rq`（私有 `Xvfb` + 真实 `rqhost` + XTEST，`56.459s`）：全 7 阶段实测通过，单实例 PID 复用、`rqhost` adopt + 首帧 + EOF 干净退出（`rqhost_rc=0`）、AV XDG 重开读回与 `user2` 隔离、零残留监听 |
| A2R 独立窗（OS-105 行 77） | **已验证（`host_receipt_wired=true`）** | `auto-ui@9d24709ba9c1` 共享 `desktop_surface_client` 接入 `devtools.rs`；`verify_spark_launcher.py --mode a2r-independent`（`52.924s`）：`028-launcher` A2R dev 包实测全 7 阶段通过，`a2r-storage.json`（`AUTO_VM_STORAGE_FILE`）无双引号污染且反序清单重开读回与 `user2` 隔离通过 |
| A2R-RQ（OS-105 行 79） | **已验证（`host_receipt_wired=true`）** | `auto-ui@9d24709ba9c1` 共享 `desktop_surface_client` 接入 `headless.rs` + `client_runtime.rs`；`verify_spark_launcher.py --mode a2r-rq`（`63.306s`）：`028-launcher` A2R dev 包 + `rqhost` 实测全 7 阶段通过，`a2r-storage.json` 重开读回与 `user2` 隔离、EOF 退出与监听回收全过 |
| 协议序号关联、超时/IME 守卫与负控 | **已验证** | `auto-ui-runtime --lib` `desktop_surface` 3/3 + `scoped_commands_and_flat_rows` 1/1（`0.00s`）；`ace_acceptance.py` 17/17 PASS（新增 `test_13..16` 为 `3.262s`–`7.960s`）；`verify_spark_launcher.py` V-01 6/6（含 `sequenced_same_id_stale_rejected`）、V-03 坏包拒收 4/4、V-04 三项负控全部正确拒收 |
| 存储语义并存 | **已保留并双端验证** | AV 沿用 `ace_app_storage`（`$XDG_STATE_HOME/autoos/<app_id>/storage.json`），A2R 沿用 `auto_host_runtime::storage`（`AUTO_VM_STORAGE_FILE`）；`CommitRecent` 显式绑定 `str` 变量消除 A2R 写入多余双引号 |
| 真实宿主在线卸载刷新 / 跨应用目录参数链 | **未闭（交下游）** | 安装态卸载刷新与 `Launcher → Explorer → AutoTerm` 跨应用目录传参保持交 `C06-A` / `OS-108`、`OS-109`；可重放清单与目标结果交 `OS-111`、`1420` |
| 其它 ASCII 控制字符（`<0x20` 除 `\r`/`\t`/`\n`） | 已知限制 | 当前 `HostSnapshot` 检查 `\r`、`\t`（列数）、`\n`（分行），其余控制字符由宿主 `desktop_surface_client.rs` / `desktop_surface_io.rs` `char::is_control` 二次兜底 |

## 4. 相关

[查询合同](query-provider-core.md) · [计划 004](../../plans/archive/004-m35-spark-launcher.md) · [计划 005](../../plans/archive/005-m3-launcher-activation-and-refresh.md) · [计划 006](../../plans/archive/006-m35-spark-launch-receipts.md) · [交付报告 006](../../reports/plan-006.md) · [独立复审 006](../../reviews/plan-006.md)
