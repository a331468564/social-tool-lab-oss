# 2026-12-27 · 巧用等待状态（Spinner / Skeleton / Progress / Optimistic）动效与交互规范 · 方法论蒸馏评测报告

- **最终评级**：🟡 **B 级（改造）**（`in-review` 推荐建议，已由主控 lead reviewer model 独立终审并完成四重挂签）
- **评测模式**：`playbook`
- **分类 / Slug**：`ui` / `2026-12-27_ui_vibe-loading-states`
- **Orca 分支**：`<your-handle>/play/2026-12-27-ui-vibe-loading-states`
- **执行节点**：`pc2`（只读审计 `<WORKSPACE>/desktop-plugin-app`、`<WORKSPACE>/static-b2b-site`、`<WORKSPACE>/analytics-workbench`）
- **原始来源**：抖音两张截图（`[img-1]` `@kubai087 Lumno` 演示帧 + 评论区；`[img-2]` 《999个小技巧，让你Vibe的产品更有质感》第 017 期正文）
- **作者利益冲突**：`LOW`（无卖课、无联盟返佣、无赞助声明；关联产品站为 `https://vibedesign.tips/`，属设计知识/个人品牌引流）
- **生材料目录**：`01_raw/`（两张原图仅 155.9 KB / 362.0 KB，无大媒体 云盘指针）
- **蒸馏手册**：[`PLAYBOOK.md`](./PLAYBOOK.md) ｜ **改造清单**：[`REFACTOR_NOTES.md`](./REFACTOR_NOTES.md)

---

## 1. 一句话结论与 A/B/C/D 评级依据

> 这套四模式框架（Spinner / Skeleton / Progress / Optimistic）与「延迟显示 + 最短停留」防闪烁机制有扎实的 Tier 1 规范支撑，且精准击中我们 `desktop-plugin-app` 与 `analytics-workbench` 的真实缺口；但原帖摘要**漏掉了无障碍保护（`prefers-reduced-motion` / `aria-busy` / `aria-live`）**、**把 1s 强制算 ETA 写成了通用规则**、且**未将审美默认值（`640ms` / `1.2s` / `40ms` / `6px`）与客观 UX 定律分开**（实站扫光实为 `1.8s`），因此判 **🟡 B 级（改造后使用）**。

- **为什么给 B 级而非 A 级**：
  1. `claims_gate.py --strict` 已通过（10 条论断 0 错 0 警），4/5 承重论断为 Tier 1 `confirmed`（`C1/C3/C4/C5`），但出现 2 条 `misleading`（`C6` 1s 强算 ETA、`C8` 漏写 A11y 护栏）与 1 处实站参数不一致（`1.2s` vs `1.8s`）。
  2. 命中两个真实 local-node 项目的明确缺口，微 MVP 脚本已产出可执行诊断；但需先按 `REFACTOR_NOTES.md` 补齐 A11y、阶段进度与并发防竞态，不可照抄原参数表上线。
- **相对 `00_prior.md` 的真实增量**：
  - `推翻` **1 条**：先验假设 `static-b2b-site` 也缺 loading/A11y，实测其为纯静态 B2B 站点且已内置 35 处 `prefers-reduced-motion`、8 处 `aria-live`/`role="status"`、2 处 `aria-busy`；同时原帖写的 `1.2s` 扫光被作者实站 `1.8s` 推翻。
  - `加深` **2 条**：确认 `300ms / 500ms` 属防闪烁经验默认区间而非唯一行业标准；发现 `analytics-workbench` 并非空白，而是已有 `aria-busy`（6）、`aria-live`（28）、`disabled` 锁（43）和重试按钮（3），真正短板在于防闪烁、骨架屏和结构化进度。
  - `新增` **2 条**：识别出 `desktop-plugin-app` 11 处 CSS 动画 **0 处 `prefers-reduced-motion`** 的硬缺口；产出了可复用只读审计脚本 `03_verify_mvp/audit_loading_states.py`。
- **推荐下一步**：由终审确认 B 级后，择期按 [`REFACTOR_NOTES.md`](./REFACTOR_NOTES.md) 对 `<WORKSPACE>/desktop-plugin-app`（2–3h）和 `<WORKSPACE>/analytics-workbench`（3–4h）实施增量改造。

---

## 2. 原文归档清单（无音轨说明）

- **来源形态**：2 张手机端抖音截图（**无音轨、无视频文件**，不适用 ASR 转录；已逐张用 `read_file` `MediaResolution=high` 完成 100% 逐字 OCR 核验与视觉细节记录）。
- **归档产物**：
  - `01_raw/original_post.md`（完整逐字转录，标注顶部截断与状态栏遮挡区域）
  - `01_raw/visual_notes.md`（视觉布局、演示徽标 `Kubai` / `1.69s skeleton`、评论区与信息缺口）
  - `[img-1]` `01_raw/item_01/images/screenshot_01.jpg`（155.9 KB，SHA-256：`0e76aeaf25bad61d78e48444f1aed182a9a7c668e3c157033da536996472cc8e`）
  - `[img-2]` `01_raw/item_02/images/screenshot_02.jpg`（362.0 KB，SHA-256：`880056a1064a7f47115d44a4843827952d2391db0caa66752703759a6bb5831d`）

### Stage 1 七桶正交拆解摘要
1. **Named Frameworks & Exact Rules**：四类场景（Spinner / Skeleton / Progress / Optimistic）；五组参数（加载门槛 `300ms/500ms`、按钮旋转 `640ms` 整圈、骨架屏 `300ms` 后显 / `1.2s` 扫光 / `40ms` 逐行替换、进度 `0.5s` 显 / `1s` ETA、乐观失败抖动 `6px` + 原地重试）；英文规格块 `static parts -> at once (title, filters)` / `skeleton -> after 300ms` / `shape -> the real rows, same sizes` / `swap -> in place, 40ms apart`。
2. **Step-by-Step Techniques**：结构已知时先渲染静态外框 → 300ms 后显示与真实行同尺寸骨架 → 数据到达原位 `40ms` 错峰替换；乐观更新先展示新态 → 后台保存 → 失败退回原处并说明原因 + 提供重试。
3. **Anti-Patterns**：300ms 内不要弹出独立加载状态；不要让未完结按钮停在半圈；不要用尺寸不匹配的骨架导致页面跳动；不要对低成功率或不可逆操作用乐观更新。
4. **Verbatim Key Quotes**：见 `02_research/claims.jsonl` 中逐条 `source_quote`（均标注 `[img-1]` / `[img-2]`）。
5. **Checkable Claims**：共提取 10 条独立命题（5 条 `load_bearing` / 5 条 `incidental`）。
6. **COI**：`LOW`（个人设计品牌/内容传播，无商业返佣或卖课漏斗）。
7. **Mentioned Tools / References**：画面水印 `@kubai087 Lumno`（对应 `vibedesign.tips`）；评论区观众提及 `shadcn/ui`、`reka-ui`、`vercel` 风格——**仅为视觉风格推测，非作者声明工具依赖**，故保持纯 `playbook` 轨（不跑工具竞品横评）。

---

## 3. 论断五级信源证伪摘要

- **确定性门禁**：`python scripts/claims_gate.py --file 02_research/claims.jsonl --strict` → **`ok: true`（0 errors / 0 warnings）**
- **论断统计**：总计 **10** 条（`confirmed` **5** ｜ `plausible` **3** ｜ `misleading` **2** ｜ `false` **0** ｜ `unverifiable` **0**）；信源分布：Tier 1 **8** 条、Tier 4 **2** 条；`load_bearing` `confirmed` 率 `4/5 (80%)`；URL 覆盖 `7/7 (100%)`。
- **利益冲突与漏斗判定**：`LOW` — 作者实站 `vibedesign.tips` 仅用于核验作者自身参数一致性与来源归属（均标 Tier 4），所有 UX 有效性核查均由 Tier 1 独立规范支撑。

### 全部核查论断汇总表（含 5 条 `load_bearing` 与关键 `incidental`）

| # | 权重 | 原文论断与位置 | 结论 | 最高信源 | 核查证据 / 钢人论证 / 关键发现 |
| :--- | :---: | :--- | :---: | :---: | :--- |
| `C1` | 承重 | 瞬时响应下延迟显示加载指示器可减少闪屏与噪音 `[img-1][img-2]` | `confirmed` | Tier 1 | NN/g（1993-01-01 `0.1s/1.0s`）、Material Design 3（`<200ms` 不显示指示器）、`smeijer/spin-delay`（`delay + minDuration`）一致背书 |
| `C2` | 承重 | 「300ms 不显示、出现至少 500ms」是经验默认区间而非唯一硬标准 `[img-2]` | `plausible` | Tier 1 | 落在 NN/g 与 M3 区间内，作起步默认稳健，但无 Tier 1 标准将 `300/500ms` 定为唯一法定值 |
| `C3` | 承重 | 结构已知时用同尺寸骨架屏原位替换可防 CLS `[img-1][img-2]` | `confirmed` | Tier 1 | NN/g《Skeleton Screens 101》（2023-06-04）+ Google web.dev CLS 优化文档均确认预留尺寸/min-height 防布局偏移 |
| `C4` | 承重 | 乐观更新适用高成功率可逆操作，失败须回滚、说明原因并提供重试 `[img-2]` | `confirmed` | Tier 1 | React `useOptimistic` 与 TanStack Query 文档（含 `cancelQueries` + 快照 + `onError` 回滚）完全支撑；但原帖未提并发竞态与幂等 |
| `C5` | 承重 | 上传/导入/诊断等耗时任务用 Progress 明确告知进度与结果 `[img-2]` | `confirmed` | Tier 1 | NN/g（2014-10-26）、IBM Carbon、M3 均确认长任务需持续状态反馈（可量化用 determinate，不可量化用 indeterminate） |
| `C6` | 附带 | 「0.5s 后显示进度，1s 后给出剩余时间（ETA）」`[img-2]` | **`misleading`** | Tier 1 | IBM Carbon 与 NN/g 反对在无稳定量化数据时强算倒计时；1s 时给 ETA 对 API/AI/多阶段任务极易跳变失真。*钢人*：仅大文件稳定分片传输可给保守区间 |
| `C7` | 附带 | `640ms` 转整圈、`1.2s` 扫光、`40ms` 错峰、`6px` 抖动均为审美默认值 `[img-1][img-2]` | `plausible` | Tier 4 | 无 Tier 1/2 实验证明精确数值更优；**实测 `https://vibedesign.tips/` CSS 源码扫光实为 `1.8s`**，与原帖 `1.2s` 不一致 |
| `C8` | 附带 | 原帖省略 `prefers-reduced-motion` / `aria-busy` / `aria-live` `[img-1][img-2]` | **`misleading`** | Tier 1 | W3C WCAG 2.3.3 与 MDN 要求交互位移/扫光/旋转支持 `prefers-reduced-motion: reduce`；**作者实站已有该保护，但抖音图文漏写** |
| `C9` | 附带 | Spinner 搭配 Toast 适合几秒内局部刷新/同步 `[img-2]` | `confirmed` | Tier 1 | M3 与 NN/g 均支持局域操作使用循环指示器 + 锁定尺寸防双击 |
| `C10` | 附带 | `@kubai087 Lumno` 与 `vibedesign.tips` 同源；评论区组件库仅为猜测 `[img-1]` | `plausible` | Tier 4 | `vibedesign.tips` 源码含 `--lumno-corner-shape` 与 `.skeleton`；`github.com/kubai087/lumno` 返回 404 |

---

## 4. 文中提及工具 1+2 竞品横评

> 纯 `playbook` 轨（评论区 `shadcn/ui`、`reka-ui` 为观众猜测，原帖未推荐或依赖特定工具），跳过本节。

---

## 5. local / remote 现有项目只读差距诊断 & 缺失模块识别

- **扫描状态**：`pc2` 本地直读（未修改任何项目文件）
- **已读项目清单（只读核查真实源码）**：
  - `<WORKSPACE>/desktop-plugin-app`（Obsidian 插件，86 文件）
  - `<WORKSPACE>/static-b2b-site`（Astro 静态 B2B 官网，91 文件，已剔除 `scripts/`）
  - `<WORKSPACE>/analytics-workbench`（分析下载工作台，6 核心前端文件）

### 对照 `02_research/00_prior.md` 的四路差距矩阵

| 存活技法 / 规则（Claim ID） | `<WORKSPACE>/desktop-plugin-app` | `<WORKSPACE>/static-b2b-site` | `<WORKSPACE>/analytics-workbench` |
| :--- | :--- | :--- | :--- |
| `delay + minDuration` 防闪烁（`C1/C2`） | **`缺失检测·能力模块`**（`week-plan-modal.ts:446, 477` 零延迟弹 loading toast） | `不适用`（0 浏览器运行时 async fetch/save） | **`缺失检测·能力模块`**（`dashboard.js:3417` 零延迟置 `aria-busy` 与长提示） |
| 同尺寸骨架屏防 CLS（`C3`） | **`有缺口·过时`**（无骨架；本地读写极快，非最高优先级） | `不适用`（静态 SSG 页面） | **`缺失检测·能力模块`**（`dashboard.js:1835`、`1330` 仅纯文本与小占位） |
| Spinner + 按钮锁 + Toast（`C9`） | `有缺口`（有 `button-loading` / `disabled` / `pushToast`，但缺防抖与统一旋转锁） | `已覆盖`（`imported-source.css:1485` `[aria-busy="true"]`，`disabled` 60 处） | `已覆盖`（`diagnosis.js:719` `.is-loading`、`dashboard.js:1147` `disabled` 43 处、`toast`） |
| 乐观更新 / 回滚 / 重试（`C4`） | **`有缺口·过时`**（仅 `try/catch` + `Notice`，无原地重试按钮） | `不适用`（无服务端写入） | `有缺口`（已有 `diagnosis.js:3884, 4374` 重试按钮；读多写少，暂不需乐观更新） |
| 长任务结构化 Progress（`C5/C6`） | `不适用`（无长耗时批量下载） | `不适用` | **`缺失检测·能力模块`**（`dashboard.js:3418` “通常需要几十秒”仅一句静态文案） |
| `prefers-reduced-motion` + ARIA（`C8`） | **`缺失检测·能力模块`**（**11 处 CSS 动画，0 处 `prefers-reduced-motion`、0 处 `aria-busy`、0 处 `aria-live`**） | **`已覆盖`**（35 处 `prefers-reduced-motion`、8 处 `aria-live`/`role="status"`、2 处 `aria-busy`） | `已覆盖`（6 处 `aria-busy`、28 处 `aria-live`/`role="status"`；0 处 CSS 动画故暂不触发 PRM 警报） |

- **Review Focus（5 类隐含失效模式）**：详见 [`PLAYBOOK.md` §4.2](./PLAYBOOK.md)（`prefers-reduced-motion` 缺失、读屏静默、动态行高二次 CLS、乐观更新并发竞态/非幂等、长列表 `40ms` 错峰累加过长）。
- **External Unknowns**：需在真实运行态观测 `desktop-plugin-app` 本地保存与 `analytics-workbench` API 下载的 P50/P90 耗时，再微调 `delay` 取 `200ms` 还是 `300ms`。

---

## 6. 细节验收微 MVP 实测证据（`03_verify_mvp/`）

### 验证项 1：跨 3 个真实 local-node 前端项目批量只读审计（`audit_loading_states.py`）
- **Hypothesis (`C1/C2/C3/C4/C5/C6/C8/C9`)**：若按核验后的加载状态与 A11y 规范扫描真实仓库，应能精确定位 `desktop-plugin-app` 与 `analytics-workbench` 的缺失模块，同时不误报静态站点 `static-b2b-site`。
- **Exact Command**：
  ```powershell
  python "examples/playbook_vibe-loading-states\03_verify_mvp\audit_loading_states.py" --json-out "examples/playbook_vibe-loading-states\03_verify_mvp\audit_result.json"
  ```
- **Real Observable Output**（已排除 `scripts/` 以消除首次运行中发现的 2 条构建脚本误报）：
  ```text
  === Loading States & Motion A11y Audit (Read-Only Micro-MVP) ===
  Project                  Kind                 Files Delay  Skel Spin/B  Dis Toast  Opt Retry Prog  Anim  PRM aBusy aLive
  ------------------------------------------------------------------------------------------------------------------------
  desktop-plugin-app           obsidian-plugin         86     0     0      8    4    42    0     0    0    11    0     0     0
  static-b2b-site                 static-b2b-site         91     0     0      2   60     1    0     0    0    52   35     2     8
  analytics-workbench    analytics-workbench      6     0     0      9   43     3    0     3    0     0    0     6    28

  [desktop-plugin-app] (obsidian-plugin, <WORKSPACE>/desktop-plugin-app)
    - C1/C2 GAP: async operations present but zero delay/minDuration anti-flicker guard
    - C3 GAP: zero skeleton/shimmer placeholders for known-layout data views
    - C8 GAP: CSS @keyframes/animation defined without any prefers-reduced-motion guard
    - C8 GAP: async operations present without aria-busy state on updating containers
    - C8 GAP: zero aria-live/role='status' announcements for async feedback
    - C4 NOTE: no formal optimistic rollback/retry helper (uses synchronous await + toast/Notice)

  [static-b2b-site] (static-b2b-site, <WORKSPACE>/static-b2b-site)
    * reduced_motion_guard: public/b1-hero-banner.css:101: @media (prefers-reduced-motion:no-preference){
    * aria_busy: src/styles/imported-source.css:1485: #a2-root .imported-page a[data-fb-route][aria-busy="true"] { opacity: .65; cursor: progress; }
    * aria_live_or_status: src/components/ContactBrief.astro:67: <p class="contact-scope-status" aria-live="polite">...

  [analytics-workbench] (analytics-workbench, <WORKSPACE>/analytics-workbench)
    - C1/C2 GAP: async operations present but zero delay/minDuration anti-flicker guard
    - C3 GAP: zero skeleton/shimmer placeholders for known-layout data views
    - C5/C6 GAP: long-running text-only download/import states with no structured progress indicator
  ```
- **Pass / Gap Verdict**：**PASS（诊断成立）** — 成功区分成熟静态站与存在真实缺口的交互插件/数据工作台，输出精确文件路径与行号（完整 JSON 见 `03_verify_mvp/audit_result.json`）。
- **Rollback / Risk**：纯只读文件扫描，零写入目标仓库，无回滚需求。

---

## 7. 🔧 本次可消除阻塞 / 后续优化提醒

- 原截图 `[img-1]` 仅截到 `Skeleton` 一个 tab，未截到 `Spinner`、`Progress`、`Optimistic` 三个 tab 的英文规格卡；`[img-2]` 顶部第一行被标题栏裁切半句。已在 `01_raw/original_post.md` 与 `visual_notes.md` 如实标记，不影响核心论断核查。
- 首次扫描 `static-b2b-site` 时正则命中 `scripts/review/prepare-review-bundle.mjs` 两条构建脚本异步函数，已立即将 `scripts` 加入 `SKIP_DIRS` 并重跑确认零误报。

---

## 8. 善后状态与一键操作

- **当前目录状态**：工作树内草稿就绪，**未触碰主仓库 `<LAB_ROOT>` 及任何 remote-node/local-node 业务项目**。
- **Fold-in 归属**：新建 Playbook（`playbooks/2026-12-27_ui_vibe-loading-states`），待终审合并。
- **如需删除测试 Worktree**（由调度员/终审执行）：
  ```powershell
  orca worktree rm --worktree branch:<your-handle>/play/2026-12-27-ui-vibe-loading-states --delete-branch --json
  ```
