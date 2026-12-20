---
plan_id: PLAN-005
status: executing
feature_name: "M3 C06 · Launcher 真实启动、聚焦和卸载刷新"
author: [Codex]
created_at: 2026-12-20
updated_at: 2026-12-21
plan_revision: 2
supersedes_spec_components: [docs/specs/launcher/spark-desktop-activation.md]
new_spec_components: []
touched_goals: []
affects: [auto-launcher/launcher]
current_step: 1
total_steps: 6
---

# PLAN-005 · M3 C06 · Launcher 真实启动、聚焦和卸载刷新

## 0. 变更摘要

**Spark 主办。** 让 Launcher 接收本机隔离包目录和启动反馈，补 A2R 两种窗口与用户最近应用持久化。

## 1. 目标

键鼠搜索后启动正确应用，重复激活聚焦同一实例，失败不写成功历史，卸载后目录及时刷新。

## 2. 架构方案

本机真实应用清单 → 宿主快照 → `src/front/app.at` 的 HostSnapshot 与启动意图 → 桌面处理结果 → 用户历史。与 AutoUI `desktop_surface_io.rs`、AutoOS 桌面入口核同一个意图和实例。

## 3. 技术栈

AV、A2R、XDG 状态目录、独立窗与 RQ、桌面服务。Spark 使用 Linux ARM64 原生工具。开发包按实际架构、宿主及进程身份取证。

## 4. 需求分析与背景调查

[联合排期](../../../auto-lang/docs/design/strategy/v06-m3-delivery-roadmap.md#wave-4) · [状态与执行顺序](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md) · [当前合同](../specs/launcher/spark-desktop-activation.md)。规划时 auto-launcher 为 `326fd8b3b6`，语言仓为 `00145dec1b`，UI 为 `8d42e2d4df`，AutoOS 为 `cddc39e38b`。开工时重新核对实际采用提交、依赖锁与活动写入者。

[LAUNCHER-004](archive/004-m35-spark-launcher.md) 的 AV 窗口未接宿主结果。UI-282～285 已能链接 Launcher，仍须核真实 `surface_client`、调用结果和默认存储。OS 的 `7d20c1e886` 与产品 `326fd8b3` 不一致。

**前置和交接。** 用本机真实宿主与隔离目录中的应用样本（如 Notes）验证启动、聚焦和刷新。完整三应用串联由 OS-108 验，无需等待 B07、D04、C04、C05。

**本案归档边界**　按用户 2026-12-21 的分工，Spark 在 Linux/ARM64 完成本案实现与实际验证。涉及 Aunix/ARM64 的应用验收由 Spark 的 OS-105 集中执行（KVM/QEMU），按清单和适用范围收件。Windows/x86-64 和 Aunix/x86-64 分别由 Win 端验收。四种结果按系统与架构分列。

本案在 §9 或正式报告中给出提交、工具与依赖锁、可复建输入、命令、逐项预期和实测、首败与剩余项。核 [分平台交接表](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#handoff) 中的接收计划和键后，可独立复审、合入及归档，无需下游运行或回签。缺少本机必验证据、真实失败未处置或未通过复审仍阻断本案。下游失败阻断对应验收和签收，具名回交修复并按同版重测。

- **C06-A** → [OS-108 · D06](../../../auto-os/docs/plans/108-m3-release-candidate-freeze.md)、[OS-109 · J02](../../../auto-os/docs/plans/109-m3-installed-system-acceptance.md)。安装目录增删刷新、启动与二次聚焦、空目录与冲突 ID、迟到回执、拒绝不入历史、双用户重登和卸载失效。与 C05-A 共享联动场景并分列判据。
- 本产品阶段件交 [OS-105 · S5b](../../../auto-os/docs/plans/105-m35-spark-apps-acceptance.md) 核 ARM64 来宾（S5b-K），由 [UI-278 · W3a](../../../auto-ui/docs/plans/278-m35-windows-ui-desktop-acceptance.md) 和 [OS-102 · W3b](../../../auto-os/docs/plans/102-m35-aunix-wayland-acceptance.md) 分别验 S5b-W 与 S5b-A 的适用项。

## 5. 详细设计

1. 按稳定 ID 核更新快照、空目录、冲突 ID 和失效项。保留选中身份，无效选择不可继续激活。
2. 以宿主真实成功或失败回执驱动历史；异步迟到、失败、重复激活不能带来重复进程。按用户 XDG 根核 AV 与 A2R 路径、次序、重启和隔离。
3. 核 `tests/verify_spark_launcher.py` 的 catalog、host-integration 和 a2r 路径，避免把未接线的独立脚本当成真实桌面。跨仓修改由各入口负责人实施和复核。

### 规范增量

SD-01 · 修改 `docs/specs/launcher/spark-desktop-activation.md`。补记已证实的宿主激活反馈、失败处理、稳定身份去重和用户级历史存储。 对应 AC-02、03。仅在独立复审确认后沉淀。

路线状态跟随实际证据更新，开发机、安装机及未执行项分列。历史归档保持原验收范围。

## 6. 测试设计

执行状态见 §9；未触达项保持待验。按原配置记录主机、命令、退出码、实际分母、耗时、原始失败、重放、排除、产物摘要与回收。无样本、缺件或未触达业务保持待验。

用 `python3 -B tests/verify_spark_launcher.py --root "$P" --catalog "$CATALOG" --mode <模式>` 分别验 host-integration、av-independent、av-rq、a2r-independent、a2r-rq。CATALOG 来自本机隔离包根的真实应用清单。以本机 AV 工程和 A2R 开发包分别跑独立窗与 RQ，逐格记录业务结果、进程、窗口和端点，阶段件随到随交 OS-105。

- **V-01**　记录宿主通道和真实清单。旧版未接通的状态不得通过，空目录和重复 ID 有不同结果。
- **V-02**　搜索并激活两次，观察一次启动和一次聚焦；重启读回最近应用。两个用户根互不影响。
- **V-03**　无效入口、启动拒绝和过期回执不增历史。受控卸载后刷新，旧选择失效。
- **V-04**　实测两类窗口的宿主回执、目录参数传递、关闭重开、用户历史和卸载后快照失效。记录真实接收进程及 cwd。

## 7. 验收标准

- AC-01 · work · V-01 核清来源、实际入口、依赖与原失败，具备可复建输入。
- AC-02 · work · V-02 真实启动可观察，重复激活不多开，历史能重读。
- AC-03 · work · V-03、04 迟到、失败、重复回执不污染历史或重复启动，目录刷新和重开可追踪。
- AC-04 · review · 独立复核 Spark 实际生产与消费路径、差异、负控、SD-01 与移交的完整性。
- AC-05 · merge · 核本机冻结版本和影响集，合入后核报告、规范、交接清单、归档、材料与专树清理。

## 8. 执行步骤

复用独立 auto-launcher 开发检出，按产品仓规则维护唯一写入点，不在 AutoOS 组合子模块开发。材料登记到 `~/autostack/plan-artifacts/plan-005/auto-launcher/`，按机器和轮次隔离，原始日志不入库。禁止在树内建链接，清理前按仓规做归属与守卫检查。

- [x] T-01 · work · 核 §4 前置，定位当前宿主反馈缺口并核目录。 V-01，AC-01。
- [ ] T-02 · work · 接 T-01，接入真实返回及状态写入。 V-02，AC-02。
- [ ] T-03 · work · 接 T-02，验证重复、失效和卸载。 V-02、03，AC-02、03。
- [ ] T-04 · work · 接 T-03，完成本机启动反馈、目录与历史复验，交联动输入。V-04，AC-03。
- [ ] T-05 · review · 接全部 work，独立核 §7，记录于 `docs/reviews/plan-005.md`。AC-04。
- [ ] T-06 · merge · 接 T-05，在冻结提交验证并交 `docs/reports/plan-005.md`，更新排期引用，归档和守卫清理。AC-05。

## 9. 复审记录

### 修订前记录（以下旧排期按本节末尾的修订执行）

- 2026-12-20 · stage: work · PLAN-005 r1 · outcome: **blocked（部分交付，1/6）** · repo: `/home/zpm/autostack/auto-launcher` `main` · base: `24efebc495a79050df5d3e31fc402e2f406a4cc3` · commit: `3fe772f`（未推送） · scope: `/home/zpm/autostack/plan-artifacts/plan-005/auto-launcher/`（已登记 `.retention/policy.json`）。
  - **T-01 事实（AC-01）**。宿主→Launcher 仍无启动回执：下行只有首帧目录快照（`desktop_surface_io.rs` 发送后丢弃 writer），上行只转发 `launch\t`，`open\t` 意图不转发。AV 把 `storage.*` 改写为内存字段，A2R 走 `AUTO_VM_STORAGE_FILE`，全仓无 `$XDG_STATE_HOME/autoos/launcher` 绑定。ACE 前端 handler 内 `env.get`/`fs.*` 无法发射（探针报 `cannot emit a checked widget transition`），XDG 历史不能在本仓前端落地。真实安装清单未交（OS-106 `drafting`）；目录源仍是 `pac.at` 注册表，无 installed 合并。`ui-desktop` 无 aarch64 构建，`--launch-installed` 本机不可执行。EXPLORER-009、TERM-031 均 `drafting`，无指定目录/终端合同。
  - **工具与输入**。规划时的 LAUNCHER-004 工具与 Notes 样本已随 `plan-004` 清理；执行中借用的 OS-105 `d3d7c5d5…` 也被其负责人清理，最终绑定 NOTES-010 工具集：`auto-ui-tool 071d8dfc125c3203b009be942cc1e7f455c398ae504022bd3782606c42a7e5fa`、`emit-aunix-a2r-app b24166ca683e99dcb7769c2c3ded71fad1391cde47879db79d94f2a200781902`、`auto 26b43d89b0256ba06e5b30e635fcccdeb4f409ee71719a7614173298edc88603`（源 `auto-ui a084f29692be`、`auto-lang 0942221597da`，`plan-010/auto-notes/inputs.txt`），副本在本案 `host/debug/`。Notes 样本取 NOTES-010 候选：ELF `4b091bcb994c6aa6845d86faab1e4af755dda6a0ab818c6c2d0ab696e4d720ee`、清单 `836eac88a908f6634a15256115dfd50fae2bdf0025879dfbeff0a35136ed2299`（开发包，非安装态）。
  - **本仓改动（`3fe772f`）**。`src/front/app.at`：托管模式 apps 启动只登记 `pending_id`/`pending_key`，新增 `LaunchResult("id|status|detail")`——`ok`/`focus` 提交最近五槽，`fail` 不写并留 `launch_error`，id 不符、未知状态、重复回执无副作用；历史写入抽为 `CommitRecent`，`recent_n`/`recent_head` 为标量镜像；合法快照到达即修剪已卸载的 apps 最近项。独立模式与快捷链接保持即时写入。
  - **A2R 路径解阻**。`rust-ui` 发射器现可生成含应用逻辑的 Launcher（生成码含 `HostSnapshot`、`launch_seq`、`LaunchResult`）。以本案源 `2232bd3b7abc…` 重建：emit 1 次、`cargo build --offline` dev 1m30s、finalize 后 ELF `eb61c9968ca2db119f6e0504ac9ab282f172130a3ea6f5f85cbf444f6144a83f`，`verify` rc=0。A2R 二进制仍未接 `surface_client`，窗内交互未驱动。
  - **本轮实跑（Spark ARM64，X11 会话 9776 解锁；`LockedHint=no`；Xorg 磁盘二进制已被系统更新替换，门禁按进程身份核）**：
    - `ace_acceptance.py` 逐例独立计时 **13/13**（r03，总 80.9s）。新增 test_07 6.436s、test_08 6.326s、test_09 4.014s、test_10 3.641s、test_11 3.624s、test_12 3.221s，均 ≤10s。test_05 为 004 既有用例 19.607s。首败：test_10 因镜像未随修剪更新而误判（实际修剪已生效），已修；`recent_n` 初版类型为 str 触发 `type-mismatch`，已改为 int。
    - 四格（r05）：`av-independent` PASS 窗 `0x2600004` 5.4s；`av-rq` PASS `adopted=true`、`listener_gone=true` 7.4s；`a2r-independent` PASS 41.2s；`a2r-rq` PASS `adopted=true`、`listener_gone=true` 42.1s。首败（r04）：`launch-dev` 校验 1.16GB 调试 ELF 约 34s 才拉起子进程，旧期限 25s 找不到窗；av-rq socket 路径超 107 字节。旧脚本无窗也返回 0，现无窗即 `fail` 并退出 1。
    - `host-integration`（r06，333s）：V-01 5/5（空目录、同名中文、在线换序、卸载选中项零指令、坏快照恢复），选中后 `pending_id` 登记、`recent_n=0`。V-02 真 Notes：冷启 PID 2929787 → 二次激活聚焦同一窗 `0x7600004`、实例数 1 → 干净退出 → 重开新 PID 2932971；3 条意图、`launch_seq=3`。V-03 篡改 desktop/清单/ELF 均 rc=1，恢复件 rc=0。V-04 断连/重连 rc=0，`av_wrote_xdg_state_home=false`。无残留进程。
    - 并发说明：等待 EXPLORER-009 窗口约 9 分钟后仍在跑，本计划按进程树定位自有窗口后继续，未操作他人窗口。`auto run`（av-rq）在隔离 HOME 内按 CLI 默认行为克隆了 automan 索引。
  - **未达成**。V-02「重启读回最近应用」：`host_receipt_wired=false`、`history_status=blocked`，读回 0 条——Launcher 侧消费已验，但真实宿主不发回执、AV 无 XDG 存储。V-04 跨应用链路未执行。T-02～T-04、T-05、T-06 保持未勾选。
  - **解除条件**。① auto-ui/auto-os 采纳 §10 的回执下行并接宿主写回；② AV 存储默认落用户状态目录；③ OS-106 交安装清单，Explorer/Term 交目录与终端合同；④ 上述落地后重跑 `host-integration` 与 `a2r-*`，再进 T-05。
2026-12-20 · stage: new · r1 · outcome: pass · 仅完成规划。next: work，待执行授权。§1～8 以获准时本文件的 Git 版本为准。未开工，V-01～04 未执行。

### 2026-12-21 · stage: new · PLAN-005 · revision: 2 · outcome: pass（仅分工修订） · next: work（T-02）

用户确认两台主机、四种系统与架构组合。原计划 r1 文本 SHA-256 为 `3c801eba54fb63eebad888605a33384c38de7ee80b14c483124d02d71fc14349`。本次仅修订计划，未新增验证通过项。此前排期和等待条件保留作历史，当前按 §§4、6～8 及 [分平台交接表](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#handoff) 执行。

保留 T-01。真实宿主反馈未接线（host_receipt_wired=false）仍挡 T-02～04，核现有专树改动与 AV 的 XDG 历史、二次激活和目录刷新，单独的消费脚本不能代证。

采用版本、工具或场景变化时，原证据仅供对照，补验受影响项。本次修订不扩大执行、发布或环境操作授权。

## 10. 待澄清事项与接口决策提案

以下为 Launcher 侧已实现并验证的消费合同，供 auto-ui / auto-os 负责人决定是否采纳；未采纳前保持未接线状态。

1. **回执下行**。宿主处理完 `autoos.launch\t<id>` 后，经 Launcher 的 stdin 写入一行 `autoos.launch.result\t<id>\t<status>\t<detail>`，`status` 取 `ok`（新进程已起）、`focus`（已有窗口已置前）、`fail`（含具名原因）。`surface_client` 把它转成 `LaunchResult("<id>|<status>|<detail>")`。需要：Launcher surface 保留下行 writer（当前发送首帧后丢弃）、`auto_ui_tool` stdin 读者增加该文法（现只认 `"` 开头快照与退出词）、宿主在 `launch_or_activate` 成败处写回。
2. **历史存储**。AV 轨 `storage.*` 缺省落到用户状态目录（如 `$XDG_STATE_HOME/autoos/<app_id>/storage.json`），或与 A2R 一致由桌面宿主按应用设置 `AUTO_VM_STORAGE_FILE`。本仓前端无法自行写该目录。
3. **安装清单与跨应用合同**。Launcher 只消费 `id\ttitle\ticon\tcategory` 快照；安装态目录的生成、卸载通知，以及 Launcher → Explorer 指定目录 → 终端的参数合同由 OS-106、EXPLORER-009、TERM-031 交出后再联调。

