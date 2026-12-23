---
plan_id: PLAN-006
status: archived
feature_name: "M3.5 S5b · Launcher 三种窗口的真实启动、聚焦与回执"
author: [Codex]
created_at: 2026-12-22
updated_at: 2026-12-23
plan_revision: 1
supersedes_spec_components: [docs/specs/launcher/spark-desktop-activation.md]
new_spec_components: []
touched_goals: []
affects: [auto-launcher/launcher, auto-ui/desktop-surface]
current_step: 6
total_steps: 6
---

# PLAN-006 · M3.5 S5b · Launcher 三种窗口的真实启动、聚焦与回执

## 0. 变更摘要

承接 028-launcher 第 75、77、79 行。将窗口生命周期验证扩到搜索、回车启动、再次聚焦、失败反馈与进程去重。 2026-12-22 用户仅授权规划，未授权开工。原 [OS-105](../../../../auto-os/docs/plans/archive/105-m35-spark-apps-acceptance.md) 保持归档，历史状态原样保存。

## 1. 目标

在 AV-RQ、A2R 独立窗、A2R-RQ 上，证明用户输入、实际宿主动作、目标进程与可见结果一致。保留 AV 独立窗作为同源对照。

## 2. 架构方案

复用现有桌面清单和 `autoos.launch.result` 协议。产品负责请求、等待、结果消费与最近使用状态，宿主负责真实启动或聚焦。需要共享代码时与 AutoUI 和桌面适配负责人划清文件归属。

## 3. 技术栈

Spark Linux/ARM64，AV、A2R、X11/Xvfb、RQ、AutoUI 桌面通道、Python 3、隔离 XDG 和私有包目录。

## 4. 需求分析与背景调查

- [M3.5 S5b](../../../../auto-lang/docs/design/strategy/v06-m35-delivery-roadmap.md#s5b) · [联合排期](../../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#spark) · [首发范围](../../../../auto-os/docs/specs/release/m3-release-app-scope.md) · [OS-105 报告](../../../../auto-os/docs/reports/plan-105.md)。
- [原始台账](../../../../auto-os/docs/reports/plan-105-spark-ledger.json) 绑定 auto-os `09a90ca8`。文中序号按 `rows` 从 1 起，复验按入口、后端、窗型、场景与采用版本匹配。非首发 89 行按 2026-12-22 裁定移交 [M8 完成后](../../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#after-m8)，不扩大本案范围。
- [Launcher-005](../../reports/plan-005.md)、[启动规范](../../specs/launcher/spark-desktop-activation.md)。`a75bb87e` 的 AV 独立窗有真实 ok → focus 记录。其余三行只验启动退出，`host_receipt_wired=false`。A2R 尚缺 `surface_client` 通道，脚本注入回执只用于协议反控。
- `src/front/app.at` 已有 `LaunchResult`、`CommitRecent` 和 IME 守卫。`tests/verify_spark_launcher.py` 有 `host-integration` 及四种模式。接 [OS-110](../../../../auto-os/docs/plans/archive/110-m35-spark-window-validation.md) T-02 的 CLI、宿主和隔离清单样例。与桌面适配工作并行时避免双写 `host/desktop/src/`，不要求 Explorer 或 Config 新版先交付。

## 5. 详细设计

1. 核 `desktop_host` → `desktop_surface_io` → 客户端 → `LaunchResult` 每一跳。按既有字段核 ID、会话、在途请求和终态。AV-RQ 与 A2R 分开跟踪实际传输。若 A2R 缺少消费入口，按原协议接入，记录 API、包版本与兼容性，不另设测试专用成功路径。
2. 用隔离真实清单、可见窗口和可区分的两个目标。输入查询并按 Enter，等待目标进程和窗口。再次回车须聚焦已有窗口，核实际活动窗和进程集合。禁止只根据宿主输出字符串判断聚焦。IME 组合期间 Enter 不重复派发。
3. 未知入口、坏包、清单失效、重复或迟到回执、宿主断开均不能写入错误最近项或拉起额外实例。复用现有 AV 与 A2R 存储语义，分别核重开读回。核回执缺席时的超时与重试。

### 规范增量

SD-01 · 拟更新 `docs/specs/launcher/spark-desktop-activation.md` §3，补齐三种窗口真实回执、失败与重复处理规则，以及可证明聚焦的依据。线上卸载刷新和目录传参的安装态范围保持不变。关联 AC-02、03。

**路线交接**　把可重放的清单摘要、请求和窗口归属、目标结果交 [OS-111](../../../../auto-os/docs/plans/111-m35-aunix-arm64-first-apps.md)、1420，安装态 C06-A 归 OS-108、109。 由排期维护者更新 S5b 分工与采用版本，产品计划不并发改联合排期。Windows/x86-64 与 Aunix/x86-64 均由 Win 集中验收，不作为本案归档条件。

## 6. 测试设计

以下均为待执行设计。`P` 为本案本轮独占目录，命令从责任仓运行，失败保留退出码与首次证据。工具、源码、依赖锁、包、实际加载件均记录完整提交或摘要。用例记录实际执行数、耗时、进程退出和资源回收，跳过、未验与通过分列。

- **V-01** `python3 -B tests/ace_acceptance.py`，再以隔离包根生成真实 `CATALOG`，执行 `python3 -B tests/verify_spark_launcher.py --root "$P" --catalog "$CATALOG" --mode "$MODE"`，MODE 分别为 host-integration、av-independent、av-rq、a2r-independent、a2r-rq。保留空清单、重排、重名和过期目录的原用例。
- **V-02** 扩展同一验证器，在实际桌面会话中输入、选择和回车。核首次启动、移开焦点、再次回车、目标重新获得焦点，核目标 PID 及实例数量、最近项落盘和重开。三种欠项各单独实跑，第 72 行 AV 独立窗对照。
- **V-03** 切换搜索目标后送旧 ID、重复回执，模拟断线和坏入口。失败、未关联、组合态不产生误启动或错误最近项。恢复清单和通道后新请求成功。协议注入与端到端实测分列。
- **V-04** 去掉宿主绑定、只写日志或让第二实例冒充聚焦，验证器必须报缺证。连续开关检查私有进程、监听、状态文件及用户真实桌面未被污染。

## 7. 验收标准

- AC-01 · work · V-01 同版真实清单与请求到回执路径可追溯，旧协议兼容。
- AC-02 · work · V-02 三行真实启动、回车聚焦、进程去重和持久化可复核。
- AC-03 · work · V-03、04 迟到、失败、断线、恢复及回收通过，未接宿主不能判业务通过。
- AC-04 · review · 独立复审按 §6 逐项回查真实入口、失败与恢复，核对一个应拒绝的变体及原始结果。未闭必验、假通过或误用其他平台证据须退回。
- AC-05 · merge · 在冻结提交复核改动与受影响验证并集，补齐规范、报告和交接，说明差额、清理结果与保留理由，完成归档。

## 8. 执行步骤

仅获后续执行授权后，按 AutoOS 应用仓规约在独立 `auto-launcher` 主检出 `main` 单写，禁用组合子模块开发。 登记 `$HOME/autostack/plan-artifacts/plan-006/auto-launcher/<round>/`，按仓隔离。涉及其他仓先确认写入者与各仓规则。按下列编号跟踪，在 §9 记实际结果。

- [x] T-01 · work · 接 OS-110 T-02，在 `tests/verify_spark_launcher.py` 复核四模式基线及通道，定共享写入归属。V-01，AC-01。
- [x] T-02 · work · 接 T-01，接通真实宿主到 `src/front/app.at` 的结果与最近项，补失效处理。V-02、03，AC-02、03。
- [x] T-03 · work · 接 T-02，扩展 `tests/verify_spark_launcher.py` 和 `tests/ace_acceptance.py`，核真实窗口及进程、失败反控。V-01～04，AC-01～03。
- [x] T-04 · work · 接 T-03，复验三行及 AV 对照，核清理与交接。V-02～04，AC-02、03。
- [x] T-05 · review · 接 T-01～04，独立复核 AC-01～03 与 §6 全部正反例，查遗漏、告警、回收及规范影响，填写 §9 与影响字段。AC-04。
- [x] T-06 · merge · 接 T-05 通过，核冻结差额及必要复验，落实 §5，新增 `docs/reports/plan-006.md`，交接并归档至 `docs/plans/archive/`。核材料与进程归属，按仓规清理。AC-05。

## 9. 复审记录

2026-12-22 · stage: new · PLAN-006 r1 · outcome: pass · 仅规划 · next: work（待执行授权）。以首次提交本案完整 r1 正文的 auto-launcher 主线版本 §1～8 为规划基准。所有任务和实测均未启动，无复审或签收结论。

2026-12-23 · stage: work · PLAN-006 r1 · outcome: execution_done · 完成 T-01～T-04，待 T-05 独立终审（`next: review`）。
- **代码归属与提交**：
  - `auto-ui` 分支 `launcher-006` 提交 `9d24709ba9c155cffc5b3bc2cd850b52a4c86a7d`（基于 `master` `278837b4289e7e36816cae65cad83d1be694f106`，在独立 worktree `/home/zpm/autostack/.wt/launcher-006/auto-ui` 单写，未触碰 `/home/zpm/autostack/auto-ui` 与 `/home/zpm/autostack/auto-os`）。新增不依赖 `ace-bridge` 的共享 `ui::desktop_surface_client`，接通 AV 独立窗 / AV-RQ / A2R 独立窗（`devtools.rs`）/ A2R-RQ（`headless.rs` + `client_runtime.rs`）四条链路的真实 stdio 通道与 EOF 干净退出；`desktop_surface_io.rs` / `desktop_host.rs` 增加向后兼容能力协商 `autoos.surface.caps\tlaunch_seq=1` 与可选第 3/5 列 `\t<seq>`，解决 §10 同 ID 过期回执反例。
  - `auto-launcher` 主线 `main`（基线 `784b32058d1d5661daff021762270721df2cec9d`）：`src/front/app.at` 增加 `pending_seq`、`LaunchTimeout`（兼容 `"1"` 与 `"seq=1"`）、4 字段 `LaunchResult`（兼容 3 字段旧协议）、`SetImeComposing`（兼容 `"on"/"off"` 与 `"1"/"0"`）、`HostSnapshot` 卸载裁剪落盘（仅实际裁剪时 `.CommitRecent()`）与 `CommitRecent` 显式 `str` 绑定（消除 A2R `storage.set` 双引号转义）及失败态可见横幅；扩展 `tests/ace_acceptance.py`（新增 `test_13..16`）与 `tests/verify_spark_launcher.py`（V-01～V-04 真实 X11/Xvfb + XTEST + 活动窗/堆叠/PID 集合核验 + 负控）。
- **冻结构建与隔离包摘要（`P=/home/zpm/autostack/plan-artifacts/plan-006/auto-launcher/r1`，只读基线 `auto-lang=59b4e8259`、`auto-os=ba8b3e0`）**：
  - `auto-ui-tool`：`sha256=61f29f29494ea7654c2ea0c3addfd315d7af53256ca537a924a6361bc28c771c`
  - `emit-aunix-a2r-app`：`sha256=cadc16b402a24e796e1cb17741d3c02caad6b7d88c4fc711ac1d35c839ae60e0`
  - `028-launcher` A2R dev 包：`elf_sha256=30e34e00aa9c4c97d891a5a2065c9a7102b3fc482fd1e8e5fda7d69144932fdd`、`manifest_sha256=cdabf8b4532762e8444db38ed2474e151eb2139a5bd43e465b0a08b16fcc229d`、`release_sha256=e0f5e4ca89a6be8ea12d7b4b9b88d6b7754bec6f89cbf0bf6123459249330f7a`
  - 目标包 `auto-term`（源 `c6aeaafaba5a`）：`elf_sha256=ce5d47fadd9a0b0ba9a7dd294ef914a5187151137e5e049b81e333a1aa4dec45`、`manifest_sha256=4d54050ec68295b7730618f005d5ad636be274d52ecf557ffb244025d72bb0d4`
  - 目标包 `os-config`（源 `d18d4f8d506a`）：`elf_sha256=112375980cae55e7c078dccb15ac5af049d16820a2bff76019fb45ea5d566cd1`、`manifest_sha256=0381d265c69c14fe6df992c2cc7e1a6bab872319f007ec5d85d80d69dd664775`
- **测试实测与耗时（零跳过，全部通过；新增单测均 ≤10.000s）**：
  - `auto-ui-runtime --lib --features ace-bridge,linux-x11,desktop-rq-present`：`desktop_surface` 3/3 PASS（`0.00s`，含新增 `launch_line_formats_legacy_and_sequenced`、`receipt_arg_preserves_legacy_and_guards_sequenced_mode`）、`scoped_commands_and_flat_rows` 1/1 PASS（`0.00s`）。
  - `tests/ace_acceptance.py`（17/17 PASS，总计 `99.276s`）：新增 `test_13_same_id_stale_seq_receipt_rejected`（`7.960s`）、`test_14_launch_timeout_and_retry_recovery`（`7.241s`）、`test_15_ime_composing_blocks_enter_dispatch`（`6.247s`）、`test_16_pruned_recent_persists_to_storage`（`3.262s`）。
  - `tests/verify_spark_launcher.py --root "$P" --catalog "$CATALOG" --mode all`（退出码 0，总计 `5m11s`，`r1/logs/verify-all.json`）：
    - **V-01 协议/集成**（6/6 PASS）：`empty`（`6.731s`）、`chinese_same_title`（`8.189s`）、`live_reorder`（`10.993s`）、`live_uninstall`（`10.923s`）、`malformed_then_valid`（`10.174s`）、新增 `sequenced_same_id_stale_rejected`（`8.508s`）。
    - **V-03 坏包拒收与恢复**（4/4 PASS）：`bad_desktop` rc=1、`bad_manifest` rc=1、`bad_elf` rc=1、`restored` rc=0。
    - **V-04 负控**（3/3 正确拒收）：`unbound_host`（`host_receipt_not_wired`）、`log_only_focus`（`focus_not_acquired`）、`second_instance_spoof`（`duplicate_instance_detected`）；`desktop_unpolluted=true`、`leaked_listeners=[]`。
    - **V-02/V-03 真实桌面四模式**（4/4 PASS，均核真 X11 输入焦点 + 窗口堆叠 + 单实例 PID 集合 + 坏目标失败不污染 + 断线干净退出 + 反序清单重开读回 + user2 隔离 + `:1` 零污染 + 零残留监听）：
      - 行 72 对照 `av-independent`：`48.471s`，`host_receipt_wired=true`，`storage=av_xdg_state_home`；
      - 行 75 `av-rq`：`56.459s`，`host_receipt_wired=true`，`storage=av_xdg_state_home`；
      - 行 77 `a2r-independent`：`52.924s`，`host_receipt_wired=true`，`storage=a2r_auto_vm_storage_file`；
      - 行 79 `a2r-rq`：`63.306s`，`host_receipt_wired=true`，`storage=a2r_auto_vm_storage_file`。
- **§10 澄清闭环**：已通过宿主下行 `autoos.surface.caps\tlaunch_seq=1` 协商 + 可选 `\t<seq>` 解决同 ID 过期回执反例；旧宿主/旧客户端自动降级 2 列请求与 3 列回执，零破坏性变更。
- **待决门禁**：T-05 独立终审、T-06 `auto-ui/master` 落盘、`SD-01` 规范增量、`docs/reports/plan-006.md`、归档及隔离物与 worktree 清理。

2026-12-23 · stage: review · PLAN-006 r1 · review_scope: final · outcome: pass · `reviewed_commit`: `auto-launcher@eca9ce7c512a` + `auto-ui@9d24709ba9c1` · 独立只读终审（`c2a32d84-6cb8-42be-a6ae-25b3cfd472b3`）核验 AC-01～AC-04、§6 V-01～V-04 原始取证、哈希/时间戳一致性、V-04 负控原件拒收与隔离清洁度，0 项阻断发现（5 项低/非阻断观察），`SD-01` 评估通过。详见 [独立终审记录](../../reviews/plan-006.md)。`next: merge`（T-06）。

2026-12-23 · stage: merge · PLAN-006 r1 · checkpoints: `prepared` → `landed` → `canonical_verified` → `archived` → `cleaned` · `auto-ui` `launcher-006`（`9d24709ba9c155cffc5b3bc2cd850b52a4c86a7d`）已无损快进至 `auto-ui/master`（主检出 `spark-desktop-parity` 未受影响）；`auto-launcher` 已落实 `SD-01`（[spark-desktop-activation.md](../../specs/launcher/spark-desktop-activation.md)）、新增 [交付报告](../../reports/plan-006.md) 并归档至 `docs/plans/archive/006-m35-spark-launch-receipts.md`（6/6，`status: archived`，归档提交 `62ad7f4ca2a1`）。已完成受守卫清理：`.wt/launcher-006/`（9 个 worktree，26,866 文件 / 928,987,562 字节，0 符号链接）与已合入分支 `auto-ui:launcher-006` 已移除；`plan-artifacts/plan-006/auto-launcher`（60,021 文件 / 39,705,272,711 字节，0 符号链接，`2.151s`）已回收并登记于 `/home/zpm/autostack/plan-artifacts/.retention/policy.json`（`status: deleted`）；残留进程与监听为 0。PLAN-006 全流程闭环完成。

## 10. 待澄清事项

（已于 T-01/T-02 闭环：A2R 通道落点为 `auto-ui` `crates/auto-ui-runtime/src/ui/desktop_surface_client.rs`（`9d24709ba9c1`），同 ID 过期回执通过向后兼容的 `autoos.surface.caps\tlaunch_seq=1` 能力协商与可选 `\t<seq>` 列解决，已在 `test_13` 与 `v01.sequenced_same_id_stale_rejected` 验证。）
