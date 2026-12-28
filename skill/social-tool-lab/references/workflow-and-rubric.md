# 评测打分细则、1+2 竞品筛选与多机协作规范

## 1. A / B / C / D 严格定级标准

终审定级必须基于 **MVP 真实运行证据** 与 **本地/远端现有资产对比**，严禁只看营销文或 README 吹嘘就给 A 级。

| 评级 | Orca 侧栏与对话标识 | 判定门槛（避免“安全中庸 B 级偏向”） | 自动产出与善后 |
| :--- | :--- | :--- | :--- |
| **🟢 A 级（核心立用）** | 显示名 `🟢[A·工具]`<br>对话 `🟢[A级·工具]`<br>看板 `in-review --unread` | **不要求原帖零瑕疵或整包照搬！**满足以下即果断判 A：<br>1. 胜出工具（或精准拆出的核心模块/脚本）真实可用、MVP 闭环通过且无致命风险；<br>2. 在 1+2 横评中胜出（若是“合集帖”如一次推 5 个工具，以其中最强胜出项为核心定级，不被凑数项拖低）；<br>3. 明确命中至少 1 个活跃项目痛点或填补空白，**今天 ≤ 半天即可上线提效**。 | 保留完整 Worktree + 自动生成 `ADOPTION_PLAN.md`（可直接执行接入步骤） |
| **🟡 B 级（改造）** | 显示名 `🟡[B·工具]`<br>对话 `🟡[B级·工具]`<br>看板 `in-review --unread` | 1. 核心机制、效果或架构有明显亮眼之处；<br>2. 存在**需实质性二次开发/改造**的短板（如缺 Windows/中文适配、协议受限需替换底层、功能偏半成品，无法半天内直接上线）；<br>3. 改造后可服务现有项目或内化为 Skill。 | 保留完整 Worktree + 自动生成 `REFACTOR_NOTES.md`（P0/P1/P2 改造清单） |
| **⚪ C 级（暂缓）** | 显示名 `⚪[C]`<br>对话 `⚪[C级]`<br>看板 `completed --read` | 1. 工具本身基本真实可用，但当前业务暂无刚需；<br>2. 或能力已被我们现有栈（如 `ego-browser`、`social-video-hub`、`agent-reach`、`orca-cli`）完全覆盖且无明显代差优势。 | 自动清空 `02_candidates/` 与大体积 `.venv/node_modules`，保留轻量 `REPORT.md` + `01_raw/`，标注 `[可删]` 并附一键删分支命令 |
| **🔴 D 级（避坑）** | 显示名 `🔴[D]`<br>对话 `🔴[D级]`<br>看板 `completed --read` | 满足任一条即判 D：<br>1. 营销号标题党/伪需求/仓库已死多年不可运行；<br>2. MVP 实测根本跑不通或效果与宣传严重不符；<br>3. 存在明显安全风险（可疑闭源二进制、窃取凭据、强制高危权限、恶意后门）。 | **立即销毁**全部第三方源码（`02_candidates/`）与 `03_mvp/`，仅保留一页 `REPORT.md` 避坑简报写入 `INDEX.md`，标注 `[待删]` 并附一键删分支命令 |

---

## 2. 同类 1+2 拔尖竞品筛选标准

- **不迷信原帖推荐**：很多社媒帖子推的是冷门套壳或过时项目；拿到目标项目后，先用 GitHub Search (`gh search repos`) + Web Search 查同赛道近 6~12 个月最活跃、社区真实口碑最好的替代品。
- **数量锁定 1+2（总计 2~3 个）**：
  - 候选 0：原截图/原帖提到的目标项目（若原帖只是概念/无仓库，则取同概念最强 2~3 个真实开源项目）。
  - 候选 1：同赛道综合排名最拔尖的标杆（高 Stars + 近期活跃提交 + 社区公认最佳实践）。
  - 候选 2：更轻量化 / 更适合 Windows + 本地 Agent 生态的差异化强手（或原生 CLI / Skill 方案）。
- **下载规范**：
  - Git 克隆统一用浅克隆 `git clone --depth 1 <url> 02_candidates/<name>` 节省时间与空间。
  - 二进制/压缩包 `≥ 2 MB` 建议使用多线程下载工具 `aria2c`（详见 `SETUP_FOR_AGENTS.md`）。
  - 任何可疑脚本（如未经审计的 `curl | sh` / 混淆 `.exe` / 要求明文填主账号密码）严禁直接运行，直接静态审计后判 D 或停下询问。

---

## 3. MVP 实测的“分情况双轨制”

1. **轨道 1（默认 85% 场景）：测试仓沙箱 + 真实数据只读抽样**
   - 在 `labs/YYYY-MM-DD_<cat>_<slug>/03_mvp/` 中创建隔离环境（`uv venv` 或 `python -m venv .venv` / 局部 `npm`）。
   - 从匹配项目里**只读**复制 1~3 条脱敏真实样本（例如几行商品数据、一篇真实博客草稿、一条真实日志或一张真实图片），跑完输入 → 处理 → 输出全闭环。
2. **轨道 2（高匹配项目真刀真枪验证）**：
   - 触发条件：工具明显服务于某个 **Git 管理的现有项目**（如你的 SEO/内容引擎、数据看板或自动化工具仓），且脱离开真实项目依赖/构建链就无法判断是否真的好用。
   - 操作规程：
     1. 必须先用 `orca worktree create --repo path:<目标项目路径> --name "exp/lab-YYYY-MM-DD-<slug>" --no-parent --json` 在目标项目开隔离分支。
     2. 仅在该隔离分支内做最小集成与实测，记录命令与结果到测试仓 `REPORT.md`。
     3. **绝对禁止**向目标项目的 `main` 提交或推送任何代码；测试结束后在 `REPORT.md` 附上目标实验分支路径与 `orca worktree rm` 清理命令，评 A 级后等用户拍板是否合并。

---

## 4. 单机自治与多机同步机制

- **开始前拉取**：先运行 `scripts/git_autosync.ps1 -Action pull` 同步对端机器的最新 `INDEX.md`、`BLOCKERS_TO_FIX.md`、`PROJECTS_INVENTORY.md` 和升级过的脚本。
- **对端离线优雅降级**：运行 `scripts/scan_projects.py` 时，若对端机器离线或未配置（`SOCIAL_TOOL_LAB_PEER_ORCA_ENV`），自动沿用 `PROJECTS_INVENTORY.json` 中缓存的对端项目清单并标注 `offline_cached`，**绝不中断评测**。
- **跨机同步到 `main` 的安全写法**：
  - 测试工作在子 Worktree 分支 `lab/YYYY-MM-DD-<cat>-<slug>` 完成；
  - `orca_rate.py` 始终将台账行写入主仓库 `<LAB_ROOT>\INDEX.md` 与 `BLOCKERS_TO_FIX.md`；
  - 同步轻量 `REPORT.md`（以及 A/B 级的 `ADOPTION_PLAN.md`/`REFACTOR_NOTES.md` 与 `01_raw/` 文本/小图）到主仓对应 `labs/YYYY-MM-DD_<cat>_<slug>/` 后，在主仓执行 `scripts/git_autosync.ps1 -Action push`，即可保证 GitHub `main` 与另一台电脑永远最新，而脏依赖与竞品源码永远隔离在 Worktree 本地且被 `.gitignore` 拦截。
