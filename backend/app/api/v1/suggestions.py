"""Link suggestions (H3/H4): see what was suggested, then accept or reject each one.

The suggestions themselves are written by the background job (#30).
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from neo4j import Session

from app.auth.dependencies import CurrentUser
from app.db.neo4j import get_session
from app.errors import ApiError
from app.repositories import suggestions as repo
from app.schemas.notes import Link, LinkList, NoteSuggestions

router = APIRouter(tags=["suggestions"])

Neo4j = Annotated[Session, Depends(get_session)]

_LINK_ERRORS = {
    404: {"description": "No such suggestion, or it belongs to another user"},
    409: {"description": "The suggestion was already accepted or rejected"},
}


@router.get(
    "/notes/{note_id}/suggestions",
    summary="Get the pending suggestions made for one note",
    responses={404: {"description": "No such note, or it belongs to another user"}},
)
def get_note_suggestions(note_id: uuid.UUID, user: CurrentUser, db: Neo4j) -> NoteSuggestions:
    """Only suggestions whose `source` is this note, so at most 5. `status` says whether the
    job is still running, so the client knows whether to poll again."""
    result = repo.get_note_suggestions(db, user.id, note_id)
    if result is None:
        raise ApiError(404, "not_found", "Note not found.")
    status, items = result
    return NoteSuggestions(status=status, items=[Link.model_validate(item) for item in items])


@router.get("/suggestions", summary="List all pending suggestions, best score first")
def list_suggestions(
    user: CurrentUser,
    db: Neo4j,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,  # see GET /notes
) -> LinkList:
    items, total = repo.list_suggestions(db, user.id, limit=limit, offset=offset)
    return LinkList(items=[Link.model_validate(item) for item in items], total=total)


@router.post(
    "/suggestions/{link_id}/accept", summary="Accept a suggested link", responses=_LINK_ERRORS
)
def accept_suggestion(link_id: uuid.UUID, user: CurrentUser, db: Neo4j) -> Link:
    """The link becomes `accepted` and appears in the graph."""
    return _decide(db, user.id, link_id, "accepted")


@router.post(
    "/suggestions/{link_id}/reject", summary="Reject a suggested link", responses=_LINK_ERRORS
)
def reject_suggestion(link_id: uuid.UUID, user: CurrentUser, db: Neo4j) -> Link:
    """The link is kept as `rejected`, so the same pair of notes is never suggested again."""
    return _decide(db, user.id, link_id, "rejected")


def _decide(
    db: Session, user_id: uuid.UUID, link_id: uuid.UUID, decision: Literal["accepted", "rejected"]
) -> Link:
    result = repo.decide_suggestion(db, user_id, link_id, decision)
    if result is None:
        raise ApiError(404, "not_found", "Suggestion not found.")
    previous, link = result
    if previous != "suggested":
        raise ApiError(409, "conflict", f"This suggestion has already been {previous}.")
    return Link.model_validate(link)
