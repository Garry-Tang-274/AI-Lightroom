# AI Lightroom

**English · 简体中文** — This primary README is intentionally bilingual. A Chinese-only reading mirror is also available at [README_zh-CN.md](README_zh-CN.md).

**中英双语** — 本主 README 采用逐节中英对照；如需只阅读中文，也可使用 [README_zh-CN.md](README_zh-CN.md)。

<p align="center">
  <img src="assets/app.png" width="128" alt="AI Lightroom app icon / AI Lightroom 应用图标">
</p>

AI Lightroom is a Windows desktop photo editor for non-destructive traditional adjustments and optional natural-language AI colour-grading plans. The local renderer applies supported parameters, HSL, curves, masks, and watermarks; it does not redraw or generate a replacement photograph.

AI Lightroom 是一款 Windows 桌面照片编辑器，提供非破坏性的传统调色与可选的自然语言 AI 调色方案。本地渲染器只应用支持的参数、HSL、曲线、蒙版和水印；不会重绘或生成一张替代照片。

![AI Lightroom interface / AI Lightroom 界面](docs/assets/application-shell.png)

**Start here / 使用入口:** [Windows release](https://github.com/Garry-Tang-274/AI-Lightroom/releases/latest) · [Edit a sunset series / 同一场日落，三张照片](docs/EDITING_WORKFLOWS.md) · [中文指南](docs/GETTING_STARTED_zh-CN.md)

**1.3.0 — Photographic processing.** Try the four local looks on your own photo, tune the amount from 0 to 150%, and compare with `C`. Pick neutral gray with `W` or check clipping with `J`. New photos use the revised tone, colour and detail controls; restored older sessions keep their original processing. [What's new and how to compare](docs/RELEASE_1_3.md).

**1.3.0 — 摄影处理。** 在左侧试四种根据当前照片计算的调色方向，下方调节 0–150% 力度，按 `C` 对比。`W` 取灰校正白平衡，`J` 检查高光与黑位。新照片默认使用新版明暗、色彩与细节处理，旧记录保留原效果。[新功能与对比教程](docs/RELEASE_1_3.md)。

## Features / 功能

- One-click Natural, Soft Portrait, Clear Landscape and Cool Documentary looks run locally without a model. Switch directly to compare alternatives without stacking them. Use the amount slider after a look, recipe or AI edit.<br>
  一键调色包含自然校正、柔和人像、通透风光和冷峻纪实，无需模型。直接切换可比较不同方案，不会重复叠加。调色方向、配方和 AI 编辑都能调节本次力度。
- Select a mask, check **只调整 / Only this mask** in AI Assistant, and ask for a local correction. Compatible controls are scoped locally; unrelated edits are skipped and listed, even when a model only offers global parameters.<br>
  选中蒙版后，在 AI 助手勾选**只调整**，再提出局部要求。即使模型只给全局参数，软件也只把兼容部分应用到该选区，并列出跳过项。
- Background JPG/PNG loading, multi-select/drag-and-drop photo sets, per-photo edit/history recovery, zoom, histogram, draggable before/after comparison, and focus mode.<br>
  支持 JPG/PNG 后台载入、多选或拖入照片组、每张照片独立的编辑/历史恢复、缩放、直方图、可拖动的左右对比与专注模式。
- Searchable, collapsible adjustment groups: tone, colour, HSL, curves, grading, detail/noise, effects, optics, geometry, and calibration. Separate **调色 / Adjustments** and **AI 助手 / AI Assistant** tabs give each workflow room.<br>
  参数按明暗、色彩、HSL、曲线、分级、细节/降噪、效果、光学、几何和校准分组，支持折叠与搜索；右侧**调色**和 **AI 助手**分开显示。
- Changed-value highlighting and filtering, single-parameter reset, grading blending/balance, and persistent named recipes for reusing a look.<br>
  已改参数高亮与筛选、单项复位、分级融合/平衡，以及可跨启动复用的命名调色配方。
- Editable gradient/range masks, brush masks, and non-destructive watermarks with exact size, opacity, and custom-position controls.<br>
  渐变/范围蒙版可修改区域参数；支持画笔蒙版和非破坏性水印，可精确设置水印大小、不透明度与自定义位置。
- Full-resolution JPG/PNG export in the sRGB working colour space, with optional photographic EXIF and available DPI metadata.<br>
  以 sRGB 工作色彩空间全分辨率导出 JPG/PNG，可选择保留或去除摄影 EXIF，并保留可用的 DPI 元数据。
- One shared `EditingPlan` and `EditorState` for manual controls and every AI provider.<br>
  手动控件和所有 AI Provider 共用同一套 `EditingPlan` 与 `EditorState`。
- Provider registry: JarvisArt Local GGUF, Gemini, OpenAI, Qwen/DashScope, DeepSeek text adjustments, Custom OpenAI-compatible API, and Offline Mock.<br>
  Provider 注册表包括 JarvisArt Local GGUF、Gemini、OpenAI、Qwen/DashScope、DeepSeek 文本增量、Custom OpenAI-compatible API 与 Offline Mock。
- Cloud safeguards: no automatic retry, one cloud request per user action by default, and a local daily safety limit.<br>
  云端请求不自动重试。默认每次操作最多请求一次，另有本地每日安全上限。

## Installation / 安装

Download the Windows x64 installer or ZIP from the GitHub Releases page. The installer is the easiest option; for the ZIP, extract the **whole** archive and run `AI Lightroom.exe`. No AI account is required for manual editing.

从 GitHub Releases 下载 Windows x64 安装包或 ZIP。安装包最省事；使用 ZIP 时必须完整解压后再运行 `AI Lightroom.exe`。仅使用手动编辑不需要 AI 账号。

For source setup, see [Installation / 安装与源码运行](docs/INSTALLATION.md) and [Building / Windows 打包](docs/BUILDING.md). Beginner guides are available in [English](docs/GETTING_STARTED.md) and [简体中文](docs/GETTING_STARTED_zh-CN.md).

源码环境请参阅[Installation / 安装与源码运行](docs/INSTALLATION.md)和[Building / Windows 打包](docs/BUILDING.md)。新手完整指南提供[英文版](docs/GETTING_STARTED.md)和[简体中文版](docs/GETTING_STARTED_zh-CN.md)。

## Quick start / 快速开始

1. Use `Ctrl+O` to select one or more JPG/PNG files, or drag several into the app. Use the canvas-title arrows or `Alt+←` / `Alt+→` to move through the set; click its counter to jump to a photo.<br>
   用 `Ctrl+O` 多选 JPG/PNG，或拖入多张照片。通过画布标题栏箭头或 `Alt+←` / `Alt+→` 切换，点击照片计数可直接跳转。
2. In **调色 / Adjustments**, search by Chinese/English name or enable **仅看已调整 / Changed only**. Use each value's reset button to restore its default; masks and watermarks stay on the left. Save a reusable look from the toolbar's **配方 / Recipes** menu.<br>
   在**调色**页按中英文名称搜索，或勾选**仅看已调整**。每个数值旁的复位按钮恢复该项默认值；蒙版和水印仍在左侧。需要复用风格时，从工具栏**配方**菜单保存。
3. Press `C` for a draggable before/after split, then export with `Ctrl+S` or `Ctrl+Shift+S`. Export refuses all originals in the current photo set and writes a separate full-resolution result.<br>
   按 `C` 打开可拖动左右对比，再用 `Ctrl+S` 或 `Ctrl+Shift+S` 导出。导出拒绝覆盖当前照片组内的任何原图，另存全分辨率成片。
4. For AI, configure a provider in **文件 → 设置 / File → Settings**, open the right **AI 助手 / AI Assistant** tab, and send with `Ctrl+Enter`.<br>
   使用 AI 时，先在**文件 → 设置**配置 Provider，再切换右侧 **AI 助手**页，用 `Ctrl+Enter` 发送。

Returning to a visited photo in the current set resumes its own edits and history. Opening saved work for the first time still asks whether to restore it. Named recipes persist after closing the app; they reuse tone, HSL, curves, grading, detail, effects, and calibration without copying photo-specific optics, geometry, masks, or watermarks. Applying a recipe is one undo step.

回到当前照片组里已经编辑过的照片时，会继续它自己的编辑与历史；首次打开持久保存的编辑记录，仍会询问是否恢复。命名配方在关闭程序后保留，复用明暗、HSL、曲线、分级、细节、效果和校准，不复制照片专属的光学、几何、蒙版或水印；应用一次配方可一次撤销。

## Preview quality / 预览质量

Use the **Low preview / High preview** button in the toolbar, or **File → Settings → Performance & Export**, to choose the working-preview size. High quality rebuilds a larger local preview; when a visual request is needed, the AI receives a JPEG preview using the independently configured AI image-quality setting.

使用工具栏的**低清预览 / 高清预览**按钮，或进入**文件 → 设置 → 性能与导出**选择工作预览尺寸。高清会重建更大的本地预览；需要视觉分析时，AI 会收到按独立“AI 图像质量”设置生成的 JPEG 预览。

**Settings → Performance & Export → Performance mode** sets the longest edge during a drag: up to 1280 px for **Balanced** (default), 768 px for **Battery** or 1600 px for **Fine interaction**. Complex edits can use a smaller temporary preview. Releasing restores the selected working quality. This does not lower AI input quality or full-resolution export. The 100% canvas view refers to working-preview pixels.

**设置 → 性能与导出 → 性能模式**控制拖动时的预览长边上限：默认**平衡**为 1280 px，**省电**为 768 px，**精细交互**为 1600 px。复杂调色时临时预览可能更小，松手恢复所选质量，不影响 AI 发送质量和全尺寸导出。画布的 100% 指工作预览像素。

- **Automatic / 自动** (default / 默认): cloud providers use low quality to limit transfer and cost; **JarvisArt Local GGUF** uses high quality because it runs locally.<br>
  云端 Provider 使用低清以控制传输量和费用；**JarvisArt Local GGUF** 在本机运行，默认使用高清。
- **Low / 低清**: default maximum edge is 1536 px.<br>
  默认最长边为 1536 px。
- **High / 高清**: default maximum edge is 3072 px; both limits are editable in Settings.<br>
  默认最长边为 3072 px；两个限制都可在设置中修改。
- Incremental text-only requests may intentionally omit an image. This preserves the existing state-aware cost safeguard.<br>
  纯文字增量请求可能有意不再发送图片，以保留基于编辑状态的费用保护机制。

## AI providers / AI Provider

AI Lightroom does not proxy photos or API keys through a project server. Each cloud provider uses the account and key configured by the user.

AI Lightroom 不会通过项目服务器代理照片或 API Key。每个云端 Provider 均使用用户自行配置的账号和密钥。

| Provider / 服务 | Vision / 视觉能力 | Cost & privacy / 费用与隐私 | Notes / 说明 |
| --- | --- | --- | --- |
| JarvisArt Local GGUF | Yes / 是 | Local, no API fee / 本地，无 API 费用 | User-supplied local GGUF bridge; high preview by default. / 用户自备本地 GGUF bridge，默认高清预览。见 [JarvisArt](docs/JARVISART.md)。 |
| Google Gemini | Yes / 是 | Cloud preview, provider quota/cost / 云端预览，服务商额度/费用 | User-configured model ID. / 用户配置模型 ID。 |
| OpenAI | Yes / 是 | Cloud preview, provider cost / 云端预览，服务商费用 | User-configured model ID. / 用户配置模型 ID。 |
| Qwen / DashScope | Yes / 是 | Cloud preview, provider quota/cost / 云端预览，服务商额度/费用 | Default endpoint can be changed. / 可更改默认 endpoint。 |
| DeepSeek | No / 否 | Text + edit state only / 仅文本与编辑状态 | For incremental text edits, not first-pass image analysis. / 用于增量文字调整，不用于首次看图分析。 |
| Custom OpenAI-compatible | User declared / 用户声明 | User configured / 用户配置 | Base URL, key, model, optional organization and safe custom headers. / Base URL、密钥、模型、可选组织与安全自定义 header。 |
| Offline Mock / JarvisArt Mock | Fixture / 固定样例 | Local, free / 本地免费 | Development-only; it cannot inspect a photograph and is blocked from real editing. / 仅供开发；无法看图，且被禁止用于真实编辑。 |

### JarvisArt Local / JarvisArt 本地运行

JarvisArt Local GGUF is an optional, user-supplied localhost runtime and is not included in this repository or release. AI Lightroom connects only to its local bridge and sends a temporary local preview over loopback. It defaults to the high-quality size; this can be changed in Settings. The GGUF, llama.cpp runtime, and any model license remain separate. See [JarvisArt Local / JarvisArt 本地说明](docs/JARVISART.md).

JarvisArt Local GGUF 是可选、由用户自备的 localhost 运行时，不随本仓库或 Release 分发。AI Lightroom 只连接其本地 bridge，并通过 loopback 发送临时本地预览。默认使用高清尺寸，可在设置中修改。GGUF、llama.cpp 运行时及模型许可证均保持独立。详见 [JarvisArt Local / JarvisArt 本地说明](docs/JARVISART_zh-CN.md)。

#### Example: a restrained cinematic aerial grade / 示例：克制的电影感航拍调色

<p align="center">
  <img src="docs/assets/jarvisart-local-before-after.jpg" width="800" alt="JarvisArt Local before and after aerial road grade: original above, edited result below / JarvisArt Local 航拍道路前后对比：上方原图，下方调整结果">
</p>

Top: original. Bottom: the locally applied result. The request was: “Give this image a cool, hard-edged, low-saturation cinematic look. Darken it slightly overall, strengthen terrain texture and road separation, keep the white subject clear, and avoid excessive HDR.”

上方为原图，下方为本地应用后的结果。使用的提示词是：“把这张照片调成冷峻、硬朗、低饱和的电影感。整体稍微压暗，加强地表纹理和道路层次，白色主体保持清晰，不要过度 HDR。”

This is a useful example of a specific photographic direction with a preservation constraint, rather than a generic “make it better” request. The full prompt, interface reference, and interpretation are in [JarvisArt Local](docs/JARVISART.md).

这展示了如何同时给出明确的摄影方向和保护条件，而不是笼统地要求“修得更好”。完整提示词、界面示意和结果解读见 [JarvisArt Local](docs/JARVISART_zh-CN.md)。

### Custom API / 自定义 API

Choose **Custom / OpenAI-compatible API** in Settings and supply a Provider Name, Base URL, API Key, and Model ID. Vision and structured output switches are declarations by the user; only enable capabilities the target service actually supports. The app rejects custom `Authorization` headers so API keys remain in Windows Credential Manager. See [Custom API](docs/CUSTOM_API.md).

在设置中选择 **Custom / OpenAI-compatible API**，并填写 Provider Name、Base URL、API Key 和 Model ID。Vision 与 structured output 开关是用户声明；只启用目标服务真实支持的能力。应用拒绝自定义 `Authorization` header，使 API Key 保持在 Windows Credential Manager 中。见[自定义 API](docs/CUSTOM_API_zh-CN.md)。

## Privacy and cost / 隐私与费用

- The editor works with no API key.<br>
  不配置 API Key 也可完整使用编辑器。
- Cloud requests can include your instruction, editing state and recent edit history. Visual requests add a size-limited JPEG preview, not the original file. Some text adjustments skip the image.<br>
  云端请求可能包含指令、编辑状态和近期编辑记录。视觉请求另附尺寸受限的 JPEG 预览，不发送原始文件。有些文字增量调整不附图片。
- Real local JarvisArt and Offline Mock do not use the cloud budget manager. Mock is a blocked development fixture, not an image-analysis option.<br>
  真实本地 JarvisArt 与 Offline Mock 不使用云端预算管理器。Mock 是被阻止的开发固定样例，不是图像分析选项。
- API keys are stored separately in Windows Credential Manager (environment variables can override them), never in project configuration, logs, release packages, or source control.<br>
  API Key 单独存储在 Windows Credential Manager 中（可由环境变量覆盖），绝不写入项目配置、日志、发布包或版本控制。
- If you enable reinspection, the model can request one additional check with an updated preview. A cancelled request may still be billed.<br>
  开启复检后，模型可额外请求一次检查，并附上更新后的预览。取消已发出的请求仍可能计费。
- AI shows the observed processing stage and elapsed time, not a guessed completion percentage. Cancelled results are not applied; a local model may continue running until its current request finishes.<br>
  AI 显示实际处理阶段与已用时间，不猜测完成百分比。取消后不应用结果；本地模型可能仍会继续执行已经发出的请求。
- Before sharing a photo, use **Settings → Performance & Export → Export EXIF** to turn off **保留拍摄信息（可能含 GPS 位置） / Keep photographic information (may include GPS)**. It is enabled by default; disabling it omits photographic EXIF, including GPS, from new exports.<br>
  分享照片前，可在**设置 → 性能与导出 → 导出 EXIF**取消**保留拍摄信息（可能含 GPS 位置）**。默认开启；关闭后，新导出的照片不携带摄影 EXIF，包括其中的 GPS。

## Keyboard shortcuts / 键盘快捷键

| Shortcut / 快捷键 | Action / 操作 |
| --- | --- |
| `Ctrl+O` | Open one or multiple photos / 打开一张或多张照片 |
| `Alt+←` / `Alt+→` | Previous / next photo in the current set / 当前照片组上一张 / 下一张 |
| `Ctrl+S` / `Ctrl+Shift+S` | Export / Export as / 导出 / 另存为 |
| `Ctrl+Z` | Undo / 撤回 |
| `Ctrl+Y` or `Ctrl+Shift+Z` | Redo / 重做 |
| `\` or hold **Original** | Before/after / 原图对比 |
| `C` | Draggable before/after split / 可拖动左右对比 |
| `W` | Neutral gray picker; Esc cancels / 白平衡取灰，Esc 取消 |
| `J` | Preview highlight and black clipping / 预览高光与纯黑警示 |
| `Ctrl+Tab` | Toggle focus mode / 切换专注模式 |
| `F` / `1` | Fit / 100% / 适合窗口 / 100% |
| `Ctrl+,` | Settings / 设置 |
| `Ctrl+Alt+C` / `Ctrl+Alt+V` | Copy / paste adjustments / 复制 / 粘贴调整 |
| Mouse wheel / 鼠标滚轮 | Zoom image; sliders ignore the wheel / 缩放图像；滑块不响应滚轮 |
| `Ctrl+Enter` | Send AI request / 发送 AI 请求 |
| `Enter` | New line in AI prompt / 在 AI 提示词中换行 |

## Documentation / 文档

- [1.3 release notes / 1.3 发布说明](docs/RELEASE_1_3.md) · [1.2 release notes / 1.2 发布说明](docs/RELEASE_1_2.md) · [Paired renderer benchmark / 渲染器配对实测](docs/benchmarks/README.md)
- [Getting started / 新手指南](docs/GETTING_STARTED.md) · [中文新手完整指南](docs/GETTING_STARTED_zh-CN.md)
- [Installer guide / 安装包说明](docs/INSTALLER.md) · [中文安装包说明](docs/INSTALLER_zh-CN.md)
- [User guide / 使用指南](docs/USER_GUIDE.md) · [中文使用指南](docs/USER_GUIDE_zh-CN.md)
- [AI providers / AI Provider](docs/AI_PROVIDERS.md) · [AI Provider 中文说明](docs/AI_PROVIDERS_zh-CN.md)
- [JarvisArt Local / JarvisArt 本地说明](docs/JARVISART.md) · [中文部署与连接说明](docs/JARVISART_zh-CN.md)
- [Custom API / 自定义 API](docs/CUSTOM_API.md) · [自定义 API 中文说明](docs/CUSTOM_API_zh-CN.md)
- [Provider development / Provider 开发](docs/PROVIDER_DEVELOPMENT.md) · [Provider 开发中文说明](docs/PROVIDER_DEVELOPMENT_zh-CN.md)
- [Architecture / 架构](docs/ARCHITECTURE.md) · [中文架构说明](docs/ARCHITECTURE_zh-CN.md)
- [Troubleshooting / 故障排除](docs/TROUBLESHOOTING.md) · [故障排除中文说明](docs/TROUBLESHOOTING_zh-CN.md)
- [Changelog / 更新日志](CHANGELOG.md) · [中文更新日志](CHANGELOG_zh-CN.md)
- [Contributing / 贡献指南](CONTRIBUTING.md) · [中文贡献指南](CONTRIBUTING_zh-CN.md)
- [Security / 安全政策](SECURITY.md) · [中文安全政策](SECURITY_zh-CN.md)
- [Code of Conduct / 行为准则](CODE_OF_CONDUCT.md) · [中文行为准则](CODE_OF_CONDUCT_zh-CN.md)

## Roadmap and limitations / 路线图与限制

This release supports JPG/PNG, not a RAW workflow. Local semantic masks are conservative OpenCV analysis rather than a large segmentation model. JarvisArt's current localhost bridge returns global Lightroom parameters; unsupported native Lightroom operations remain visible and are never silently applied. See the [CHANGELOG](CHANGELOG.md) for the release scope.

当前版本支持 JPG/PNG，而非 RAW 工作流。局部语义蒙版采用保守的 OpenCV 分析，不是大型分割模型。JarvisArt 当前 localhost bridge 返回全局 Lightroom 参数；尚不支持的原生 Lightroom 操作会明确显示，绝不会被悄悄伪装为已应用。发布范围见 [CHANGELOG](CHANGELOG.md)。

## License and credits / 许可证与致谢

AI Lightroom source code is released under the [MIT License (authoritative English text)](LICENSE); a [Chinese reference translation](LICENSE_zh-CN.md) is provided for convenience. Third-party notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). JarvisArt and its model are separate optional components governed by their own license; this project does not redistribute either one. AI Lightroom is not affiliated with or endorsed by Adobe.

AI Lightroom 源代码采用 [MIT License（具法律效力的英文原文）](LICENSE)，并提供便于阅读的[中文参考译文](LICENSE_zh-CN.md)。第三方说明见 [THIRD_PARTY_NOTICES_zh-CN.md](THIRD_PARTY_NOTICES_zh-CN.md)。JarvisArt 及其模型是受自身许可证约束的独立可选组件，本项目不重新分发其中任何一个。AI Lightroom 与 Adobe 没有隶属或认可关系。
