"""Instagram Reels writer."""

from __future__ import annotations

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ContentChannel
from app.prompts import render_writer_prompt
from app.writers.base.context import WriterContext
from app.writers.base.validators import character_count, persian_letter_ratio
from app.writers.base.writer import BaseContentWriter


class ReelsScene(BaseModel):
    number: int = Field(ge=1, le=6)
    visual: str = Field(min_length=10, max_length=500)
    on_screen_text: str = Field(min_length=3, max_length=120)
    voice_over: str = Field(min_length=10, max_length=500)


class ReelsDraft(BaseModel):
    hook: str = Field(min_length=10, max_length=200)
    scenes: list[ReelsScene] = Field(min_length=4, max_length=6)
    cta: str = Field(min_length=5, max_length=200)
    caption: str = Field(min_length=10, max_length=500)
    visual_brief: str = Field(min_length=20, max_length=1200)

    @model_validator(mode="after")
    def _scene_numbers_are_sequential(self) -> ReelsDraft:
        expected = list(range(1, len(self.scenes) + 1))
        if [scene.number for scene in self.scenes] != expected:
            raise ValueError("scenes must be numbered sequentially starting at 1")
        return self


class ReelsWriter(BaseContentWriter[ReelsDraft]):
    channel = ContentChannel.INSTAGRAM_REELS
    prompt_name = "reels"
    task = "reels"
    output_schema = ReelsDraft
    system_file = "reels/prompts/system_v1.md"
    template_file = "reels/prompts/template_v1.md"
    user_file = "reels/prompts/user_v1.md"

    def build_category_guideline(self, context: WriterContext) -> str:
        return render_writer_prompt(
            "reels/prompts/guideline_v1.md",
            category_name=context.category_name,
        ).strip()

    def prompt_values(self, context: WriterContext) -> dict[str, str]:
        return self._common_prompt_values(context)

    def validate(self, draft: ReelsDraft, context: WriterContext) -> list[str]:
        errors: list[str] = []
        spoken = " ".join([draft.hook, *(scene.voice_over for scene in draft.scenes), draft.cta, draft.caption])
        if persian_letter_ratio(spoken) < 0.55:
            errors.append("The Reels script must be natural Persian; the Persian letter ratio is too low.")
        if not draft.caption.strip():
            errors.append("A short caption is required.")
        if character_count(draft.caption) > 500:
            errors.append("The Reels caption must be short (approximately ۵۰۰ characters maximum).")
        for scene in draft.scenes:
            if persian_letter_ratio(scene.on_screen_text) < 0.2:
                errors.append(f"Scene {scene.number} on-screen text must be Persian and readable at a glance.")
        return errors

    def render(self, draft: ReelsDraft) -> tuple[str, str]:
        lines = [
            "🎬 اسکریپت ریلز",
            "",
            f"قلاب: {draft.hook}",
            "",
        ]
        for scene in draft.scenes:
            lines.extend(
                [
                    f"صحنه‌ی {scene.number}",
                    f"تصویر: {scene.visual}",
                    f"متن روی تصویر: {scene.on_screen_text}",
                    f"گویندگی: {scene.voice_over}",
                    "",
                ]
            )
        lines.extend(
            [
                f"فراخوان: {draft.cta}",
                "",
                "کپشن:",
                draft.caption,
                "",
                "راهنمای تصویری:",
                draft.visual_brief,
            ]
        )
        return draft.caption.splitlines()[0][:200] or "ریلز کافه‌تدریس", "\n".join(lines).strip()

    @property
    def max_output_tokens(self) -> int:
        return 8192
