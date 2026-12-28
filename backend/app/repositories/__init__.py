"""Repositories: the only place for Neo4j queries about user data.

Rules for every function here (tests/test_repositories.py checks the first one):

- it takes a required `user_id` parameter;
- its query filters on that `user_id`, so one user can never reach another user's data.
"""
