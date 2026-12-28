# 社媒全平台采集链路与自进化补齐协议

## 1. 现有采集级联路由（由 `scripts/social_ingest.py` 自动执行）

| 平台 | 主通道 | 降级通道 | 必采内容（存入 `01_raw/`） |
| :--- | :--- | :--- | :--- |
| **小红书 (`xhs`)** | `ego-browser` 登录态（`__INITIAL_STATE__` + DOM 评论） / `agent-reach xiaohongshu` | `social_video_hub.py`（视频流 + SenseVoice GPU 转录） | 标题、完整正文、标签、作者、**全部轮播图**、前 30 条评论；视频帖另加音频转录 + 关键帧 |
| **抖音 (`douyin`)** | `yt-dlp`（自动解析 `v.douyin.com` 短链） | `ego-browser` 渲染态提取图文/视频流/文案/评论 + 页面截屏 | 文案、作者、话题、图文轮播或视频流、关键帧 + SenseVoice 转录 |
| **YouTube (`youtube`)** | `yt-dlp` 元数据 + 官方/自动字幕 + 低清流抽关键帧 | `agent-reach youtube` + 缩略图/Storyboard | 标题、简介、完整清洗字幕 `transcript.txt`、6 张关键帧 `keyframes/` |
| **Instagram (`ig`)** | `social_video_hub.py`（`yt-dlp`/`instaloader`/`ego-browser`） | `agent-reach instagram` | 帖文/视频/轮播图、caption、关键帧 + Whisper/SenseVoice 转录 |
| **X / Twitter (`x`)** | `agent-reach twitter` / FxTwitter 公开 JSON API | `ego-browser` 渲染提取 + 截图 | 推文正文、Thread、引用推文、配图与视频链接 |
| **Reddit (`reddit`)** | `agent-reach reddit` / 官方 `.json` 公开接口 | `ego-browser` 渲染提取 | 帖子正文、高赞评论、附带外链与图片 |
| **B 站 (`bilibili`)** | `agent-reach bilibili` + `yt-dlp` | `ego-browser` | 标题、简介、字幕/转录、关键帧 |
| **GitHub (`github`)** | `gh api` | 公开 HTTP API / `agent-reach github` | Stars、近半年提交活跃度、README、最新 Release、近期 Issues |
| **通用网页 / 公众号 / 其他 (`web`)** | `agent-reach web` | `ego-browser` 完整 DOM 正文 + 图片 + 截屏 | 页面清洗文本、正文插图、外链、截图 |

---

## 2. 遇到未覆盖平台或提取失效时的“自进化补齐 5 步法”

当 `social_ingest.py` 返回 `ok: false` 或出现 `self_evolution_hint`（例如遇到新社媒平台：Threads、即刻、知乎、微信公众号防盗链、TikTok 新结构、小宇宙播客，或某老平台改版失效）：

1. **先分清“缺工具”还是“硬门禁”**：
   - 若错误码为 `NEED_LOGIN` / `PLATFORM_BLOCKED` / `RATE_LIMITED` / 验证码弹窗 → **严禁绕过**！先检查是否可用 `ego-browser` 已有登录态；若确实需要用户登录/点验证，提示用户手动完成后再续跑，并把该一次性登录命令记入 `BLOCKERS_TO_FIX.md`。
   - 若确实是**缺少该平台的提取器或现有解析规则失效** → 进入第 2 步自进化！
2. **现场检索最佳轻量开源提取方案**：
   - 先查 `agent-reach channels` 是否已内置但未添加（如 `agent-reach add <channel>`）。
   - 再查 `yt-dlp --list-extractors` 是否原生支持该域名，或升级 `yt-dlp`（`pip install -U yt-dlp`）。
   - 若两者皆无，用 `search_web` / GitHub 搜索该平台最简洁稳定的开源只读提取方式（公开 JSON 端点、oEmbed、RSS/API、或 `ego-browser` 精确 DOM 选择器）。
3. **写回 `scripts/social_ingest.py` 持久化**：
   - 在 `detect_platform()` 注册新平台域名，新增干净的 `ingest_<platform>()` 函数并接入总路由器（不破坏既有平台，不引入无必要重依赖）。
4. **立即用本次真实链接验活**：
   - 重新执行 `social_ingest.py` 并确认 `01_raw/manifest.json` 拿全文本/图片/音视频/转录稿。
5. **自动同步到 GitHub**：
   - 本次评测结束推 `main` 时顺带把升级后的 `scripts/social_ingest.py`（及本参考文档更新表格）推送至你的仓库 `<your-handle>/social-tool-lab`，其他设备下次 `git pull` 自动获得新能力，绝不重复造轮子！

---

## 3. 大体积生材料自动分流规范（可选云盘转存）

- 单文件 `< 50 MB`（截图、压缩图、文本、转录稿、短视频）：直接留在当前测试目录 `01_raw/`（小图与文本可随 `REPORT.md` 同步，`.mp4/.wav` 等音视频被 `.gitignore` 拦截仅留本地或转存云盘）。
- 单文件 `≥ 50 MB`（长视频、大压缩包）：若配置了 `SOCIAL_TOOL_LAB_OFFLOAD_SCRIPT`（例如基于 `rclone` 的上传校验脚本），由 `social_ingest.py` 自动上传校验、删除本地大文件并在 `01_raw/` 留存 `<filename>.gdrive-pointer.json` 指针。
