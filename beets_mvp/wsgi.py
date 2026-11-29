"""Gunicorn application target for direct and shell-wrapped container startup."""
from . import create_app

app = create_app()
