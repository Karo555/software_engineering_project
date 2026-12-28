"""Queries about notes. The rest of the note operations come with the notes API (#22)."""

from typing import Any
from uuid import UUID

from neo4j import Session


def get_note(session: Session, user_id: UUID, note_id: UUID) -> dict[str, Any] | None:
    """Return the note, or None if it doesn't exist or belongs to another user."""
    record = session.run(
        """
        MATCH (n:Note {id: $note_id, user_id: $user_id})
        RETURN n {.id, .content, .entry_date, .created_at, .updated_at} AS note
        """,
        note_id=str(note_id),  # Neo4j has no UUID type, so ids are stored as strings
        user_id=str(user_id),
    ).single()
    return record["note"] if record else None
