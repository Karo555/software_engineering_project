"""`/api/v1/notes/{id}/suggestions` and `/api/v1/suggestions` (#31), against real databases.

The suggestion job comes with #30, so these tests write suggested links straight into Neo4j,
in the shape the job will write them.
"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from neo4j import Session

from app.repositories import suggestions

NOTES = "/api/v1/notes"
SUGGESTIONS = "/api/v1/suggestions"


def log_in(client: TestClient, email: str) -> dict[str, str]:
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


def create(client: TestClient, auth: dict[str, str], content: str = "A note") -> str:
    response = client.post(
        NOTES, json={"content": content, "entry_date": "2026-12-20"}, headers=auth
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def suggest(
    session: Session, source: str, target: str, *, score: float = 0.8, status: str = "suggested"
) -> str:
    """Write a link the way the suggestion job does; returns its id."""
    link_id = str(uuid.uuid4())
    session.run(
        """
        MATCH (s:Note {id: $source}), (t:Note {id: $target})
        CREATE (s)-[:LINKED_TO {id: $id, status: $status, type: 'supports', score: $score,
                                reason: 'Both are about sleep', origin: 'system',
                                created_at: datetime(), decided_at: null}]->(t)
        """,
        id=link_id,
        source=source,
        target=target,
        score=score,
        status=status,
    ).consume()
    return link_id


def set_status(session: Session, note_id: str, status: str) -> None:
    session.run(
        "MATCH (n:Note {id: $id}) SET n.suggestion_status = $status", id=note_id, status=status
    ).consume()


# ------------------------------------------------------------- per note (H3)


def test_note_suggestions_are_its_own_best_first(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    note, a, b, c = (create(api_client, ana, f"Note {i}") for i in range(4))
    low = suggest(neo4j_session, note, a, score=0.6)
    high = suggest(neo4j_session, note, b, score=0.9)
    suggest(neo4j_session, c, note, score=0.95)  # made when c was saved: not this note's
    set_status(neo4j_session, note, "ready")

    response = api_client.get(f"{NOTES}/{note}/suggestions", headers=ana)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert [item["id"] for item in body["items"]] == [high, low]
    first = body["items"][0]
    assert first["source"]["id"] == note
    assert first["target"] == {"id": b, "entry_date": "2026-12-20", "preview": "Note 2"}
    assert first["status"] == "suggested"
    assert first["decided_at"] is None


def test_new_note_has_pending_status_and_no_suggestions(
    api_client: TestClient, ana: dict[str, str]
) -> None:
    note = create(api_client, ana)

    response = api_client.get(f"{NOTES}/{note}/suggestions", headers=ana)

    assert response.json() == {"status": "pending", "items": []}


def test_note_suggestions_leave_out_decided_links(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    note, a, b = (create(api_client, ana) for _ in range(3))
    suggest(neo4j_session, note, a, status="accepted")
    suggest(neo4j_session, note, b, status="rejected")

    response = api_client.get(f"{NOTES}/{note}/suggestions", headers=ana)

    assert response.json()["items"] == []


def test_note_suggestions_are_capped_at_five(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    note = create(api_client, ana)
    for i in range(6):
        suggest(neo4j_session, note, create(api_client, ana), score=i / 10)

    items = api_client.get(f"{NOTES}/{note}/suggestions", headers=ana).json()["items"]

    assert [item["score"] for item in items] == [0.5, 0.4, 0.3, 0.2, 0.1]


def test_another_users_note_suggestions_are_not_found(
    api_client: TestClient, ana: dict[str, str], ben: dict[str, str]
) -> None:
    bens = create(api_client, ben)

    for note_id in (bens, str(uuid.uuid4())):
        response = api_client.get(f"{NOTES}/{note_id}/suggestions", headers=ana)
        assert response.status_code == 404
        assert response.json() == {"error": {"code": "not_found", "message": "Note not found."}}


# ------------------------------------------------------------ review queue (H4)


def test_queue_lists_all_pending_suggestions_best_first(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    a, b, c = (create(api_client, ana) for _ in range(3))
    middle = suggest(neo4j_session, a, b, score=0.7)
    best = suggest(neo4j_session, c, a, score=0.9)
    worst = suggest(neo4j_session, b, c, score=0.5)
    suggest(neo4j_session, c, b, status="rejected")

    response = api_client.get(SUGGESTIONS, headers=ana)

    assert response.status_code == 200
    body = response.json()
    assert [item["id"] for item in body["items"]] == [best, middle, worst]
    assert body["total"] == 3


def test_queue_pages_with_limit_and_offset(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    a, b = create(api_client, ana), create(api_client, ana)
    ids = [suggest(neo4j_session, a, b, score=score) for score in (0.9, 0.8, 0.7)]

    body = api_client.get(SUGGESTIONS, params={"limit": 1, "offset": 1}, headers=ana).json()

    assert [item["id"] for item in body["items"]] == [ids[1]]
    assert body["total"] == 3


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"offset": 2**63}]
)
def test_queue_rejects_invalid_paging(
    api_client: TestClient, ana: dict[str, str], params: dict
) -> None:
    assert api_client.get(SUGGESTIONS, params=params, headers=ana).status_code == 422


def test_queue_shows_only_the_users_own_suggestions(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str], ben: dict[str, str]
) -> None:
    suggest(neo4j_session, create(api_client, ben), create(api_client, ben))

    assert api_client.get(SUGGESTIONS, headers=ana).json() == {"items": [], "total": 0}


# ---------------------------------------------------------- accept and reject


@pytest.mark.parametrize("action, status", [("accept", "accepted"), ("reject", "rejected")])
def test_decision_sets_status_and_decided_at(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str], action: str, status: str
) -> None:
    a, b = create(api_client, ana), create(api_client, ana)
    link_id = suggest(neo4j_session, a, b)

    response = api_client.post(f"{SUGGESTIONS}/{link_id}/{action}", headers=ana)

    assert response.status_code == 200, response.text
    link = response.json()
    assert link["id"] == link_id
    assert link["status"] == status
    assert link["source"]["id"] == a and link["target"]["id"] == b
    datetime.fromisoformat(link["decided_at"])
    stored = neo4j_session.run(
        "MATCH ()-[r:LINKED_TO {id: $id}]->() RETURN r.status AS status, keys(r) AS keys",
        id=link_id,
    ).single()
    assert stored["status"] == status
    assert "_LOCK_" not in stored["keys"]


def test_decided_suggestions_leave_the_queue(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    a, b, c = (create(api_client, ana) for _ in range(3))
    accepted = suggest(neo4j_session, a, b)
    rejected = suggest(neo4j_session, a, c)

    api_client.post(f"{SUGGESTIONS}/{accepted}/accept", headers=ana)
    api_client.post(f"{SUGGESTIONS}/{rejected}/reject", headers=ana)

    assert api_client.get(SUGGESTIONS, headers=ana).json()["total"] == 0
    assert api_client.get(f"{NOTES}/{a}/suggestions", headers=ana).json()["items"] == []


def test_accepted_link_shows_on_both_notes(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    a, b = create(api_client, ana), create(api_client, ana)
    link_id = suggest(neo4j_session, a, b)

    api_client.post(f"{SUGGESTIONS}/{link_id}/accept", headers=ana)

    for note in (a, b):
        links = api_client.get(f"{NOTES}/{note}", headers=ana).json()["links"]
        assert [link["id"] for link in links] == [link_id]


def test_rejected_link_is_kept_but_not_shown(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    a, b = create(api_client, ana), create(api_client, ana)
    link_id = suggest(neo4j_session, a, b)

    api_client.post(f"{SUGGESTIONS}/{link_id}/reject", headers=ana)

    assert api_client.get(f"{NOTES}/{a}", headers=ana).json()["links"] == []
    # Kept, so the job knows the pair was already suggested (see linked_note_ids).
    count = neo4j_session.run(
        "MATCH ()-[r:LINKED_TO {id: $id, status: 'rejected'}]->() RETURN count(r) AS n", id=link_id
    ).single()["n"]
    assert count == 1


@pytest.mark.parametrize("first", ["accept", "reject"])
@pytest.mark.parametrize("second", ["accept", "reject"])
def test_second_decision_is_a_conflict(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str], first: str, second: str
) -> None:
    a, b = create(api_client, ana), create(api_client, ana)
    link_id = suggest(neo4j_session, a, b)
    decided = api_client.post(f"{SUGGESTIONS}/{link_id}/{first}", headers=ana).json()

    response = api_client.post(f"{SUGGESTIONS}/{link_id}/{second}", headers=ana)

    assert response.status_code == 409
    status = {"accept": "accepted", "reject": "rejected"}[first]
    assert response.json() == {
        "error": {"code": "conflict", "message": f"This suggestion has already been {status}."}
    }
    after = api_client.get(f"{NOTES}/{a}", headers=ana).json()["links"]
    assert after == ([decided] if first == "accept" else [])


def test_simultaneous_decisions_have_one_winner(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    a, b = create(api_client, ana), create(api_client, ana)
    link_id = suggest(neo4j_session, a, b)
    actions = ["accept", "reject"] * 4

    with ThreadPoolExecutor(len(actions)) as pool:
        responses = list(
            pool.map(
                lambda action: api_client.post(f"{SUGGESTIONS}/{link_id}/{action}", headers=ana),
                actions,
            )
        )

    winners = [r for r in responses if r.status_code == 200]
    assert len(winners) == 1
    assert sorted(r.status_code for r in responses) == [200] + [409] * (len(actions) - 1)
    stored = neo4j_session.run(
        "MATCH ()-[r:LINKED_TO {id: $id}]->() RETURN r.status AS status", id=link_id
    ).single()["status"]
    assert stored == winners[0].json()["status"]


def test_another_users_suggestion_is_not_found(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str], ben: dict[str, str]
) -> None:
    bens = suggest(neo4j_session, create(api_client, ben), create(api_client, ben))

    for link_id in (bens, str(uuid.uuid4())):
        for action in ("accept", "reject"):
            response = api_client.post(f"{SUGGESTIONS}/{link_id}/{action}", headers=ana)
            assert response.status_code == 404
            assert response.json()["error"]["message"] == "Suggestion not found."
    status = neo4j_session.run(
        "MATCH ()-[r:LINKED_TO {id: $id}]->() RETURN r.status AS status", id=bens
    ).single()["status"]
    assert status == "suggested"


def test_invalid_link_id_is_a_validation_error(api_client: TestClient, ana: dict[str, str]) -> None:
    response = api_client.post(f"{SUGGESTIONS}/not-a-uuid/accept", headers=ana)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "path.link_id"


# ----------------------------------------------------- never suggested again


def test_linked_note_ids_covers_every_status_and_direction(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str], ben: dict[str, str]
) -> None:
    note, out, into, rejected, unlinked = (create(api_client, ana) for _ in range(5))
    suggest(neo4j_session, note, out)
    suggest(neo4j_session, into, note, status="accepted")
    suggest(neo4j_session, note, rejected, status="rejected")
    user_id = uuid.UUID(api_client.get("/api/v1/auth/me", headers=ana).json()["id"])

    linked = suggestions.linked_note_ids(neo4j_session, user_id, uuid.UUID(note))

    assert linked == {uuid.UUID(out), uuid.UUID(into), uuid.UUID(rejected)}
    assert uuid.UUID(unlinked) not in linked


def test_linked_note_ids_is_scoped_to_the_user(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str], ben: dict[str, str]
) -> None:
    bens, other = create(api_client, ben), create(api_client, ben)
    suggest(neo4j_session, bens, other)
    ana_id = uuid.UUID(api_client.get("/api/v1/auth/me", headers=ana).json()["id"])

    assert suggestions.linked_note_ids(neo4j_session, ana_id, uuid.UUID(bens)) == set()


def test_deciding_during_an_edit_never_fails(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    """An edit locks the note, then its links; a decision locks the link, then its notes. When
    both run at once Neo4j aborts one as a deadlock, and it must be retried, not become a 500.
    Each round sends both at the same moment."""
    for round_ in range(30):
        a, b = create(api_client, ana), create(api_client, ana)
        link_id = suggest(neo4j_session, a, b)

        with ThreadPoolExecutor(2) as pool:
            edit = pool.submit(
                api_client.patch, f"{NOTES}/{a}", json={"content": f"Edit {round_}"}, headers=ana
            )
            accept = pool.submit(api_client.post, f"{SUGGESTIONS}/{link_id}/accept", headers=ana)

        assert edit.result().status_code == 200, edit.result().text
        # 200 if the accept went first, 404 if the edit had already dropped the suggestion.
        assert accept.result().status_code in (200, 404), accept.result().text
        links = api_client.get(f"{NOTES}/{a}", headers=ana).json()["links"]
        assert [link["id"] for link in links] == (
            [link_id] if accept.result().status_code == 200 else []
        )
