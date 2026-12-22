"""Dataset management, CSV/JSONL import, and seed loading routes."""

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from promptstudio.core.config import Settings, get_settings
from promptstudio.core.dataset_io import parse_csv_cases, parse_jsonl_cases
from promptstudio.data.seed_datasets import ensure_seed_datasets
from promptstudio.storage.repositories import DatasetRepository

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


class CreateDatasetRequest(BaseModel):
    name: str
    description: str = ""
    category: str = "custom"
    cases: List[Dict[str, Any]] = Field(default_factory=list)


class ImportDatasetRequest(BaseModel):
    name: str
    description: str = ""
    category: str = "custom"
    format: str = Field(pattern="^(csv|jsonl)$")
    content: str


def _get_repo(settings: Settings = Depends(get_settings)) -> DatasetRepository:
    return DatasetRepository(settings.resolved_db_path)


@router.get("")
async def list_datasets(repo: DatasetRepository = Depends(_get_repo)) -> dict:
    return {"datasets": repo.list_datasets()}


@router.post("/seed")
async def seed_datasets(settings: Settings = Depends(get_settings)) -> dict:
    seeded = ensure_seed_datasets(settings.resolved_db_path)
    return {
        "seeded": [{"id": d["id"], "name": d["name"], "case_count": len(d["cases"])} for d in seeded]
    }


@router.post("")
async def create_dataset(
    req: CreateDatasetRequest,
    repo: DatasetRepository = Depends(_get_repo),
) -> dict:
    try:
        ds = repo.create_dataset(
            name=req.name,
            description=req.description,
            category=req.category,
            cases=req.cases,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"dataset": ds}


@router.post("/import")
async def import_dataset(
    req: ImportDatasetRequest,
    repo: DatasetRepository = Depends(_get_repo),
) -> dict:
    try:
        cases = parse_csv_cases(req.content) if req.format == "csv" else parse_jsonl_cases(req.content)
        ds = repo.create_dataset(
            name=req.name,
            description=req.description,
            category=req.category,
            cases=cases,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"dataset": ds}


@router.get("/{identifier}")
async def get_dataset(
    identifier: str,
    repo: DatasetRepository = Depends(_get_repo),
) -> dict:
    ds = repo.get_dataset(identifier)
    if ds is None:
        raise HTTPException(status_code=404, detail=f"Dataset '{identifier}' not found.")
    return {"dataset": ds}


@router.delete("/{dataset_id}")
async def delete_dataset(
    dataset_id: str,
    repo: DatasetRepository = Depends(_get_repo),
) -> dict:
    deleted = repo.delete_dataset(dataset_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Dataset '{dataset_id}' not found.")
    return {"deleted": True}
