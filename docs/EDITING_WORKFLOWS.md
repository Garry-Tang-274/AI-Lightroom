# One evening, three frames / 同一场日落，三张照片

A bright sky, a backlit portrait and a street after sunset can share a palette. They rarely need the same exposure. Here is how to edit all three without a model account.

天空、逆光人像和入夜的街道，可以保留相近的颜色，但三张照片需要的曝光往往不同。下面把它们放在一起调，不需要模型账号。

## Start with the sky / 先调天空

1. Press `Ctrl+O` and select the three JPG or PNG files. Click the photo counter to jump to the sky by name.<br>
   按 `Ctrl+O` 多选三张 JPG 或 PNG，点照片计数，按文件名跳到天空那张。
2. Set the white balance, then lower highlights until there is detail around the clouds. Press `C` and drag the divider across the horizon to compare the sky with the original. Check the histogram before pushing the reds any further.<br>
   先调白平衡，再压一点高光，看云边有没有层次。按 `C`，拖动分隔线，对比地平线附近的颜色。再加红色之前，先看一眼直方图。
3. Choose **Recipes → Save current grading as recipe…** and call it “Dusk”. This saves the current settings locally, not a link to the first file.<br>
   选 **配方 → 将当前调色存为配方…**，起名“暮色”。程序把这组参数存在本机，之后不需要再打开第一张。

In 1.3, try the **Amount** slider right after applying the recipe. Start at 60% on a backlit portrait, then fine-tune the face. The slider closes when you start manual edits.

在 1.3 中，刚套用配方时可以拖动画布下方的**力度**。逆光人像可先试 60%，再单独调脸部。开始手动调参后，本次力度条会收起。

## What should travel to the next frame? / 下一张要带走什么？

| Action / 操作 | Replaced on the destination / 在目标照片上替换 | Left alone / 原样保留 |
| --- | --- | --- |
| Apply “Dusk” / 应用“暮色” | Basic adjustments **including exposure**, HSL, curves, grading, detail, effects and calibration / **含曝光**的基础调整、HSL、曲线、分级、细节、效果、校准 | Optics, geometry, masks and watermarks / 光学、几何、蒙版、水印 |
| Copy and paste / 复制后粘贴（`Ctrl+Alt+C`、`Ctrl+Alt+V`） | The same settings **plus optics and geometry** / 上述参数**再加光学和几何** | Masks and watermarks / 蒙版、水印 |

On the portrait, apply “Dusk” **before** correcting the face. A recipe replaces exposure rather than adding to it. In **Adjustments → Changed only**, check the skin tones and ease off the orange saturation if needed. The filter shows differences from defaults, not differences from the last step. To undo the whole recipe, press `Ctrl+Z` immediately after applying it.

按 `Alt+→` 切到人像，**先套“暮色”，再调脸部亮度**。配方会覆盖原来的曝光值，不是在原值上继续加。勾选 **调色 → 仅看已调整**，看一下肤色，偏橙就收一点橙色饱和度。这里列出的是偏离默认值的参数，不是上一步改动的清单。刚套完配方就想撤回，按一次 `Ctrl+Z` 即可。

For the street, straighten the buildings first and apply the recipe: the verticals should stay put. Use `Alt+←` to revisit the portrait. Its edits and history are separate. Export each keeper with `Ctrl+Shift+S`; moving through a set does not export it.

街景可以先校正建筑的垂直线，再套配方，透视校正会保留。按 `Alt+←` 回看人像，它有自己的编辑记录和撤销历史。选中的成片逐张用 `Ctrl+Shift+S` 另存，切换照片不会批量导出。

## If you ask for a second opinion / 想让模型试调时

Try “Cool the shadows slightly; keep skin tones warm.” Inspect the controls it changes. A cloud request can include the instruction, editing state and recent edit history. Visual requests add a rendered JPEG preview; some incremental adjustments need no image. **Cancel waiting** stops the plan from being applied, but cannot recall a request already sent. For a local model, see [JarvisArt setup](JARVISART.md).

可以试试“阴影稍微偏冷，保留肤色的暖调”，再看具体改了哪些参数。云端请求可能包含指令、编辑状态和近期编辑记录。需要看图时还会附上渲染过的 JPEG 预览，有些增量调整不带图片。**取消等待**能阻止方案生效，不能撤回已经发出的请求。本地模型见 [JarvisArt 配置](JARVISART_zh-CN.md)。

## Before posting / 发图前

**Settings → Performance & Export → Export EXIF** keeps photographic metadata by default. If you do not want to share GPS coordinates, turn it off, export again and check the new file's properties. An older export will still contain its original metadata. Check visible details such as street signs separately.

**设置 → 性能与导出 → 导出 EXIF** 默认保留拍摄信息。不想公开定位时，取消保留，重新导出，检查新文件的属性。之前导出的照片不会跟着变。画面里的路牌、门牌还要自己看一遍。

[Preview quality / 预览质量](../README.md#preview-quality--预览质量) · [User guide / 使用指南](USER_GUIDE.md) · [中文手册](USER_GUIDE_zh-CN.md)
