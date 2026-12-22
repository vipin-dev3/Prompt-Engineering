"""Prompt versioning and diffing API routes."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from promptstudio.core.config import Settings, get_settings
from promptstudio.storage.repositories import PromptRepository

router = APIRouter(prefix="/api/prompts", tags=["prompts"])


class SaveVersionRequest(BaseModel):
    name: str
    description: str = ""
    system_prompt: str = ""
    user_prompt: str
    model_id: str
    params: Dict[str, Any] = Field(default_factory=dict)
    notes: str = ""


def _get_repo(settings: Settings = Depends(get_settings)) -> PromptRepository:
    return PromptRepository(settings.resolved_db_path)


@router.get("")
async def list_prompts(repo: PromptRepository = Depends(_get_repo)) -> dict:
    return {"prompts": repo.list_prompts()}


@router.post("/versions")
async def save_prompt_version(
    req: SaveVersionRequest,
    repo: PromptRepository = Depends(_get_repo),
) -> dict:
    try:
        version = repo.create_or_add_version(
            name=req.name,
            description=req.description,
            system_prompt=req.system_prompt,
            user_prompt=req.user_prompt,
            model_id=req.model_id,
            params=req.params,
            notes=req.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"version": version}


@router.get("/diff")
async def diff_versions(
    a: str,
    b: str,
    repo: PromptRepository = Depends(_get_repo),
) -> dict:
    try:
        return repo.diff_versions(a, b)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{identifier}")
async def get_prompt(
    identifier: str,
    repo: PromptRepository = Depends(_get_repo),
) -> dict:
    prompt = repo.get_prompt_by_id_or_name(identifier)
    if prompt is None:
        raise HTTPException(status_code=404, detail=f"Prompt '{identifier}' not found.")
    return {"prompt": prompt}


@router.get("/versions/{version_id}")
async def get_version(
    version_id: str,
    repo: PromptRepository = Depends(_get_repo),
) -> dict:
    version = repo.get_version(version_id)
    if version is None:
        raise HTTPException(status_code=404, detail=f"Prompt version '{version_id}' not found.")
    return {"version": version}
