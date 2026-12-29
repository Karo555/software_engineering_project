"""`/api/v1/graph` (H5): the notes and accepted links the graph view draws."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from neo4j import Session

from app.auth.dependencies import CurrentUser
from app.db.neo4j import get_session
from app.repositories import graph as repo
from app.schemas.notes import Graph

router = APIRouter(prefix="/graph", tags=["graph"])


@router.get("", summary="Get notes and accepted links for the graph view")
def get_graph(
    user: CurrentUser,
    db: Annotated[Session, Depends(get_session)],
    date_from: Annotated[
        date | None, Query(alias="from", description="Earliest entry date to include")
    ] = None,
    date_to: Annotated[
        date | None, Query(alias="to", description="Latest entry date to include")
    ] = None,
) -> Graph:
    """Every note in the range, with a short preview instead of the full content, and the
    accepted links between them. Suggested and rejected links are never included."""
    nodes, edges = repo.get_graph(db, user.id, date_from=date_from, date_to=date_to)
    return Graph.model_validate({"nodes": nodes, "edges": edges})
