# spark-desktop-activation — Spark 桌面目录、意图去重、激活与故障恢复

状态：current-state（LAUNCHER-004 / M3.5 S5b C06 实测沉淀）。日期：2026-12-20。

## 职责与边界

在 [query-provider-core](query-provider-core.md) 之上约定 Spark ARM64 Linux（AV 通道与 A2R 状态）的宿主目录准入、稳定身份保持、重复激活意图去重、错件拒绝、历史存储及跨仓边界。

## 1. 宿主目录快照（`HostSnapshot`）

- **通道（AV）**：仅当 `AUTO_UI_IN_DESKTOP=1` 且 `AUTO_OS_SURFACE=028-launcher` 时启用 `surface_client.rs` / `desktop_surface_io.rs`。宿主经 `stdin` 发送 JSON 引号转义的完整快照（每行 `id\ttitle\ticon\tcategory`），上行经 `stdout` 接收 `autoos.launch\t<id>`。
- **空目录与独立模式区分**：`hosted="1"` 时，字面空串 `""` 清空 mock 应用与快速链接，`load_state="empty"`、`nres=0`，清空 `sel_result_id` / `sel_provider` / `sel_target` / `actions_open`；独立模式（`hosted="0"`）保留调试样本。
- **畸形/冲突快照拒绝与恢复**：缺列或多列、包含 `\r`、空/纯空白或含空格 ID、空/纯空白标题、重复 ID 均整帧拒收，置 `load_state="error"`、`stale_selection="1"`、清空可启动项，禁止发射任何启动意图。下一个合法 `HostSnapshot` 自动清除错误并恢复。

## 2. 身份保持、过期选择与意图去重

- **稳定身份**：同名中文或英文条目以 `(provider_id, result_id)` 区分；在线刷新且窗口可见时按该二元组重新定位选中项，换序不改变所选目标。
- **卸载与过期拒绝**：在线刷新若移除原已选 `apps` 项，立即置 `stale_selection="1"`、`load_error="selected item removed"` 并清空 `sel`/`sel_result_id`/`sel_provider`/`sel_target`/`actions_open`。`Pick` 与 `Launch` 均在 `stale_selection="1"` 或 `load_state="error"` 时直接返回；托管模式下 `Launch` 还校验目标 ID 仍存在于当前 `.apps_names`，拒绝任何控制字符。
- **键鼠一致准入**：`ClickGrid` 与 `Pick`/`Launch` 共用 `apps_admit`/`ql_admit`。
- **重复激活去重**：`launch_seq` 仅在显式 `.Launch(name)` 中递增，`SurfaceClient::publish` 在写出并刷新后更新 `self.sent = *seq`。空闲重绘不重复发出 `autoos.launch`；用户再次有意选中并确认（第二次 `Open`/`SetQ`/`Pick`）会递增 `launch_seq` 并再发一次意图，由宿主决定聚焦已运行单实例窗口还是退出后冷启新 PID。

## 3. 已验证能力与跨仓阻断

| 维度 | 状态 | 依据 / 移交 |
|---|---|---|
| AV 独立窗与 RQHost（Spark X11） | 已验证 | `av-independent`（`windows=["0x6000004"]`）、`av-rq`（`adopted=true`、`listener_gone=true`）；注意独立窗脚本不注入 `AUTO_UI_IN_DESKTOP` 管道，管道与真实 `autonix-notes` 联动由 V-01/V-02/V-04 单独验证 |
| 坏包拒绝与恢复（Spark ARM64 开发包） | 已验证 | `emit-aunix-a2r-app verify` 拒收篡改 `.desktop`、`package-manifest.json` 与 ELF 字节；恢复原件通过。x64 B05 `linux_pkg.rs` 原门禁未动，交 `OS-102` |
| AV 启动结果反馈通道 | **缺失（跨仓）** | `desktop_surface_io.rs` 当前仅单向上行 `autoos.launch\t<id>`，无宿主成功/失败回传，Launcher 无法区分“已发意图”与“宿主启动成功”。交 `auto-ui` / `auto-os` |
| `launcher.recent_apps.0..4` 持久化路径 | **未默认接 C06 XDG（跨仓）** | AV 将 `storage.get/set` 改写为内存字段 `.__st_<key>`；A2R 走 `auto_host_runtime::storage`（`AUTO_VM_STORAGE_FILE` 或临时目录）。两者均未默认绑定 `$XDG_STATE_HOME/autoos/launcher/`。交 `auto-ui` / `auto-os` |
| A2R `spark-arm64-dev` 打包与真窗 | **blocked（跨仓）** | `--emitter auto` 报 ``button `` references missing ACE handler `PickCat` `` 且未回落；`--emitter rust-ui` 触发 `used[best]=1`（E0308 `Value` vs int）、`PickCat(c)`（E0308 `__at_str(&String)`）及 `src/main.rs:526` `HostSnapshot` 7 处生成错误（`__at_len(&Vec<String>)`、`line.split("\t".to_string())`、`__at_len(&Split)`、`4×E0608 parts[0..3]`），且生成二进制未接 `surface_client`。交 `auto-ui` / `UI-278` / `OS-102` |
| 其它 ASCII 控制字符（`<0x20` 除 `\r`/`\t`/`\n`） | 已知限制 | 当前 `HostSnapshot` 检查 `\r`、`\t`（列数）、`\n`（分行），其余控制字符由宿主 `surface_client.rs` / `desktop_surface_io.rs` `char::is_control` 二次兜底 |

## 4. 相关

[查询合同](query-provider-core.md) · [计划 004](../../plans/archive/004-m35-spark-launcher.md) · [交付报告](../../reports/plan-004.md) · [独立复审](../../reviews/plan-004.md)
