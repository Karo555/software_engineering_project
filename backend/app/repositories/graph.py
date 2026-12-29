"""The graph view's data (H5): the user's notes and the accepted links between them."""

from datetime import date
from typing import Any
from uuid import UUID

from neo4j import ManagedTransaction, Session

from app.db.neo4j import to_python
from app.repositories.notes import SUMMARY

_IN_RANGE = """
    ($date_from IS NULL OR {0}.entry_date >= $date_from)
    AND ($date_to IS NULL OR {0}.entry_date <= $date_to)
"""


def get_graph(
    session: Session,
    user_id: UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The user's notes in the date range, as summaries, and the accepted links between them.

    A link is only included when both of its notes are, so every edge's ends are in the nodes.
    Suggested and rejected links never are. Both lists are read in one transaction, so a note
    deleted in between can't leave an edge pointing at nothing.
    """
    params = {"user_id": str(user_id), "date_from": date_from, "date_to": date_to}

    def read(tx: ManagedTransaction) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        nodes = tx.run(
            f"""
            MATCH (n:Note {{user_id: $user_id}})
            WHERE {_IN_RANGE.format("n")}
            RETURN {SUMMARY.format("n")} AS node
            ORDER BY n.entry_date, n.created_at, n.id
            """,
            params,
        )
        node_list = [to_python(record["node"]) for record in nodes]
        edges = tx.run(
            f"""
            MATCH (s:Note {{user_id: $user_id}})-[r:LINKED_TO {{status: 'accepted'}}]->
                  (t:Note {{user_id: $user_id}})
            WHERE {_IN_RANGE.format("s")} AND {_IN_RANGE.format("t")}
            RETURN {{id: r.id, source: s.id, target: t.id, type: r.type, score: r.score}} AS edge
            ORDER BY r.id
            """,
            params,
        )
        return node_list, [record["edge"] for record in edges]

    return session.execute_read(read)
