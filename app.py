"""Vercel loads this file. The FastAPI instance must be named app."""

from server.app import create_app

app = create_app()
