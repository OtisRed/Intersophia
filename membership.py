"""Stable Flask and Gunicorn entry point for installed Intersophia services."""
from backend.membership import create_app

__all__ = ["create_app"]
