# {{DATE}} · {{TITLE}} 评测报告

- **最终评级**：{{GRADE_BADGE}}（{{GRADE_VERDICT}}）
- **分类 / Slug**：`{{CATEGORY}}` / `{{SLUG}}`
- **Orca 分支**：`{{BRANCH}}`
- **执行节点**：`{{NODE}}`
- **原始来源**：{{SOURCE_PLATFORM}} · {{SOURCE_URL}}
- **生材料目录**：`01_raw/`（大媒体云盘指针：{{CLOUD_POINTER}}）

---

## 1. 一句话结论与决策建议

> {{EXECUTIVE_SUMMARY}}

- **为什么给 {{GRADE}} 级**：{{GRADE_REASON}}
- **推荐下一步**：{{NEXT_ACTION}}

---

## 2. 来源解析与原始诉求

- **原帖核心卖点**：{{ORIGINAL_CLAIMS}}
- **真伪核查结果**：{{FACT_CHECK}}
- **已归档生材料清单**：
  - {{RAW_FILES_LIST}}

---

## 3. 同类 1+2 拔尖竞品横评

| 维度 | 目标项目：{{TARGET_NAME}} | 竞品 1：{{COMP1_NAME}} | 竞品 2：{{COMP2_NAME}} |
| :--- | :--- | :--- | :--- |
| **仓库 / 链接** | {{TARGET_URL}} | {{COMP1_URL}} | {{COMP2_URL}} |
| **活跃度 / Stars** | {{TARGET_STATS}} | {{COMP1_STATS}} | {{COMP2_STATS}} |
| **社区真实口碑** | {{TARGET_REVIEWS}} | {{COMP1_REVIEWS}} | {{COMP2_REVIEWS}} |
| **最佳用法** | {{TARGET_BEST_USE}} | {{COMP1_BEST_USE}} | {{COMP2_BEST_USE}} |
| **上手 / 维护成本** | {{TARGET_COST}} | {{COMP1_COST}} | {{COMP2_COST}} |
| **实测结论** | {{TARGET_VERDICT}} | {{COMP1_VERDICT}} | {{COMP2_VERDICT}} |

**横评胜出者**：{{WINNER}}

---

## 4. 本地 / 远端现有项目实时匹配

- **扫描状态**：local={{LOCAL_SCAN_STATE}} ｜ remote={{REMOTE_SCAN_STATE}}
- **高度匹配现有项目**：
  - {{MATCHED_PROJECTS}}
- **是否值得新开独立工具 / Skill**：{{NEW_TOOL_OPPORTUNITY}}

---

## 5. 可闭环 MVP 实测记录

- **测试模式**：{{MVP_MODE}}（沙箱 + 真实数据只读抽样 / 目标仓库独立实验分支）
- **复现命令与目录**：`03_mvp/`
- **输入样本**：{{MVP_INPUT}}
- **可观测运行证据**：
  ```text
  {{MVP_EVIDENCE}}
  ```
- **实测亮点与坑点**：{{MVP_FINDINGS}}

---

## 6. 🔧 本次可消除阻塞 / 后续优化提醒

> 以下问题若顺手处理一次，后续同类评测将全自动无卡点：

- {{BLOCKERS_REMINDER}}

---

## 7. 善后状态与一键操作

- **当前目录瘦身状态**：{{CLEANUP_STATE}}
- **如需彻底删除本测试 Worktree**：
  ```powershell
  orca worktree rm --worktree branch:{{BRANCH}} --delete-branch --json
  ```
