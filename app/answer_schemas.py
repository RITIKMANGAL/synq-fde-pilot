from pydantic import BaseModel, ConfigDict, field_validator


class AnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    supplier: str
    question: str

    @field_validator("supplier")
    @classmethod
    def supplier_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("supplier must not be empty")
        return value
