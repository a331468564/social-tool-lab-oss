# Batch 批量拆单、并行编排与 `/orca-cli` + `/task-router` 协作协议

当用户在单次消息里**批量发送多条链接、多张截图或视频**时，按本协议执行「智能聚类拆单 → 批量自动开分支 → 控流并行 → 主控统一终审与零冲突落盘」。

---

## 1. 智能聚类拆单与三态判模（Triage & Clustering）

1. **先读全量素材，绝不盲目 1 图开 1 分支**：
   - 用 `read_file` 快速浏览全部附图，并扫描消息里的全部链接/分享口令。
   - **合并原则**：多张截图 + 1 条链接明显指向**同一个项目/工具/帖子** → 合并为 **1 个评测项**（所有图和链接统一放进该项的 `inputs[]`）。
   - **拆单与三态判模**：指向**不同主题**的截图或链接 → 拆成 **N 个独立项**，分别为每项判定：
     - `mode`：`tool`（工具/Skill/仓库）、`playbook`（技术方法论/SEO/最佳实践/教程）、或 `hybrid`（既讲方法论又推荐具体工具，同分支双轨闭环）；
     - `<cat>`（固定 8 大短码）与简短 `<slug>`。
   - **重复去重**：与 `INDEX.md` 中近期已评测项目高度重复的链接，提示已有评级（对 `playbook` 模式支持按 `playbook-engine.md` 的 **Fold-in** 规则把新干货折叠并入已有 Playbook）。
2. **体量闸门**：
   - **N = 1**：直接走标准单项目 7 步 SOP。
   - **2 ≤ N ≤ 8**：直接自动进入 Batch 批量模式按难度动态并行开跑（无需额外打断用户）。
   - **N > 8**：先输出精简的拆单表（编号 / 模式 / 分类 / 标题 / 素材数）并按每波 **5~8 路** 分波推进，或把明显凑数重复项先标出。

---

## 2. 动态并行拓扑（上限 5~8 路）与模型分层

批量执行前，按任务难度动态决定并发上限（最高 8 路）：

| 批量规模与任务难度 | 推荐执行拓扑 | 模型分层（推荐策略） | 动态并发上限 |
| :--- | :--- | :--- | :---: |
| **1 项** | 单会话（重调研时 1 路 Subagent） | 主控/终审：强推理模型｜调研：高性价比执行模型 | 1 |
| **轻/中度项**（截图调研、纯 GitHub 工具、图文/已完成转录的方法论、轻量 Python 检测脚本） | 主控 + Subagent 并行扇出（每路独占 1 个 Worktree 目录） | 主控/拆单/终审：**强推理模型**<br>各单执行 Worker：**高性价比执行模型**（硬核代码改造可升级推理档） | **5 ~ 8 路** |
| **重度项**（多仓编译构建、大型 Docker/前端依赖安装、复杂多模块实测，或跨多台机器分担） | 分波 Subagent 或 Orchestration（`--worktree <selector>`，可选 `--environment <peer>`） | 统筹与终审：**强推理模型**；执行 Worker：**高性价比执行模型** | **3 ~ 5 路** |

> **关键防膨胀原则**：主控窗本身必须保持清爽——不把每个竞品的大量构建/克隆日志直接灌进主窗，由各 Worker 在各自 Worktree 独立消化并只回传结构化评测证据包。

---

## 3. 批量自动开分支（`scripts/batch_init.py`）

1. 主控先在仓库根目录 `<LAB_ROOT>` 执行 **1 次**主干同步与项目扫描（全批共享，不重复扫描）：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\git_autosync.ps1 -Action pull
   python scripts\scan_projects.py
   ```
2. 将拆单结果写为临时 JSON 文件（Windows PowerShell 5.1 必须用 `--spec-file`，避免命令行引号转义丢字段），例如 `.batch_spec.tmp.json`：
   ```json
   {
     "items": [
       {
         "date": "2026-12-27",
         "mode": "tool",
         "category": "agent",
         "slug": "mcp-router",
         "title": "MCP 统一路由器",
         "inputs": ["https://github.com/...", "C:\\path\\to\\shot1.png"]
       },
       {
         "date": "2026-12-27",
         "mode": "playbook",
         "category": "growth",
         "slug": "geo-schema-best-practice",
         "title": "2026 SEO/GEO 结构化数据打法",
         "inputs": ["https://www.youtube.com/watch?v=..."]
       },
       {
         "date": "2026-12-27",
         "mode": "hybrid",
         "category": "media",
         "slug": "douyin-clipper-workflow",
         "title": "抖音切片方法论与开源工具",
         "inputs": ["https://v.douyin.com/..."]
       }
     ]
   }
   ```
3. 运行 `batch_init.py` 一次性拉起全部隔离 Orca Worktree 分支并生成各单 `00_ITEM_BRIEF.json`：
   ```powershell
   $env:PYTHONUTF8 = "1"
   python scripts\batch_init.py --spec-file .batch_spec.tmp.json --manifest-out .batch_manifest.tmp.json
   ```
   *(跑完后记得删掉两个 `.batch_*.tmp.json` 临时文件，绝不提交进 Git。)*

---

## 4. 三大并发防冲突与流水线加速铁律（必守）

### 铁律 A：单道共享队列 + 无依赖项同步并跑（拒绝白等！）
- `batch_init.py` 会把整批自动拆出 3 组清单：
  1. **`parallel_ready_slugs`（纯截图 / 纯 GitHub / 无需 Ego 也无需 GPU 转录）**：**立刻第一时间满速扇出 5~8 路并行启动**，绝不干等视频转录！
  2. **`serialize_ego_browser_slugs`（小红书 / 抖音等需 `ego-browser`）**：在独立 1 条串行通道里依次落盘原始图文/视频，防止浏览器 Profile 锁冲突；**每完 1 个即刻放行给空闲 Worker 并行评测**！
  3. **`hq_asr_slugs`（需本地 GPU 跑 `Qwen3-ASR-1.7B` / `FireRedASR2-AED`）**：严格保持 **GPU 单道串行**（严禁 2 路同时加载大模型触发 OOM）；**每转完 1 个视频立即触发对应 Worker 入场评测**，实现「GPU 转下一个 + Worker 评上一个」的流水线并发！

### 铁律 B：Worker 绝不写主干，主控串行终审 + 自动开报告标签页 + 一次性 `git push`
- **各并行 Worker 的严格权限边界**：
  - ✅ 只允许读写自己专属 `worktree_path/<labs|playbooks>/<dir>/`（`01_raw/`、`02_candidates/`、`02_research/`、`03_mvp/`、`03_verify_mvp/`、草拟 `REPORT_DRAFT.md` / `PLAYBOOK_DRAFT.md`）。
  - ❌ **绝对禁止**修改主仓 `INDEX.md`、`BLOCKERS_TO_FIX.md`、`PROJECTS_INVENTORY.*`，也**绝对禁止**调用 `orca_rate.py` 或 `git_autosync.ps1 -Action push`！
- **主控统一收口顺序**：
  1. 回收全部 Worker 的草稿、`claims.jsonl`（必过 `claims_gate.py --strict` 门禁！）与 MVP 真实运行输出，逐项做独立终审，敲定最终 **A / B / C / D 评级**、定稿 `REPORT.md`（及 `PLAYBOOK.md` / `ADOPTION_PLAN.md` / `REFACTOR_NOTES.md`，**务必清净标题行里的 `Draft`/`DRAFT` 字样**）。
  2. 逐项串行执行：
     - `python scripts\lab_cleanup.py --lab-dir "<worktree_lab_dir>" --mode <tool|playbook|hybrid> --grade <A|B|C|D> --branch "<actual_branch>"`
     - `python scripts\orca_rate.py --mode <tool|playbook|hybrid> ... --worktree "<worktree_selector>" --commit-worktree`（自动完成：四重侧栏挂签 + 本地分支干净 commit + **`orca file open` 自动打开报告与手册标签页** + 校验无 `Draft` 残留与长稿留存率 `>= 85%` + 顺序写回主仓 `INDEX.md` 与 `BLOCKERS_TO_FIX.md`！）
     - 将每项轻量归档产物（`REPORT.md`、`PLAYBOOK.md`、计划文档、`01_raw/` 原文/精校稿/小图、`02_research/claims.jsonl`）拷贝进主仓对应 `labs/` 或 `playbooks/` 目录（绝不拷贝 `02_candidates/`、`.exe` 与大音视频）。
  3. 删除临时 `.batch_*.tmp.json`，执行 **1 次** `git_autosync.ps1 -Action push -Message "lab(YYYY-MM-DD): batch <N> items (<grades summary>)"`，零冲突同步 GitHub！

---

## 5. 批量结果总览卡格式

全部完成后，向用户输出一屏总览表 + 阻塞提醒 + C/D 级一键清理区：

```markdown
### 本批评测总览（共 N 项 · 已同步 GitHub）

| # | 评级 | 分类 | 项目 | 胜出方案 (1+2) | 匹配项目 | Orca 分支 | 报告 |
| :-: | :-: | :-: | :--- | :--- | :--- | :--- | :--- |
| 1 | 🟢 **A级** | `agent` | ... | ... | `your-app` | `<user>/lab/...` | [REPORT](file:///...) |
| 2 | 🟡 **B级** | `media` | ... | ... | `your-media-repo` | `<user>/lab/...` | [REPORT](file:///...) |
| 3 | 🔴 **D级** | `growth` | ... | 无（营销噱头） | 无 | `<user>/lab/...` | [REPORT](file:///...) |

**🔧 本批可消除阻塞提醒**：...
**🧹 C / D 级一键删分支**：
`orca worktree rm --worktree branch:<actual_branch> --delete-branch --json`
```
