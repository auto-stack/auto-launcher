# LAUNCHER-004 — 独立复审记录（T-06 / AC-05）

- **计划**：[LAUNCHER-004](../plans/archive/004-m35-spark-launcher.md) r1（M3.5 S5b · C06）
- **仓库 / 分支**：`/home/zpm/autostack/auto-launcher` · `main`
- **基线提交**：`da5c76914f051e9b6d72ff3f27367fea19dfa46a`
- **复审人**：独立只读复审子代理（`5a5e7a60-ebd2-4e4f-a057-faa239d0a580`）

## 轮次 1 — `needs_fix`

- **审查提交**：`c04b934f83a614f878537be531b56335d2486b6`
- **行为反控结论**：`src/front/app.at` 重复激活意图去重（`launch_seq` 仅在显式 `.Launch` 中递增）与卸载后过期选择拒发（`stale_selection="1"`、`Pick`/`Launch` 双重早退及托管成员校验）均通过独立核查。
- **问题清单**：
  - **F-01（中 · AC-05 / SD-01）**：`docs/specs/launcher/spark-desktop-activation.md` 尚未创建。
  - **F-02（中 · 证据准确度）**：`tests/verify_spark_launcher.py:992` 在独立 X11 检查 `run_x11_mode` 中硬编码 `"host_channel_wired": mode.startswith("av-")`，容易将独立窗口检查误读为端到端宿主管道检查。
  - **F-03（低 · 落盘证据完整性）**：因首次运行在锁屏门禁处中止，缺少 `verify-all.json`、V-03 `emit-aunix-a2r-app verify` stdout/stderr 回执 JSON 与 V-02 聚焦元数据落盘。
  - **F-04（低 · 跨仓移交完整性）**：`logs/launcher-a2r-build.jsonl` 除 2 处 `E0308`（`src/main.rs:465` `used[best]=1`、`src/main.rs:615` `PickCat(c)`）外，还包含 `src/main.rs:526` `HostSnapshot` 的 7 处生成错误（`__at_len(&Vec<String>)`、`line.split("\t".to_string())`、`__at_len(&Split)`、`4×E0608 parts[0..3]`）。
  - **F-05（低 · 非阻断建议）**：除 `\r`/`\t`/`\n` 外其余 ASCII 控制字符 `<0x20` 由宿主二次兜底；`ace_acceptance.py` 可考虑后续补充单用例耗时。

## 轮次 2（聚焦复审）— `pass`

- **审查提交**：`6fd3249e5ed2a12c0eddf994ba81d8d4bdf4b57b`
- **修复差异**：`docs/specs/launcher/spark-desktop-activation.md`（+35）、`tests/verify_spark_launcher.py`（+13 / -5）。`src/front/app.at` 与 `tests/ace_acceptance.py` 未改，轮次 1 反控与 `ace_acceptance_final.log`（7/7 OK，`76.212s`）持续有效。
- **问题闭环**：
  - **F-01 已解决**：`SD-01` 已落盘并如实记录目录校验、身份保持、意图去重、AV 反馈缺口、XDG 存储缺口、A2R 阻断与 x64 B05 移交。
  - **F-02 已解决**：`host_channel_wired` 改为 `False` 并附 `host_channel_note`；已刷新 `logs/verify-av-independent.json`（`owner_pid=651996`、`windows=["0x6000004"]`、`4982.0ms`、`host_channel_wired=false`）与 `logs/verify-av-rq.json`（`owner_pid=652320`、`windows=["0x6200004"]`、`adopted=true`、`listener_gone=true`、`7298.1ms`、`host_channel_wired=false`）。
  - **F-03 已解决**：`tests/verify_spark_launcher.py` 增加分阶段 JSON 回执写入，并落盘 `logs/verify-v03.json`（`bad_desktop`/`bad_manifest`/`bad_elf` 均 `rc=1` 且带精确错误原因，`restored` `rc=0`）。
  - **F-04 已解决**：`SD-01` 已完整补列 `src/main.rs:526` `HostSnapshot` 7 处生成错误（并按复审提示在归档时将 `line.split(&"\t")` 修正为日志原文 `line.split("\t".to_string())`）。
- **结论**：**`pass`**（0 项阻断发现）。
