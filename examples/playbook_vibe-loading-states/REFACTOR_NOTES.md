# 改造说明与落地清单（`REFACTOR_NOTES.md`）

> 评级原因：**🟡 B 级（改造）**——原帖四模式框架与防闪烁双门限值得吸收，但**必须先改造 4 处参数/边界缺陷**后再合入 local-node 真实项目（本次仅出方案，**未改动任何项目源码**）。

---

## 1. 对原帖规范的 4 项强制改造

| 原帖条款 | 缺陷 / 证据（Claim ID） | 改造后规范 |
| :--- | :--- | :--- |
| `进度：开始约0.5秒后显示，1秒后给出剩余时间` | 非匀速 API/多阶段批处理在 1s 时强算 ETA 极易失真跳变（`C6` misleading） | 保留 `0.5s` 延迟显现；**移除“1s 必给剩余时间”**。改用阶段文案（如“第 2/4 天”）或 indeterminate 进度条，仅当字节/分片总数已知且吞吐平滑时显示保守区间 ETA |
| 旋转 `640ms` / 扫光 `1.2s` / 失败抖动 `6px`（无 A11y） | 漏写 `prefers-reduced-motion`、`aria-busy`、`aria-live`（`C8` misleading；作者实站 `vibedesign.tips` 已实现 `prefers-reduced-motion` 且扫光为 `1.8s`） | 所有动画 Token 标注为**审美默认值**；强制包裹 `@media (prefers-reduced-motion: reduce)` 关闭扫光与抖动位移；所有异步容器补 `aria-busy` 与 `role="status" aria-live="polite"` |
| `swap -> in place, 40ms apart`（无上限） | 100 行长列表会导致最后一行延迟 4s 显现（Review Focus #5） | 错峰仅应用于首屏可见行（上限 8–10 行或总错峰时长 `≤300ms`），其余行立即渲染 |
| `Optimistic` 未提并发与幂等 | 快速连续点击可能被先发后到的旧响应覆盖（`C4` 补充边界） | 强制搭配 `requestSeq` / `AbortController` / `cancelQueries` 防竞态，高风险写操作禁用乐观更新 |

---

## 2. local-node 真实项目最小改造清单（后续另开任务执行）

### A. `<WORKSPACE>/desktop-plugin-app`（高优先级，工作量 ≈ 2–3 小时）
1. **补齐 `prefers-reduced-motion` 兜底**（对应 `C8` GAP）：
   - 文件：`<WORKSPACE>/desktop-plugin-app\styles.css`（当前 11 处 `animation:`，0 处 `prefers-reduced-motion`，详见 lines `3978`, `4071`, `4082`, `4122`, `4149`）。
   - 动作：在文件末尾添加 `@media (prefers-reduced-motion: reduce)`，将 panel/confirm/toast 动画时长压至 `0.01ms` 或 `animation: none`。
2. **为 Week Plan 异步操作加 `delay: 300ms + minDuration: 500ms` 防闪烁工具**（对应 `C1/C2` GAP）：
   - 文件：`<WORKSPACE>/desktop-plugin-app\src\modal\week-plan-modal.ts`（当前 lines `446`, `477` 在本地写入前立即触发 `this.pushToast("loading", ...)`，`<100ms` 完成时闪屏）。
   - 动作：抽一个 ~25 行 `createDelayedBusyController(delayMs=300, minDurationMs=500)` 复用至 clear/convert/delete 三个动作。
3. **补齐 `role="status" aria-live="polite"` 与 `aria-busy`**（对应 `C8` GAP）：
   - 文件：`src/modal/week-plan-modal.ts` 的 `renderToastStack` 与按钮加载态。
4. **骨架屏/乐观更新取舍**：
   - 本地 Obsidian Vault 读写通常极快，暂**不盲上骨架屏**（避免过度工程）；仅对「失败时保留输入并给出原地重试按钮」补齐（对应 `C4` 轻量版）。

### B. `<WORKSPACE>/analytics-workbench`（高优先级，工作量 ≈ 3–4 小时）
1. **为下载/刷新与诊断切换加 `delay + minDuration` 防闪烁**（对应 `C1/C2` GAP）：
   - 文件：`<WORKSPACE>/analytics-workbench\dashboard.js`（line `3417` 立即置 `aria-busy="true"` 与长文提示）。
   - 动作：缓存快照读取（通常 `<200ms`）加 `250–300ms` 延迟，避免每次切筛选或点日期闪现loading文案。
2. **长耗时多日下载（`通常需要几十秒`）补结构化阶段进度**（对应 `C5/C6` GAP）：
   - 文件：`dashboard.js` lines `3418-3438`。
   - 动作：不强行伪造 1s ETA！改为展示 `indeterminate` 细进度条 + **真实阶段文本**（或后端若已支持分日回调则展示 `已下载 k / N 天` 确定态进度）。
3. **核心已知布局区块加等高骨架屏**（对应 `C3` GAP）：
   - 目标：`visitor-table` 首屏空态（`dashboard.js:1835`）与 `product-path-card` 图片/元信息异步回填（`dashboard.js:1330-1363`）。
   - 约束：沿用 `visitor-dashboard.html` 的真实行高与 `52x52` 缩略图尺寸，并自带 `@media (prefers-reduced-motion: reduce)` 关闭扫光。
4. **复用既有优势**：保留已做得很好的 `aria-busy`（6 处）、`aria-live`/`role="status"`（28 处）、按钮 `disabled` 锁（43 处）及 `diagnosis.js:3884, 4374` 的 `重试拉取` + `role="alert"` 机制。

### C. `<WORKSPACE>/static-b2b-site`（无需改造）
- 静态 B2B 官网，0 处浏览器运行时异步 fetch/save，且已内置 35 处 `prefers-reduced-motion`、8 处 `aria-live`/`role="status"`、2 处 `aria-busy`。本方法论大部**不适用**，维持现状即可。

---

## 3. 回归验证方式
每次项目改造后重跑：
```powershell
python "examples/playbook_vibe-loading-states\03_verify_mvp\audit_loading_states.py"
```
确认对应项目的 `C1/C2`、`C3`、`C5/C6`、`C8` GAP 逐项清零，并在浏览器 DevTools 验证 `prefers-reduced-motion: reduce` 与慢网/快网双场景。
