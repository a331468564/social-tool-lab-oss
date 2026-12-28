# 巧用等待状态（Spinner / Skeleton / Progress / Optimistic）动效与交互规范 · 实证蒸馏手册

> **渐进式披露说明**：本文件为独立可复用行动手册。后续项目 Agent 只需按需读取本文件（及下方 `03_verify_mvp/audit_loading_states.py` 审计脚本），**无需重读 `01_raw/` 原始截图转录稿**。

- **评级 / 模式**：🟡 B 级（改造后使用） ｜ `playbook`
- **领域 / 分类**：`ui` / `ui_vibe-loading-states`
- **核验日期**：2026-12-27
- **来源与指纹**：抖音截图 `@kubai087 Lumno`（关联实站 `https://vibedesign.tips/`）+ 《999个小技巧，让你Vibe的产品更有质感》第 017 期（无音轨，纯截图 OCR 核验）
  - `[img-1]` SHA-256: `0e76aeaf25bad61d78e48444f1aed182a9a7c668e3c157033da536996472cc8e`
  - `[img-2]` SHA-256: `880056a1064a7f47115d44a4843827952d2391db0caa66752703759a6bb5831d`
- **适用项目**：`<WORKSPACE>/desktop-plugin-app`（Obsidian 插件）、`<WORKSPACE>/analytics-workbench`（分析下载工作台）；`<WORKSPACE>/static-b2b-site`（静态 B2B 官网，大部不适用，仅保留现有 A11y 基线）
- **作者利益冲突**：`LOW`（原帖无卖课/返佣/赞助链接，属设计内容引流；评论区 `shadcn/ui`、`reka-ui` 仅为观众猜测，非作者背书）
- **门禁状态**：`claims_gate.py --strict` **`ok: true`（0 errors / 0 warnings）** ｜ `03_verify_mvp/audit_loading_states.py` 已在 3 个 local-node 真实项目（183 个源码文件）跑通

---

## 1. 一页速查决策表（Quick Decision Cheatsheet）

| 场景 / 症状 | 推荐模式 | 经改造后的安全参数 / 规则 | 证据等级（Claim ID） |
| :--- | :--- | :--- | :--- |
| `< 200–300ms` 瞬时完成（本地读写/缓存命中） | **不显示独立加载器** | 延迟门限 `delay: 300ms`（起步默认）；超过门限显现后至少保持 `minDuration: 500ms` 防闪烁 | `C1` · Tier 1（机制确认） / `C2` · Tier 1（默认区间） |
| 几秒内局部按钮操作（刷新、同步、提交） | **Spinner + Toast** | 锁定按钮宽高 + `disabled` + `aria-busy="true"`；可选旋转 ≥1 圈（`640ms` 属审美默认值）；完成后用 `role="status"` / Toast 反馈 | `C9` · Tier 1（confirmed） / `C7` · Tier 4（审美参数） |
| 布局已知的数据页/列表/看板/图表（1–10s） | **Skeleton 骨架屏** | 静态骨架（标题/筛选器）立即显示；骨架 `after 300ms` 显现；占位高度/宽度匹配真实内容防 CLS；扫光周期 `1.2–1.8s`（审美默认，实站为 `1.8s`）；**必加 `prefers-reduced-motion` 关闭扫光** | `C3` · Tier 1（confirmed） / `C7` · Tier 4 / `C8` · Tier 1（补齐 A11y） |
| 上传、导入、诊断等耗时任务（>5–10s） | **Progress 进度指示** | `~500ms` 后显现；**优先展示真实步骤/阶段（如“第 2/4 天”）或 indeterminate 态**，仅在可量化且吞吐平滑后给保守区间 ETA（**禁用“1s 强行算剩余时间”**） | `C5` · Tier 1（confirmed） / `C6` · Tier 1（misleading 修正） |
| 高成功率、可逆、低风险交互（勾选/收藏/行内改名） | **Optimistic 乐观更新** | 立即展示新状态 → 取消冲突在途请求 + 保存快照 → 后台提交；失败则**回滚原快照 + 明确报错原因 + 原地重试按钮**；可选 `6px` 轻抖但**必须在 `prefers-reduced-motion: reduce` 下禁用** | `C4` · Tier 1（confirmed） / `C8` · Tier 1（补齐 A11y） |
| 支付、永久删除、跨系统不可逆批量写入 | **禁用 Optimistic** | 走确认弹窗 + 显式 Spinner/Progress + 幂等键 + 后端成功后更新 | `C4` · Tier 1 边界 |

---

## 2. 命名框架与精确参数（Named Frameworks & Exact Parameters）

> 严格区分「Tier 1 实证机制」与「原作者审美经验默认值」；对缺失的 A11y 与失真 ETA 条目做了显式标注。

- **Four Loading Patterns / Strategy（四类等待状态心智模型）**：
  - `Spinner`（局部循环等待）：按钮搭配 Toast，适合几秒内完成的局部操作（刷新、同步）。
  - `Skeleton`（结构占位）：布局已知时先画同尺寸骨架再原位替换，避免跳动。
    - `[img-1]` 原文规范块：`static parts -> at once (title, filters)` ｜ `skeleton -> after 300ms` ｜ `shape -> the real rows, same sizes` ｜ `swap -> in place, 40ms apart`。
  - `Progress`（耗时进度反馈）：告知进度与最终结果，容器可为 Toast / 通知卡 / 内嵌表单。
  - `Optimistic`（乐观更新策略，非纯视觉模式）：先展示结果再后台保存，失败回滚 + 说明原因 + 原地重试。
- **Anti-Flicker Dual Threshold（防闪烁双门限）**：
  - 原帖参数：`delay = 300ms`（300ms 内不显示独立加载状态）、`minDuration = 500ms`（出现后至少停留 500ms）。
  - 边界判定：双门限机制为 Tier 1/工程公认最佳实践（参照 NN/g `0.1s / 1.0s / 10s`、Material Design 3 `200ms` 及 `smeijer/spin-delay`），但具体 `300ms / 500ms` 应作为**起步默认值**而非跨业务硬法律（`C1` confirmed / `C2` plausible）。
- **Micro-Motion Token Defaults（审美默认值，非 UX 定律）**：
  - 按钮图标旋转：至少转满一圈（原帖 `640ms`）并停在整圈（`C7` plausible，Tier 4）。
  - 骨架屏扫光：原帖写 `1.2s`，**核验作者实站 `https://vibedesign.tips/` CSS 源码实际为 `animation:1.8s ease-in-out infinite skeleton-light`**（`C7`）。
  - 骨架逐行替换错峰：原帖 `40ms`（`C7` plausible，Tier 4）。
  - 乐观失败抖动：原帖 `6px` 横向轻抖（`C7` plausible，Tier 4；**强制叠加 `prefers-reduced-motion: reduce` 禁用**，`C8`）。
- **Progress ETA Correction（对原帖 `0.5s / 1s` 的强制改造）**：
  - 原帖写「开始约 0.5 秒后显示，1 秒后给出剩余时间」。
  - 改造后规则：`0.5s` 延迟显现保留；**删去“1 秒后统一给出剩余时间”硬规则**——仅对字节/分片总数已知且速率平滑的长任务在采样稳定后展示保守区间 ETA（如“约 20–30 秒”）；对多阶段/API/AI 任务一律改用阶段文案（如“第 2/4 步”）或 indeterminate 指示器（`C6` misleading）。

---

## 3. 经核验的分步打法（Verified Step-by-Step Playbook）

1. **先按「风险 × 时长 × 结构已知度」选型**（关联：`C1`、`C3`、`C4`、`C5`、`C9` · Tier 1）
   - 输入 / 前置：明确该异步操作的 P50/P90 耗时、是否可回滚、最终 DOM 布局是否提前可知。
   - 动作：快操作不弹独立加载器；局部短操作用 Spinner+禁用态；结构已知拉取用 Skeleton；耗时可/不可量化任务用 Progress（determinate / indeterminate）；低风险可逆操作用 Optimistic。
   - 验收信号：无全屏阻塞式空白遮罩，无不可逆操作走乐观更新。
2. **接入 `delay + minDuration` 防闪烁门限**（关联：`C1`、`C2` · Tier 1）
   - 输入 / 前置：任意显示 loading 文本、spinner、toast-loading 或骨架屏的异步路径。
   - 动作：启动请求时挂 `setTimeout(delay=300ms)` 才切入加载 UI；若已进入加载 UI，记录 `shownAt` 并保证至少停留 `minDuration=500ms` 后再切回完成态（React 可直接复用 `smeijer/spin-delay`，原生 JS 用 ~20 行等价状态机）。
   - 验收信号：模拟 80ms 本地/缓存响应时 **0 次** 闪现 loading UI；模拟 350ms 响应时 loading UI 停留 ≥500ms。
3. **骨架屏对齐真实尺寸并锁定容器空间**（关联：`C3` · Tier 1）
   - 输入 / 前置：列表、表格、指标卡、详情页等结构已知视图。
   - 动作：静态外框（标题、筛选栏、表头）立即渲染；骨架行复用真实组件的 `min-height` / `line-height` / `aspect-ratio`；数据到达后原位替换（如需错峰 `40ms` 仅对首屏可见行应用，避免长列表延迟）。
   - 验收信号：Chrome DevTools Performance 面板下加载切换阶段 CLS `< 0.1`（理想接近 `0`）。
4. **乐观更新补全并发与回滚三件套**（关联：`C4` · Tier 1）
   - 输入 / 前置：勾选、排序、备注更新等高成功率可逆写操作。
   - 动作：写入前取消/忽略旧在途读取（如 TanStack Query `cancelQueries` 或递增 `requestSeq`）→ 保存 `snapshot` → 即刻渲染新态 → 失败时回滚 `snapshot` + 展示可读错误原因 + 提供原地「重试」按钮。
   - 验收信号：断网/500 模拟下 UI 无幽灵脏数据，且点击重试可幂等成功。
5. **补齐无障碍与前庭敏感兜底（原帖漏项，必做）**（关联：`C8` · Tier 1）
   - 输入 / 前置：所有旋转、扫光、抖动动效及异步更新容器。
   - 动作：在 CSS 中加 `@media (prefers-reduced-motion: reduce)` 关闭 `skeleton:after` 扫光与 `error-shake` 位移（仅保留静态边框色/文字/图标）；加载区域设置 `aria-busy="true/false"`，结果通知放在 `role="status" aria-live="polite"` 容器。
   - 验收信号：DevTools 开启 `Emulate CSS prefers-reduced-motion: reduce` 后无持续扫光与抖动；无仅靠颜色/动画表达的错误态。

---

## 4. 反模式与隐含失效模式（Anti-Patterns & Review Focus）

### 4.1 明确反模式（不要做）

- **零延迟闪屏**：快于 200–300ms 的本地保存/缓存读取立刻弹出 `loading` toast 或转圈，引发视觉频闪与廉价感。
- **假进度 / 1 秒强算 ETA**：未知时长任务（API 汇总、AI 生成、后端批处理）用假线性动画推进到 99% 卡死，或在启动 1s 时输出跳变倒计时。
- **裸上 `6px` 抖动与扫光而无 `prefers-reduced-motion`**：对前庭敏感用户可能引发眩晕，违反 WCAG 2.3.3 最佳实践。
- **高风险操作走乐观更新**：支付、不可逆删除、覆盖共享数据时严禁“先展示成功”。

### 4.2 Review Focus（作者未提但落地易翻车的 5 类边界）

1. **`prefers-reduced-motion` 缺失**：抖音图文 `[img-2]` 漏写了作者实站 `vibedesign.tips` 已有的媒体查询保护；照抄代码会让旋转/扫光/抖动全量无差别播放。
2. **读屏器静默 / 喧闹（`aria-busy` & `aria-live`）**：`skeleton` / `button-loading` 若缺 `aria-busy="true"` 和 `role="status" aria-live="polite"`，屏幕阅读器用户完全不知页面正在加载或已失败。
3. **动态行高导致的二次抖动（Double CLS）**：多行标题、折叠警告条、空状态替换固定高度骨架时，仍会出现布局跳动；容器需设合理 `min-height` 并在失败/空态时优雅过渡而非瞬间塌缩为 `0px`。
4. **乐观更新并发竞态与非幂等重试**：连续快速点击切换状态时，先发后到的旧响应会覆盖新状态（需 `requestSeq` / `AbortController` / `cancelQueries`）；提供「重试」按钮时后端必须具备幂等性。
5. **长列表 40ms 错峰累加过长**：100 行列表若全量 `index * 40ms` 错峰替换，最后一行要等 **4 秒** 才显现；错峰必须封顶（如仅对前 8–10 行或总时长封顶 `≤300ms`）。

### 4.3 External Unknowns（需线上真实数据验证的悬案）

- 各自业务真实用户的 P50/P90 请求耗时分布（需按实际网络与 API 日志决定 `delay` 取 `200ms`、`300ms` 还是 `500ms`）。
- 骨架屏 vs 简洁文本占位在内部工作台（`analytics-workbench`）对操作效率与主观满意度的真实差异（需小范围使用观察/计时）。

---

## 5. 可复用验证 / 审计模块（`03_verify_mvp/`）

- **入口脚本 / 模块**：`03_verify_mvp/audit_loading_states.py`（纯只读，无副作用）
- **检测目标**：批量扫描前端源码中 `delay/minDuration`、`skeleton`、`spinner/loading`、`disabled` 锁、`toast/Notice`、`optimistic/rollback`、`retry`、`progress/ETA`、`@keyframes`、`prefers-reduced-motion`、`aria-busy`、`aria-live/role=status`。
- **一键只读运行命令**：
  ```powershell
  python "examples/playbook_vibe-loading-states\03_verify_mvp\audit_loading_states.py" --json-out "03_verify_mvp\audit_result.json"
  ```
- **判定基准**：有异步操作但 `delay_min_duration=0` 标 `C1/C2 GAP`；数据工作台/插件缺骨架标 `C3 GAP`；有 CSS 动画但 `reduced_motion_guard=0` 标 `C8 GAP`；长耗时下载仅纯文本无结构化进度标 `C5/C6 GAP`。
- **已实测样本与摘要**：已扫 3 个 local-node 真实项目共 183 文件（详见 `REPORT.md` 第 6 节与 `03_verify_mvp/audit_result.json`）。

---

## 6. Fold-in Changelog（折叠更新记录）

| 日期 | 版本 | 变更类型（推翻/加深/新增） | 新来源 & SHA-256 前 8 位 | 变更摘要 |
| :--- | :--- | :--- | :--- | :--- |
| 2026-12-27 | `v1.0` | `新增` | 抖音截图 `@kubai087 Lumno` · `0e76aeaf` + 抖音图文第 017 期 · `880056a1` | 初始蒸馏并通过 `claims_gate.py --strict`（10 条论断 0 错 0 警）及 3 项目只读审计微 MVP 验证；显式修正 C6（1s ETA）与 C8（A11y 缺失） |
