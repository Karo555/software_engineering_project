"""`/api/v1/graph` (#34), against real PostgreSQL and Neo4j."""

import time
import uuid

import pytest
from fastapi.testclient import TestClient
from neo4j import Session

GRAPH = "/api/v1/graph"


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


def create(
    client: TestClient,
    auth: dict[str, str],
    entry_date: str = "2026-12-20",
    content: str = "A note",
) -> str:
    response = client.post(
        "/api/v1/notes", json={"content": content, "entry_date": entry_date}, headers=auth
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def link(session: Session, source: str, target: str, status: str = "accepted") -> str:
    link_id = str(uuid.uuid4())
    session.run(
        """
        MATCH (s:Note {id: $source}), (t:Note {id: $target})
        CREATE (s)-[:LINKED_TO {id: $id, status: $status, type: 'supports', score: 0.8,
                                reason: 'Both are about sleep', origin: 'system',
                                created_at: datetime(), decided_at: datetime()}]->(t)
        """,
        id=link_id,
        source=source,
        target=target,
        status=status,
    ).consume()
    return link_id


def test_graph_has_notes_and_accepted_links_only(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    a = create(api_client, ana, "2026-12-01", "First")
    b = create(api_client, ana, "2026-12-02", "Second")
    c = create(api_client, ana, "2026-12-03", "Third")
    accepted = link(neo4j_session, a, b)
    link(neo4j_session, b, c, "suggested")
    link(neo4j_session, c, a, "rejected")

    response = api_client.get(GRAPH, headers=ana)

    assert response.status_code == 200
    body = response.json()
    assert body["nodes"] == [
        {"id": a, "entry_date": "2026-12-01", "preview": "First"},
        {"id": b, "entry_date": "2026-12-02", "preview": "Second"},
        {"id": c, "entry_date": "2026-12-03", "preview": "Third"},
    ]
    assert body["edges"] == [
        {"id": accepted, "source": a, "target": b, "type": "supports", "score": 0.8}
    ]


def test_nodes_carry_a_preview_not_the_full_content(
    api_client: TestClient, ana: dict[str, str]
) -> None:
    create(api_client, ana, content="x" * 5000)

    (node,) = api_client.get(GRAPH, headers=ana).json()["nodes"]

    assert node["preview"] == "x" * 140
    assert set(node) == {"id", "entry_date", "preview"}


def test_empty_graph(api_client: TestClient, ana: dict[str, str]) -> None:
    assert api_client.get(GRAPH, headers=ana).json() == {"nodes": [], "edges": []}


def test_date_range_keeps_only_edges_with_both_ends_inside(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    before = create(api_client, ana, "2026-11-30")
    first = create(api_client, ana, "2026-12-01")
    last = create(api_client, ana, "2026-12-31")
    after = create(api_client, ana, "2027-01-01")
    inside = link(neo4j_session, first, last)
    link(neo4j_session, before, first)
    link(neo4j_session, last, after)

    body = api_client.get(
        GRAPH, params={"from": "2026-12-01", "to": "2026-12-31"}, headers=ana
    ).json()

    assert [node["id"] for node in body["nodes"]] == [first, last]
    assert [edge["id"] for edge in body["edges"]] == [inside]


def test_open_ended_date_range(api_client: TestClient, ana: dict[str, str]) -> None:
    old = create(api_client, ana, "2026-01-01")
    new = create(api_client, ana, "2026-12-01")

    since = api_client.get(GRAPH, params={"from": "2026-06-01"}, headers=ana).json()["nodes"]
    until = api_client.get(GRAPH, params={"to": "2026-06-01"}, headers=ana).json()["nodes"]

    assert [node["id"] for node in since] == [new]
    assert [node["id"] for node in until] == [old]


def test_invalid_date_is_a_validation_error(api_client: TestClient, ana: dict[str, str]) -> None:
    response = api_client.get(GRAPH, params={"from": "yesterday"}, headers=ana)

    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "query.from"


def test_graph_shows_only_the_users_own_notes(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str], ben: dict[str, str]
) -> None:
    mine = create(api_client, ana)
    link(neo4j_session, create(api_client, ben), create(api_client, ben))

    body = api_client.get(GRAPH, headers=ana).json()

    assert [node["id"] for node in body["nodes"]] == [mine]
    assert body["edges"] == []


def test_graph_with_500_notes_responds_in_under_500_ms(
    api_client: TestClient, neo4j_session: Session, ana: dict[str, str]
) -> None:
    """The speed requirement from #34. Notes of about a page each, two accepted links per note."""
    user_id = api_client.get("/api/v1/auth/me", headers=ana).json()["id"]
    neo4j_session.run(
        """
        UNWIND range(0, 499) AS i
        CREATE (:Note {id: randomUUID(), user_id: $user_id, content: $content,
                       entry_date: date('2026-01-01') + duration({days: i % 365}),
                       suggestion_status: 'ready', content_version: 1,
                       created_at: datetime(), updated_at: datetime(), i: i})
        """,
        user_id=user_id,
        content="Slept badly after coffee. " * 80,
    ).consume()
    neo4j_session.run(
        """
        MATCH (s:Note {user_id: $user_id}), (t:Note {user_id: $user_id})
        WHERE t.i IN [(s.i + 1) % 500, (s.i + 7) % 500]
        CREATE (s)-[:LINKED_TO {id: randomUUID(), status: 'accepted', type: 'related',
                                score: 0.7, reason: 'Similar', origin: 'system',
                                created_at: datetime(), decided_at: datetime()}]->(t)
        """,
        user_id=user_id,
    ).consume()

    timings = []
    for _ in range(3):
        started = time.perf_counter()
        response = api_client.get(GRAPH, headers=ana)
        timings.append(time.perf_counter() - started)

    body = response.json()
    assert len(body["nodes"]) == 500
    assert len(body["edges"]) == 1000
    assert min(timings) < 0.5, f"fastest of 3 took {min(timings):.3f} s"
