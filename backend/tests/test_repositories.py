"""Rules for the repository layer, and checks on its queries that need no database."""

import inspect
import pkgutil
from importlib import import_module
from unittest.mock import MagicMock
from uuid import uuid4

from app import repositories
from app.repositories import notes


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
