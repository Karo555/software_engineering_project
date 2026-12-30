"""Queries about notes. Every function takes the user's id and only touches their notes.

Another user's note behaves exactly like a missing one (None or False), so the API can answer
404 for both and nobody can find out whether an id exists.

Properties are drawn in docs/diagrams/data-model.drawio. Neo4j has no UUID type, so ids are
stored as strings; `entry_date` is a Neo4j date and the timestamps are datetimes.
"""

from datetime import date
from typing import Any
from uuid import UUID, uuid4

from neo4j import Session

# The properties returned for a note, as in the `Note` schema of docs/api/openapi.yaml.
_NOTE = """n {
    .id, .content, .entry_date, .suggestion_status, .content_version, .created_at, .updated_at
}"""

# A short reference to a note, as in the `NoteSummary` schema.
_SUMMARY = "{{id: {0}.id, entry_date: {0}.entry_date, preview: left({0}.content, 140)}}"


def create_note(session: Session, user_id: UUID, content: str, entry_date: date) -> dict[str, Any]:
    """Save a new note. Its suggestions start as `pending`; the job comes with #30."""
    record = session.run(
        f"""
        CREATE (n:Note {{
            id: $note_id, user_id: $user_id, content: $content, entry_date: $entry_date,
            suggestion_status: 'pending', content_version: 1,
            created_at: datetime(), updated_at: datetime()
        }})
        RETURN {_NOTE} AS note
        """,
        note_id=str(uuid4()),
        user_id=str(user_id),
        content=content,
        entry_date=entry_date,
    ).single()
    return _native(record["note"])


def list_notes(
    session: Session,
    user_id: UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """A page of the user's notes, newest entry date first, and how many match in total."""
    where = """
        MATCH (n:Note {user_id: $user_id})
        WHERE ($date_from IS NULL OR n.entry_date >= $date_from)
          AND ($date_to IS NULL OR n.entry_date <= $date_to)
    """
    params = {"user_id": str(user_id), "date_from": date_from, "date_to": date_to}
    total = session.run(f"{where} RETURN count(n) AS total", params).single()["total"]
    records = session.run(
        f"""
        {where}
        RETURN {_NOTE} AS note
        ORDER BY n.entry_date DESC, n.created_at DESC, n.id
        SKIP $offset LIMIT $limit
        """,
        params,
        offset=offset,
        limit=limit,
    )
    return [_native(record["note"]) for record in records], total


def get_note(session: Session, user_id: UUID, note_id: UUID) -> dict[str, Any] | None:
    """Return the note, or None if it doesn't exist or belongs to another user."""
    record = session.run(
        f"""
        MATCH (n:Note {{id: $note_id, user_id: $user_id}})
        RETURN {_NOTE} AS note
        """,
        note_id=str(note_id),
        user_id=str(user_id),
    ).single()
    return _native(record["note"]) if record else None


def get_accepted_links(session: Session, user_id: UUID, note_id: UUID) -> list[dict[str, Any]]:
    """The note's accepted links, in either direction, as in the `Link` schema."""
    records = session.run(
        f"""
        MATCH (n:Note {{id: $note_id, user_id: $user_id}})-[r:LINKED_TO {{status: 'accepted'}}]-()
        MATCH (source:Note {{user_id: $user_id}})-[r]->(target:Note {{user_id: $user_id}})
        RETURN r {{
            .id, .status, .type, .score, .reason, .origin, .created_at, .decided_at,
            source: {_SUMMARY.format("source")},
            target: {_SUMMARY.format("target")}
        }} AS link
        ORDER BY r.decided_at DESC, r.id
        """,
        note_id=str(note_id),
        user_id=str(user_id),
    )
    return [_native(record["link"]) for record in records]


def update_note(
    session: Session,
    user_id: UUID,
    note_id: UUID,
    *,
    content: str | None = None,
    entry_date: date | None = None,
) -> dict[str, Any] | None:
    """Change the content and/or entry date. Returns the note, or None if it isn't the user's.

    When the content changes (see `PATCH /notes/{note_id}` in docs/api/openapi.yaml):
    - links to or from the note that are still `suggested` are deleted, because their reason
      may no longer be true; accepted and rejected links are kept;
    - `content_version` goes up by one, so older suggestion jobs stop without writing;
    - `suggestion_status` goes back to `pending`, and the old embedding is removed.
    Changing only the entry date does none of this.
    """
    record = session.run(
        f"""
        MATCH (n:Note {{id: $note_id, user_id: $user_id}})
        // Writing first locks the note, so the comparison below sees the content left by any
        // save that was running at the same time, and the version can't be bumped from stale data.
        SET n.updated_at = datetime()
        WITH n, ($content IS NOT NULL AND $content <> n.content) AS content_changed
        CALL (n, content_changed) {{
            WITH n WHERE content_changed
            MATCH (n)-[r:LINKED_TO {{status: 'suggested'}}]-()
            DELETE r
        }}
        SET n.content = coalesce($content, n.content),
            n.entry_date = coalesce($entry_date, n.entry_date),
            n.content_version = coalesce(n.content_version, 0)
                + CASE WHEN content_changed THEN 1 ELSE 0 END,
            n.suggestion_status = CASE WHEN content_changed
                THEN 'pending' ELSE n.suggestion_status END,
            n.embedding = CASE WHEN content_changed THEN null ELSE n.embedding END
        RETURN {_NOTE} AS note
        """,
        note_id=str(note_id),
        user_id=str(user_id),
        content=content,
        entry_date=entry_date,
    ).single()
    return _native(record["note"]) if record else None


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


def _native(value: Any) -> Any:
    """Convert Neo4j's date and time types to Python's, inside dicts and lists too."""
    if isinstance(value, dict):
        return {key: _native(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_native(item) for item in value]
    to_native = getattr(value, "to_native", None)
    return to_native() if callable(to_native) else value
