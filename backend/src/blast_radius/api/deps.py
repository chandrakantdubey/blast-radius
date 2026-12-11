"""FastAPI dependencies."""
from fastapi import Request

from blast_radius.config import Settings
from blast_radius.db.repo import Repository


def get_repo(request: Request) -> Repository:
    return request.app.state.repo


def get_settings(request: Request) -> Settings:
    return request.app.state.settings
