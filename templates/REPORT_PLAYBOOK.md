# {{DATE}} · {{TITLE}} 方法论蒸馏评测报告

- **最终评级**：{{GRADE_BADGE}}（{{GRADE_VERDICT}}）
- **评测模式**：`{{MODE}}`（`playbook` / `hybrid`）
- **分类 / Slug**：`{{CATEGORY}}` / `{{SLUG}}`
- **Orca 分支**：`{{BRANCH}}`
- **执行节点**：`{{NODE}}`
- **原始来源**：{{SOURCE_PLATFORM}} · {{SOURCE_URL}}
- **作者利益冲突**：`{{COI_LEVEL}}`（{{COI_SUMMARY}}）
- **生材料目录**：`01_raw/`（大媒体云盘指针：{{CLOUD_POINTER}}）
- **蒸馏手册**：[`PLAYBOOK.md`](./PLAYBOOK.md)（后续项目 Agent 可直接按需读取）

---

## 1. 一句话结论与 A/B/C/D 评级依据

> {{EXECUTIVE_SUMMARY}}

- **为什么给 {{GRADE}} 级**：{{GRADE_REASON}}
- **相对 `00_prior.md` 的真实增量**：`推翻` {{DELTA_OVERTURN}} 条 ｜ `加深` {{DELTA_DEEPEN}} 条 ｜ `新增` {{DELTA_ADD}} 条
- **推荐下一步**：{{NEXT_ACTION}}

---

## 2. 原文与最高质量双稿转录归档清单

- **采集/转录引擎**：{{ASR_ENGINE}}（热词：`{{ASR_HOTWORDS}}`）
- **总时长 / 篇幅**：{{DURATION_OR_LENGTH}}
- **双稿与视觉产物**：
  - `01_raw/transcript_raw.txt`（只读原稿，SHA-256：`{{RAW_SHA256}}`）
  - `01_raw/transcript_polished.md`（精校全稿，保留 100% 原意与时间戳，SHA-256：`{{POLISHED_SHA256}}`）
  - `01_raw/visual_notes.md`（已查看关键帧/轮播图数量：{{VISUAL_COUNT}}）
  - {{EXTRA_RAW_FILES}}

---

## 3. 论断五级信源证伪摘要

- **确定性门禁**：`python scripts/claims_gate.py --file 02_research/claims.jsonl` → **`{{CLAIMS_GATE_RESULT}}`**
- **论断统计**：总计 {{CLAIMS_TOTAL}} 条（`confirmed` {{N_CONFIRMED}} ｜ `plausible` {{N_PLAUSIBLE}} ｜ `misleading` {{N_MISLEADING}} ｜ `false` {{N_FALSE}} ｜ `unverifiable` {{N_UNVERIFIABLE}}）
- **利益冲突与漏斗判定**：`{{COI_LEVEL}}` — {{COI_DETAIL}}

### 核心承重论断核查表（`load_bearing`）

| # | 原文论断与位置 | 结论 | 最高信源等级 | 核查证据 / 钢人论证 / 算式口径 |
| :--- | :--- | :--- | :--- | :--- |
| {{C1_N}} | {{C1_CLAIM}} | {{C1_VERDICT}} | Tier {{C1_TIER}} | {{C1_EVIDENCE}} |
| {{C2_N}} | {{C2_CLAIM}} | {{C2_VERDICT}} | Tier {{C2_TIER}} | {{C2_EVIDENCE}} |

---

## 4. 文中提及工具 1+2 竞品横评（仅 `hybrid` 轨填写）

> 纯 `playbook` 轨可标注：「无新增工具依赖，跳过本节。」

| 维度 | 目标工具：{{TARGET_NAME}} | 竞品 1：{{COMP1_NAME}} | 竞品 2：{{COMP2_NAME}} |
| :--- | :--- | :--- | :--- |
| **仓库 / 链接** | {{TARGET_URL}} | {{COMP1_URL}} | {{COMP2_URL}} |
| **活跃度 / Stars** | {{TARGET_STATS}} | {{COMP1_STATS}} | {{COMP2_STATS}} |
| **社区真实口碑** | {{TARGET_REVIEWS}} | {{COMP1_REVIEWS}} | {{COMP2_REVIEWS}} |
| **实测结论** | {{TARGET_VERDICT}} | {{COMP1_VERDICT}} | {{COMP2_VERDICT}} |

**横评胜出者**：{{WINNER}}

---

## 5. 本地 / 远端现有项目只读差距诊断 & 缺失技术检测模块识别

- **扫描状态**：local={{LOCAL_SCAN_STATE}} ｜ remote={{REMOTE_SCAN_STATE}}
- **已读项目清单（只读核查真实代码/配置）**：{{MATCHED_PROJECTS_LIST}}
- **对照 `02_research/00_prior.md` 的四路差距矩阵**：

| 存活技法 / 规则（Claim ID） | 归类（已覆盖 / 有缺口·过时 / 缺失检测·能力模块 / 不适用） | 命中项目与证据路径 | 具体差距 / 建议动作 |
| :--- | :--- | :--- | :--- |
| {{TECH_1}} | {{STATUS_1}} | {{PROJ_PATH_1}} | {{GAP_ACTION_1}} |
| {{TECH_2}} | {{STATUS_2}} | {{PROJ_PATH_2}} | {{GAP_ACTION_2}} |

- **Review Focus（作者未提的隐含失效模式）**：{{REVIEW_FOCUS_LIST}}
- **External Unknowns（需线上数据回答的悬案）**：{{EXTERNAL_UNKNOWNS_LIST}}

---

## 6. 细节验收微 MVP 实测证据（`03_verify_mvp/`）

> Iron Law：每项结论附当轮真实命令与输出，严禁“应该有效 / 听起来合理”。

### 验证项 1：{{MVP_1_TITLE}}
- **Hypothesis (Claim ID)**：{{MVP_1_HYPOTHESIS}}
- **Exact Command / Script**：`{{MVP_1_COMMAND}}`
- **Real Observable Output**：
  ```text
  {{MVP_1_OUTPUT}}
  ```
- **Pass / Gap Verdict**：{{MVP_1_VERDICT}}
- **Rollback / Risk**：{{MVP_1_RISK}}

---

## 7. 🔧 本次可消除阻塞 / 后续优化提醒

> 以下问题若顺手处理一次，后续同类蒸馏与实测将全自动无卡点：

- {{BLOCKERS_REMINDER}}

---

## 8. 善后状态与一键操作

- **当前目录瘦身状态**：{{CLEANUP_STATE}}
- **Fold-in 归属**：{{FOLD_IN_TARGET}}（新建 / 折叠进已有 Playbook）
- **如需彻底删除本测试 Worktree**：
  ```powershell
  orca worktree rm --worktree branch:{{BRANCH}} --delete-branch --json
  ```
