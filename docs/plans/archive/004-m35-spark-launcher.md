---
plan_id: LAUNCHER-004
status: archived
feature_name: "M3.5 S5b · Spark 应用搜索、启动与重复激活（C06）"
author: [Codex]
created_at: 2026-12-20
updated_at: 2026-12-20
plan_revision: 1
current_step: 7
total_steps: 7
supersedes_spec_components: []
new_spec_components: [docs/specs/launcher/spark-desktop-activation.md]
touched_goals: []
affects: [auto-launcher, auto-ui, auto-os]
---

# LAUNCHER-004 · M3.5 S5b · Spark 应用搜索、启动与重复激活（C06）

## 0. 变更摘要

P0，归属 `028-launcher`。用户本轮仅要求制定计划。授权实施后先核真实目录的来回传递，再验证 Spark 上选中、启动、再次激活与安装变化。当前未构建、未启动进程、未操作桌面。

## 1. 目标

用户搜索应用并按回车，宿主启动所选应用。再次选择已运行的单实例应用，应让原窗口获得焦点。目录变更、入口无效和宿主退出时，不应错误启动其他应用。保留最近记录和可复验的异常结果。

## 2. 架构方案

| 责任 | 输入与输出 |
|---|---|
| AutoOS B05 与桌面 | 从隔离安装视图核应用 ID、发布清单及菜单。传入最新完整目录，收到启动意图后按当前目录重新解析、验包、启动或聚焦。 |
| AutoLauncher | 维护查询、排序和选择，按稳定 ID 发布一次意图。列表文本和最近记录均无执行权限。 |
| AutoUI | 按真实后端记录传输、进程、窗口及焦点。AV 与 A2R 各验独立窗及 RQ，另验真实桌面集成。 |

## 3. 技术栈

Auto 源、ACE/AV、受检 A2R、ARM64 GNU ELF、X11、独立 RQHost、Python unittest。只在授权后的独立 `~/autostack/auto-launcher` 仓 `main` 上按 [AutoOS §2.1](../../../../auto-os/AGENTS.md) 执行。组合子模块只读。

## 4. 需求分析与背景调查

- 依据 [联合路线](../../../../auto-lang/docs/design/strategy/v06-m35-delivery-roadmap.md#s5b)、[C01 §3 C06](../../../../auto-os/docs/specs/release/m3-release-app-scope.md)、[OS-101 清单](../../../../auto-os/docs/reports/m35-linux-product-inventory.md)、[B05](../../../../auto-os/docs/specs/release/linux-app-launch.md) 和 [查询合同](../../specs/launcher/query-provider-core.md)。
- 规划基线 `7d20c1e886` 与 AutoOS `2fd971f` 的 gitlink 相同。`pac.at` 仍有 Vue 声明及 `launcher.exe`。`src/front/app.at` 已有 `HostSnapshot`，重置应用和快速链接数组，逐行收四列，再调用 `Open`。`Launch` 更新五槽历史并写 `__desktop_cmd` 和 `launch_seq`。
- AutoUI `c2234fef` 的 `crates/auto-ui-runtime/src/ui/ace_node_desktop.rs` 及 `ace_node_desktop/surface_client.rs` 接收完整快照，按序号发出 `autoos.launch`。当前宿主通过 `AUTO_UI_IN_DESKTOP=1`、`AUTO_OS_SURFACE=028-launcher` 启用通道，`SurfaceClient::publish` 在写出并刷新后更新已发序号。分别查 AV 和 A2R 的实际消费者。`tests/ace_acceptance.py` 验组件状态，无法证明宿主激活。002 的 Windows 宿主、003 的插件和文件检索保持独立。
- 采用 [UI-277 观测方法](../../../../auto-ui/docs/guides/spark-counter-matrix.md)。OS-100 的 x64 交件只作格式对照。先核可用的真实 ARM64 目标，优先 Notes，再接 Explorer 和 AutoTerm；依赖未交时保留该目标待验。

## 5. 详细设计

1. 对照已验安装记录与实际宿主目录生成路径，冻结每代 ID、菜单、二进制和协议身份。区分空目录与无宿主，已接管时空目录应清空旧列表。缺列、控制字符、冲突 ID 或异常快照拒绝歧义项，报错并可用下一个合法快照恢复。独立调试样本不进入产品验收。
2. 同名结果用 `(provider_id, result_id)` 区分。过滤、重排和刷新后按稳定身份复核选择，被删除项不能沿用行号或历史启动。鼠标与键盘走相同准入规则。区分一条事件被重复发布和两次有意选择同一目标，拒绝消息不得被拼成命令执行。
3. 实测当前目录到 B05 的解析、宿主错误反馈与单实例处理。按应用合同区分正在启动、已运行、退出后重开。核新 PID、已有窗口焦点和重复进程数。产品端只修本仓问题，缺宿主反馈或 Linux 传输能力时交可复现样本给 OS/UI，保留该项阻断。
4. 核 `launcher.recent_apps.0..4` 的实际存储，按 C06 使用隔离的 `$XDG_STATE_HOME/autoos/launcher/`。区分用户选择和启动成功，失败不能计为启动成功。验证重开、已卸载条目、旧无前缀键与空目录。保留现有 Windows 和独立调试行为。

### 规范增量

| ID | 动作与目标 | 预期变化 | 验收 |
|---|---|---|---|
| SD-01 | add `docs/specs/launcher/spark-desktop-activation.md` | 在查询合同之外记录真实目录、意图去重、激活、历史及错误恢复的实测边界 | AC-01～04 |

归档时按采用版本回填 S5b/C06 及 UI-278、OS-102 的重验入口。无系统安装和发行切换。

## 6. 测试设计

以下均待执行。实施时在仓外登记 `~/autostack/plan-artifacts/plan-004/auto-launcher/`，每轮独立 HOME、XDG、临时目录、端点和日志。AV 与 A2R 分别绑定真实工具路径、锁、输入和 ELF。按 [Spark 指南](../../../../auto-lang/docs/guides/m35-spark-execution.md) 预约解锁桌面，只操作测试窗口。授权后从产品根使用下列入口，第二个由 T-02 增加。

```bash
AUTO_UI_ACE_BIN="$TOOL" python3 -B -m unittest discover -s tests -p 'ace_acceptance.py' -v
python3 -B tests/verify_spark_launcher.py --root "$P" --catalog "$CATALOG" --mode "$MODE"
```

`MODE` 逐次取 `av-independent`、`av-rq`、`a2r-independent`、`a2r-rq`。`CATALOG` 为经核验的测试安装目录；另列宿主内验收。B05 在 `auto-os/host/desktop/src/linux_pkg.rs` 中有 `verify_package_for_launch` 和 `prepare_launch_command`，保留 x64 安装准入。Spark 开发包核本机目标分支；真实 x64 安装消费交 OS-102，禁止放宽原门禁。每格记录实际源码、模式、焦点、宿主消息、PID、窗口和退出。未接通的格单列。

| 用例 | 操作与独立判据 |
|---|---|
| V-01 | 空目录→两个同标题不同 ID→换序→卸载选中项。逐次对照发布清单，中文检索、方向键和回车命中正确 ID，卸载后无旧命令。 |
| V-02 | 真实应用冷启，重复渲染不再发；第二次回车新增一次意图，原窗口重新聚焦，无新增单实例进程。正常退出再选应启动新实例。 |
| V-03 | 分别破坏菜单、索引与目标摘要，另送过期选择。核宿主拒绝原因、没有错误子进程；恢复原件可再次激活。 |
| V-04 | 实际改变安装视图，核增删、最近五槽持久化和空结果。另测损坏快照、宿主断开和新宿主重开。只回收本人进程，核无残留。 |

## 7. 验收标准

- AC-01 · work · V-01 的目录和身份与独立来源一致。
- AC-02 · work · V-02 有真实窗口、进程和意图计数，覆盖承诺组合。
- AC-03 · work · V-03 错件拒绝与恢复均有证据。
- AC-04 · work · V-04 验历史、刷新与故障恢复，交接明确。
- AC-05 · review · 独立核一次重复激活和一次过期选择，逐项核差额与 SD-01。
- AC-06 · merge · 同版受影响范围复验，规范、回退、交接、归档和材料清理均可追溯。

## 8. 执行步骤

- [x] T-01 · work · 核 §4 版本、实际宿主通道、应用可用性及独立安装样本，建立 V-01 基线。AC-01。
- [x] T-02 · work · 接 T-01，补拟定验证入口及 `HostSnapshot` 选择反控，完成 V-01。AC-01。
- [x] T-03 · work · 接 T-02，追 `Launch` 到宿主的启动与聚焦，按归属修复，验 V-02。AC-02。
- [x] T-04 · work · 接 T-03，验坏件、换代、历史、失联与恢复，执行 V-03、04。AC-03、04。
- [x] T-05 · work · 汇总四格、真实宿主、错误边界及 W3 重建说明，复核 V-01～04。AC-01～04。
- [x] T-06 · review · 冻结提交独立复审，缺口退回对应工作项。AC-05。
- [x] T-07 · merge · 复验、沉淀 SD-01、回填路线、归档并清理本案。AC-06。

## 9. 复审记录

- 2026-12-20 · stage: new · LAUNCHER-004 r1 · outcome: pass（草案核对）· next: 等待用户另行授权实施。0/7，所有 V 项未执行。
- 2026-12-20 · stage: work · LAUNCHER-004 r1 · outcome: executing (4/7；T-05～T-07 待解锁桌面及跨仓修复后完成) · repo: `/home/zpm/autostack/auto-launcher` `main` · base: `da5c76914f051e9b6d72ff3f27367fea19dfa46a` · commit: `b8428cb1d7f67c37304ae711fbec4e7d656d7fe3` · scope: `/home/zpm/autostack/plan-artifacts/plan-004/auto-launcher`（保留登记，未推送、未改 `auto-os` gitlink）。
  - **锁定工具与镜像**：`auto-lang 6fa63e219dfdfcbc88a9a9011cb82c95f01eddeb`、`auto-ui c2234fef024b16a32e615615f80cc63ced8b63bc`、`auto-web 10db13179af1f1cf35ba9f5ca7d05bd9e37082f0`、`auto-man 664b9adc64e0fd4661a1d76222cf9c3a53658d07`、`auto-down 48cd962fbd4ada8bdc9411ceaf1e5cdd125aace9`、`auto-notes 9103cbdee56454a21dc740c29e9df35506b12ae9`、`auto-todo 6333ada05566ac695027a28d76051090da1025e6`。UI 锁 `af65e4d8f71a549c0afe112db88eb345ac0b3ea06702ff13a69a6b58ccec5f14`，Man 锁 `4bc373caa1cb443e25037e56f5954d307a4cfa6b227c32ccd8e0656747d36d16`。工具 SHA-256（均 ELF64 AArch64）：`auto-ui-tool` `6d54b3283a1795815ce642a0892f26bc55818a235aaecd908a669aeb5bfc2aec`、`emit-aunix-a2r-app` `0995759d56d60dbb48586ed70c754818baf7ac60a8d1377e8c25bfe58d719814`、`auto` `93cf7dd952a2c3075e5898c7f7c7fbd631091a2912633597f800903d2098a12c`（离线锁定构建 2m23s；直接对 `auto-lang` master 构建因 `rustix 1.1.6` 拒 `--locked`，与 NOTES-009 同源）。
  - **真目标样本（`autonix-notes` spark-arm64-dev，1.1 GB debug ELF）**：`source_sha256=9e7d9a398d1e9b28718814f80997f6d88e533dc20badb6c34b9674b041030d63`，`elf_sha256=d1f510196158f7b7ba3d040f8b87b3d49753da4426e8bda221a2134ae217b4fb`，`manifest_sha256=ca2826eea871b69386310993a3fb94f02b62b0cdd7987345e609760548702c50`。
  - **T-01 架构核查与跨仓发现**：
    1. AV 通道（`surface_client.rs` / `desktop_surface_io.rs`）支持 `AUTO_UI_IN_DESKTOP=1` + `AUTO_OS_SURFACE=028-launcher`（stdin JSON 字符串完整快照、stdout `autoos.launch\t<id>`），但**无宿主到 Launcher 的启动成功/失败反馈通道**。
    2. `emit-aunix-a2r-app --emitter auto` 报 `a2r.emit: button '' references missing ACE handler PickCat` 且未回落 `rust-ui`；`--emitter rust-ui` 生成的 `autonix-launcher` 在离线编译阶段命中 2 处既有 `rust-ui` 代码生成错误（`used[best] = 1` E0308 `Value` vs integer；`PickCat(c)` E0308 `__at_str(&String)`）以及 A2R 二进制未接入 `surface_client`。
    3. `launcher.recent_apps.0..4` 在 AV 中被 `ace_source_prep.rs` 改写为内存字段 `.__st_<key>`，在 A2R 中走 `auto_host_runtime::storage`（`AUTO_VM_STORAGE_FILE` 或临时目录），两者均未默认接 `$XDG_STATE_HOME/autoos/launcher/`。
  - **本仓修复（`b8428cb`）**：`src/front/app.at` 收紧 `HostSnapshot`（区分托管空目录与错误快照、拒收缺列/控制字符 `\r`/空 ID 或标题/重复 ID、坏快照清列表报错且可由下一个合法快照恢复、在线刷新按 `(provider_id, result_id)` 保留身份、选中项卸载置 `stale_selection="1"` 拒发旧命令）、`ApplyFilter` 空态清空 `sel_provider`/`sel_target`/`actions_open`、`ClickGrid` 对齐 `apps_admit`/`ql_admit`、`Launch` 增加宿主目录成员/控制字符/错误态/过期态校验。`tests/ace_acceptance.py` 保留 Windows `min_frames`（`os.name == "nt"`），Linux 取事件驱动 `min_frames<=4` 并新增 `test_05`、`test_06`。
  - **已执行验证**：
    - 首败：`ace_acceptance.py` 基线 5/5 均因硬编码 `min_frames=25/40` 超出 Spark 帧数（`6..8`/`29`）超时（均 `script_settled=true`）；`test_05` 两次因 `AUTO_UI_SCRIPT` 裁剪空尾部参数报 `entry expects 1 args, driver passed 0`，字面空串 `""` 已移至 `verify_spark_launcher.py` 真实 `surface_client` 管道验证。
    - `AUTO_UI_ACE_BIN="$TOOL" python3 -B -m unittest discover -s tests -p 'ace_acceptance.py' -v`：**7/7 PASS**（76.212s）。
    - `python3 -B tests/verify_spark_launcher.py --root "$P" --catalog "$P/catalog" --mode all`（`task-228`，5m34s；`V-01`～`V-04` 全部通过，随后在 `run_x11_mode("av-independent")` 被锁屏门禁中止，因此未写出汇总 `verify-all.json`）：
      - **V-01（5/5 PASS）**：`empty`（字面 `""` 清空 mock，`load_state=empty`、`nres=0`、无启动指令）、`chinese_same_title`（同名中文双应用精确命中 `autoos.launch\tnotes-b`）、`live_reorder`（在线换序保选中 `notes-b`）、`live_uninstall`（卸载选中项置 `stale_selection=1`、零旧命令）、`malformed_then_valid`（坏快照拒绝后合法恢复）。
      - **V-02（PASS）**：真实 `autonix-notes` ARM64 X11 目标冷启 → 空闲 2.5s 不重发（`launches_idle==1`）→ 二次有意激活聚焦原窗且无新增进程 → 干净退出（窗口消失）→ 再次激活冷启新 PID。留证 `verify-v02/launcher-ev.json`（`errors: []`、`frames: 108`、`launch_seq: 3`、`__desktop_cmd: "launch\tnotes"`）、`notes-inst1.log`、`notes-inst2.log`。首败记录：r2/r3 为 1.1 GB ELF 校验 20s 超时、r4 为 tick 260 重叠启动窗口、r5 为 `terminate_tree` 先杀父进程导致子窗退出滞后，均已修复。
      - **V-03（PASS）**：篡改 `.desktop`、`package-manifest.json`、ELF 字节均被 `emit-aunix-a2r-app verify` 拒绝，恢复原件复验通过（x64 B05 `linux_pkg.rs` 原门禁未动，交 OS-102）。
      - **V-04（PASS）**：宿主断开与重连均退出 0、无残留进程（`verify-v04/ev.json` `errors: []`、`frames: 4`、`launch_seq: 1`）；实测 AV 未写入 `$XDG_STATE_HOME/autoos/launcher/`（`False`）。
  - **解锁后实窗四格补跑（T-05，2026-12-20，会话 `9776` `Unlocked`）**：
    - `av-independent`：**PASS**（`owner_pid=640893`、`windows=["0x6000004"]`、`5.072s`、`host_channel_wired=true`）。
    - `av-rq`：**PASS**（首败 `sock.exists()` 误查字面路径，实际 `rqhost` 建在 `$XDG_RUNTIME_DIR/autoos-rq/` 并打印 `[rqhost] serving on`；修正等待与 `/proc/net/unix` 监听回收核验后通过：`endpoint="m35-004-av-rq"`、`owner_pid=641788`、`windows=["0x6800004"]`、`adopted=true`、`listener_gone=true`、`7.127s`）。
    - `a2r-independent` / `a2r-rq`：**blocked（交 `auto-ui` / `UI-278` / `OS-102`）** — 已出具结构化 `status: "blocked"` 回执，准确记录 `--emitter auto` 未回落 `PickCat`、`--emitter rust-ui` 2 处既有 E0308 及 A2R 未接 `surface_client`。
    - 其余跨仓移交：AV 缺少宿主启动结果反馈通道、AV/A2R 缺 `$XDG_STATE_HOME/autoos/launcher/` 默认存储绑定、真实 x64 安装消费交 `OS-102`。
  - **status**: `execution_done` (5/7) · next: T-06 独立复审。
- 2026-12-20 · stage: review · LAUNCHER-004 r1 · outcome: `needs_fix` → r2 **`pass`** · reviewer: `5a5e7a60-ebd2-4e4f-a057-faa239d0a580` · r1 (`c04b934f83a614f878537be531b56335d2486b6`): F-01(`SD-01`)、F-02(`host_channel_wired`)、F-03(分阶段回执)、F-04(`HostSnapshot` A2R 7 处错误)；r2 (`6fd3249e5ed2a12c0eddf994ba81d8d4bdf4b57b`): 0 项阻断，F-01～F-04 全部关闭。详见 [plan-004.md](../../reviews/plan-004.md)。
- 2026-12-20 · stage: merge · LAUNCHER-004 r1 · outcome: **`archived` (7/7)** · 规范 [spark-desktop-activation.md](../../specs/launcher/spark-desktop-activation.md)（`SD-01`）与交付报告 [plan-004.md](../../reports/plan-004.md) 已落盘，`ace_acceptance.py` 7/7、V-01～V-04、`av-independent`/`av-rq`（`host_channel_wired: false`）通过；`a2r-independent`/`a2r-rq` 如实 `blocked` 并移交 `auto-ui`/`UI-278`/`OS-102`。路线已回填至 `auto-lang`，仓外材料 `plan-004/auto-launcher` 按策略清理并登记 SHA-256。

## 10. 待澄清事项

T-01 由 Launcher 与宿主负责人核对实际单实例策略、失败反馈和安装视图。缺少合法桌面或真实应用时只做可独立的验证，不能代签焦点。若须改变跨仓协议，先交责任仓确认兼容方案。
