"""Queries about suggested links (H3/H4). Every function takes the user's id.

A suggestion is a LINKED_TO relationship with status `suggested`, written by the suggestion job
(#30). Accepting or rejecting it changes its status and keeps the relationship, so the pair is
never suggested again (see `linked_note_ids`). Both notes of a link must be the user's; another
user's link behaves exactly like a missing one.
"""

from typing import Any, Literal
from uuid import UUID

from neo4j import Session

from app.db.neo4j import to_python, write_one
from app.repositories.notes import LINK

# The contract allows at most 5 suggestions per saved note.
MAX_PER_NOTE = 5

_SUGGESTED = """
    MATCH (source:Note {user_id: $user_id})-[r:LINKED_TO {status: 'suggested'}]->
          (target:Note {user_id: $user_id})
"""


def get_note_suggestions(
    session: Session, user_id: UUID, note_id: UUID
) -> tuple[str, list[dict[str, Any]]] | None:
    """The note's `suggestion_status` and its pending suggestions, best score first.

    Only links whose `source` is this note: the ones made when it was saved. Returns None if
    the note doesn't exist or isn't the user's.
    """
    record = session.run(
        f"""
        MATCH (n:Note {{id: $note_id, user_id: $user_id}})
        CALL (n) {{
            // Starting from the note itself, not from every note of the user.
            WITH n AS source
            MATCH (source)-[r:LINKED_TO {{status: 'suggested'}}]->
                  (target:Note {{user_id: $user_id}})
            WITH source, r, target ORDER BY r.score DESC, r.id LIMIT $max
            RETURN collect({LINK}) AS items
        }}
        RETURN n.suggestion_status AS status, items
        """,
        note_id=str(note_id),
        user_id=str(user_id),
        max=MAX_PER_NOTE,
    ).single()
    return (record["status"], to_python(record["items"])) if record else None


def list_suggestions(
    session: Session, user_id: UUID, *, limit: int = 20, offset: int = 0
) -> tuple[list[dict[str, Any]], int]:
    """A page of all the user's pending suggestions, best score first, and the total."""
    params = {"user_id": str(user_id)}
    total = session.run(f"{_SUGGESTED} RETURN count(r) AS total", params).single()["total"]
    records = session.run(
        f"""
        {_SUGGESTED}
        RETURN {LINK} AS link
        ORDER BY r.score DESC, r.created_at DESC, r.id
        SKIP $offset LIMIT $limit
        """,
        params,
        offset=offset,
        limit=limit,
    )
    return [to_python(record["link"]) for record in records], total


def decide_suggestion(
    session: Session, user_id: UUID, link_id: UUID, decision: Literal["accepted", "rejected"]
) -> tuple[str, dict[str, Any]] | None:
    """Accept or reject a suggestion, once.

    Returns the link's status before the call and the link after it. The change is only made
    if that status was `suggested`; otherwise the link is returned unchanged, so the caller can
    answer 409. Returns None if the link doesn't exist or isn't between the user's notes.

    The relationship is locked before its status is read, so of two decisions sent at the same
    time exactly one wins and the other sees the first one's result (the `_LOCK_` pattern from
    the Neo4j manual on lost updates). Run with retries, because it can deadlock with an edit
    of the note, which locks the note and then its links; after the edit the suggestion may be
    gone, and the result is None.
    """
    record = write_one(
        session,
        f"""
        MATCH (source:Note {{user_id: $user_id}})-[r:LINKED_TO {{id: $link_id}}]->
              (target:Note {{user_id: $user_id}})
        SET r._LOCK_ = true
        WITH source, r, target, r.status AS previous
        SET r.status = CASE WHEN previous = 'suggested' THEN $decision ELSE r.status END,
            r.decided_at = CASE WHEN previous = 'suggested' THEN datetime() ELSE r.decided_at END
        REMOVE r._LOCK_
        RETURN previous, {LINK} AS link
        """,
        link_id=str(link_id),
        user_id=str(user_id),
        decision=decision,
    )
    # `previous` is null when an edit deleted the suggestion while this query waited for its
    # lock: the row still comes back, but the relationship is gone. That's a missing link.
    if record is None or record["previous"] is None:
        return None
    return record["previous"], to_python(record["link"])


def linked_note_ids(session: Session, user_id: UUID, note_id: UUID) -> set[UUID]:
    """Ids of the notes that already have a link with this one, in any status or direction.

    The suggestion job (#30) leaves these out of the candidates, so a pair is suggested at
    most once and a rejected pair never comes back.
    """
    records = session.run(
        """
        MATCH (:Note {id: $note_id, user_id: $user_id})-[:LINKED_TO]-
              (other:Note {user_id: $user_id})
        RETURN DISTINCT other.id AS id
        """,
        note_id=str(note_id),
        user_id=str(user_id),
    )
    return {UUID(record["id"]) for record in records}
