# LAUNCHER-005 — 独立终审记录（`review_scope: final` / T-05 / AC-04）

- **计划**：[PLAN-005](../plans/archive/005-m3-launcher-activation-and-refresh.md) r2（M3 C06 · Launcher 真实启动、聚焦和卸载刷新）
- **仓库 / 分支**：`/home/zpm/autostack/auto-launcher` · `main`
- **基线提交**：`24efebc495a79050df5d3e31fc402e2f406a4cc3`
- **前序提交**：`644a21f4d9e0cd4b45c8be466c850f46af475d0f`
- **审查提交（`reviewed_commit`）**：`8dd81e0c1d7eb79e1ac83d9f1d7eacbb42fa624a`（`24efebc495..8dd81e0`：5 文件，`+598 / -60`）
- **复审人**：独立只读终审子代理（`30fa2d04-c28a-4292-afc9-f3aac64af3ca`）— 未改文件、未执行构建、未开窗口
- **结论**：**`pass`**（0 项阻断发现）

## 跨仓基线核查

- `auto-ui`：`master` HEAD `d613af87`，`3d8df5e4ebed1e5970fea19f02d4aa444064d1b2` 是 `d613af87` 的祖先，且与 `.wt/launcher-005/auto-ui`（`a66a245c3cea1c17c6794fd3b3b4e86ceb1deaa0`）的 `git patch-id --stable` 完全一致（`829eee5e21d859285f04a08bbfec5a84c7a068c0`，9 文件 `+307 / -20`）。
- `auto-os`：`main` HEAD `09a90ca8188110ce11389f715ca0488a2a4f85bb`（干净）。

## AC-01～AC-05 证据映射

| AC | 状态 | 独立核查证据（`r16-landed/` 与代码） |
|---|---|---|
| **AC-01**（V-01） | **满足** | `host-integration.log`：`v01` 5/5 `rc=0`（`empty`、`chinese_same_title`、`live_reorder`、`live_uninstall`、`malformed_then_valid`）。`live_uninstall` 置 `stale_selection="1"`、`load_error="selected item removed"`、`launches=[]`；`chinese_same_title` 精确发起 `notes-b` 且未收前 `pending_id="notes-b"`、`recent_n=0`。`candidate/SHA256SUMS` 4/4 通过（`ui-desktop.exe` `990f3e37…`）。 |
| **AC-02**（V-02） | **满足** | 真实 `ui-desktop`（私有 `Xvfb :7`）`rc1`（`69.1s`，`errors=[]`）：`HostSnapshot` → `Open`/`SetQ("终端")`/`Pick`（`launch_seq=1`，`pending_id="auto-term"`，`recent_n=0`）→ `LaunchResult`（`ok`，`recent_n=1`，`recent_head="auto-term"`）→ 二次 `Open`/`SetQ`/`Pick`（`launch_seq=2`）→ `LaunchResult`（`focus`，单实例 PID `110745`、`etimes=61`，`host.log` 仅派发一次）。落盘 `storage.json`；`rc2`（`13.6s`）重启读回 `recent_head="auto-term"`；`rc3`（`13.6s`）新用户隔离 `recent_n=0`、`storage=null`、`state_apps=[]`。 |
| **AC-03**（V-03/04） | **满足** | `src/front/app.at` 忽略错 ID / 无分隔符 / 未知状态回执（不清空 `pending_id`），`fail` 不写 `.recent` 仅留 `launch_error`，重复回执无副作用。`ace/ace-times.json` **13/13 `ok: true`**（新增用例 `3.125s`–`6.955s` ≤10s）。`host-integration.log`：`v02` Notes 冷启 PID `79992` → 聚焦同窗 → 退出 → 重开 PID `82853` → `fail_receipt`（`launch_seq=4`，`recent_n_after=1`）；`v03` 三类坏包均 `rc=1`、`restored` `rc=0`；`v04` 断连/重连 `rc=0`。四格真窗全 `status: "pass"`（`host_receipt_wired: false`）：`av-independent`（`5403.6ms`）、`av-rq`（`7527.8ms`，`adopted=true`，`listener_gone=true`）、`a2r-independent`（`40825.1ms`）、`a2r-rq`（`41393.7ms`，`adopted=true`，`listener_gone=true`）。三个 A2R 哈希（`8e8120a7…`、`14806e9f…`、`49ae64cb…`）与 §9 一致。 |
| **AC-04** | **满足** | 本独立终审完成；`SD-01` 评估通过。 |
| **AC-05** | **待 T-06 merge** | 正式报告、归档与专树/材料清理。 |

## 发现（全部低 / 非阻断）

- **L-01（低 · `src/front/app.at:687-715`）**：在线刷新修剪已卸载应用 `.recent` 时未调 `.CommitRecent()` 立即覆写磁盘（重启后新 `HostSnapshot` 会再次修剪内存态；建议 `C06-A` 关注）。
- **L-02（低 · `src/front/app.at:1818-1819`）**：`.CommitRecent` 注释仍写“AV 为内存字段”，未随 `auto-ui@3d8df5e4` 更新。
- **L-03（低 · 产物卫生）**：`r16-landed/SHA256SUMS` 记有重建前 `ui-desktop` 哈希 `8ee2796a…`；实际驱动 `rc1..rc3` 的 `candidate/SHA256SUMS` 与 `ace-candidate.json` 均为 `990f3e37…`。`rc1/host.log` 有 `rc1/run` 权限 `775` 及缺 `libautoterm_core.so` 提示，不影响 Launcher 回执与 XDG 持久化取证。
- **L-04（低 · 测试耗时）**：既有 `LAUNCHER-004` `test_05` 耗时 `15.995s`（未改动）；其余 12 例均 ≤`6.955s`。
- **L-05（低）**：`host-integration.log` `v01` 4 个子例有 Wayland socket >108 字节提示（均 `rc=0`；`av-rq`/`a2r-rq` 已用短路径 `l5rq-*`）。
- **L-06（低）**：`v04.av_wrote_xdg_state_home` 为 `false`（该子例仅测断连/重连，未触发 `LaunchResult`；真实 XDG 持久化已由 `rc1`～`rc3` 证实）。

## 非阻断边界 / 下游保留

1. `ui-desktop` 注册表启动时装载，安装态卸载刷新交 `C06-A` / `OS-108`、`OS-109`。
2. A2R `host_receipt_wired=false`（未接 `surface_client`），日志与 `SD-01` 均诚实标注。
3. `Launcher → Explorer → AutoTerm` 跨应用目录参数链交 `OS-108` / `OS-109`。
4. 真实宿主 `fail` 回执由 `desktop_host.rs` 与 mock 宿主 `v02` 覆盖，未在真桌面故意触发。
5. 其它 ASCII 控制字符 `<0x20` 由宿主 `char::is_control` 二次兜底。

## `SD-01` 评估

`docs/specs/launcher/spark-desktop-activation.md` 与实际实现、`auto-ui@3d8df5e4`/`d613af87` 及 `r16-landed` 证据逐项一致，**确认通过**。
