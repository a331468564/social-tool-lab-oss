# {{TITLE}} · 实证蒸馏手册（Playbook）

> **渐进式披露说明**：本文件为独立可复用行动手册。后续项目 Agent 只需按需读取本文件（及下方 `03_verify_mvp/` 验证脚本），**无需重读 `01_raw/` 原始长转录稿**。

- **评级 / 模式**：{{GRADE_BADGE}} ｜ `{{MODE}}`（`playbook` / `hybrid`）
- **领域 / 分类**：`{{DOMAIN}}` / `{{CATEGORY}}`
- **核验日期**：{{VERIFIED_DATE}}
- **来源与指纹**：{{SOURCE_PLATFORM}} · {{SOURCE_URL}}（raw SHA-256: `{{SOURCE_SHA256}}`）
- **适用项目**：{{APPLICABLE_PROJECTS}}
- **作者利益冲突**：`{{COI_LEVEL}}`（{{COI_NOTE}}）
- **门禁状态**：`claims_gate.py` {{CLAIMS_GATE_STATUS}} ｜ `03_verify_mvp/` {{MVP_STATUS}}

---

## 1. 一页速查决策表（Quick Decision Cheatsheet）

| 场景 / 症状 | 推荐动作 / 规则 | 关键阈值 / 参数 | 证据等级（Claim ID） |
| :--- | :--- | :--- | :--- |
| {{SCENARIO_1}} | {{ACTION_1}} | {{PARAMS_1}} | `C{{ID_1}}` · Tier {{TIER_1}} |
| {{SCENARIO_2}} | {{ACTION_2}} | {{PARAMS_2}} | `C{{ID_2}}` · Tier {{TIER_2}} |
| {{SCENARIO_3}} | {{ACTION_3}} | {{PARAMS_3}} | `C{{ID_3}}` · Tier {{TIER_3}} |

---

## 2. 命名框架与精确参数（Named Frameworks & Exact Parameters）

> 保留原始命名、精确阈值与计算口径；已证伪或需限条件的条目标注边界。

- **{{FRAMEWORK_1_NAME}}**：{{FRAMEWORK_1_DEF}}
  - 精确参数 / 公式：{{FRAMEWORK_1_PARAMS}}
  - 适用边界：{{FRAMEWORK_1_BOUNDARY}}（`C{{ID}}` · {{VERDICT}}）
- **{{FRAMEWORK_2_NAME}}**：{{FRAMEWORK_2_DEF}}
  - 精确参数 / 公式：{{FRAMEWORK_2_PARAMS}}
  - 适用边界：{{FRAMEWORK_2_BOUNDARY}}（`C{{ID}}` · {{VERDICT}}）

---

## 3. 经核验的分步打法（Verified Step-by-Step Playbook）

1. **{{STEP_1_TITLE}}**（关联：`C{{STEP_1_CLAIM}}` · Tier {{STEP_1_TIER}} · {{STEP_1_VERDICT}}）
   - 输入 / 前置：{{STEP_1_INPUT}}
   - 动作：{{STEP_1_ACTION}}
   - 验收信号：{{STEP_1_CHECK}}
2. **{{STEP_2_TITLE}}**（关联：`C{{STEP_2_CLAIM}}` · Tier {{STEP_2_TIER}} · {{STEP_2_VERDICT}}）
   - 输入 / 前置：{{STEP_2_INPUT}}
   - 动作：{{STEP_2_ACTION}}
   - 验收信号：{{STEP_2_CHECK}}
3. **{{STEP_3_TITLE}}**（关联：`C{{STEP_3_CLAIM}}` · Tier {{STEP_3_TIER}} · {{STEP_3_VERDICT}}）
   - 输入 / 前置：{{STEP_3_INPUT}}
   - 动作：{{STEP_3_ACTION}}
   - 验收信号：{{STEP_3_CHECK}}

*(如为 `hybrid` 轨，注明已胜出并推荐搭配的工具/仓库：{{HYBRID_TOOL_PICK}})*

---

## 4. 反模式与隐含失效模式（Anti-Patterns & Review Focus）

### 4.1 明确反模式（不要做）

- **{{ANTIPATTERN_1}}**：{{ANTIPATTERN_1_WHY}}
- **{{ANTIPATTERN_2}}**：{{ANTIPATTERN_2_WHY}}

### 4.2 Review Focus（作者未提但落地易翻车的 5 类边界）

1. **{{RISK_1_TITLE}}**：{{RISK_1_DETAIL}}
2. **{{RISK_2_TITLE}}**：{{RISK_2_DETAIL}}
3. **{{RISK_3_TITLE}}**：{{RISK_3_DETAIL}}
4. **{{RISK_4_TITLE}}**：{{RISK_4_DETAIL}}
5. **{{RISK_5_TITLE}}**：{{RISK_5_DETAIL}}

### 4.3 External Unknowns（需线上真实数据验证的悬案）

- {{EXTERNAL_UNKNOWNS}}

---

## 5. 可复用验证 / 审计模块（`03_verify_mvp/`）

- **入口脚本 / 模块**：`{{VERIFY_ENTRY_PATH}}`
- **检测目标**：{{VERIFY_TARGET}}
- **一键只读运行命令**：
  ```powershell
  {{VERIFY_COMMAND}}
  ```
- **判定基准**：{{VERIFY_PASS_CRITERIA}}
- **已实测样本与摘要**：{{VERIFY_LAST_RESULT}}

---

## 6. Fold-in Changelog（折叠更新记录）

| 日期 | 版本 | 变更类型（推翻/加深/新增） | 新来源 & SHA-256 前 8 位 | 变更摘要 |
| :--- | :--- | :--- | :--- | :--- |
| {{VERIFIED_DATE}} | `v1.0` | `新增` | {{SOURCE_PLATFORM}} · `{{SOURCE_SHA256_SHORT}}` | 初始蒸馏并通过 `claims_gate.py` 与微 MVP 验证 |
