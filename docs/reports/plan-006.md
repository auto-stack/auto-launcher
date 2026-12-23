# LAUNCHER-006 — 交付报告（M3.5 S5b · Launcher 三种窗口的真实启动、聚焦与回执）

- **计划**：[PLAN-006](../plans/archive/006-m35-spark-launch-receipts.md)（6/6，`archived`，`plan_revision: 1`）
- **承接行**：OS-105 原始台账第 **75** 行（AV-RQ）、第 **77** 行（A2R 独立窗）、第 **79** 行（A2R-RQ），保留第 **72** 行（AV 独立窗）为同源对照
- **仓库 / 分支**：`/home/zpm/autostack/auto-launcher` · `main`
- **基线与审查提交**：
  - `auto-launcher`：`base_commit` `784b32058d1d5661daff021762270721df2cec9d` → `reviewed_commit` `eca9ce7c512ad87e922b3ec095ced98e1e7bdc94`（4 文件，`+1741 / -902`）→ review 文档提交 `d7118243becbee53fd8426d71994b58e71958a13`
  - `auto-ui`：`base_commit` `278837b4289e7e36816cae65cad83d1be694f106` → `reviewed_commit` & `master` 落盘提交 `9d24709ba9c155cffc5b3bc2cd850b52a4c86a7d`（12 文件，`+494 / -103`，无损快进至 `auto-ui/master`）
  - 只读基线：`auto-lang@59b4e8259`、`auto-os@ba8b3e0`（`main`）、`auto-term@c6aeaafaba5a`、`os-config@d18d4f8d506a`（主检出 `auto-ui`/`auto-os` 未受影响）
- **独立终审**：[plan-006.md](../reviews/plan-006.md) — **`pass`**（0 项阻断发现，L-01～L-05 均为低/非阻断观察）
- **规范更新（`SD-01`）**：[spark-desktop-activation.md](../specs/launcher/spark-desktop-activation.md)

## 1. 交付范围

1. **统一 AV/A2R 桌面通道与序号协议（`auto-ui@9d24709ba9c1`）**：
   - 新增不依赖 `ace-bridge` 特性的 `crates/auto-ui-runtime/src/ui/desktop_surface_client.rs`，由 AV（`ace_node_desktop/surface_client.rs`）、A2R 独立窗（`devtools.rs`）、A2R-RQ（`headless.rs` + `client_runtime.rs`）共同消费；`Component::uses_generic_surface_client()` 在 `AceNodeDesktopWindow` 覆写为 `false` 防止双泵；宿主关闭 `stdin`（EOF）时四条链路均干净退出（`rc=0`）。
   - `desktop_surface_io.rs` / `desktop_host.rs` 增加向后兼容能力协商 `autoos.surface.caps\tlaunch_seq=1`（先于目录快照下行）、支持 2 列旧请求与 3 列带序号请求 `autoos.launch\t<id>\t<seq>`（拒绝 `seq=0`/非数字/控制字符）、回显可选第 5 列 `\t<seq>`，并将通道缓冲容量由 1 扩至 8；从协议根因闭环 §10 同 ID 过期回执反例。
2. **Launcher 状态机与存储修复（`auto-launcher/src/front/app.at`）**：
   - 新增 `pending_seq`、`LaunchTimeout`（兼容 `"1"` 与 `"seq=1"`）、4 字段 `LaunchResult("id|status|detail|seq")`（兼容 3 字段旧协议）、`SetImeComposing`（兼容 `"on"/"off"` 与 `"1"/"0"`）。
   - 修复 LAUNCHER-005 遗留观察 L-01/L-02：`HostSnapshot` 仅在实际修剪已卸载 `.recent` 槽位时调用 `.CommitRecent()` 落盘（不为空用户预建文件）；`.CommitRecent` 显式绑定 `var s0 str = cr[0]`，消除 A2R `rust-ui` `storage.set` 写入多余双引号；命令面板页脚可见展示 `.launch_error`。
3. **验证体系升级（`tests/ace_acceptance.py`、`tests/verify_spark_launcher.py`）**：
   - 新增 4 项快速确定性单测 `test_13..16`（均 ≤ `7.960s`）及 V-01 `sequenced_same_id_stale_rejected`（`8.508s`）。
   - 四模式实测升级为私有 `Xvfb` + 真实 XTEST 键鼠 + 双目标真实隔离包（`auto-term`、`os-config`）+ 共享 X11 `GetInputFocus`/堆叠 topmost/单实例 PID 集合校验器（`validate_focus_and_single_instance`）+ 真实坏包失败与恢复 + 宿主断连 + 反序清单重开读回与 `user2` 隔离 + V-04 三项负控。

## 2. 冻结构建与实测证据汇总（Spark Linux ARM64，`--locked --offline`）

### 工具与隔离包摘要（`r1/`）

| 构件 | SHA-256 | 备注 |
|---|---|---|
| `auto-ui-tool` | `61f29f29494ea7654c2ea0c3addfd315d7af53256ca537a924a6361bc28c771c` | `auto-ui@9d24709ba9c1` debug 构建 |
| `emit-aunix-a2r-app` | `cadc16b402a24e796e1cb17741d3c02caad6b7d88c4fc711ac1d35c839ae60e0` | `auto-ui@9d24709ba9c1` debug 构建 |
| `028-launcher` A2R ELF | `30e34e00aa9c4c97d891a5a2065c9a7102b3fc482fd1e8e5fda7d69144932fdd` | `spark-arm64-dev`（manifest `cdabf8b4…` / release `e0f5e4ca…`，`50.47s`） |
| `auto-term` A2R ELF | `ce5d47fadd9a0b0ba9a7dd294ef914a5187151137e5e049b81e333a1aa4dec45` | 源 `c6aeaafaba5a` + sidecar `libautoterm_core.so`（manifest `4d54050e…`，`50.62s`） |
| `os-config` A2R ELF | `112375980cae55e7c078dccb15ac5af049d16820a2bff76019fb45ea5d566cd1` | 源 `d18d4f8d506a`（manifest `0381d265…`，`50.00s`） |

### 单元测试与协议验证（零跳过，新增单测均 ≤10.000s）

| 模块 / 用例 | 状态 | 实测耗时 | 关键断言 |
|---|---|---|---|
| `auto-ui-runtime --lib` `desktop_surface`（3 例） | **PASS** | `0.00s` | 含新增 `launch_line_formats_legacy_and_sequenced`、`receipt_arg_preserves_legacy_and_guards_sequenced_mode` |
| `auto-ui-runtime --lib` `scoped_commands_and_flat_rows`（1 例） | **PASS** | `0.00s` | 2 列/3 列解析、非法序号拒收、可选 `\t<seq>` 回显 |
| `ace_acceptance.py` 全套（17/17） | **PASS** | `99.276s` | 0 跳过；既有 `test_01..12` + `test_registry_snapshot` 全过 |
| ↳ 新增 `test_13_same_id_stale_seq_receipt_rejected` | **PASS** | `7.960s` | 同 ID 旧序号 `seq=1` fail 与无序号欺骗被拒，新 `seq=2` 提交 |
| ↳ 新增 `test_14_launch_timeout_and_retry_recovery` | **PASS** | `7.241s` | 错误 `seq` 超时忽略，匹配 `seq` 清挂起不污染历史，重试恢复 |
| ↳ 新增 `test_15_ime_composing_blocks_enter_dispatch` | **PASS** | `6.247s` | IME 组合态阻塞回车与 `Escape`，解除后正常派发 |
| ↳ 新增 `test_16_pruned_recent_persists_to_storage` | **PASS** | `3.262s` | 在线卸载裁剪 `.recent` 同步落盘 `storage.json` |
| `verify_spark_launcher.py` V-01（6/6） | **PASS** | `55.518s` | `empty` `6.731s`、`chinese_same_title` `8.189s`、`live_reorder` `10.993s`、`live_uninstall` `10.923s`、`malformed_then_valid` `10.174s`、新增 `sequenced_same_id_stale_rejected` `8.508s` |
| `verify_spark_launcher.py` V-03 坏包拒收（4/4） | **PASS** | 含于 `--mode all` | `bad_desktop`/`bad_manifest`/`bad_elf` 均 `rc=1`，`restored` `rc=0` |
| `verify_spark_launcher.py` V-04 负控（3/3） | **PASS** | 含于 `--mode all` | `unbound_host` → `host_receipt_not_wired`；`log_only_focus` → `focus_not_acquired`（真 X11 `0x800002 != 0x200002`）；`second_instance_spoof` → `duplicate_instance_detected`（双真 PID `[3402338, 3402901]`）；`:1` 零污染、零监听泄漏 |

### 真实 Spark 桌面四模式实测（`--mode all`，总计 `5m11s`，全部 `host_receipt_wired=true`、`desktop_unpolluted=true`、`leaked_listeners=[]`）

| OS-105 行 / 模式 | 状态 | 耗时 | 真实启动 → 移焦 → X11 聚焦与单实例去重 | 失败/恢复/断连与重开读回 |
|---|---|---|---|---|
| 行 72 对照 · `av-independent` | **PASS** | `48.471s` | `auto-term` PID `3403622` (`0xa00002`) → `os-config` PID `3403860` (`0x1000002`) → 再次回车聚焦 `0x1000002 → 0xa00002`（topmost `0xa00002`，活 PID `[3403622]`） | `bad-target` `rc=1` 不污染、畸形快照恢复（`seq=5`）、EOF `rc=0`；`storage.json` 反序重开读回 `auto-term\t1`、`user2` 读回 `os-config\t1` |
| 行 75 · `av-rq` | **PASS** | `56.459s` | `auto-term` PID `3405467` (`0xa00002`) → `os-config` PID `3405700` (`0x1000002`) → 再次回车聚焦 `0x1000002 → 0xa00002`（topmost `0xa00002`，活 PID `[3405467]`） | 同上；`rqhost` adopt + 首帧 + EOF `rqhost_rc=0`；`storage.json` 反序重开与 `user2` 隔离全过 |
| 行 77 · `a2r-independent` | **PASS** | `52.924s` | `auto-term` PID `3414228` (`0xa00002`) → `os-config` PID `3415479` (`0x1000002`) → 再次回车聚焦 `0x1000002 → 0xa00002`（topmost `0xa00002`，活 PID `[3414228]`） | 同上；`a2r-storage.json` 干净写入无双引号的 `"auto-term"`/`"os-config"`，反序重开读回 `auto-term\t1`、`user2` 读回 `os-config\t1` |
| 行 79 · `a2r-rq` | **PASS** | `63.306s` | `auto-term` PID `3418925` (`0xa00002`) → `os-config` PID `3419723` (`0x1000002`) → 再次回车聚焦 `0x1000002 → 0xa00002`（topmost `0xa00002`，活 PID `[3418925]`） | 同上；`rqhost` adopt + 首帧 + EOF `rqhost_rc=0`；`a2r-storage.json` 反序重开与 `user2` 隔离全过 |

## 3. 路线交接与已知边界

- **交接 `OS-111` / `1420`**：上述可重放的隔离包清单摘要（`028-launcher` / `auto-term` / `os-config`）、`autoos.surface.caps\tlaunch_seq=1` 请求/回执归属、X11 焦点/堆叠/单实例核验脚本（`tests/verify_spark_launcher.py`）与采用版本（`auto-ui@9d24709ba9c1`、`auto-launcher@eca9ce7c512a`）已就绪；联合排期 `v06-m3-m35-execution.md` 按计划约定保留由排期维护者更新，本案未并发修改。
- **交接 `C06-A`（`OS-108`、`OS-109`）**：安装态目录实时卸载刷新与 `Launcher → Explorer → AutoTerm` 跨应用目录参数链保持归口下游。
- **平台范围**：Windows/x86-64 与 Aunix/x86-64 由 Win 集中验收，非本案归档条件。
- **独立终审低级观察（L-01～L-05）**：`run_app_with_task_devtools` 订阅对称性、运行态自动墙钟 `LaunchTimeout`、九宫格模式页脚错误横幅等均为非阻断项，详见 [plan-006.md](../reviews/plan-006.md)。

## 4. 清理与保留说明

- 专树 `/home/zpm/autostack/.wt/launcher-006/`（9 个 worktree，26,866 文件 / 928,987,562 字节，核验 0 符号链接）与已合入分支 `auto-ui:launcher-006`（`9d24709ba9c1`，已无损快进至 `auto-ui/master`）已全部移除；主检出 `/home/zpm/autostack/auto-ui`（`spark-desktop-parity`）与 `/home/zpm/autostack/auto-os`（`spark-desktop-parity`）全程未触碰。
- 隔离产物目录 `/home/zpm/autostack/plan-artifacts/plan-006/auto-launcher`（60,021 文件 / 39,705,272,711 字节，0 符号链接，耗时 `2.151s`）已完成回收清理，并更新 `/home/zpm/autostack/plan-artifacts/.retention/policy.json`（`status: deleted`，归档提交 `62ad7f4ca2a1`）；残留进程与 socket 为 0。
