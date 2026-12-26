from __future__ import annotations

import re
from dataclasses import dataclass, field
from collections.abc import Callable
from io import BytesIO

import cv2
import numpy as np
from PIL import Image

from app.ai.executor import ExecutionResult, GLOBAL_FIELD_MAP, apply_editing_plan
from app.ai.provider import AIProvider, PlanningRequest
from app.ai.schemas import EditingPlan, LocalAdjustmentPlan, LocalAdjustmentValues
from app.ai.errors import AIRequestError
from app.core import image_processor
from app.core.editor_state import EditorState
from app.core.image_processor import render_image, prepare_mask_source
from app.core.masks import generate_mask, mask_confidence
from app.core.editor_state import MaskLayer, MaskType


_VISIONLESS_PATTERNS = re.compile(
    r"(太重|淡一点|退一点|减弱|减半|恢复一点|对比弱一点|饱和度少一点|less intense|tone it down)",
    re.IGNORECASE,
)
_FORCE_VISION_PATTERNS = re.compile(r"(重新看看|再看|是不是|脸|天空.*太暗|look again|reinspect)", re.IGNORECASE)


@dataclass(slots=True)
class AIProcessResult:
    state: EditorState
    plans: list[EditingPlan]
    changed_fields: list[str]
    created_masks: list[str]
    provider_name: str
    vision_calls: int
    unsupported_operations: list[str]
    analysis_preview_max_edge: int
    preview_pixels: np.ndarray | None = None
    warnings: list[str] = field(default_factory=list)
    has_changes: bool = True

    @property
    def final_plan(self) -> EditingPlan:
        return self.plans[-1]


class AIOrchestrator:
    def __init__(
        self,
        provider: AIProvider,
        *,
        preview_size: int = 1280,
        jpeg_quality: int = 85,
        reinspection_enabled: bool = False,
        max_vision_calls: int = 2,
        check_cancelled: Callable[[], None] | None = None,
        on_stage: Callable[[str, str], None] | None = None,
    ) -> None:
        self.provider = provider
        self.preview_size = max(512, min(4096, preview_size))
        self.jpeg_quality = max(70, min(95, jpeg_quality))
        self.reinspection_enabled = reinspection_enabled
        self.max_vision_calls = max(1, min(2, max_vision_calls))
        self.check_cancelled = check_cancelled or (lambda: None)
        self.on_stage = on_stage or (lambda _stage, _message: None)

    def process(
        self,
        instruction: str,
        source_preview: np.ndarray,
        state: EditorState,
        history_summary: list[str],
        selected_mask_id: str | None = None,
        *,
        only_selected: bool = False,
    ) -> AIProcessResult:
        self.check_cancelled()
        use_vision = self.should_use_vision(instruction) or bool(getattr(self.provider, "requires_visual_input", False))
        self.on_stage("preparing_preview", "正在准备当前照片预览…" if use_vision else "正在整理当前参数与增量指令…")
        target = None
        if only_selected:
            target = next((m for m in state.masks if m.id == selected_mask_id), None)
            if target is None or not target.enabled or target.opacity <= 0:
                raise AIRequestError("蒙版不可用", "请先选择并启用有效蒙版，或取消局部限制。", provider=self.provider.name)
            try:
                selected = generate_mask(prepare_mask_source(source_preview, state), target, legacy=state.classic)
            except Exception as exc:
                raise AIRequestError("Mask 生成错误", "选区生成失败，请检查蒙版。本次未发送请求。",
                                     provider=self.provider.name, local_exception=type(exc).__name__) from exc
            if not np.any(selected > 0.001):
                raise AIRequestError("蒙版为空", "当前蒙版没有选中像素，请先检查选区或绘制笔触。", provider=self.provider.name)
        # Logos and signatures are export overlays, not scene content.
        initial = self._render(source_preview, state.model_copy(update={"watermarks": []})) if use_vision else None
        if target:
            instruction = _region_prompt(instruction, target, selected, initial)
        preview_jpeg = encode_preview(initial, self.preview_size, self.jpeg_quality) if use_vision else None
        request = PlanningRequest(instruction, state.snapshot(), preview_jpeg, history_summary)
        self.check_cancelled()
        self.on_stage("planning", "正在准备调色请求…")
        plan = self.provider.plan(request)
        self.check_cancelled()
        self.on_stage("validating", "已收到方案，正在校验参数和局部蒙版…")
        plan, skipped = _restrict_to_mask(plan, target)
        execution = apply_editing_plan(state, plan, selected_mask_id)
        warnings = _reject_unreliable_masks(source_preview, state, execution)
        plans = [plan]
        changed = execution.changed_fields.copy()
        created = execution.created_masks.copy()
        vision_calls = 1 if use_vision else 0
        unsupported = [*getattr(self.provider, "last_unsupported_operations", ()), *skipped]

        if (
            plan.needs_reinspection
            and self.reinspection_enabled
            and vision_calls < self.max_vision_calls
            and len(plans) < self.max_vision_calls
        ):
            self.check_cancelled()
            self.on_stage("preparing_reinspection", "正在准备已开启的第二次检查…")
            rerendered = self._render(source_preview, execution.state.model_copy(update={"watermarks": []}))
            followup_text = "重新检查刚才的结果，只输出必要的微调，不重复已经正确的操作。"
            if target:
                target = next(m for m in execution.state.masks if m.id == target.id)
                followup_text = _region_prompt(followup_text, target, selected, rerendered)
            followup = PlanningRequest(
                instruction=followup_text,
                state=execution.state.snapshot(),
                preview_jpeg=encode_preview(rerendered, self.preview_size, self.jpeg_quality),
                history_summary=history_summary + [plan.summary],
                is_reinspection=True,
            )
            self.check_cancelled()
            self.on_stage("planning", "正在准备第二次调色请求…")
            second_plan = self.provider.plan(followup)
            self.check_cancelled()
            self.on_stage("validating", "正在校验复检方案…")
            second_plan, skipped = _restrict_to_mask(second_plan, target)
            unsupported.extend(skipped)
            second = apply_editing_plan(execution.state, second_plan, selected_mask_id)
            warnings.extend(_reject_unreliable_masks(source_preview, execution.state, second))
            execution = second
            plans.append(second_plan)
            changed.extend(second.changed_fields)
            created.extend(second.created_masks)
            vision_calls += 1
            unsupported.extend(getattr(self.provider, "last_unsupported_operations", ()))

        # Validate the whole proposed transaction before the GUI can commit it.
        self.check_cancelled()
        self.on_stage("rendering", "正在渲染调整结果…")
        preview_pixels = self._render(source_preview, execution.state.model_copy(update={"watermarks": []}))
        if execution.state != state and initial is not None:
            warnings.extend(_proof_warnings(initial, preview_pixels, selected if target else None))
        if execution.state.watermarks:
            try:
                preview_pixels = image_processor.composite_watermarks(preview_pixels, execution.state.watermarks)
            except Exception as exc:
                raise AIRequestError("本地图像处理错误", "无法合成水印，当前编辑保持不变。",
                                     provider=self.provider.name, local_exception=type(exc).__name__) from exc
        self.check_cancelled()
        return AIProcessResult(
            state=execution.state,
            plans=plans,
            changed_fields=changed,
            created_masks=created,
            provider_name=self.provider.name,
            vision_calls=vision_calls,
            unsupported_operations=list(dict.fromkeys(unsupported)),
            analysis_preview_max_edge=self.preview_size,
            preview_pixels=preview_pixels,
            warnings=warnings,
            has_changes=execution.state != state,
        )

    def _render(self, source: np.ndarray, state: EditorState) -> np.ndarray:
        try:
            return render_image(source, state)
        except Exception as exc:
            raise AIRequestError("本地图像处理错误", "无法渲染本次调色方案，当前编辑保持不变。",
                                 provider=self.provider.name, local_exception=type(exc).__name__) from exc

    @staticmethod
    def should_use_vision(instruction: str) -> bool:
        if _FORCE_VISION_PATTERNS.search(instruction):
            return True
        return not bool(_VISIONLESS_PATTERNS.search(instruction))


def encode_preview(pixels: np.ndarray, max_edge: int = 1280, quality: int = 85) -> bytes:
    image = Image.fromarray(pixels, "RGB")
    scale = min(1.0, max_edge / max(image.size))
    if scale < 1.0:
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
    output = BytesIO()
    image.save(output, format="JPEG", quality=quality, optimize=True, subsampling=2)
    return output.getvalue()


def _proof_warnings(before: np.ndarray, after: np.ndarray, mask: np.ndarray | None) -> list[str]:
    """Local proofing only. Never retry, overwrite a plan or charge for this check."""
    if np.array_equal(before, after):
        return ["参数已改变，但当前预览没有可见像素差异。请检查选区或换一个调整方向。"]
    stride = max(1, max(before.shape[:2]) // 512)
    a, b = before[::stride, ::stride], after[::stride, ::stride]
    scope = "画面"
    if mask is not None:
        core = mask[::stride, ::stride] >= mask.max() * .35
        a, b = a[core], b[core]
        scope = "选区"
    if a.size < 192:
        return []
    warnings = []
    for code, rule, label in ((255, np.any, "高光通道溢出"), (0, np.all, "纯黑")):
        old = rule(a == code, axis=-1).mean()
        new = rule(b == code, axis=-1).mean()
        if new - old >= .015:
            warnings.append(f"预览抽样：{scope}{label}由 {old:.1%} 增至 {new:.1%}。按 J 检查，必要时降低力度。")
    return warnings


def _region_prompt(instruction: str, layer: MaskLayer, mask: np.ndarray, image: np.ndarray | None) -> str:
    # Supply the location and measured colour of the actual selection without
    # tinting the analysed photo red or sending a second image.
    core = cv2.compare(mask, float(mask.max()) * 0.35, cv2.CMP_GE)
    x, y, w, h = cv2.boundingRect(core)
    height, width = mask.shape
    region = (f"选区主体范围（左、上、右、下，从左上角起）："
              f"{x/width:.0%}、{y/height:.0%}、{(x+w)/width:.0%}、{(y+h)/height:.0%}；"
              f"面积约 {cv2.countNonZero(core)/mask.size:.1%}，不透明度 {layer.opacity:.0%}。")
    if image is not None:
        rgb = tuple(round(v) for v in cv2.mean(image, mask=core)[:3])
        region += f"该区域当前平均 RGB（0–255）：{rgb}。"
    return (f"{instruction}\n仅调整当前选区「{layer.name}」（{layer.semantic_label or layer.type.value}）。"
            f"{region}"
            "不创建其他选区。仅输出该选区的明暗、色彩或细节参数目标值；使用 selected 局部调整，"
            "若只能输出全局基础参数，由客户端限定到选区。"
            f"当前选区参数：{layer.adjustments.model_dump_json(exclude_defaults=True)}")


def _restrict_to_mask(plan: EditingPlan, target: MaskLayer | None) -> tuple[EditingPlan, list[str]]:
    """Turn compatible controls into local targets; never leak changes globally."""
    if target is None:
        return plan, []
    values, skipped = {}, []
    for item in plan.global_adjustments:
        section, field, *_ = GLOBAL_FIELD_MAP[item.tool]
        if section == "basic" and field in LocalAdjustmentValues.model_fields:
            values[field] = item.value
        else:
            skipped.append(f"{item.tool}：仅支持全局调整")
    if plan.hsl_adjustments:
        skipped.append("HSL：仅支持全局调整")
    if plan.curve_adjustments:
        skipped.append("曲线：仅支持全局调整")
    if plan.requested_masks:
        skipped.append("创建新蒙版：已锁定当前选区")
    for local in plan.local_adjustments:
        if local.mask_ref in {"selected", target.id, target.name}:
            values.update(local.adjustments.model_dump(exclude_none=True))
        else:
            skipped.append("其他蒙版：已锁定当前选区")
    local_plans = [LocalAdjustmentPlan(mask_ref="selected", adjustments=LocalAdjustmentValues(**values))] if values else []
    return plan.model_copy(update={
        "global_adjustments": [], "hsl_adjustments": [], "curve_adjustments": [],
        "requested_masks": [], "local_adjustments": local_plans,
        "summary": f"{target.name} · 仅局部调整" if values else "未返回该蒙版可用的局部参数",
    }), skipped


def _reject_unreliable_masks(source: np.ndarray, prior_state: EditorState, execution: ExecutionResult) -> list[str]:
    """AI mask requests use the same local image analysis as the manual UI."""
    existing_ids = {layer.id for layer in prior_state.masks}
    rejected: list[str] = []
    retained = []
    mask_source = None
    for layer in execution.state.masks:
        if layer.id in existing_ids or layer.type not in {MaskType.SKY, MaskType.SUBJECT, MaskType.SEMANTIC}:
            retained.append(layer)
            continue
        try:
            if mask_source is None:
                mask_source = prepare_mask_source(source, execution.state)
            confidence = mask_confidence(generate_mask(mask_source, layer, legacy=execution.state.classic),
                                         layer.semantic_label or layer.type.value)
        except Exception as exc:
            raise AIRequestError("Mask 生成错误", f"无法生成 {layer.name} 蒙版，当前编辑保持不变。",
                                 local_exception=type(exc).__name__) from exc
        if confidence <= 0:
            rejected.append(layer.name)
            continue
        layer.parameters["mask_confidence"] = confidence
        retained.append(layer)
    if rejected:
        execution.state.masks = retained
        execution.created_masks[:] = [name for name in execution.created_masks if name not in rejected]
        execution.changed_fields[:] = [change for change in execution.changed_fields if not any(change.startswith(name + " ") for name in rejected)]
    return [f"未能可靠识别 {name}，该区域未调整。请使用手动画笔选择。" for name in rejected]
