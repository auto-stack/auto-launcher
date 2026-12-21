---
plan_id: PLAN-005
status: archived
feature_name: "M3 C06 · Launcher 真实启动、聚焦和卸载刷新"
author: [Codex]
created_at: 2026-12-20
updated_at: 2026-12-21
plan_revision: 2
supersedes_spec_components: [docs/specs/launcher/spark-desktop-activation.md]
new_spec_components: []
touched_goals: []
affects: [auto-launcher/launcher]
current_step: 6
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

[联合排期](../../../../auto-lang/docs/design/strategy/v06-m3-delivery-roadmap.md#wave-4) · [状态与执行顺序](../../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md) · [当前合同](../../specs/launcher/spark-desktop-activation.md)。规划时 auto-launcher 为 `326fd8b3b6`，语言仓为 `00145dec1b`，UI 为 `8d42e2d4df`，AutoOS 为 `cddc39e38b`。开工时重新核对实际采用提交、依赖锁与活动写入者。

[LAUNCHER-004](004-m35-spark-launcher.md) 的 AV 窗口未接宿主结果。UI-282～285 已能链接 Launcher，仍须核真实 `surface_client`、调用结果和默认存储。OS 的 `7d20c1e886` 与产品 `326fd8b3` 不一致。

**前置和交接。** 用本机真实宿主与隔离目录中的应用样本（如 Notes）验证启动、聚焦和刷新。完整三应用串联由 OS-108 验，无需等待 B07、D04、C04、C05。

**本案归档边界**　按用户 2026-12-21 的分工，Spark 在 Linux/ARM64 完成本案实现与实际验证。涉及 Aunix/ARM64 的应用验收由 Spark 的 OS-105 集中执行（KVM/QEMU），按清单和适用范围收件。Windows/x86-64 和 Aunix/x86-64 分别由 Win 端验收。四种结果按系统与架构分列。

本案在 §9 或正式报告中给出提交、工具与依赖锁、可复建输入、命令、逐项预期和实测、首败与剩余项。核 [分平台交接表](../../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#handoff) 中的接收计划和键后，可独立复审、合入及归档，无需下游运行或回签。缺少本机必验证据、真实失败未处置或未通过复审仍阻断本案。下游失败阻断对应验收和签收，具名回交修复并按同版重测。

- **C06-A** → [OS-108 · D06](../../../../auto-os/docs/plans/108-m3-release-candidate-freeze.md)、[OS-109 · J02](../../../../auto-os/docs/plans/109-m3-installed-system-acceptance.md)。安装目录增删刷新、启动与二次聚焦、空目录与冲突 ID、迟到回执、拒绝不入历史、双用户重登和卸载失效。与 C05-A 共享联动场景并分列判据。
- 本产品阶段件交 [OS-105 · S5b](../../../../auto-os/docs/plans/archive/105-m35-spark-apps-acceptance.md) 核 ARM64 来宾（S5b-K），由 [UI-278 · W3a](../../../../auto-ui/docs/plans/278-m35-windows-ui-desktop-acceptance.md) 和 [OS-102 · W3b](../../../../auto-os/docs/plans/102-m35-aunix-wayland-acceptance.md) 分别验 S5b-W 与 S5b-A 的适用项。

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
- [x] T-02 · work · 接 T-01，接入真实返回及状态写入。 V-02，AC-02。
- [x] T-03 · work · 接 T-02，验证重复、失效和卸载。 V-02、03，AC-02、03。
- [x] T-04 · work · 接 T-03，完成本机启动反馈、目录与历史复验，交联动输入。V-04，AC-03。
- [x] T-05 · review · 接全部 work，独立核 §7，记录于 `docs/reviews/plan-005.md`。AC-04。
- [x] T-06 · merge · 接 T-05，在冻结提交验证并交 `docs/reports/plan-005.md`，更新排期引用，归档和守卫清理。AC-05。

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

用户确认两台主机、四种系统与架构组合。原计划 r1 文本 SHA-256 为 `3c801eba54fb63eebad888605a33384c38de7ee80b14c483124d02d71fc14349`。本次仅修订计划，未新增验证通过项。此前排期和等待条件保留作历史，当前按 §§4、6～8 及 [分平台交接表](../../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#handoff) 执行。

保留 T-01。真实宿主反馈未接线（host_receipt_wired=false）仍挡 T-02～04，核现有专树改动与 AV 的 XDG 历史、二次激活和目录刷新，单独的消费脚本不能代证。

采用版本、工具或场景变化时，原证据仅供对照，补验受影响项。本次修订不扩大执行、发布或环境操作授权。

### 2026-12-21 · stage: work · PLAN-005 r2 · outcome: **部分交付（3/6，T-04 余项见下）** · repo: `/home/zpm/autostack/auto-launcher` `main` · base: `5a7400d` · scope: `/home/zpm/autostack/plan-artifacts/plan-005/auto-launcher/`（已登记 `.retention/policy.json`）· 主机: Spark Linux ARM64，X11 会话 9776（`LockedHint=no`）。

- **授权与跨仓实施**。用户 2026-12-20 授权在独立专树实施 §10 的回执下行与 AV 存储，只留分支提交，不合入、不推送。auto-ui 专树 `/home/zpm/autostack/.wt/launcher-005/auto-ui` 分支 `launcher-005`，基 `d056b46a`，提交 **`a66a245c`**（9 文件 +305/−20）：`desktop_host` 在 `launch_or_activate` 成败处回 `ok|focus|fail`；`desktop_surface_io` 保留下行 writer（`Downstream::Line`）；`auto_ui_tool` stdin 读者识别 `autoos.launch.result\t<id>\t<status>\t<detail>`，`surface_client` 转 `LaunchResult`；`ace_widget_host` 的 `storage.get/set` 表由 `$XDG_STATE_HOME/autoos/<app_id>/storage.json` 种子并直写（`ace_app_storage`，`AUTO_UI_APP_STORAGE=0` 关闭，绑定在 `run_ace_entry_file` 等三处入口）。auto-os 专树 `/home/zpm/autostack/.wt/launcher-005/auto-os` 分支 `launcher-005`（基 `e0fbedc`）**无源码改动**，仅用于构建真实宿主。单元测试：`ace_app_storage` 2/2、`surface_io`/`widget_host` 相关 8/8。
- **工具身份（`host/dev-005/`，`--features linux-x11`，离线）**。`auto-ui-tool eb64babb88bdab0e486691f138c6f228a4609f5416831f1b18615d40eb572317`、`emit-aunix-a2r-app acea31ce50f7c982dafe4ab951d65d002a082deb447e658318e2b82baf8cadd3`、`auto 26b43d89…`（沿用）。真实宿主 `ui-desktop b47f09e895104146603b7f27e41d7edf2f32d5283d2ec3d39c68894e5f5237ef`（`--features ace-min,auto-ui-runtime/linux-x11`，候选目录 `r13-ui-desktop/candidate/`，`ace-candidate.json` 盖章对象为只给 028-launcher 注入取证脚本的包装器 `auto-ui-tool.exe 83648053…`）。
- **真实宿主回执（r13-ui-desktop/rd1–rd3，私有 `Xvfb :7`，隔离 HOME/XDG，`AUTO_OS_ROOT=r13-ui-desktop/osroot`，注册表 3 项：启动器、终端、备忘录）**。`ui-desktop --ace-launch 028-launcher` 拉起 Launcher surface，真实目录快照 3 项。rd1：选「终端」→ 宿主派发 auto-term 一次（PID 3531191，slot 2）→ 真实回执 `ok`；再次激活 → **无新派发**，真实回执 `focus`；`launch_seq=2`、`recent_n=1`、`recent_head=auto-term`、终端单实例存活 60s；`state/autoos/launcher/storage.json` 落 `launcher.recent_apps.0=auto-term`。rd2（同用户根重启）：`recent_n=1`、`recent_head=auto-term`。rd3（第二用户根）：`recent_n=0`、无存储文件。rc1–rc3、rb1–rb3、ra1–ra3 同判据复跑一致。
- **mock 宿主页（r15-host，`host-integration` rc=0，仅作旁证，`host_receipt_wired=mock_host_stdin`）**。V-01 5/5；V-02 真 Notes A2R 包冷启 → 二次激活同窗 → 退出 → 重开，另加错 id 回执与 `fail` 回执：`launch_seq=4`、`recent_n=1`、`last_status=fail`、`launch_error` 带原因，同根读回 1、第二根 0，会话 158.4s；V-03 篡改三件均拒、恢复件过；V-04 断连/重连 rc=0。
- **其余实跑（最终工具集）**。`ace_acceptance` **13/13**，新用例 3.3–6.9s（r15）。A2R 以 `r15-a2r` 重建（emit 1 次、`cargo build --offline` 1m30s、finalize/verify rc=0）：ELF `1b1a6496a149decd4039a6939c9d4943c50af5e4e99a5fbfea3c3435617f3d43`、清单 `875979f2…`，`a2r-independent` PASS 41.5s、`a2r-rq` PASS 42.1s（端点 `m35-005-a2r-rq`，`adopted`/`listener_gone` 真）。`av-independent` PASS 6.1s、`av-rq` PASS 7.6s（r14，不依赖工具）。无残留进程，真实用户目录未被写入。
- **首败与修正**。① 包面 `storage.*` 实走 `ace_widget_host` 进程表而非模型字段，首版挂在状态帧上不落盘，改为表上直写。② 绑定入口拿到的是模块名 `app::app`，`OnceLock` 把首次失败缓存成无存储，改为只在找到 `pac.at` 时固定，并在工具入口绑定。③ 把 `ace_app_storage` 插到 `#[cfg]` 与 `ace_widget_host` 之间，使后者失去门控、A2R 生成码编不过（r14），已恢复。④ `ace_acceptance` 继承真实用户环境后把历史写进 `~/.local/state/autoos/launcher/storage.json`（本会话创建，内容为用例样本，已删），用例改为各自独立 `XDG_STATE_HOME`。⑤ 备忘录 ACE 窗口需构建合并 Rust 后端，在专树布局下 `auto-web-contract` 双根冲突（r13 try5–try7：回执 `ok` 后进程即退，二次激活变冷启），属 UI/OS 侧拓扑问题，未在本案处置。
- **T-04 余项（未勾选）**。真实宿主下的**卸载后目录刷新/旧选择失效**（注册表为启动时装载，未能在线变更；AV 轨由 ace test_06/10/11 覆盖）；**A2R 窗口轨的宿主回执**（A2R 二进制未接 `surface_client`，两格 `host_receipt_wired=False`）；**目录参数传递**（Launcher → Explorer → 指定目录终端，按 r2 交 OS-108 联动）；真实宿主的 `fail` 回执仅有编译与单测，未在真桌面触发。

### 2026-12-21 · stage: work · PLAN-005 r2 · T-04（`r16-landed` 已合入基线复验） · outcome: **pass（4/6，转 T-05 独立复审）**

- **已合入基线**：原 `auto-ui` 专树提交 `a66a245c` 已变基合入 `auto-ui` `master` 为 **`3d8df5e4`**。本轮直接基于 **`auto-ui@d613af87`** 与 **`auto-os@09a90ca`** 离线构建（`--locked --offline`，`ui-desktop` 启用 `--features ace-min,auto-ui-runtime/linux-x11`）：
  - `auto-ui-tool`：`1517190792d421541b4b306f5893963e29a77a02fab5542b4d498226c43f32c7`
  - `emit-aunix-a2r-app`：`bb2ebaa5b61c36bbcaed82bf770e0de51b6b5c987af6186f7b783fe995b3c101`
  - `ui-desktop`：`990f3e3746df138a9451d0000b6e0dddd27b7cbe4add0227790bf0abc46662f1`
  - `auto`：`26b43d89b0256ba06e5b30e635fcccdeb4f409ee71719a7614173298edc88603`
- **真实 `ui-desktop` 宿主回执与 XDG 存储（私有 `Xvfb :7`，`r16-landed/rc1..rc3`）**：
  - `rc1`（`69.1s`，`host_rc=-15`）：`launch_seq=2`、`LaunchResult` 先 `ok` 后 `focus`、单个 `auto-term` 子进程（PID `110745`、`etimes=61`）、`recent_n=1`、`recent_head="auto-term"`、`errors=[]`、落盘 `$XDG_STATE_HOME/autoos/launcher/storage.json`。
  - `rc2`（`13.6s`，复用 `rc1/state`）：`recent_n=1`、`recent_head="auto-term"`、`sel_result_id="auto-term"`、`errors=[]` — 重启读回通过。
  - `rc3`（`13.6s`，全新隔离用户）：`recent_n=0`、`recent_head=""`、`storage=null`、`state_apps=[]`、`errors=[]` — 双用户隔离通过。
- **`ace_acceptance.py`**：**13/13 PASS**（新增 `test_06..12` 与 `test_registry_snapshot` 均为 `3.002s`–`6.955s` ≤10s；既有 `test_05` `15.995s`）。
- **`host-integration`**：**PASS（`rc=0`，`mock_host_stdin`）**；V-01 5/5、V-02 `launch_seq=4`、V-03 坏件（`bad_desktop`/`bad_manifest`/`bad_elf` 均 `rc=1`、`restored` `rc=0`）。
- **A2R Launcher 重建（`auto-ui@d613af87`，`spark-arm64-dev`）**：`build`/`finalize`/`verify` 均 `rc=0`；ELF `8e8120a7f42167a3fa9756571d50bf0c94055fe782028f5b8db7fb15242fabb5`、`package-manifest.json` `14806e9f8f442e6eaf3e380ee0e1ad8d7393934abec182d34d10573f0691ad3d`、`launcher.release.json` `49ae64cbf35b703b1601145bf46446a1ea828cdaefffb6f026a3f9f4c00e01d9`。
- **四格真窗（Spark X11 `:1`，会话 `9776` `State=active`、`LockedHint=no`）**：
  - `av-independent`：**PASS**（PID `101594`、`0x6000004`、`5403.6ms`、`host_receipt_wired=false`）
  - `av-rq`：**PASS**（PID `117127`、`0x5e00004`、`m35-005-av-rq`、`adopted=true`、`listener_gone=true`、`7527.8ms`、`host_receipt_wired=false`）
  - `a2r-independent`：**PASS**（PID `119537`、`0x5e00004`、`40825.1ms`、`host_receipt_wired=false`）
  - `a2r-rq`：**PASS**（PID `119718`、`0x5e00004`、`m35-005-a2r-rq`、`adopted=true`、`listener_gone=true`、`41393.7ms`、`host_receipt_wired=false`）
- **如实保留边界（交下游）**：① `ui-desktop` 注册表启动时装载，安装态卸载刷新由 `C06-A`/`OS-108`/`OS-109` 验收（AV 在线刷新由 `test_06/10/11` 与 `host-integration` 覆盖）；② A2R 二进制尚未接 `surface_client`（`host_receipt_wired=false`）；③ `Launcher → Explorer → AutoTerm` 跨应用目录参数链交 `OS-108`/`OS-109`。
- **`SD-01` 已更新**：[spark-desktop-activation.md](../../specs/launcher/spark-desktop-activation.md)。
- **首轮试跑修正**：首次 `r16` 误未传 `--features ace-min,auto-ui-runtime/linux-x11`（`ui-desktop` 缺 X11）且未拷贝 `auto` 至 `ui-target/debug/`（`av-rq` 报 ENOENT），补齐后全部通过。

### 2026-12-21 · stage: review · PLAN-005 r2 · T-05 · outcome: **pass（5/6，转 T-06 归档与清理）**

- 独立只读终审子代理（`30fa2d04-c28a-4292-afc9-f3aac64af3ca`）复核 `reviewed_commit: 8dd81e0c1d7eb79e1ac83d9f1d7eacbb42fa624a`，**`verdict: pass`**（0 项阻断发现，L-01～L-06 均为低/非阻断）；确认 `auto-ui@3d8df5e4` 与 `.wt/launcher-005/auto-ui` `a66a245c` 的 `patch-id` 完全一致；`SD-01` 确认通过。详情见 [docs/reviews/plan-005.md](../../reviews/plan-005.md)。

### 2026-12-21 · stage: merge · PLAN-005 r2 · T-06 · outcome: **archived（Spark 6/6）**

- 交付报告：[docs/reports/plan-005.md](../../reports/plan-005.md)；独立终审：[docs/reviews/plan-005.md](../../reviews/plan-005.md)（`pass`，L-01～L-06 非阻断）；`SD-01` 已更新。
- 守卫清理：`.wt/launcher-005`（零软链，`auto-ui` `a66a245c` == `3d8df5e4` patch-id，`auto-os` `e0fbedc` 已落主，两合并分支已删）与 `plan-artifacts/plan-005/auto-launcher` 已按归档流程回收并更新 `.retention/policy.json`。

## 10. 待澄清事项与接口决策提案

以下为 Launcher 侧已实现并验证的消费合同。第 1、2 项已按用户授权在 `auto-ui` 实施并变基合入 `master`（**`3d8df5e4`**，并在 `d613af87` 完成 `r16-landed` 复验）。第 3 项按 r2 交 OS-108。

1. **回执下行**。宿主处理完 `autoos.launch\t<id>` 后，经 Launcher 的 stdin 写入一行 `autoos.launch.result\t<id>\t<status>\t<detail>`，`status` 取 `ok`（新进程已起）、`focus`（已有窗口已置前）、`fail`（含具名原因）。`surface_client` 把它转成 `LaunchResult("<id>|<status>|<detail>")`。需要：Launcher surface 保留下行 writer（当前发送首帧后丢弃）、`auto_ui_tool` stdin 读者增加该文法（现只认 `"` 开头快照与退出词）、宿主在 `launch_or_activate` 成败处写回。
2. **历史存储**。AV 轨 `storage.*` 缺省落到用户状态目录（如 `$XDG_STATE_HOME/autoos/<app_id>/storage.json`），或与 A2R 一致由桌面宿主按应用设置 `AUTO_VM_STORAGE_FILE`。本仓前端无法自行写该目录。
3. **安装清单与跨应用合同**。Launcher 只消费 `id\ttitle\ticon\tcategory` 快照；安装态目录的生成、卸载通知，以及 Launcher → Explorer 指定目录 → 终端的参数合同由 OS-106、EXPLORER-009、TERM-031 交出后再联调。
