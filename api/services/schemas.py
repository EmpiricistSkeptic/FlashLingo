from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    field_validator,
    model_validator,
)


class ExplanationListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: StrictStr = Field(min_length=1)
    translation: StrictStr | None = None
    note: StrictStr | None = None


class ExplanationSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "meaning",
        "word_forms",
        "conjugation",
        "grammar",
        "structure",
        "usage",
        "collocations",
        "register",
        "common_mistakes",
    ]

    format: Literal["text", "list", "table"]
    title: StrictStr = Field(min_length=1)

    content: StrictStr | None = None

    items: list[ExplanationListItem] | None = None

    columns: list[StrictStr] | None = None
    rows: list[list[StrictStr]] | None = None

    @model_validator(mode="after")
    def validate_section_format(self):
        if self.format == "text":
            if not self.content or not self.content.strip():
                raise ValueError(
                    "Text sections must contain non-empty content."
                )

            if any(
                value is not None
                for value in (self.items, self.columns, self.rows)
            ):
                raise ValueError(
                    "Text sections cannot contain list or table data."
                )

        elif self.format == "list":
            if not self.items:
                raise ValueError(
                    "List sections must contain at least one item."
                )

            if any(
                value is not None
                for value in (self.content, self.columns, self.rows)
            ):
                raise ValueError(
                    "List sections cannot contain text or table data."
                )

        elif self.format == "table":
            if not self.columns or not self.rows:
                raise ValueError(
                    "Table sections must contain columns and rows."
                )

            if any(
                value is not None
                for value in (self.content, self.items)
            ):
                raise ValueError(
                    "Table sections cannot contain text or list data."
                )

            for row in self.rows:
                if len(row) != len(self.columns):
                    raise ValueError(
                        "Every table row must match the number of columns."
                    )

        return self


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit_type: Literal[
        "word",
        "expression",
        "sentence",
    ]

    features: list[StrictStr]

    summary: StrictStr = Field(min_length=1)

    sections: list[ExplanationSection]


class FlashcardAIResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: StrictStr = Field(
        min_length=1,
        max_length=255,
    )

    corrected_text: StrictStr | None

    translations: list[StrictStr] = Field(
        min_length=1,
        max_length=3,
    )

    examples: list[StrictStr] = Field(
        min_length=1,
        max_length=3,
    )

    transcription: StrictStr

    explanation: Explanation

    @field_validator("text")
    @classmethod
    def validate_text(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Text cannot be empty.")

        return value

    @field_validator("corrected_text")
    @classmethod
    def validate_corrected_text(cls, value):
        if value is None:
            return None

        value = value.strip()

        return value or None

    @field_validator("translations", "examples")
    @classmethod
    def validate_string_lists(cls, value):
        normalized = [
            item.strip()
            for item in value
        ]

        if not all(normalized):
            raise ValueError(
                "Lists cannot contain empty strings."
            )

        return normalized

    @field_validator("transcription")
    @classmethod
    def normalize_transcription(cls, value):
        return value.strip()