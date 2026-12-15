from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EventRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    event_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    revision: int = Field(gt=0)
    operation: Literal["upsert", "withdraw"]
    supplier: str | None = None
    visibility: Literal["operations", "finance"] | None = None
    excerpt: str | None = None

    @model_validator(mode="after")
    def validate_operation_fields(self) -> "EventRequest":
        business_fields = {"supplier", "visibility", "excerpt"}
        supplied = business_fields.intersection(self.model_fields_set)
        if self.operation == "upsert":
            if supplied != business_fields or any(
                getattr(self, field) is None for field in business_fields
            ):
                raise ValueError("upsert requires supplier, visibility, and excerpt")
        elif supplied:
            raise ValueError("withdraw must omit supplier, visibility, and excerpt")

        if not self.event_id.strip() or not self.document_id.strip():
            raise ValueError("event_id and document_id must not be empty")
        return self

    def full_payload(self) -> dict:
        return self.model_dump(exclude_unset=True)

    def business_payload(self) -> dict:
        fields = {"operation": self.operation}
        if self.operation == "upsert":
            fields.update(
                supplier=self.supplier,
                visibility=self.visibility,
                excerpt=self.excerpt,
            )
        return fields
