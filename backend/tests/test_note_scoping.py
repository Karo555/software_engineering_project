"""User A can't read, edit or delete user B's notes (#21), against a real Neo4j.

The repository functions are where the `user_id` filter lives, so this is where it's proven.
The notes API (#22) calls them with the id from `CurrentUser`.
"""

import uuid

import pytest
from neo4j import Session

from app.repositories import notes

ANA = uuid.uuid4()
BEN = uuid.uuid4()


def create_note(session: Session, user_id: uuid.UUID, content: str) -> uuid.UUID:
    note_id = uuid.uuid4()
    session.run(
        """
        CREATE (:Note {id: $id, user_id: $user_id, content: $content, entry_date: date(),
                       content_version: 1, created_at: datetime(), updated_at: datetime()})
        """,
        id=str(note_id),
        user_id=str(user_id),
        content=content,
    ).consume()
    return note_id


def stored_content(session: Session, note_id: uuid.UUID) -> str | None:
    record = session.run(
        "MATCH (n:Note {id: $id}) RETURN n.content AS content", id=str(note_id)
    ).single()
    return record["content"] if record else None


@pytest.fixture
def bens_note(neo4j_session: Session) -> uuid.UUID:
    return create_note(neo4j_session, BEN, "Ben's private note")


# -------------------------------------------------- another user's note


def test_user_cannot_read_another_users_note(neo4j_session: Session, bens_note: uuid.UUID) -> None:
    assert notes.get_note(neo4j_session, ANA, bens_note) is None


def test_user_cannot_edit_another_users_note(neo4j_session: Session, bens_note: uuid.UUID) -> None:
    assert notes.update_note(neo4j_session, ANA, bens_note, content="changed by Ana") is None

    assert stored_content(neo4j_session, bens_note) == "Ben's private note"


def test_user_cannot_delete_another_users_note(
    neo4j_session: Session, bens_note: uuid.UUID
) -> None:
    assert notes.delete_note(neo4j_session, ANA, bens_note) is False

    assert stored_content(neo4j_session, bens_note) == "Ben's private note"


def test_another_users_note_looks_the_same_as_a_missing_one(
    neo4j_session: Session, bens_note: uuid.UUID
) -> None:
    # The API turns both into 404, so nobody can find out whether an id exists.
    missing = uuid.uuid4()
    assert notes.get_note(neo4j_session, ANA, bens_note) == notes.get_note(
        neo4j_session, ANA, missing
    )
    assert notes.delete_note(neo4j_session, ANA, bens_note) == notes.delete_note(
        neo4j_session, ANA, missing
    )


# -------------------------------------------------------- their own note


def test_user_can_read_edit_and_delete_their_own_note(
    neo4j_session: Session, bens_note: uuid.UUID
) -> None:
    anas_note = create_note(neo4j_session, ANA, "Ana's note")

    assert notes.get_note(neo4j_session, ANA, anas_note)["content"] == "Ana's note"

    updated = notes.update_note(neo4j_session, ANA, anas_note, content="Ana's edited note")
    assert updated["content"] == "Ana's edited note"

    assert notes.delete_note(neo4j_session, ANA, anas_note) is True
    assert stored_content(neo4j_session, anas_note) is None
    assert stored_content(neo4j_session, bens_note) == "Ben's private note"


def test_editing_content_bumps_the_content_version(neo4j_session: Session) -> None:
    note_id = create_note(neo4j_session, ANA, "first")

    notes.update_note(neo4j_session, ANA, note_id, content="second")

    record = neo4j_session.run(
        "MATCH (n:Note {id: $id}) RETURN n.content_version AS v", id=str(note_id)
    ).single()
    assert record["v"] == 2


def test_deleting_a_note_removes_its_links_and_mentions(neo4j_session: Session) -> None:
    note_id = create_note(neo4j_session, ANA, "linked note")
    other_id = create_note(neo4j_session, ANA, "other note")
    neo4j_session.run(
        """
        MATCH (a:Note {id: $a}), (b:Note {id: $b})
        CREATE (a)-[:LINKED_TO {id: randomUUID(), type: 'related'}]->(b)
        CREATE (a)-[:MENTIONS]->(:Concept {id: randomUUID(), user_id: $user,
                                           normalized_name: 'graphs'})
        """,
        a=str(note_id),
        b=str(other_id),
        user=str(ANA),
    ).consume()

    assert notes.delete_note(neo4j_session, ANA, note_id) is True

    relationships = neo4j_session.run("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"]
    assert relationships == 0
    assert stored_content(neo4j_session, other_id) == "other note"
