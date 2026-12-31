"""Rules for the repository layer, and checks on its queries that need no database."""

import inspect
import pkgutil
from importlib import import_module
from unittest.mock import MagicMock
from uuid import uuid4

from app import repositories
from app.repositories import notes, suggestions


def repository_functions():
    """Every public function defined in any module of app/repositories."""
    for info in pkgutil.walk_packages(repositories.__path__, f"{repositories.__name__}."):
        module = import_module(info.name)
        for name, function in inspect.getmembers(module, inspect.isfunction):
            if function.__module__ == module.__name__ and not name.startswith("_"):
                yield function


def test_every_repository_function_requires_a_user_id():
    functions = list(repository_functions())
    assert functions  # otherwise this test would pass without checking anything

    for function in functions:
        user_id = inspect.signature(function).parameters.get("user_id")
        assert user_id is not None, f"{function.__qualname__} has no user_id parameter"
        assert user_id.default is inspect.Parameter.empty, (
            f"{function.__qualname__}: user_id must not have a default"
        )


def test_get_note_filters_by_user_id():
    session = MagicMock()
    session.run.return_value.single.return_value = {"note": {"content": "hello"}}
    user_id, note_id = uuid4(), uuid4()

    assert notes.get_note(session, user_id, note_id) == {"content": "hello"}

    query = session.run.call_args.args[0]
    assert "user_id: $user_id" in query
    assert session.run.call_args.kwargs == {"user_id": str(user_id), "note_id": str(note_id)}


def test_get_note_returns_none_when_nothing_matches():
    session = MagicMock()
    session.run.return_value.single.return_value = None

    assert notes.get_note(session, uuid4(), uuid4()) is None


def test_suggestion_deleted_while_waiting_for_its_lock_is_missing():
    """An edit can delete the suggestion while a decision waits for the lock. The row still
    comes back, with `previous` null; that must read as missing (404), not as a decided link
    (409). The race is rare, so this stubs the database instead of timing real requests."""
    session = MagicMock()
    session.execute_write.return_value = {"previous": None, "link": {"id": None}}

    assert suggestions.decide_suggestion(session, uuid4(), uuid4(), "accepted") is None


def test_decided_suggestion_reports_its_previous_status():
    session = MagicMock()
    session.execute_write.return_value = {"previous": "rejected", "link": {"status": "rejected"}}

    assert suggestions.decide_suggestion(session, uuid4(), uuid4(), "accepted") == (
        "rejected",
        {"status": "rejected"},
    )
