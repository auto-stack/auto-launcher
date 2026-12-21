# LAUNCHER-005 — 交付报告（M3 C06 · Launcher 真实启动、聚焦和卸载刷新）

- **计划**：[PLAN-005](../plans/archive/005-m3-launcher-activation-and-refresh.md)（6/6，`archived`，`plan_revision: 2`）
- **仓库 / 分支**：`/home/zpm/autostack/auto-launcher` · `main`
- **基线与审查提交**：`base_commit` `24efebc495a79050df5d3e31fc402e2f406a4cc3`；`reviewed_commit` `8dd81e0c1d7eb79e1ac83d9f1d7eacbb42fa624a`（`24efebc495..8dd81e0`：5 文件，`+598 / -60`）
- **跨仓已合入基线**：
  - `auto-ui`：`master` `d613af87`（含 **`3d8df5e4`** `feat(ui-launcher-005): launch receipt downlink and per-app AV storage`，与原专树 `a66a245c` `git patch-id --stable` 完全一致：`829eee5e21d859285f04a08bbfec5a84c7a068c0`）
  - `auto-os`：`main` `09a90ca8188110ce11389f715ca0488a2a4f85bb`
- **独立终审**：[plan-005.md](../reviews/plan-005.md) — **`pass`**（0 项阻断发现，L-01～L-06 均为低/非阻断）
- **规范更新（`SD-01`）**：[spark-desktop-activation.md](../specs/launcher/spark-desktop-activation.md)

## 1. 交付范围

1. **回执驱动历史（`src/front/app.at`）**：托管模式下 apps 启动登记 `pending_id`/`pending_key`，新增 `LaunchResult("id|status|detail")`；`ok`/`focus` 写入最近五槽（抽为 `CommitRecent`），`fail` 不写并留 `launch_error`，错 ID / 无分隔符 / 未知状态 / 重复回执无副作用；合法快照到达修剪已卸载 apps 最近项。
2. **跨仓宿主回执与 per-app AV 存储（`auto-ui@3d8df5e4`）**：`desktop_host` → `desktop_surface_io` (`Downstream::Line`) → `auto_ui_tool` stdin (`autoos.launch.result\t<id>\t<status>\t<detail>`) → `surface_client` → `LaunchResult`；新增 `ace_app_storage`（`ace_widget_host` 进程表绑定 `$XDG_STATE_HOME/autoos/<app_id>/storage.json`）。
3. **验证覆盖（`tests/ace_acceptance.py`、`tests/verify_spark_launcher.py`）**：新增 `test_06..12`、`test_registry_snapshot` 与 `host-integration` / 四格真窗检查。

## 2. `r16-landed` 验证汇总（`auto-ui@d613af87` + `auto-os@09a90ca`）

### 工具与包摘要（Spark Linux ARM64，`--locked --offline`）

- `auto-ui-tool`：`1517190792d421541b4b306f5893963e29a77a02fab5542b4d498226c43f32c7`
- `emit-aunix-a2r-app`：`bb2ebaa5b61c36bbcaed82bf770e0de51b6b5c987af6186f7b783fe995b3c101`
- `ui-desktop`（`--features ace-min,auto-ui-runtime/linux-x11`）：`990f3e3746df138a9451d0000b6e0dddd27b7cbe4add0227790bf0abc46662f1`
- `auto`：`26b43d89b0256ba06e5b306f5b30e635fcccdeb4f409ee71719a7614173298edc88603`
- A2R Launcher 包（`spark-arm64-dev`）：ELF `8e8120a7f42167a3fa9756571d50bf0c94055fe782028f5b8db7fb15242fabb5`、`package-manifest.json` `14806e9f8f442e6eaf3e380ee0e1ad8d7393934abec182d34d10573f0691ad3d`、`launcher.release.json` `49ae64cbf35b703b1601145bf46446a1ea828cdaefffb6f026a3f9f4c00e01d9`

### 测试与真窗结果

| 检查 | 结果 | 关键证据 / 耗时 |
|---|---|---|
| 真实 `ui-desktop` `rc1`（私有 `Xvfb :7`） | **PASS** | `69.1s`，`launch_seq=2`，`LaunchResult` `ok` → `focus`，单实例 `auto-term` PID `110745`（`etimes=61`），`recent_head="auto-term"`，落盘 `storage.json`，`errors=[]` |
| 真实 `ui-desktop` `rc2`（重启读回） | **PASS** | `13.6s`，复用 `rc1/state`，`recent_n=1`、`recent_head="auto-term"`、`sel_result_id="auto-term"` |
| 真实 `ui-desktop` `rc3`（双用户隔离） | **PASS** | `13.6s`，新用户 `recent_n=0`、`storage=null`、`state_apps=[]` |
| `ace_acceptance.py` | **13/13 PASS** | 新增 `test_06..12` 与 `test_registry_snapshot` 为 `3.125s`–`6.955s` ≤10s（既有 `test_05` `15.995s`） |
| `host-integration` | **PASS** | `mock_host_stdin`；`v01` 5/5、`v02` Notes 冷启/聚焦/重开/`fail` 回执（`launch_seq=4`）、`v03` 三类坏包 `rc=1` 与恢复 `rc=0`、`v04` 断连重连 `rc=0` |
| `av-independent`（X11 `:1`，会话 `9776`） | **PASS** | PID `101594`、`0x6000004`、`5403.6ms`、`host_receipt_wired=false` |
| `av-rq`（X11 `:1`，会话 `9776`） | **PASS** | PID `117127`、`0x5e00004`、`m35-005-av-rq`、`adopted=true`、`listener_gone=true`、`7527.8ms`、`host_receipt_wired=false` |
| `a2r-independent`（X11 `:1`，会话 `9776`） | **PASS** | PID `119537`、`0x5e00004`、`40825.1ms`、`host_receipt_wired=false` |
| `a2r-rq`（X11 `:1`，会话 `9776`） | **PASS** | PID `119718`、`0x5e00004`、`m35-005-a2r-rq`、`adopted=true`、`listener_gone=true`、`41393.7ms`、`host_receipt_wired=false` |

## 3. 已知边界与跨仓交接

- **`C06-A`（`OS-108 D06`、`OS-109 J02`）**：安装态目录增删/卸载在线刷新（`ui-desktop` 当前启动时装载注册表）、`Launcher → Explorer → AutoTerm` 跨应用目录参数传递、真实宿主 `fail` 回执触发。
- **A2R 宿主回执**：A2R 二进制尚未接 `surface_client`（`host_receipt_wired=false`）。
- **`S5b-K`（`OS-105`）**：Spark KVM/QEMU Aunix ARM64 来宾验收。
- **复审低级注记（L-01～L-06）**：`HostSnapshot` 修剪 `.recent` 未立即落盘、`app.at` 注释陈旧等均非阻断，详见 [plan-005.md](../reviews/plan-005.md)。

## 4. 清理与约束

- 已核 `.wt/launcher-005` 零符号链接；`.wt/launcher-005/auto-ui`（`a66a245c` == `3d8df5e4`）与 `.wt/launcher-005/auto-os`（`e0fbedc`，`main` 祖先）已安全移除并清理合并分支 `launcher-005`；其余无 git 暂存副本一并核验干净后移除。
- `plan-artifacts/plan-005/auto-launcher` 已按归档流程回收并更新 `/home/zpm/autostack/plan-artifacts/.retention/policy.json`。
