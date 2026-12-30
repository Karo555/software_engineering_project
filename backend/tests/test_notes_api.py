"""`/api/v1/notes` (#22), against real PostgreSQL and Neo4j.

That every route needs a token is checked for all routes in test_auth_dependency.py.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from neo4j import Session

NOTES = "/api/v1/notes"


def log_in(client: TestClient, email: str) -> dict[str, str]:
    """Register and log in; returns the Authorization header."""
    credentials = {"email": email, "password": "long enough"}
    client.post("/api/v1/auth/register", json=credentials)
    token = client.post("/api/v1/auth/login", json=credentials).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def ana(api_client: TestClient) -> dict[str, str]:
    return log_in(api_client, "ana@example.com")


@pytest.fixture
def ben(api_client: TestClient) -> dict[str, str]:
    return log_in(api_client, "ben@example.com")


def create(client: TestClient, auth: dict[str, str], content: str, entry_date: str) -> dict:
    response = client.post(NOTES, json={"content": content, "entry_date": entry_date}, headers=auth)
    assert response.status_code == 201, response.text
    return response.json()


def link(session: Session, source: str, target: str, status: str) -> None:
    session.run(
        """
        MATCH (s:Note {id: $source}), (t:Note {id: $target})
        CREATE (s)-[:LINKED_TO {id: randomUUID(), status: $status, type: 'supports', score: 0.8,
                                reason: 'Both are about sleep', origin: 'system',
                                created_at: datetime(), decided_at: datetime()}]->(t)
        """,
        source=source,
        target=target,
        status=status,
    ).consume()


def link_statuses(session: Session, note_id: str) -> list[str]:
    records = session.run(
        "MATCH (:Note {id: $id})-[r:LINKED_TO]-() RETURN r.status AS status ORDER BY status",
        id=note_id,
    )
    return [record["status"] for record in records]


# ------------------------------------------------------------------- create


def test_create_returns_the_saved_note(api_client: TestClient, ana: dict[str, str]) -> None:
    note = create(api_client, ana, "Slept badly after coffee at 6pm.", "2026-12-20")

    assert set(note) == {
        "id", "content", "entry_date", "suggestion_status", "content_version",
        "created_at", "updated_at",
    }  # fmt: skip
    uuid.UUID(note["id"])
    assert note["content"] == "Slept badly after coffee at 6pm."
    assert note["entry_date"] == "2026-12-20"
    assert note["suggestion_status"] == "pending"
    assert note["content_version"] == 1
    assert datetime.fromisoformat(note["created_at"]) == datetime.fromisoformat(note["updated_at"])


def test_created_note_is_stored_under_the_user(
    api_client: TestClient, ana: dict[str, str], neo4j_session: Session
) -> None:
    note = create(api_client, ana, "hello", "2026-12-20")
    me = api_client.get("/api/v1/auth/me", headers=ana).json()

    record = neo4j_session.run(
        "MATCH (n:Note {id: $id}) RETURN n.user_id AS user_id, n.entry_date AS d", id=note["id"]
    ).single()
    assert record["user_id"] == me["id"]
    assert record["d"].iso_format() == "2026-12-20"  # a Neo4j date, not a string


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"entry_date": "2026-12-20"}, "body.content"),
        ({"content": "", "entry_date": "2026-12-20"}, "body.content"),
        ({"content": "x" * 20001, "entry_date": "2026-12-20"}, "body.content"),
        ({"content": "hello"}, "body.entry_date"),
        ({"content": "hello", "entry_date": "20 December"}, "body.entry_date"),
        ({"content": "hello", "entry_date": "2026-02-30"}, "body.entry_date"),
        ({"content": "hello", "entry_date": 0}, "body.entry_date"),  # not a timestamp
        ({"content": "hello", "entry_date": 1766000000}, "body.entry_date"),
    ],
)
def test_invalid_note_is_rejected(
    api_client: TestClient, ana: dict[str, str], body: dict, field: str
) -> None:
    response = api_client.post(NOTES, json=body, headers=ana)

    assert response.status_code == 422
    assert field in {detail["field"] for detail in response.json()["error"]["details"]}


# --------------------------------------------------------------------- list


def test_list_is_newest_entry_date_first(api_client: TestClient, ana: dict[str, str]) -> None:
    create(api_client, ana, "middle", "2026-12-10")
    create(api_client, ana, "newest", "2026-12-20")
    create(api_client, ana, "oldest", "2026-12-01")

    body = api_client.get(NOTES, headers=ana).json()

    assert [note["content"] for note in body["items"]] == ["newest", "middle", "oldest"]
    assert body["total"] == 3


def test_list_filters_by_entry_date(api_client: TestClient, ana: dict[str, str]) -> None:
    for day in ("2026-12-01", "2026-12-10", "2026-12-20"):
        create(api_client, ana, day, day)

    body = api_client.get(NOTES, params={"from": "2026-12-05", "to": "2026-12-20"}, headers=ana)

    assert [note["entry_date"] for note in body.json()["items"]] == ["2026-12-20", "2026-12-10"]
    assert body.json()["total"] == 2


def test_list_pages_with_limit_and_offset(api_client: TestClient, ana: dict[str, str]) -> None:
    for day in range(1, 6):
        create(api_client, ana, f"day {day}", f"2026-12-0{day}")

    body = api_client.get(NOTES, params={"limit": 2, "offset": 2}, headers=ana).json()

    assert [note["content"] for note in body["items"]] == ["day 3", "day 2"]
    assert body["total"] == 5  # all matching notes, not just this page


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"offset": -1},
        {"offset": 2**63},  # would overflow the Neo4j driver
        {"from": "yesterday"},
    ],
)
def test_list_rejects_invalid_parameters(
    api_client: TestClient, ana: dict[str, str], params: dict
) -> None:
    assert api_client.get(NOTES, params=params, headers=ana).status_code == 422


def test_list_shows_only_the_users_own_notes(
    api_client: TestClient, ana: dict[str, str], ben: dict[str, str]
) -> None:
    create(api_client, ana, "Ana's", "2026-12-20")
    create(api_client, ben, "Ben's", "2026-12-20")

    body = api_client.get(NOTES, headers=ana).json()

    assert [note["content"] for note in body["items"]] == ["Ana's"]
    assert body["total"] == 1


# ---------------------------------------------------------------------- get


def test_get_returns_the_note_with_its_accepted_links(
    api_client: TestClient, ana: dict[str, str], neo4j_session: Session
) -> None:
    note = create(api_client, ana, "Coffee late keeps me awake.", "2026-12-20")
    supported = create(api_client, ana, "Caffeine has a long half-life.", "2026-12-01")
    supporter = create(api_client, ana, "Slept fine on a no-coffee day.", "2026-12-21")
    suggested = create(api_client, ana, "Tea in the evening.", "2026-12-19")
    link(neo4j_session, note["id"], supported["id"], "accepted")
    link(neo4j_session, supporter["id"], note["id"], "accepted")  # the other direction
    link(neo4j_session, note["id"], suggested["id"], "suggested")

    response = api_client.get(f"{NOTES}/{note['id']}", headers=ana)

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "Coffee late keeps me awake."
    pairs = {(item["source"]["id"], item["target"]["id"]) for item in body["links"]}
    assert pairs == {(note["id"], supported["id"]), (supporter["id"], note["id"])}
    first = body["links"][0]
    assert first["status"] == "accepted"
    assert set(first["source"]) == {"id", "entry_date", "preview"}


def test_link_preview_is_at_most_140_characters(
    api_client: TestClient, ana: dict[str, str], neo4j_session: Session
) -> None:
    note = create(api_client, ana, "short", "2026-12-20")
    other = create(api_client, ana, "y" * 500, "2026-12-01")
    link(neo4j_session, note["id"], other["id"], "accepted")

    body = api_client.get(f"{NOTES}/{note['id']}", headers=ana).json()

    assert body["links"][0]["target"]["preview"] == "y" * 140


def test_another_users_note_is_not_found(
    api_client: TestClient, ana: dict[str, str], ben: dict[str, str]
) -> None:
    bens = create(api_client, ben, "Ben's", "2026-12-20")
    url = f"{NOTES}/{bens['id']}"

    for response in (
        api_client.get(url, headers=ana),
        api_client.patch(url, json={"content": "hacked"}, headers=ana),
        api_client.delete(url, headers=ana),
    ):
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found", "message": "Note not found."}}

    assert api_client.get(url, headers=ben).json()["content"] == "Ben's"


def test_missing_note_looks_the_same_as_another_users(
    api_client: TestClient, ana: dict[str, str], ben: dict[str, str]
) -> None:
    bens = create(api_client, ben, "Ben's", "2026-12-20")

    theirs = api_client.get(f"{NOTES}/{bens['id']}", headers=ana)
    missing = api_client.get(f"{NOTES}/{uuid.uuid4()}", headers=ana)

    assert (theirs.status_code, theirs.json()) == (missing.status_code, missing.json())


def test_invalid_note_id_is_a_validation_error(api_client: TestClient, ana: dict[str, str]) -> None:
    response = api_client.get(f"{NOTES}/not-a-uuid", headers=ana)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "path.note_id"


# -------------------------------------------------------------------- patch


def test_editing_content_restarts_suggestions(
    api_client: TestClient, ana: dict[str, str], neo4j_session: Session
) -> None:
    note = create(api_client, ana, "first", "2026-12-20")
    neo4j_session.run(
        "MATCH (n:Note {id: $id}) SET n.suggestion_status = 'ready', n.embedding = [0.1, 0.2]",
        id=note["id"],
    ).consume()

    response = api_client.patch(f"{NOTES}/{note['id']}", json={"content": "second"}, headers=ana)

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "second"
    assert body["content_version"] == 2
    assert body["suggestion_status"] == "pending"
    assert body["updated_at"] > note["updated_at"]
    stored = neo4j_session.run(
        "MATCH (n:Note {id: $id}) RETURN n.embedding AS e", id=note["id"]
    ).single()
    assert stored["e"] is None  # the old embedding no longer matches the content


def test_editing_content_drops_only_suggested_links(
    api_client: TestClient, ana: dict[str, str], neo4j_session: Session
) -> None:
    note = create(api_client, ana, "first", "2026-12-20")
    for status in ("suggested", "accepted", "rejected"):
        other = create(api_client, ana, status, "2026-12-01")
        link(neo4j_session, other["id"], note["id"], status)

    api_client.patch(f"{NOTES}/{note['id']}", json={"content": "second"}, headers=ana)

    assert link_statuses(neo4j_session, note["id"]) == ["accepted", "rejected"]


def test_editing_only_the_date_keeps_suggestions(
    api_client: TestClient, ana: dict[str, str], neo4j_session: Session
) -> None:
    note = create(api_client, ana, "same", "2026-12-20")
    other = create(api_client, ana, "other", "2026-12-01")
    link(neo4j_session, note["id"], other["id"], "suggested")

    response = api_client.patch(
        f"{NOTES}/{note['id']}", json={"entry_date": "2026-12-19"}, headers=ana
    )

    body = response.json()
    assert body["entry_date"] == "2026-12-19"
    assert body["content_version"] == 1
    assert link_statuses(neo4j_session, note["id"]) == ["suggested"]


def test_saving_the_same_content_is_not_a_change(
    api_client: TestClient, ana: dict[str, str]
) -> None:
    note = create(api_client, ana, "same", "2026-12-20")

    body = api_client.patch(f"{NOTES}/{note['id']}", json={"content": "same"}, headers=ana).json()

    assert body["content_version"] == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"content": None},
        {"entry_date": None},
        {"content": ""},
        {"entry_date": "x"},
        {"entry_date": 0},
    ],
)
def test_invalid_edit_is_rejected(api_client: TestClient, ana: dict[str, str], body: dict) -> None:
    note = create(api_client, ana, "hello", "2026-12-20")

    response = api_client.patch(f"{NOTES}/{note['id']}", json=body, headers=ana)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_overlapping_edits_never_share_a_version_with_different_content(
    api_client: TestClient, ana: dict[str, str]
) -> None:
    """Each content version must name exactly one content, or a suggestion job started for one
    text could write its results against another (#30). Saves are sent at the same time, so
    without the note being locked before the comparison some of them read stale content."""
    note = create(api_client, ana, "old", "2026-12-20")
    contents = ["NEW", "old"] * 10

    with ThreadPoolExecutor(len(contents)) as pool:
        responses = list(
            pool.map(
                lambda content: api_client.patch(
                    f"{NOTES}/{note['id']}", json={"content": content}, headers=ana
                ),
                contents,
            )
        )

    seen: dict[int, set[str]] = {}
    for response in responses:
        assert response.status_code == 200, response.text
        body = response.json()
        seen.setdefault(body["content_version"], set()).add(body["content"])
    assert all(len(texts) == 1 for texts in seen.values()), seen
    final = api_client.get(f"{NOTES}/{note['id']}", headers=ana).json()
    assert seen[final["content_version"]] == {final["content"]}


# ------------------------------------------------------------------- delete


def test_delete_removes_the_note_and_its_relationships(
    api_client: TestClient, ana: dict[str, str], neo4j_session: Session
) -> None:
    note = create(api_client, ana, "to delete", "2026-12-20")
    other = create(api_client, ana, "stays", "2026-12-01")
    link(neo4j_session, note["id"], other["id"], "accepted")
    neo4j_session.run(
        """
        MATCH (n:Note {id: $id})
        CREATE (n)-[:MENTIONS]->(:Concept {id: randomUUID(), user_id: n.user_id,
                                           normalized_name: 'sleep'})
        """,
        id=note["id"],
    ).consume()

    response = api_client.delete(f"{NOTES}/{note['id']}", headers=ana)

    assert response.status_code == 204
    assert response.content == b""
    assert api_client.get(f"{NOTES}/{note['id']}", headers=ana).status_code == 404
    assert neo4j_session.run("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"] == 0
    assert api_client.get(f"{NOTES}/{other['id']}", headers=ana).status_code == 200


def test_deleting_twice_is_not_found(api_client: TestClient, ana: dict[str, str]) -> None:
    note = create(api_client, ana, "once", "2026-12-20")

    assert api_client.delete(f"{NOTES}/{note['id']}", headers=ana).status_code == 204
    assert api_client.delete(f"{NOTES}/{note['id']}", headers=ana).status_code == 404
