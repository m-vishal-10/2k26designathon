"""Shared API dependencies: DB session and reviewer authentication/roles."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Header, HTTPException, status

from app.config import Reviewer, get_settings
from app.database import get_db  # noqa: F401  (re-export)

ROLE_RANK = {"analyst": 1, "reviewer": 2, "senior_reviewer": 3}


def current_reviewer(authorization: str | None = Header(default=None)) -> Reviewer:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    reviewer = get_settings().reviewer_by_token(token)
    if reviewer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Valid reviewer token required",
                            headers={"WWW-Authenticate": "Bearer"})
    return reviewer


def require_role(min_role: str) -> Callable[[Reviewer], Reviewer]:
    def dep(reviewer: Reviewer = Depends(current_reviewer)) -> Reviewer:
        if ROLE_RANK.get(reviewer.role, 0) < ROLE_RANK[min_role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role '{min_role}' or higher")
        return reviewer
    return dep
