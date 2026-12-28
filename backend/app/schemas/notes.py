"""Note bodies, matching `NoteCreate`, `NoteUpdate`, `Note`, `NoteDetail`, `NoteList` and `Link`
in docs/api/openapi.yaml."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

Content = Annotated[str, StringConstraints(min_length=1, max_length=20000)]


class NoteCreate(BaseModel):
    content: Content
    # Always sent by the client: the server runs in UTC, so its "today" is wrong for part of
    # every day in the user's time zone.
    entry_date: date


class NoteUpdate(BaseModel):
    content: Content | None = None
    entry_date: date | None = None

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Send content, entry_date or both.")
        for name in self.model_fields_set:
            if getattr(self, name) is None:
                raise ValueError(f"{name} can't be null; leave it out to keep it.")
        return self


class Note(BaseModel):
    id: uuid.UUID
    content: str
    entry_date: date
    suggestion_status: Literal["pending", "ready", "failed"]
    content_version: int = Field(ge=1)
    created_at: datetime
    updated_at: datetime


class NoteList(BaseModel):
    items: list[Note]
    total: int


class NoteSummary(BaseModel):
    id: uuid.UUID
    entry_date: date
    preview: str = Field(max_length=140)


class Link(BaseModel):
    id: uuid.UUID
    source: NoteSummary
    target: NoteSummary
    status: Literal["suggested", "accepted", "rejected"]
    type: Literal["related", "supports", "contradicts", "extends", "example_of"]
    score: float = Field(ge=0, le=1)
    reason: str
    origin: Literal["system", "user"]
    created_at: datetime
    decided_at: datetime | None


class NoteDetail(Note):
    links: list[Link]  # accepted links to and from this note
