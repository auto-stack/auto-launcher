---
plan_id: PLAN-006
status: drafting
feature_name: "M3.5 S5b · Launcher 三种窗口的真实启动、聚焦与回执"
author: [Codex]
created_at: 2026-12-22
updated_at: 2026-12-22
plan_revision: 1
supersedes_spec_components: []
new_spec_components: []
touched_goals: []
affects: [auto-launcher/launcher]
current_step: 0
total_steps: 6
---

# PLAN-006 · M3.5 S5b · Launcher 三种窗口的真实启动、聚焦与回执

## 0. 变更摘要

承接 028-launcher 第 75、77、79 行。将窗口生命周期验证扩到搜索、回车启动、再次聚焦、失败反馈与进程去重。 2026-12-22 用户仅授权规划，未授权开工。原 [OS-105](../../../auto-os/docs/plans/archive/105-m35-spark-apps-acceptance.md) 保持归档，历史状态原样保存。

## 1. 目标

在 AV-RQ、A2R 独立窗、A2R-RQ 上，证明用户输入、实际宿主动作、目标进程与可见结果一致。保留 AV 独立窗作为同源对照。

## 2. 架构方案

复用现有桌面清单和 `autoos.launch.result` 协议。产品负责请求、等待、结果消费与最近使用状态，宿主负责真实启动或聚焦。需要共享代码时与 AutoUI 和桌面适配负责人划清文件归属。

## 3. 技术栈

Spark Linux/ARM64，AV、A2R、X11/Xvfb、RQ、AutoUI 桌面通道、Python 3、隔离 XDG 和私有包目录。

## 4. 需求分析与背景调查

- [M3.5 S5b](../../../auto-lang/docs/design/strategy/v06-m35-delivery-roadmap.md#s5b) · [联合排期](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#spark) · [首发范围](../../../auto-os/docs/specs/release/m3-release-app-scope.md) · [OS-105 报告](../../../auto-os/docs/reports/plan-105.md)。
- [原始台账](../../../auto-os/docs/reports/plan-105-spark-ledger.json) 绑定 auto-os `09a90ca8`。文中序号按 `rows` 从 1 起，复验按入口、后端、窗型、场景与采用版本匹配。非首发 89 行按 2026-12-22 裁定移交 [M8 完成后](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md#after-m8)，不扩大本案范围。
- [Launcher-005](../reports/plan-005.md)、[启动规范](../specs/launcher/spark-desktop-activation.md)。`a75bb87e` 的 AV 独立窗有真实 ok → focus 记录。其余三行只验启动退出，`host_receipt_wired=false`。A2R 尚缺 `surface_client` 通道，脚本注入回执只用于协议反控。
- `src/front/app.at` 已有 `LaunchResult`、`CommitRecent` 和 IME 守卫。`tests/verify_spark_launcher.py` 有 `host-integration` 及四种模式。接 [OS-110](../../../auto-os/docs/plans/110-m35-spark-window-validation.md) T-02 的 CLI、宿主和隔离清单样例。与桌面适配工作并行时避免双写 `host/desktop/src/`，不要求 Explorer 或 Config 新版先交付。

## 5. 详细设计

1. 核 `desktop_host` → `desktop_surface_io` → 客户端 → `LaunchResult` 每一跳。按既有字段核 ID、会话、在途请求和终态。AV-RQ 与 A2R 分开跟踪实际传输。若 A2R 缺少消费入口，按原协议接入，记录 API、包版本与兼容性，不另设测试专用成功路径。
2. 用隔离真实清单、可见窗口和可区分的两个目标。输入查询并按 Enter，等待目标进程和窗口。再次回车须聚焦已有窗口，核实际活动窗和进程集合。禁止只根据宿主输出字符串判断聚焦。IME 组合期间 Enter 不重复派发。
3. 未知入口、坏包、清单失效、重复或迟到回执、宿主断开均不能写入错误最近项或拉起额外实例。复用现有 AV 与 A2R 存储语义，分别核重开读回。核回执缺席时的超时与重试。

### 规范增量

SD-01 · 拟更新 `docs/specs/launcher/spark-desktop-activation.md` §3，补齐三种窗口真实回执、失败与重复处理规则，以及可证明聚焦的依据。线上卸载刷新和目录传参的安装态范围保持不变。关联 AC-02、03。

**路线交接**　把可重放的清单摘要、请求和窗口归属、目标结果交 [OS-111](../../../auto-os/docs/plans/111-m35-aunix-arm64-first-apps.md)、1420，安装态 C06-A 归 OS-108、109。 由排期维护者更新 S5b 分工与采用版本，产品计划不并发改联合排期。Windows/x86-64 与 Aunix/x86-64 均由 Win 集中验收，不作为本案归档条件。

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

- [ ] T-01 · work · 接 OS-110 T-02，在 `tests/verify_spark_launcher.py` 复核四模式基线及通道，定共享写入归属。V-01，AC-01。
- [ ] T-02 · work · 接 T-01，接通真实宿主到 `src/front/app.at` 的结果与最近项，补失效处理。V-02、03，AC-02、03。
- [ ] T-03 · work · 接 T-02，扩展 `tests/verify_spark_launcher.py` 和 `tests/ace_acceptance.py`，核真实窗口及进程、失败反控。V-01～04，AC-01～03。
- [ ] T-04 · work · 接 T-03，复验三行及 AV 对照，核清理与交接。V-02～04，AC-02、03。
- [ ] T-05 · review · 接 T-01～04，独立复核 AC-01～03 与 §6 全部正反例，查遗漏、告警、回收及规范影响，填写 §9 与影响字段。AC-04。
- [ ] T-06 · merge · 接 T-05 通过，核冻结差额及必要复验，落实 §5，新增 `docs/reports/plan-006.md`，交接并归档至 `docs/plans/archive/`。核材料与进程归属，按仓规清理。AC-05。

## 9. 复审记录

2026-12-22 · stage: new · PLAN-006 r1 · outcome: pass · 仅规划 · next: work（待执行授权）。以首次提交本案完整 r1 正文的 auto-launcher 主线版本 §1～8 为规划基准。所有任务和实测均未启动，无复审或签收结论。

## 10. 待澄清事项

T-01 由 Launcher、AutoUI 和桌面适配负责人核定 A2R 通道落点和可采用提交。若原协议不足以区分同 ID 的过期响应，先记录反例并评审兼容方案，未解决不得以模拟回执签收。
