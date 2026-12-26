# 架构

[English](ARCHITECTURE.md)

```text
原始像素 + EditorState + 蒙版/水印
                    │
               本地渲染器
              ├─ 预览 Worker
              └─ 全分辨率导出 Worker

指令 + 低清/高清预览 + EditorState
                    │
              Provider Registry
                    │
         严格 EditingPlan / Adapter
                    │
          executor → 单个历史事务
```

`EditorState` 是唯一编辑状态。预览渲染绝不会修改源像素；UI 只读取/修改该状态，并把耗时的渲染、导出、AI 请求与 JarvisArt Local GGUF 启动/推理交给 Worker。

JarvisArt Local GGUF 还有一层本地边界：localhost 返回 Lightroom 风格输出后，先变为 `JarvisArtNativePlan`，再由 `JarvisArtAdapter` 转成通用 `EditingPlan`。

1.3 的会话格式（v3）在每个历史快照中保存处理版本，缺少版本字段的旧记录使用经典模式。摄影处理路径包括单调色调映射、色域保护和亮度细节滤镜。快速预览、精细预览、AI 和导出共用渲染器。过期的精细预览会在检查点停止；全尺寸导出不接收预览的取消信号，也不使用临时小图。

一键调色和力度控制产生普通参数快照。限定选区的 AI 请求在每次执行计划前都要过滤，复检也不例外。交给界面前先在本地渲染检查。溢出警示和选区叠加只用于显示，水印也不参与模型分析。
