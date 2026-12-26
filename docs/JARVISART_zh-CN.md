# JarvisArt Local GGUF：部署、模型和连接说明

JarvisArt 是独立项目；AI Lightroom 通过 localhost 连接你已有的本地运行时，将支持的调色参数应用到当前照片。代码、运行时和权重不随本应用分发。

## 1.3 如何检查调色结果

本地模型建议参数，软件按参数渲染。遇到相机绝对值和 JPEG 相对值同时出现时，优先使用相对色温与色调。后续编辑会附带非默认参数，模型没指定的 HSL 分量继续保留。这是本地近似转换，无法保证和 Adobe 显影完全一致。PointColors 等不支持的操作会单独列出。

要只调局部，先选蒙版，再到 AI 助手勾选**只调整**。即使桥接服务只返回全局设置，软件也只把兼容的基础参数写入选中图层。结果偏轻或偏重时，拖动画布下的力度条，无需再次推理。本地桥接推理请求超时为 600 秒，不含启动准备，不改变云端设置，失败不自动重试。[详见 1.3 操作说明](RELEASE_1_3.md)。

## 1. 先确认许可证和硬件

请先阅读 [JarvisArt 官方仓库](https://github.com/LYL1015/JarvisArt) 与 [官方模型页](https://huggingface.co/JarvisArt/JarvisArt-1208)。官方仓库说明 JarvisArt 的权重、推理代码和相关资料按照其非商业许可证提供；商业使用需要向官方申请许可。

模型不是一个小插件。下载前请确认：

- 有足够的磁盘空间给权重、缓存和临时结果；
- 有可用的 NVIDIA CUDA GPU，或准备接受很慢的 CPU / offload 推理；
- 能接受官方环境可能更适合 Linux/WSL/服务器而不是普通 Windows 桌面机；
- 已经确认服务端口没有被其他程序占用。

AI Lightroom 不会下载或分发你的量化权重。你可以连接自己已经验证可用、并有使用权限的 GGUF / llama.cpp 本地运行时；不要把它误标为项目随附的官方权重。

## 2. 官方、可复现的最小验证：生成 `.lrtemplate`

官方 [Batch Inference Guide](https://github.com/LYL1015/JarvisArt/blob/main/docs/README_Inference.md) 把 Basic 模式定义为“仅生成 Lightroom 预设”。这条路线最适合先验证模型输出是否正确。

1. 克隆官方仓库，创建 Python 3.11 Conda 环境，安装 `envs/requirements_demo.txt`。
2. 按官方指南下载它指定的 `JarvisArt-preview` 权重到 `checkpoints/pretrained/JarvisArt-preview`，并确保配置中的 `model_name_or_path` 指向这个目录。
3. 启动 `llamafactory-cli api src/inference/config/qwen2_vl.yaml`，官方示例端口为 `8002`。
4. 在输入目录的每个子目录放入 `before.jpg` 或 `before.png` 和 `user_want.txt`。
5. 执行 `python inference.py --image_path <输入目录>`。
6. 看到 `output_image.lrtemplate` 后，用 Lightroom Classic 的 **Develop → Presets 面板加号 → Import Presets** 导入。

请以官方原文为准；上游更新命令、模型 ID、环境依赖或许可时，本项目不会静默替你改写上游流程。

## 3. AI Lightroom 的本地连接接口

AI Lightroom 的 **JarvisArt Local GGUF** 不是通用的“模型文件选择器”，而是一个 localhost 客户端。选择 **Local GGUF** 后，它会：

1. 检查 `http://127.0.0.1:8765/health`；
2. 只有健康检查返回 `status=ok` 和 `model_status=online` 才显示 Ready；
3. 将缩小的 JPEG 预览临时写入本机；
4. `POST /develop_settings`，提交 `photo_path` 和用户 `prompt`；
5. 读取返回的 Lightroom Lua 参数，映射仅限当前渲染器支持的参数；
6. 删除临时预览文件。

原图不会离开电脑；本地请求不消耗云端 API 预算。未知或当前不支持的 Lightroom 参数会在应用中显示为“未支持”，不会被伪装成已应用。

支持映射的操作包括现有渲染器的明暗、HSL、RGB/通道曲线、细节/降噪、暗角/颗粒、去色边、几何、校准及色彩分级。程序只解析 Lua 数据，不执行 Lua。无效响应或没有可用操作的方案不会显示为成功编辑。Adobe 专有镜头配置文件、Lens Blur、Point Color、Generative Remove 不由当前渲染器复现；原生局部蒙版还取决于独立 bridge 返回的能力。

## 4. 如何在应用中设置

1. 打开 **文件 → 设置 → AI 服务**。
2. Provider 选 **JarvisArt Local GGUF**。
3. 运行模式选 **Local GGUF（主力本地推理）**，不要选 Mock；Mock 仅供开发界面和事务流程验证，软件会阻止它执行真实调色，因为它不会分析照片。
4. **JarvisArt 根目录**填写包含 `scripts/launch_services.ps1` 的本地桥接服务目录；若没有这个启动器，应用不会猜测或篡改你的官方安装。
5. Endpoint 保持 `http://127.0.0.1:8765`，除非你的桥接服务明确使用其他本机端口。
6. 点击 **启动 JarvisArt**，等待状态变为 **Ready**。
7. 打开照片，切换右侧 **AI 助手**页输入要求，按 `Ctrl+Enter`。请求期间禁止冲突编辑，通过校验的方案作为一个完整撤回事务应用。Local GGUF 的“自动”预览质量默认为高清（最长边默认 3072 px）；可在 **文件 → 设置 → 性能与导出**改成低清或指定 AI 发送质量。
8. 按 `C` 打开可拖动左右对比，检查结果后继续手动或文字微调。拖动预览由性能模式决定（默认平衡 1280 px、省电 768 px、精细交互 1600 px），不会降低 AI 的独立发送尺寸。

## 5. 与 Lightroom Classic 插件共用本地服务

Lightroom Classic 插件可以与 AI Lightroom 共用同一个 localhost JarvisArt bridge。推荐让两个客户端连接同一套根目录和 endpoint，而不是各自重复启动第二份模型进程。这样可以减少端口冲突，也避免重复占用显存。

如果 Lightroom Classic 插件已经配置为在打开 Lightroom 时自动启动 bridge，只要 `/health` 已经显示 Ready，AI Lightroom 就可以直接连接该服务；反过来，如果 bridge 由 AI Lightroom 先启动，兼容的 Lightroom 插件也可以复用同一个 endpoint。

退出 AI Lightroom 会保留本地服务运行，因此不会打断 Lightroom Classic 对共享 bridge 的使用。需要停止时，在 **文件 → 设置 → AI 服务**中主动点击**停止并释放显存**；该按钮只停止当前应用实例自己启动的服务。Lightroom Classic、手动脚本或其他程序拥有的服务不会被它关闭。

Lightroom Classic 中插件菜单放在哪里、是否能在 Develop 界面直接调用，以及给插件绑定什么快捷键，都属于 Lightroom 插件自身的配置范围，不需要修改 AI Lightroom 的 Provider 设置。

## 6. 状态解释

| 状态 | 意义 | 下一步 |
| --- | --- | --- |
| Offline Mock Test | 固定离线测试数据，绝不会读取或分析照片 | 切换到 Local GGUF 或云端 Provider。 |
| Offline | 没找到根目录或本地服务未启动 | 检查启动器路径、端口和服务日志。 |
| Loading | 服务已启动但模型尚未就绪 | 等待模型加载；不要重复点击发送。 |
| Ready | 健康检查通过 | 可发送一张照片的调色请求。 |
| Error / timeout | 服务启动或推理失败 | 查看服务日志、显存、端口占用和模型路径。 |

## 7. 常见误区

- **把官方 `8002` 端口直接填入 AI Lightroom**：不可行。官方 API 与本应用的 `8765 /develop_settings` 本地桥接接口不同。
- **只下载 `JarvisArt-1208` 就点“启动”**：不可行。权重还需要符合官方或桥接服务要求的推理运行时。
- **看到 Mock 返回方案就以为模型已跑通**：不对。Mock 从不加载模型，也不会分析照片；当前版本会直接阻止它对真实照片执行固定演示方案。
- **要求应用导入任何第三方量化文件**：当前发布版不把第三方量化权重作为官方部署路径。
- **AI Lightroom 和 Lightroom Classic 各自启动一份 bridge**：通常没有必要。先确认是否能共用同一个健康的 localhost 服务。

## 8. 提交问题时需要的安全信息

可提供：Provider 状态、模型名、端口、脱敏后的 `/health` JSON、最近 100 行启动日志、GPU 显存错误、应用的错误详情。不要提供：API Key、完整照片、Windows 凭据导出、完整的用户目录。

## 9. 效果示例：克制的电影感航拍调色

<p align="center">
  <img src="assets/jarvisart-local-before-after.jpg" width="800" alt="JarvisArt Local 航拍照片前后对比：上方原图，下方调整结果">
  <br>
  <em>上：原图。下：本地 JarvisArt 调整结果。</em>
</p>

**使用的提示词：**

> 把这张照片调成冷峻、硬朗、低饱和的电影感。整体稍微压暗，加强地表纹理和道路层次，白色主体保持清晰，不要过度 HDR。

该请求刻意同时写清了视觉方向和约束：既要求冷峻、硬朗的低饱和氛围及更强的地表/道路层次，也要求白色主体保持可辨识，并明确避免夸张 HDR。结果是更暗、更克制、道路与地表分离更明显的调色；它不改变构图，也不会凭空生成内容。

对应英文提示词：

> Give this image a cool, hard-edged, low-saturation cinematic look. Darken it slightly overall, strengthen terrain texture and road separation, keep the white subject clear, and avoid excessive HDR.

## 10. 应用内界面示意

<p align="center">
  <img src="assets/jarvisart-local-interface.png" width="1000" alt="AI Lightroom 界面：编辑历史、调整参数、JarvisArt Local 状态和自然语言提示区">
  <br>
  <em>建议工作流：查看结果、细化提示词，再通过历史记录比较方案后决定保留。</em>
</p>

该参考图展示较早的布局。1.1 的输入框位于右侧 **AI 助手**标签页。先查看结果，再提交一条聚焦的后续请求，用历史/撤销或左右对比检查后决定保留。
