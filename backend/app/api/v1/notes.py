"""`/api/v1/notes`: create, list, read, edit and delete the user's dated notes (H2).

Link suggestions (#30) and rate limiting (#42) hook in where marked.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from neo4j import Session

from app.auth.dependencies import CurrentUser
from app.db.neo4j import get_session
from app.errors import ApiError
from app.repositories import notes as repo
from app.schemas.notes import Note, NoteCreate, NoteDetail, NoteList, NoteUpdate

router = APIRouter(prefix="/notes", tags=["notes"])

Neo4j = Annotated[Session, Depends(get_session)]

_NOT_FOUND = {404: {"description": "No such note, or it belongs to another user"}}


def _not_found() -> ApiError:
    # The same answer whether the note is missing or someone else's.
    return ApiError(404, "not_found", "Note not found.")


@router.get("", summary="List notes, newest entry date first")
def list_notes(
    user: CurrentUser,
    db: Neo4j,
    date_from: Annotated[
        date | None, Query(alias="from", description="Earliest entry date to include")
    ] = None,
    date_to: Annotated[
        date | None, Query(alias="to", description="Latest entry date to include")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    # The cap keeps huge numbers from overflowing the Neo4j driver, which would be a 500.
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> NoteList:
    items, total = repo.list_notes(
        db, user.id, date_from=date_from, date_to=date_to, limit=limit, offset=offset
    )
    return NoteList(items=[Note.model_validate(item) for item in items], total=total)


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a note")
def create_note(body: NoteCreate, user: CurrentUser, db: Neo4j) -> Note:
    """Saves the note with `suggestion_status: pending` and returns at once."""
    note = repo.create_note(db, user.id, body.content, body.entry_date)
    # TODO(#30): start the suggestion job for this note and content_version 1.
    return Note.model_validate(note)


@router.get("/{note_id}", summary="Get a note with its accepted links", responses=_NOT_FOUND)
def get_note(note_id: uuid.UUID, user: CurrentUser, db: Neo4j) -> NoteDetail:
    note = repo.get_note(db, user.id, note_id)
    if note is None:
        raise _not_found()
    return NoteDetail.model_validate(
        {**note, "links": repo.get_accepted_links(db, user.id, note_id)}
    )


@router.patch("/{note_id}", summary="Edit a note", responses=_NOT_FOUND)
def update_note(note_id: uuid.UUID, body: NoteUpdate, user: CurrentUser, db: Neo4j) -> Note:
    """If the content changes, suggestions start again; editing only the date keeps them."""
    note = repo.update_note(db, user.id, note_id, content=body.content, entry_date=body.entry_date)
    if note is None:
        raise _not_found()
    # TODO(#30): if content_version went up, start a suggestion job for the new version.
    return Note.model_validate(note)


@router.delete(
    "/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a note and all of its links",
    responses=_NOT_FOUND,
)
def delete_note(note_id: uuid.UUID, user: CurrentUser, db: Neo4j) -> Response:
    if not repo.delete_note(db, user.id, note_id):
        raise _not_found()
    # A running suggestion job stops on its own: the note no longer exists (see #30).
    return Response(status_code=status.HTTP_204_NO_CONTENT)
