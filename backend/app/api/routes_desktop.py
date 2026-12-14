"""Desktop control routes: open approved applications and websites."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.schemas import DesktopOpenApplicationRequest, DesktopOpenWebsiteRequest
from app.integrations.desktop import open_application, open_website

router = APIRouter(prefix="/api", tags=["desktop"])


def _app_name(body: DesktopOpenApplicationRequest) -> str:
    return body.app_name or body.application or body.name or body.app or ""


def _website_target(body: DesktopOpenWebsiteRequest) -> str:
    return body.url or body.website or body.link or ""


@router.post("/desktop/open-application")
@router.post("/desktop/open-app")
@router.post("/desktop/application")
def open_application_route(body: DesktopOpenApplicationRequest) -> dict:
    return open_application(_app_name(body))


@router.post("/desktop/open-website")
@router.post("/desktop/open-url")
@router.post("/desktop/website")
def open_website_route(body: DesktopOpenWebsiteRequest) -> dict:
    return open_website(_website_target(body))
