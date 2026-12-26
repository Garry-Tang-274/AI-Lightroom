# AI Lightroom 1.3.0 — Photographic processing / 摄影处理

Open a JPG or PNG and compare the four thumbnails in **调色与历史**. These are local adjustments calculated from the current frame. No model, API key, subscription or upload is required.

打开 JPG 或 PNG，在**调色与历史**里比较四张缩略图。软件按当前画面在本地计算参数，不需要模型、API Key 或订阅，也不会上传照片。

![Cool Documentary, split view at 110% / 冷峻纪实 110% 的左右对比](assets/application-shell.png)

## First edit / 第一次试修

| Goal / 目标 | Try / 建议起点 |
| --- | --- |
| Correct a flat picture / 改善灰平画面 | **自然校正 · Natural** — balances midtones and contrast without forcing night scenes or snow to middle gray. 根据中间调和反差调整，保留夜景或雪景本来的明暗倾向。 |
| Soften fine detail / 柔化细节 | **柔和人像 · Soft Portrait** — reduces aggressive surface contrast; no face reshaping or skin replacement. 轻减表面反差，不改脸型、不替换皮肤。 |
| Separate distant layers / 拉开远近层次 | **通透风光 · Clear Landscape** — adapts haze, colour and texture to the photo. 根据画面的灰雾、色彩和纹理调整。 |
| Darken and mute / 压暗、收色 | **冷峻纪实 · Cool Documentary** — subdued colour, cooler shadows and a little warmth in the lights. 降低饱和度，暗部略冷，亮部保留少量暖色。 |

Switch between tiles before any other edit to compare them from the same starting point. After a look, recipe or AI edit, drag **力度 / Amount** below the canvas. At 0% you get the prior edit; 100% is the proposal. Up to 150% extends supported values within their bounds. Double-click to reset to 100%. Manual edits, undo or switching photos end this temporary control; the resulting settings are saved, not a baked image.

连续点击不同方向时，四种效果都基于本轮开始前的画面。选中调色方向、应用配方或收到 AI 编辑后，拖动画布下方的**力度**。0% 回到调整前，100% 是原方案，最高 150%，受参数范围约束。双击恢复 100%。继续手动编辑、撤回或换片后，本次力度条结束，保存的是实际参数，不是处理后的图片。

## Check the photograph / 核对照片

- **W · 取灰** — Click a neutral midtone. The sampler uses a small neighbourhood before creative grading and sets temperature and tint together. Right-click or press Esc to cancel. / 点击本应为中性灰的中间调。取样使用创意调色前的一小块区域，一次调整色温与色调。右键或 Esc 取消。
- **J · 溢出** — Red marks any RGB channel at 255; blue marks all three at 0. These are preview guides, not a judgment on creative intent. They are absent from exports and model inputs. / 红色表示至少一个通道达到 255，蓝色表示三个通道都为 0。警示只用于检查预览，不代表这些区域一定有问题，也不会导出或发给模型。
- **C · 左右对比** — Drag the divider. Check the sky, shadow colour, fine edges and subject, not just the overall brightness. / 拖动分隔线，观察天空、暗部色彩、轮廓和主体，不只比较整体亮度。

If a saved photo opens with **经典处理 · 升级**, its old processing has been retained. Click to try the new process, then **Ctrl+Z** to return. The same choice is in **编辑 → 照片处理版本**. Recipes use the target photo's process.

旧照片出现**经典处理 · 升级**表示已保留原有处理方式。点击试用新版，按 **Ctrl+Z** 恢复。也可在**编辑 → 照片处理版本**切换。配方按目标照片的处理版本渲染。

## Edit one area with AI / 只让 AI 调一个区域

1. In **蒙版**, create a road, sky, range, gradient or brush mask. Inspect the red overlay. Correct the selection or use a brush if it is unreliable. / 在**蒙版**创建道路、天空、范围、渐变或画笔蒙版。检查红色范围；识别不准时改用画笔或调整选区。
2. Enable and select the mask. In **AI 助手**, check **只调整** and enter e.g. “Deepen the asphalt; keep the highlights.” The AI sees the normal preview and a summary of the region, not the red overlay. / 选中启用的蒙版，在 **AI 助手**勾选**只调整**，输入例如“压深沥青，保留高光”。AI 收到的是正常预览及区域说明，不是红色覆盖图。
3. Only compatible controls are applied to that layer, even when the model outputs global parameters. HSL, curves, geometry, new masks and other layers cannot escape the restriction. Open **调整详情** for skipped operations. / 即使模型给出全局参数，也只把兼容项写入该图层。HSL、曲线、几何、新蒙版及其他图层改动不会越过限制。跳过项见**调整详情**。

The app checks visually analysed edits locally for identical pixels and increases in clipped area. It does not send a second request for that check. The separate, optional model reinspection remains off by default. See [JarvisArt setup](JARVISART.md) and [中文配置](JARVISART_zh-CN.md).

对于带预览的 AI 编辑，程序在本地检查是否没有像素变化、亮部或纯黑区域是否明显增加。这项检查不发出第二次请求；独立的模型复检选项仍默认关闭。详见 [JarvisArt 配置](JARVISART_zh-CN.md)。

## Processing and limits / 处理方式与边界

The new process adds linear-light exposure with gradual highlight roll-off, monotone tone mapping, neutral-aware colour control, smooth curves and edge-limited luminance detail. Rendered JPG/PNG files cannot supply lost sensor data. Heuristic masks can miss or misclassify an area; verify the overlay. Different preview and export sizes may reveal different fine detail. JarvisArt parameter conversion is not Adobe Lightroom's rendering engine. It does not implement PointColors.

新版采用线性光曝光、高光柔和过渡、保持明暗顺序的色调映射、中性色保护、平滑曲线和抑制光晕的亮度细节处理。JPG/PNG 无法找回已丢失的传感器信息。自动蒙版基于图像特征，可能漏选或误选，请检查覆盖范围。预览和导出分辨率不同，细节可能有别。JarvisArt 参数转换不等于 Adobe Lightroom 的渲染引擎，暂不支持 PointColors。

[Renderer measurements / 渲染实测](benchmarks/README.md) · [User guide](USER_GUIDE.md) · [中文操作指南](USER_GUIDE_zh-CN.md)
