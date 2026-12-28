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


def update_note_content(
    session: Session, user_id: UUID, note_id: UUID, content: str
) -> dict[str, Any] | None:
    """Replace the note's content. Returns the note, or None if it isn't the user's.

    `content_version` goes up by one, so suggestion jobs for the old content stop (see
    "Suggestions" in docs/api/README.md).
    """
    record = session.run(
        """
        MATCH (n:Note {id: $note_id, user_id: $user_id})
        SET n.content = $content,
            n.content_version = coalesce(n.content_version, 0) + 1,
            n.updated_at = datetime()
        RETURN n {.id, .content, .entry_date, .created_at, .updated_at} AS note
        """,
        note_id=str(note_id),
        user_id=str(user_id),
        content=content,
    ).single()
    return record["note"] if record else None


def delete_note(session: Session, user_id: UUID, note_id: UUID) -> bool:
    """Delete the note and all its relationships (links and mentions).

    Returns False if it doesn't exist or isn't the user's, so nothing was deleted.
    """
    record = session.run(
        """
        MATCH (n:Note {id: $note_id, user_id: $user_id})
        DETACH DELETE n
        RETURN count(*) AS deleted
        """,
        note_id=str(note_id),
        user_id=str(user_id),
    ).single()
    return record is not None and record["deleted"] > 0
