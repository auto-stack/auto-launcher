---
plan_id: PLAN-005
status: drafting
feature_name: "M3 C06 · Launcher 真实启动、聚焦和卸载刷新"
author: [Codex]
created_at: 2026-12-20
updated_at: 2026-12-20
plan_revision: 1
supersedes_spec_components: [docs/specs/launcher/spark-desktop-activation.md]
new_spec_components: []
touched_goals: []
affects: [auto-launcher/launcher]
current_step: 0
total_steps: 6
---

# PLAN-005 · M3 C06 · Launcher 真实启动、聚焦和卸载刷新

## 0. 变更摘要

**Spark 主办。** 让 Launcher 接收实际安装目录和启动反馈，补 A2R 两种窗口与用户最近应用持久化。

## 1. 目标

键鼠搜索后启动正确应用，重复激活聚焦同一实例，失败不写成功历史，卸载后目录及时刷新。

## 2. 架构方案

实际安装清单 → 宿主快照 → `src/front/app.at` 的 HostSnapshot 与启动意图 → 桌面处理结果 → 用户历史。与 AutoUI `desktop_surface_io.rs`、AutoOS 桌面入口核同一个意图和实例。

## 3. 技术栈

AV、A2R、XDG 状态目录、独立窗与 RQ、桌面服务。Spark 使用 Linux ARM64 原生工具。涉及目标系统时，由 Windows 侧在 Aunix x86-64 上单独回验，记录两端的来源差额。

## 4. 需求分析与背景调查

[联合排期](../../../auto-lang/docs/design/strategy/v06-m3-delivery-roadmap.md#wave-4) · [状态与执行顺序](../../../auto-lang/docs/design/strategy/v06-m3-m35-execution.md) · [当前合同](../specs/launcher/spark-desktop-activation.md)。规划时 auto-launcher 为 `326fd8b3b6`，语言仓为 `00145dec1b`，UI 为 `8d42e2d4df`，AutoOS 为 `cddc39e38b`。开工时重新核对实际采用提交、依赖锁与活动写入者。

[LAUNCHER-004](archive/004-m35-spark-launcher.md) 的 AV 窗口未接宿主结果。UI-282～285 已能链接 Launcher，仍须核真实 `surface_client`、调用结果和默认存储。OS 的 `7d20c1e886` 与产品 `326fd8b3` 不一致。

**前置和交接。** [MAN-009 · B07](../../../auto-man/docs/plans/009-m3-public-av-a2r-rq.md) 交入口协议，[OS-106 · D04](../../../auto-os/docs/plans/106-m3-first-integrated-image.md) 交安装清单。先用 Notes 和已有样本，在 W3 四格与 [EXPLORER-009 · C04](../../../auto-explorer/docs/plans/009-m3-explorer-a2r-file-flows.md)、[TERM-031 · C05](../../../auto-term/docs/plans/031-m3-terminal-installed-shell.md) 阶段件就绪后联调；与 Man-007 交换卸载通知，避免互等最终归档。

## 5. 详细设计

1. 按稳定 ID 核更新快照、空目录、冲突 ID 和失效项。保留选中身份，无效选择不可继续激活。
2. 以宿主真实成功或失败回执驱动历史；异步迟到、失败、重复激活不能带来重复进程。按用户 XDG 根核 AV 与 A2R 路径、次序、重启和隔离。
3. 核 `tests/verify_spark_launcher.py` 的 catalog、host-integration 和 a2r 路径，避免把未接线的独立脚本当成真实桌面。跨仓修改由各入口负责人实施和复核。

### 规范增量

SD-01 · 修改 `docs/specs/launcher/spark-desktop-activation.md`。补记已证实的宿主激活反馈、失败处理、稳定身份去重和用户级历史存储。 对应 AC-02、03。仅在独立复审确认后沉淀。

路线状态跟随实际证据更新，开发机、安装机及未执行项分列。历史归档保持原验收范围。

## 6. 测试设计

均待执行。按原配置记录主机、命令、退出码、实际分母、耗时、原始失败、重放、排除、产物摘要与回收。无样本、缺件或未触达业务保持待验。

用 `python3 -B tests/verify_spark_launcher.py --root "$P" --catalog "$CATALOG" --mode <模式>` 分别验 host-integration、av-independent、av-rq、a2r-independent、a2r-rq。CATALOG 来自本次真实安装清单。Spark 的真实开发窗口结果先交 [OS-105 · S5b](../../../auto-os/docs/plans/105-m35-spark-apps-acceptance.md)。M3 安装态另按[应用启动合同](../../../auto-os/docs/specs/release/linux-app-launch.md)在 Aunix 普通账户用菜单和 `ui-desktop --launch-installed <id> --render-mode <independent 或 rq>` 核同版只读包，AV 从工程入口运行。分别记录业务状态、进程、窗口和 RQ 端点。

- **V-01**　记录宿主通道和真实清单。旧版未接通的状态不得通过，空目录和重复 ID 有不同结果。
- **V-02**　搜索并激活两次，观察一次启动和一次聚焦；重启读回最近应用。两个用户根互不影响。
- **V-03**　无效入口、启动拒绝和过期回执不增历史。受控卸载后刷新，旧选择失效。
- **V-04**　走完整的 Launcher → Explorer → 指定目录终端流程，核两种窗口、目录和结果。

## 7. 验收标准

- AC-01 · work · V-01 核清来源、实际入口、依赖与原失败，具备可复建输入。
- AC-02 · work · V-02 真实启动可观察，重复激活不多开，历史能重读。
- AC-03 · work · V-03、04 失效项安全退出，目标机跨应用链路可复现。
- AC-04 · review · 独立复核实际生产与消费路径、差异、负控和 SD-01。未解决的必验缺口保持开放。
- AC-05 · merge · 复核冻结版本与受影响验证集。合入后核对报告、规范影响、交接、归档及本案材料和专树清理。

## 8. 执行步骤

复用独立 auto-launcher 开发检出，按产品仓规则维护唯一写入点，不在 AutoOS 组合子模块开发。材料登记到 `~/autostack/plan-artifacts/plan-005/auto-launcher/`，按机器和轮次隔离，原始日志不入库。禁止在树内建链接，清理前按仓规做归属与守卫检查。

- [ ] T-01 · work · 核 §4 前置，定位当前宿主反馈缺口并核目录。 V-01，AC-01。
- [ ] T-02 · work · 接 T-01，接入真实返回及状态写入。 V-02，AC-02。
- [ ] T-03 · work · 接 T-02，验证重复、失效和卸载。 V-02、03，AC-02、03。
- [ ] T-04 · work · 接 T-03 和 §4 现场条件，用实际安装入口做跨应用回验。 V-04，AC-03。
- [ ] T-05 · review · 接全部 work，独立核 §7，记录于 `docs/reviews/plan-005.md`。AC-04。
- [ ] T-06 · merge · 接 T-05，在冻结提交验证并交 `docs/reports/plan-005.md`，更新排期引用，归档和守卫清理。AC-05。

## 9. 复审记录

2026-12-20 · stage: new · r1 · outcome: pass · 仅完成规划。next: work，待执行授权。§1～8 以获准时本文件的 Git 版本为准。未开工，V-01～04 未执行。

## 10. 待澄清事项

主办人先核宿主是否已有能区分成功、聚焦和失败的回执。若要新增跨仓协议，先提交接口决策，保留未验证状态。
