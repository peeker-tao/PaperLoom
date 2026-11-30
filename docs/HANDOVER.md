# PaperLoom 交接文档

> 写给接手的智能体/开发者。读完这一份就能开工，不需要看对话历史。
> 生成时间：2026-12-01。所有结论都标注了 `path:line` 或验证命令，未验证的会显式写「未验证」。
>
> **先读这一节**：项目当前处于「用户验收测试中，逐个修真实论文上的粗糙点」的阶段。
> 最近六次提交全部来自用户实测反馈（图没插进去、段数不对、划不了词、附录图缺），
> 不是按计划表推进的功能开发。改代码前请先读第 7 节「验证方法论」——这个项目里
> 「看起来修好了」和「真的修好了」差距很大，几乎每个 bug 都是靠**对着真实 PDF/数据库
> 测量**才定位的。

---

## 1. 项目是什么

PaperLoom（文织）是一个 **Zotero 插件 + 本地 Python 服务**，在 Zotero 里完成
「翻译 → 中英对照阅读 → 划词提问 → 存带出处的笔记 → 恢复进度」的闭环。

两半的分工是硬约束，不要合并：

| 半边 | 位置 | 职责 |
| --- | --- | --- |
| Zotero 插件 | `plugin/` | 只做 UI + 读取器集成，**不联网、不存密钥、不解析 PDF** |
| 本地服务 | `service/paperloom_service/` | PDF 解析、翻译任务、LLM 调用、SQLite、渲染 |

技术栈：TypeScript strict + React 18 + esbuild（IIFE，`globalName PaperLoom`）；
FastAPI + uvicorn + SQLite(WAL, FTS5) + SSE + httpx + pdfminer.six + pypdfium2 + Pillow。

### 三条不可违背的设计铁律

1. **主阅读视图不复制 PDF 版式。** 每段英文在上、中文在下，正常文本流。
   理由：窄侧边栏里重建两栏版式必然把文字塞进按另一种栏宽设计的框里。
2. **论文正文是不可信内容。** 提示词里显式隔离；模型返回的引用标记 `[[seg:<id>]]`
   必须经服务端校验（见 `service/paperloom_service/app.py`、`context.py`）。
3. **宁可明说做不到，也不要假装做到了。** 对齐只能做到段落级就显示 `page` 级回退
   （`controller.ts` 的 `alignmentNote`）；渲染失败要给出**原因**（`PageCrop.tsx`
   的 `failed.reason`），不是一句「失败」。

---

## 2. 当前状态快照

| 项 | 值 | 说明 |
| --- | --- | --- |
| Git HEAD | `7f8db84` "Read appendix numbering, and stop a crop at the margin's white space" | 本地领先 origin **1 个提交**（推送因网络失败，见 §8.1） |
| origin/main | `8b3d926` | 需要恢复网络后 `git push` |
| 版本 | `0.3.0`（`plugin/manifest.json`） | 自 `v0.3.0` tag（`1aeb3d0`）以来有 **6 个未发布提交** |
| 解析版本 | `PARSER_VERSION = 12`（`service/paperloom_service/pdf/extract.py:51`） | 改动解析/几何必须 +1，否则已入库论文不会重解析 |
| 服务端测试 | **251 passed**（`pytest service -q`） | 已验证（2026-12-01） |
| 插件测试 | **105 passed / 8 组** | 已验证（2026-12-01） |
| 全量检查 | `scripts/check.ps1` 全绿 | tsc + 8 组插件测试 + 构建 + ruff + pytest + 密钥扫描 |
| 本地服务 | **当前未运行** | 跑测试不需要它；调试 UI 才需要 |
| 插件产物 | `plugin/content/plugin.js` ≈ 331KB（`prefs.js` ≈ 19.5KB） | 由 `node esbuild.config.mjs` 生成 |
| 工作区 | **4 个文件有未提交改动，纯格式化** | 见 §8.2，可直接提交 |

### 测试分布（用于判断改动影响面）

服务端 22 个测试文件（`service/tests/`），其中与 PDF 几何直接相关的：

- `test_figures.py`（18 条）— 图片区域几何，改 `figures.py` 必跑
- `test_classification.py`（8 条）— 段落 kind 判定，改 `_classify` 必跑
- `test_render.py`（17 条）— 裁切/旋转/并发/缓存；旋转按 0/90/180/270 参数化，
  每个角度都测「标记点裁对」+「空白区仍空白」
- `test_migrations.py`（5 条）— 从零重放迁移，防「插入迁移」事故
- `test_job_idempotency.py`（7 条）— 直接驱动 `JobManager`（不能走 HTTP，见 §5.6）

插件 8 组（`plugin/test/*.test.mjs`，各自独立 `esbuild` 打包后用 node 跑）：
overlay 17 / jump 7 / model 7 / pages 11 / composer 8 / attachments 21 /
selection 25 / counts 9。

---

## 3. 仓库地图

```
plugin/                     Zotero 插件（TS + React）
  manifest.json             版本号、strict_max_version 10.0.*
  src/index.ts              插件入口、Zotero notifier、注释弹窗
  src/prefs.ts              设置面板（偏好页）
  src/reader/controller.ts  ★ 唯一的状态中心（UIState + 所有动作）
  src/service/client.ts     HTTP 客户端（带 service_down 友好报错）
  src/service/manager.ts    本地服务的探测/启动/复用
  src/zotero/api.ts         读取器适配（pageImage、跳页、选区、笔记）
  src/ui/                   ★ 全部界面（挂进 shadow root）
    mount.tsx               创建 host + shadow root，注入 SHADOW_CSS
    App.tsx                 骨架：tabs / footer / 部分翻译卡片 / 快捷键
    MarkdownReading.tsx     主阅读视图（英文+中文段落流）
    BilingualView.tsx       双语对照（版式浮层 / Markdown 两种 layout）
    PageCrop.tsx            图片裁切组件（服务端优先，读取器兜底）
    SelectionToolbar.tsx    划词工具条（解释/提问/存笔记）
    text-selection.ts       选区读取（含 shadow root 的 composed ranges）
    Select.tsx              自定义下拉 + 分段控件
    TranslateDialog.tsx     选页弹窗（页码网格 + 预设）
    JobBanner.tsx           任务横幅（取消/重试/继续）
    styles.ts               ★ SHADOW_CSS 模板字符串（禁止出现反引号）
    overlay.ts              版式叠层的纯几何计算（可测）
  src/counts.ts             ★ 「可译段落」的唯一口径（与服务端一致）
  src/attachments.ts        附图规则（类型/大小/数量）
  src/pages.ts              页码输入解析/格式化
  test/*.test.mjs           8 组 node 单元测试

service/paperloom_service/
  app.py                    ★ FastAPI 全部路由 + 模型白名单 + 图片校验
  db.py                     迁移列表（★ 只能追加）、segments/messages 等
  jobs.py                   翻译任务队列（进度/取消/重试/幂等）
  translate.py              ★ 翻译流水线 + is_translatable（可译判定真源）
  translation_config.py     译文时效性（模型/术语/提示词变了的比对）
  deepseek.py               LLM 调用 + 假 LLM（测试用）+ SSE
  context.py                上下文拼装 + 引用标记校验
  markdown.py               文档 → Markdown（导出）
  analysis.py / glossary.py 阅读卡片/术语抽取
  config.py / models.py / urls.py / __main__.py
  pdf/
    extract.py              ★ PDF → segments（PARSER_VERSION 在此）
    figures.py              ★ 图/表区域几何（本项目最复杂的文件）
    ink.py                  ★ 新增：整页墨迹测量（行 × 96 列带）
    render.py               页面/区域渲染 PNG（_PDFIUM_LOCK + 缓存）
    babeldoc.py             外部排版引擎调用（可选依赖）

docs/                       ARCHITECTURE / DEVELOPMENT / INSTALL / TESTING / TROUBLESHOOTING
scripts/                    check.ps1（全量检查）、build.ps1、pack.py、check_*.py 等
schemas/                    JSON schema
dist/                       打包产物
```

### 关键符号锚点（改动前先读这些）

| 符号 | 位置 | 作用 |
| --- | --- | --- |
| `PARSER_VERSION` | `pdf/extract.py:51` | 解析/几何变更必须 +1，并在上方注释写「vN: 改了什么」 |
| `_classify()` | `pdf/extract.py:546` | 段落 kind 判定顺序（noise→meta→title→caption→heading→…→body） |
| `_mark_layout_fragments()` | `pdf/extract.py:720` | 表格/公式识别（误判杀伤面最大） |
| `parse_pdf()` | `pdf/extract.py:1061` | 主流程；尾部调用 `insert_figures(..., ink=ink_provider(path))` |
| `CAPTION_LABEL_RE` | `pdf/figures.py:24` | 题注识别（**必须支持附录编号 `A5`**） |
| `MAX_CAPTION_CHARS` | `pdf/figures.py:45` | 现为 1200（历史值 400 导致漏图） |
| `_candidate_spans()` | `pdf/figures.py:147` | 横向候选：整栏 → 半栏 → 题注宽度 |
| `_neighbour_top()` | `pdf/figures.py:185` | 向上找边界；无可吸收块时可退到页边 |
| `_band()` | `pdf/figures.py:336` | 搜索带 + `at_margin` 标志（决定是否用墨迹） |
| `_ink_extent()` | `pdf/figures.py:371` | 仅在页边兜底时使用 |
| `_region()` | `pdf/figures.py:422` | 单方向完整决策 |
| `detect_figures()` | `pdf/figures.py:468` | 汇总、去重、页占比保护 |
| `InkMap` / `page_ink()` | `pdf/ink.py:51` / `:90` | 每页一次小渲染，行 × 列带深色像素计数 |
| `SUPPORTED_MODELS` | `app.py:76` | 模型白名单 + `vision` 能力 |
| `image_problem()` | `app.py:104` | 服务端图片校验（客户端规则在 `attachments.ts`） |
| `is_translatable()` | `translate.py:57` | **可译判定真源**，客户端 `counts.ts:57` 必须与之同步 |
| `translationCounts()` | `plugin/src/counts.ts:93` | 页脚/卡片/工具栏/双语头条的唯一口径 |
| `shadowSelection()` | `plugin/src/ui/text-selection.ts:186` | 划词读取（composed ranges） |
| `:host { user-select: text }` | `plugin/src/ui/styles.ts:8` | 划词能用的前提 |

---

## 4. 三条主数据流

### 4.1 打开论文 → 分段

`controller.init()` → `client.registerDocument()` → 服务端 `register_document`
判定是否 stale（`parser_version != PARSER_VERSION`）→ 必要时 `parse_pdf()`
→ `client.getSegments()` → `UIState.segments`。

分段里注入的 `figure` 段带 `align: "region"` 和 `bbox`，前端用 `PageCrop` 裁出来。

### 4.2 翻译任务

`startTranslation(pages, {force})` → `POST /v1/jobs`（带 `attach_existing`）
→ `jobs.py` 批量调用 LLM → SSE 推送 `progress` → 前端 `JobBanner`/页脚。
`find_duplicate()` 按**排序后的页码集合**去重，`None` 只与 `None` 相同。

### 4.3 提问

`ChatPanel` → `POST /v1/chat`（SSE）→ `context.py` 拼上下文（引入选区/章节/全文）
→ LLM 流式返回 → 校验 `[[seg:<id>]]` → 前端渲染引用并可回跳 PDF。

---

## 5. 已固化的架构决策（有原因，别推翻）

### 5.1 数据库迁移只能追加

`db.py` 的 `MIGRATIONS` 是**位置式**的（`schema_version` = 已应用条数）。
在中间插入会让已有库重放旧脚本，而 `ALTER TABLE ADD COLUMN` 不幂等
（真实事故：`duplicate column name: parser_version` 让服务启动即崩）。
`migrate()` 容忍 `duplicate column name`；`test_migrations.py` 从零重放守护。

### 5.2 pdfium 不是线程安全的

`pdf/render.py` 的 `_PDFIUM_LOCK` 是**唯一**入口锁，`ink.py` 也复用它。
不加锁的后果不是异常而是**进程直接消失**（无 traceback，只剩 TIME_WAIT），
插件随后每个请求都 "connection refused"。

### 5.3 旋转页是坐标变换，不是细节

`render._crop_box()` 为 0/90/180/270 分别映射。pdfminer 给的 bbox 是**未旋转**的，
pdfium 渲染是**正向**的。测试对每个角度都裁一个标记点 + 一个空白区
（第一次实现 270° 时上下写反，被空白测试抓到）。

### 5.4 图片区域 = 文字几何 + 极少量墨迹

演进过程（每一版都是被真实论文打出来的）：

| 版本 | 教训 |
| --- | --- |
| v5 | 题注旁边的空白就是图 —— 初版 |
| v6 | 表格是**逐格**文本，必须吸收；"Table 1 shows…" 是正文不是题注 |
| v10 | 横向范围取自**宽块**，表格最外几列（窄格）落在范围外被切 → `_widen_to_content()` + `FIGURE_EDGE_PAD=12` |
| v11 | 题注上限 400 字导致含子图的长题注被当正文（`Fig. 2` 877 字）；页眉被当边界把图截成坐标轴；双栏页图旁正文使整块被否 → 上限 1200；`_is_running_line()`；三档候选跨度 |
| v12 | 附录编号 `Figure A5` 不被识别（正则只收数字/罗马数字）→ 整篇附录图全丢；扩到页边的区域含 200pt 空白 → `ink.py` 收紧 |

**墨迹只用于文字层瞎了的方向**（`_band()` 的 `at_margin=True`）。
曾尝试用墨迹**分段**（在空白处断行），实测否掉：多子图内部空白 8.7pt 与两个
对象之间的空白 7–21pt 量级重叠，按墨迹切会把完整图切两半。

### 5.5 「可译段落」只有一个定义

`plugin/src/counts.ts` 是唯一口径，镜像服务端 `translate.is_translatable`
（`SKIP_KINDS` + `MIN_TRANSLATE_CHARS` + 正文字母占比）。
引发事故：同一屏同时显示 `105/472`（页脚）、`104/112`（工具栏）、`3/9`（双语头条）。
`SKIP_KINDS = {reference, meta, noise, formula, table, figure}`。
**改任一侧必须同步另一侧**，`plugin/test/counts.test.mjs` 钉死了这一点。

### 5.6 任务幂等测试不能走 HTTP

假 LLM 在同一 tick 就完成，第二次 HTTP POST 看到的已经是「已完成」。
`test_job_idempotency.py` 直接驱动 `JobManager`。

### 5.7 划词能用的两个前提

1. `:host { all: initial }` 会把 `user-select` 重置为 `auto`，其**实际值跟随父元素**
   —— Zotero 阅读器 chrome 是 `none`，于是侧边栏所有段落都不可选。
   现在显式 `user-select: text`（`styles.ts:8`、`:51`），chrome 部分 `none`。
2. 只监听 `pointerup` 会被宿主吞掉；`selectionchange` 不可被 cancel，必须同时监听。
   选区用 `Selection.getComposedRanges({shadowRoots})` 读，因为
   `document.getSelection()` 会把 shadow 内节点**重定向到宿主**（没有 segment id、算不出位置）。

### 5.8 其他

- 图片随消息持久化（`messages.attachments`），重开论文仍在。
- 模型能力（`vision`）只来自 `/v1/settings`，插件**不保存副本**。
- 密钥：Windows DPAPI 存 `%APPDATA%\PaperLoom\secret.bin`，绝不进日志/偏好。
- 引用标记 `[[seg:<id>]]`；对比模式 `[[seg:<docIndex>:<id>]]`。
- 测试强制 `PAPERLOOM_FAKE_LLM=1`（无网络）。

---

## 6. 环境手册

### 6.1 本机事实（已核实）

| 项 | 值 |
| --- | --- |
| 仓库 | `D:\document\PaperLoom` |
| Python | `D:\document\PaperLoom\.venv\Scripts\python.exe` |
| Zotero | `10.0.8`，安装 `D:\app\zetero`，dataDir `D:\app\zetero\data` |
| 配置目录 | `%APPDATA%\Zotero\Zotero\Profiles\hpnbh483.default` |
| 插件是**开发指针**，不是 XPI | `...\Profiles\hpnbh483.default\extensions\paperloom@peeker.dev` 是一个 30 字节文本文件，内容为 `D:\document\PaperLoom\plugin` |
| 服务 | `127.0.0.1:23151`，令牌 `%APPDATA%\PaperLoom\token` |
| 数据库 | `%APPDATA%\PaperLoom\paperloom.sqlite`（WAL） |
| 日志 | `%APPDATA%\PaperLoom\logs\service.log` / `plugin.log` |
| 预览服务器 | `127.0.0.1:23152`（静态目录，非仓库内） |

**改插件代码后必须重启整个 Zotero 才生效**（不是刷新阅读器）。

### 6.2 常用命令

```powershell
# 全量检查（tsc + 8 组插件测试 + 构建 + ruff + pytest + 密钥扫描）
.\scripts\check.ps1

# 分项
.venv\Scripts\python.exe -m pytest service -q
.venv\Scripts\python.exe -m ruff check service scripts
cd plugin; node node_modules\typescript\bin\tsc --noEmit
cd plugin; node esbuild.config.mjs          # 构建 content/*.js
cd plugin; node test\figures.test.mjs       # 单个插件测试（实际在 service/tests）

# 打包
.venv\Scripts\python.exe scripts\pack.py    # → dist/paperloom-<ver>.xpi + 服务包 + updates.json
# 之后需把 dist\updates.json 复制到仓库根的 updates.json
```

### 6.3 起重启服务（调试 UI/接口时）

旧版：`%TEMP%\paperloom-preview\_restart_service.py`（若仍存在）会杀掉 23151 监听进程
并重新 spawn。要点：

```powershell
# 找监听进程并杀掉
Get-NetTCPConnection -LocalPort 23151 -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
# 启动（cwd 必须是 service 或仓库根，两种都能 import 到同一份代码，已核实）
Start-Process -FilePath D:\document\PaperLoom\.venv\Scripts\python.exe `
  -ArgumentList "-m","paperloom_service","--port","23151","--data-dir","$env:APPDATA\PaperLoom" `
  -WorkingDirectory D:\document\PaperLoom
# 等待就绪
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:23151/health
```

### 6.4 数据库里的真实论文（回归素材）

`%APPDATA%\PaperLoom\paperloom.sqlite` 的 `documents` 表（id → 标题）：

| id | 论文 | 特点 |
| --- | --- | --- |
| `eecb49c7d1ca8c1c` | MINIMA (Ren 2025) | 17 页，**附录 A1–A8 齐全**，图片几何最好的回归样本（17 张图） |
| `b75a8c157b26b6f1` | E-RayZer | 17 页，多表格、子图密集（12 张） |
| `4f20056c60824eef` | Understanding Geometric Representations | 18 页，双栏 + 长题注（9 张） |
| `3253912b40539caf` | Masked-Diffusion Autoencoders | 12 页，图少（4 张） |
| `1e1856ce41239201` | CogView3 | 21 页，10 张 |
| `328058f91a82239c` | CogView3（副本） | 解析 0 张图，疑似旧版本存留，**未排查** |

`pdf_path` 指向 `D:\app\zetero\data\storage\<KEY>\*.pdf`，可直接用 pdfium 打开做测量。

### 6.5 视觉 QA（不用开 Zotero）

`%TEMP%\paperloom-preview\` 里有（可能已被清理，需重建）：

- `harness.tsx` + `build-harness.mjs`：把真实 `App` 挂载进 shadow root（假 controller），
  用来量布局（例如侧边栏 280px 时按钮溢出）。
- `_preview_reading.py`：取真实 segments + 真实 `SHADOW_CSS`，用 pdfium 裁图，
  生成独立 HTML。`python -m http.server 23152` 打开截图。
- 各类一次性诊断脚本（`_appvis.py` 拼图、`_audit3.py` 墨迹审计等）——**没有进仓库**，
  需要时按第 7 节重新写。

---

## 7. 验证方法论（本项目最重要的经验）

用户报的 bug 几乎都是「某篇真实论文上看起来不对」。凭函数返回值判断会**反复误判**。
下面这套流程是被验证有效的，请沿用。

### 7.1 先确认用户在说哪一层

阅读视图（`MarkdownReading`）、版式叠层（`BilingualView` layout=overlay）、
PDF 原文是三套不同的渲染。把用户截图里的文字去 `segments` 表里比对，
能立刻确定是哪一层出的问题。

### 7.2 对着真实数据测量，不要猜

**图片类问题**（`figures.py`）的诊断套路：

1. 从 SQLite 读该文档的 segments（`kind='figure'` 的 bbox + 相邻文本块）。
2. 用 `pdfium` 渲染整页，在**裁剪框内的行/列**统计深色像素 → 判断是否空白。
3. 在**裁剪边外**的窄条里统计：「贴着边的那一行有墨，且边外同一行也有墨」
   → 图形在继续，说明被切断。
4. **关键是第 3 步只看窄条**。整页扫描会大量误报（"下方缺 350pt" 其实只是正文）。

**文字/段数类问题**：直接 `SELECT kind, count(*) GROUP BY kind`，再看
`COUNT(*) FILTER (kind IN (...))`，把界面上每个数字的来源对出来。

**几何参数的三条实测数字**（来自真实论文，改阈值前先复测）：

| 间距 | 实测 |
| --- | --- |
| 题注 → 它的图 | 4–11pt |
| 图 → 下一个对象 | 7–21pt |
| 同一表格的行间 | 3–5pt |
| 多子图内部空白 | **7–21pt（与「对象之间」重叠，所以不能用墨迹分段）** |

### 7.3 一定要「看」结果

数字对了不等于图片对。把裁出来的区域**渲染成一张拼图**然后看图
（`view_image`）是唯一能发现「虽然墨迹覆盖率正常，但框进来的其实是上面那张表」
的方法。MINIMA 附录的 A5/A6/A7 就是这样确认的。

### 7.4 回归测试只钉住「已经踩过的坑」

每个修过的真实 bug 都加一条带注释说明**为什么**的测试
（例如 `test_narrow_outer_cells_are_included_in_the_crop` 里写明了 +9pt 的来历）。
测试里不要断言「恰好等于某个阈值」，要断言**不变量**
（"必须包含 520 处的单元格" 而不是 "右边必须等于 532"）。

### 7.5 改完跑什么

| 改了什么 | 必跑 |
| --- | --- |
| `pdf/figures.py`、`pdf/ink.py` | `pytest service/tests/test_figures.py -q` + 真论文拼图目视 |
| `pdf/extract.py` 的 `_classify` | `test_classification.py` + 全库 kind 分布前后对比 |
| `db.py` 迁移 | `test_migrations.py`（从零重放）+ **真的重启一次服务** |
| `counts.ts` 或 `translate.is_translatable` | 两边一起改 + `plugin/test/counts.test.mjs` |
| `styles.ts` | `node esbuild.config.mjs` 后**目视**（它是模板字符串） |
| 任何插件代码 | 必须重启 Zotero 才算验证，或先用 §6.5 的 harness |

---

## 8. 已知问题与未完成

### 8.1 推送未完成（P1，一行命令）

本地 `7f8db84` 领先 origin `8b3d926` **1 个提交**。推送时 GitHub 443 连不上，
重试 3 次均 `Failed to connect to github.com:443`。网络恢复后：

```powershell
cd D:\document\PaperLoom; git push; git rev-parse --short HEAD; git rev-parse --short origin/main
```

### 8.2 工作区有 4 个文件的未提交改动（**纯格式化**）

`extract.py` / `figures.py` / `test_classification.py` / `test_figures.py`，
`git diff` 全部是行宽重排（把一个多行调用合并、或把一个长行拆开、删掉文件末尾空行），
**无逻辑变化**，251 测试仍全绿。可以直接 `git add -A && git commit -m "chore: reformat"`。

### 8.3 图片「多含」而非缺失（3 处，已知，**不要贸然再调**）

MINIMA 上这几张框多了内容：

| 位置 | 现象 | 已知原因 |
| --- | --- | --- |
| p12 `Figure A2` | 把上一张图（A2 的 (a)(b)）一起框进来；`Table A1` 含下方正文 | 中间那条题注**pdfminer 没提取出来**，于是"上方无文字"退化为扩到页边 |
| p14 `Figure A4` | 含上方表格 | 题注与上方表格仅隔 20.7pt，与「图内子图间距」量级接近 |
| p15 `Table A5` | 显示的是上方那张表 | 上下两个表相邻（题注在其间） |

再收紧会开始切完整图（见 §5.4 的墨迹分段否决记录）。
**真正的根治方向**是修 `_lift_inline_labels` / `_join_broken_segments` 让那条漏掉的
题注被提取出来，而不是继续调几何阈值。

### 8.4 文档已过期（P2，纯文字工作）

| 文件 | 过期之处 |
| --- | --- |
| `README.md` 的「验证状态」 | 写「157 项」；实际 251 + 105 |
| `README.md` 功能表 | 仍标注 v0.1.3 / v0.1.4，未提图片裁切、划词、附录图、counts 统一 |
| `docs/TESTING.md` | 写 `227 passed`、`selection 20`，且漏了 `counts.test.mjs` |
| `CHANGELOG.md` 的 `[Unreleased]` | 只有划词/选择控件/选页三节；图 11 与 v12 的两次修复、counts 统一都没写 |

### 8.5 未验证的功能

- **BabelDOC 排版 PDF**：本机未安装，代码路径（`pdf/babeldoc.py`）只有单测，无真机验证。
- **图内文字重绘**：未实现（README 标 ⛔）。
- **需要鼠标操作的交互细节**（拖拽调宽、划词手势）：只能靠用户在真实 Zotero 里试。

### 8.6 审计工具的坑（给接手者避雷）

`_audit3.py` 那类「spill 审计」会把**表格上下方的正文**误判为「图形在继续」，
所以它报的 `cut=47` 不能当结论（MINIMA 17 张里只有 1 张真被切过）。
判定只能靠：**框内墨迹覆盖率**（发现空白框）+ **目视拼图**（发现框多了）。
两者结合才可靠。

---

## 9. 下一步路线

以下 8 项来自用户侧的路线清单（**仅标题，实施细节未与本机代码逐条核对**）：

- [ ] 统一 Base URL 规范化与测试（`urls.py` 已有相关代码，先读再动）
- [ ] 译文生成配置标识与旧译文识别（`translation_config.py` 已有 `diff_reasons`）
- [ ] BabelDOC 子进程管理与产物校验（`_validate_pdf` 已有雏形）
- [ ] 阅读状态防抖合并与回归测试（`controller.ts` 的 reading state 写入）
- [ ] 图文双语视图与坐标联动
- [ ] 测试超时守卫与停滞定位
- [ ] Windows 安装与交付包改进（`scripts/install_service.ps1`）
- [ ] 文档、版本与打包发布（正好对应 §8.4）

除此之外，按优先级建议先做：

1. **推送**（§8.1）与**提交格式化**（§8.2）—— 一分钟的事。
2. **修那条漏提取的题注**（§8.3 的根因），可同时消掉 MINIMA 上两处「多含」。
3. **更新文档**（§8.4），避免下一个人重读过期数字。

---

## 10. 上手 checklist（新智能体照做）

1. 读 §1 的三条铁律、§5 的决策清单。**不要**在没有理由的情况下重构 `figures.py`。
2. `.\scripts\check.ps1` —— 确认基线全绿（应为 251 + 105）。
3. `git log --oneline -8` + `git status` —— 确认 HEAD `7f8db84`、有无未提交改动。
4. 看一眼 §8 的已知问题，避免把「已知且刻意保留」当成 bug 去"修"。
5. 要改解析/几何：先按 §7.2 写一个一次性诊断脚本（放 `%TEMP%`，**不要进仓库**），
   拿 `eecb49c7d1ca8c1c`（MINIMA）当基准，改前后都用拼图目视。
6. 改完 `PARSER_VERSION` +1、加一条说明原因的回归测试、跑 `check.ps1`。
7. 提交信息按仓库风格写「为什么」而不是「改了什么」
   （例：`Find the pictures that were never inserted, and let text be selected`）。

---

## 11. Windows / 终端踩坑清单（血泪，逐条都踩过）

| 症状 | 原因 / 对策 |
| --- | --- |
| 命令「成功」但没有任何输出 | PowerShell 经常吞输出（尤其经管道）。**重定向到文件再 `Get-Content`**，或用 async 模式读 idle 快照 |
| 终端一直回 `>>` | 有未闭合的引号/括号，shell 在等续行。**开新终端**，别试图 `"` 补 |
| `cmd` / `powershell.exe` 突然 "not recognized" | 该终端会话的 PATH 丢了。开新终端 |
| 中文/重定向后文件是乱码或开头有 `ï»¿` | `Set-Content -Encoding UTF8` 会加 BOM，破坏 JSON。用 Python 写文件，或事后剥 `\xef\xbb\xbf` |
| `npx` / `npm` 报 "running scripts is disabled" | 执行策略限制。用 `cmd /c "npm.cmd ..."` 或直接 `node node_modules/.../tsc` |
| `git commit -F -` 无反应 | PowerShell 不支持 heredoc。先把提交信息写进文件再 `-F 文件` |
| ruff 报 `os error 2` / pytest 找不到文件 | 相对 `cd` 落错目录。**用绝对路径** `cd /d D:\document\PaperLoom\...` |
| `plugin/src/ui/styles.ts` 编译报 TS1005 | 那是模板字符串，**任何地方都不能出现反引号**，注释里也不行 |
| 改了插件但界面没变 | 需要重启整个 Zotero；确认 `plugin/content/plugin.js` 时间戳已更新 |

---

## 附：一次性诊断脚本的最小骨架（复制即用）

```python
# 放到 %TEMP%\paperloom-preview\ 下，不要提交
import json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, r"D:\document\PaperLoom\service")

import pypdfium2 as pdfium
from paperloom_service.pdf import figures as F
from paperloom_service.pdf.ink import provider as ink_provider

DB = Path.home() / "AppData/Roaming/PaperLoom/paperloom.sqlite"
DOC = "eecb49c7d1ca8c1c"          # MINIMA：图最多，回归首选

con = sqlite3.connect(DB)
pdf_path = con.execute("SELECT pdf_path FROM documents WHERE id=?", (DOC,)).fetchone()[0]
rows = con.execute(
    "SELECT id, page, kind, text, bbox FROM segments "
    "WHERE document_id=? AND kind != 'figure' ORDER BY page, ordinal", (DOC,)
).fetchall()
con.close()
segments = [{"id": r[0], "page": r[1], "kind": r[2], "text": r[3], "bbox": json.loads(r[4])}
            for r in rows]

pdf = pdfium.PdfDocument(pdf_path)
sizes = {i + 1: tuple(float(v) for v in pdf[i].get_size()) for i in range(len(pdf))}
pdf.close()

found = F.detect_figures(segments, sizes, ink=ink_provider(pdf_path))
for f in found:
    print(f["page"], f["text"], f["bbox"])
```

> 注意：`detect_figures()` 必须显式传 `ink=`，否则走纯文字几何（会少很多图）。
