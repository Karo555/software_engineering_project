"""Checks on the demo dataset. Only the user test needs a database."""

from unittest.mock import MagicMock

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import seed
from app.auth.passwords import verify_password
from app.db.models import User
from app.repositories.seed import replace_demo_graph


@pytest.fixture
def no_demo_user(postgres_engine):
    def remove():
        with Session(postgres_engine) as session:
            session.execute(delete(User).where(User.email == seed.DEMO_EMAIL))
            session.commit()

    remove()
    yield
    remove()


def test_there_are_500_different_notes():
    notes = seed.build_notes()

    assert len(notes) == 500
    assert len({note["id"] for note in notes}) == 500
    assert len({note["content"] for note in notes}) == 500


def test_the_dataset_is_the_same_every_time():
    notes = seed.build_notes()

    assert notes == seed.build_notes()
    assert seed.build_links(notes) == seed.build_links(notes)


def test_links_follow_the_api_contract():
    notes = {note["id"]: note for note in seed.build_notes()}
    links = seed.build_links(list(notes.values()))

    # At most one link per pair of notes, in either direction, and never to itself.
    pairs = {frozenset((link["source"], link["target"])) for link in links}
    assert len(pairs) == len(links)
    assert all(len(pair) == 2 for pair in pairs)
    for link in links:
        properties = link["properties"]
        assert notes[link["source"]]["created_at"] > notes[link["target"]]["created_at"]
        assert properties["type"] in {
            "related",
            "supports",
            "contradicts",
            "extends",
            "example_of",
        }
        assert (properties["decided_at"] is None) == (properties["status"] == "suggested")
    assert {link["properties"]["status"] for link in links} == {
        "suggested",
        "accepted",
        "rejected",
    }


def test_every_graph_query_is_limited_to_the_demo_user():
    tx = MagicMock()

    replace_demo_graph(tx, "user-1", [], [])

    assert tx.run.call_count == 3
    for call in tx.run.call_args_list:
        assert "user_id: $user_id" in call.args[0]
        assert call.kwargs["user_id"] == "user-1"


def test_seeding_the_user_twice_creates_one_account(postgres_engine, no_demo_user):
    assert seed.seed_user(postgres_engine) == seed.seed_user(postgres_engine)

    with Session(postgres_engine) as session:
        user = session.get(User, seed.DEMO_USER_ID)
        assert verify_password(password_hash=user.password_hash, password=seed.DEMO_PASSWORD)


def test_an_account_registered_by_hand_is_left_alone(postgres_engine, no_demo_user):
    with Session(postgres_engine) as session:
        session.add(User(email=seed.DEMO_EMAIL, password_hash="x"))
        session.commit()

    with pytest.raises(SystemExit):
        seed.seed_user(postgres_engine)
