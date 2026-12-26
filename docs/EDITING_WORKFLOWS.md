# One evening, three frames / 同一场日落，三张照片

A bright sky, a backlit portrait and a street after sunset can share a palette. They rarely need the same exposure. Here is how to edit all three without a model account.

天空、逆光人像和入夜的街道，可以保留相近的颜色，但三张照片需要的曝光往往不同。下面把它们放在一起调，不需要模型账号。

## Start with the sky / 先调天空

1. Press `Ctrl+O` and select the three JPG or PNG files. Click the photo counter to jump to the sky by name.<br>
   按 `Ctrl+O` 多选三张 JPG 或 PNG，点照片计数，按文件名跳到天空那张。
2. Try **Natural** and **Clear Landscape** in succession. They start from the same frame. Pick the one that keeps the cloud edges you want. Press `J` to check clipping and `C` to drag the divider across the horizon. A red patch means at least one channel has reached 255, not necessarily that all the detail is gone.<br>
   连着试「自然校正」和「通透风光」，两者从同一张底片出发。看哪一种更能保留云边的层次。按 `J` 检查溢出，再按 `C`，拖动分隔线看地平线。标红只表示至少有一个通道到了 255，不一定所有细节都没了。
3. Choose **Recipes → Save current grading as recipe…** and call it “Dusk”. This saves the current settings locally, not a link to the first file.<br>
   选 **配方 → 将当前调色存为配方…**，起名“暮色”。程序把这组参数存在本机，之后不需要再打开第一张。

## What does 60% mean? / 力度 60% 是多少？

Press `Alt+→` to open the portrait. Suppose its exposure is already **+0.60 EV** and “Dusk” stores **−0.40 EV**. Apply the recipe, then move **Amount** before touching any other slider. Watch the exposure value:

按 `Alt+→` 切到逆光人像。假设这张照片的曝光已经调到 **+0.60 EV**，“暮色”里存的是 **−0.40 EV**。套用配方后，先别动其他滑块，拖动画布下方的**力度**，看曝光值怎么变：

| Amount / 力度 | Exposure / 曝光 | What changed / 变化 |
| ---: | ---: | --- |
| 0% | +0.60 EV | The portrait before the recipe / 套用前的人像 |
| 60% | 0.00 EV | 60% of the way from +0.60 to −0.40 / 两者相差 1 档，往下调 0.6 档 |
| 100% | −0.40 EV | The value in the recipe / 配方里的曝光 |
| 150% | −0.90 EV | Half a stop past the recipe / 比配方再暗半档 |

The slider scales the **change in settings**, not the brightness of a finished image. Double-click it to return to 100%. A manual edit, undo or change of photo closes it. The adjusted values stay with the photo; the saved recipe is unchanged.

力度调的是**参数的变化量**。60% 不是把配方里的 −0.40 乘以 0.6，也不是把成片亮度降到六成。双击力度条回到 100%。手动修改、撤销或换片都会收起力度条。换片时保留的是这张照片的实际参数，已存的配方不变。

## What should travel to the next frame? / 下一张要带走什么？

| Action / 操作 | Replaced on the destination / 在目标照片上替换 | Left alone / 原样保留 |
| --- | --- | --- |
| Apply “Dusk” / 应用“暮色” | Basic adjustments **including exposure**, HSL, curves, grading, detail, effects and calibration / **含曝光**的基础调整、HSL、曲线、分级、细节、效果、校准 | Optics, geometry, masks and watermarks / 光学、几何、蒙版、水印 |
| Copy and paste / 复制后粘贴（`Ctrl+Alt+C`、`Ctrl+Alt+V`） | The same settings **plus optics and geometry** / 上述参数**再加光学和几何** | Masks and watermarks / 蒙版、水印 |

Once the sky looks right, adjust the face with a local mask. In **Adjustments → Changed only**, check the skin tones and ease off the orange saturation if needed. The filter shows differences from defaults, not differences from the last step. To undo just the recipe in one step, press `Ctrl+Z` immediately after applying it, before moving Amount.

先看背景的天空，满意了再用局部蒙版提亮脸部。勾选 **调色 → 仅看已调整**，看一下肤色，偏橙就收一点橙色饱和度。这里列出的是偏离默认值的参数，不是上一步改动的清单。如果刚套完配方就想撤回，在拖动力度之前按一次 `Ctrl+Z` 即可。

For the street, straighten the buildings first and apply the recipe: the verticals should stay put. Use `Alt+←` to revisit the portrait. Its edits and history are separate. Export each keeper with `Ctrl+Shift+S`; moving through a set does not export it.

街景可以先校正建筑的垂直线，再套配方，透视校正会保留。按 `Alt+←` 回看人像，它有自己的编辑记录和撤销历史。选中的成片逐张用 `Ctrl+Shift+S` 另存，切换照片不会批量导出。

**If the street photo looks different:** check the processing version. A saved photo marked **经典处理 · 升级** still uses the older renderer. Applying “Dusk” keeps that version. Use **Edit → Photo processing version** to compare the new rendering, then `Ctrl+Z` to return. [More on the two versions](RELEASE_1_3.md).

**如果街景的效果对不上**，看一眼照片处理版本。标着「经典处理 · 升级」的旧照片仍按旧版渲染，套用“暮色”不会切换版本。用「编辑 → 照片处理版本」试一下新版，按 `Ctrl+Z` 就能切回去。[两种处理版本的区别](RELEASE_1_3.md)。

## If you ask for a second opinion / 想让模型试调时

Try “Cool the shadows slightly; keep skin tones warm.” Inspect the controls it changes. A cloud request can include the instruction, editing state and recent edit history. Visual requests add a rendered JPEG preview; some incremental adjustments need no image. **Cancel waiting** stops the plan from being applied, but cannot recall a request already sent. For a local model, see [JarvisArt setup](JARVISART.md).

可以试试“阴影稍微偏冷，保留肤色的暖调”，再看具体改了哪些参数。云端请求可能包含指令、编辑状态和近期编辑记录。需要看图时还会附上渲染过的 JPEG 预览，有些增量调整不带图片。**取消等待**能阻止方案生效，不能撤回已经发出的请求。本地模型见 [JarvisArt 配置](JARVISART_zh-CN.md)。

## Before posting / 发图前

**Settings → Performance & Export → Export EXIF** keeps photographic metadata by default. If you do not want to share GPS coordinates, turn it off, export again and check the new file's properties. An older export will still contain its original metadata. Check visible details such as street signs separately.

**设置 → 性能与导出 → 导出 EXIF** 默认保留拍摄信息。不想公开定位时，取消保留，重新导出，检查新文件的属性。之前导出的照片不会跟着变。画面里的路牌、门牌还要自己看一遍。

[Preview quality / 预览质量](../README.md#preview-quality--预览质量) · [User guide / 使用指南](USER_GUIDE.md) · [中文手册](USER_GUIDE_zh-CN.md)
