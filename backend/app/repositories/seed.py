from typing import Any

from neo4j import ManagedTransaction


def replace_demo_graph(
    tx: ManagedTransaction,
    user_id: str,
    notes: list[dict[str, Any]],
    links: list[dict[str, Any]],
) -> None:
    """Replace one user's notes and links in the caller's transaction."""
    tx.run("MATCH (n:Note {user_id: $user_id}) DETACH DELETE n", user_id=user_id).consume()
    tx.run(
        "UNWIND $notes AS note CREATE (n:Note {user_id: $user_id}) SET n += note",
        user_id=user_id,
        notes=notes,
    ).consume()
    tx.run(
        """
        UNWIND $links AS link
        MATCH (source:Note {id: link.source, user_id: $user_id})
        MATCH (target:Note {id: link.target, user_id: $user_id})
        CREATE (source)-[r:LINKED_TO]->(target)
        SET r = link.properties
        """,
        user_id=user_id,
        links=links,
    ).consume()
