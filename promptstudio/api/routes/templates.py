"""YAML Templates API routes."""

from typing import Dict

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from promptstudio.core.template_catalog import TemplateCatalog

router = APIRouter(prefix="/api/templates", tags=["templates"])
_catalog = TemplateCatalog()


class RenderTemplateRequest(BaseModel):
    template_id: str
    variables: Dict[str, str] = Field(default_factory=dict)
    escape_delimiters: bool = True


@router.get("")
async def list_templates() -> dict:
    return {"templates": _catalog.list_templates()}


@router.post("/render")
async def render_template(req: RenderTemplateRequest) -> dict:
    try:
        return _catalog.render(
            req.template_id,
            req.variables,
            escape_delimiters=req.escape_delimiters,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
