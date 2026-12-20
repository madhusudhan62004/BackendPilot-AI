import asyncio
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.analysis.extractor import resolve_repository_root
from app.repositories.dao import update_repository, update_repository_if_status
from app.repositories.service import get_user_repository
from app.system_model.builder import build_system_model
from app.system_model.dao import (
    get_current_model_header,
    get_model_nodes,
    get_model_relationships,
    save_system_model,
)

logger = logging.getLogger(__name__)

# An "analyzing" status older than this is treated as a crashed run.
STALE_ANALYSIS_AFTER = timedelta(minutes=10)

STARTABLE_STATUSES = ["extracted", "analyzed", "analysis_failed"]


class AnalysisConflict(Exception):
    """The repository is not in a state where analysis can start."""


class AnalysisNotFound(Exception):
    """No analysis result exists for the repository."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(value: datetime | None) -> datetime | None:
    # MongoDB returns naive UTC datetimes by default.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _resolve_root(repository: dict) -> Path:
    extracted_path = repository.get("extracted_path")

    if extracted_path:
        return Path(extracted_path)

    # Repositories uploaded before extracted_path existed.
    storage_path = repository.get("storage_path")
    if storage_path:
        extracted_dir = Path(storage_path).parent / "extracted"
        if extracted_dir.exists():
            return resolve_repository_root(str(extracted_dir))

    raise AnalysisConflict(
        "Extracted repository files not found; please upload the repository again"
    )


async def start_analysis(
    repository_id: str,
    owner_id: str,
    force: bool = False,
) -> tuple[dict, dict | None]:
    """Validate and claim the repository for analysis.

    Returns (repository, job). `job` is None when nothing needs to run
    (already analyzed and force was not requested).
    """
    repository = await get_user_repository(repository_id, owner_id)
    status = repository["status"]

    if status == "analyzed" and not force:
        return repository, None

    allowed = list(STARTABLE_STATUSES)

    if status == "analyzing":
        started = _as_aware(repository.get("analysis_started_at"))
        is_stale = started is None or _utcnow() - started > STALE_ANALYSIS_AFTER

        if not is_stale:
            raise AnalysisConflict("Analysis is already in progress")

        allowed.append("analyzing")

    elif status not in STARTABLE_STATUSES:
        raise AnalysisConflict(
            f"Repository must be extracted before analysis (current status: {status})"
        )

    root = _resolve_root(repository)

    if not root.exists():
        raise AnalysisConflict(
            "Extracted repository files not found; please upload the repository again"
        )

    now = _utcnow()
    claimed = await update_repository_if_status(
        repository_id,
        allowed,
        {
            "status": "analyzing",
            "analysis_started_at": now,
            "analysis_completed_at": None,
            "analysis_error": None,
            "updated_at": now,
        },
    )

    if claimed is None:
        raise AnalysisConflict("Analysis is already in progress")

    job = {
        "repository_id": repository_id,
        "project_id": str(repository["project_id"]),
        "name": repository["name"],
        "root": str(root),
    }
    return claimed, job


async def run_analysis(job: dict) -> None:
    """Background task: run the pipeline and persist the System Model."""
    repository_id = job["repository_id"]

    try:
        # Parsing is CPU/file bound, so keep it off the event loop.
        model = await asyncio.to_thread(
            build_system_model,
            repository_id,
            job["name"],
            job["root"],
        )

        await save_system_model(repository_id, job["project_id"], model)

        now = _utcnow()
        await update_repository(
            repository_id,
            {
                "status": "analyzed",
                "analysis_error": None,
                "analysis_completed_at": now,
                "updated_at": now,
            },
        )

    except Exception as exc:
        logger.exception("Analysis failed for repository %s", repository_id)

        now = _utcnow()
        await update_repository(
            repository_id,
            {
                "status": "analysis_failed",
                "analysis_error": f"Analysis failed ({type(exc).__name__})",
                "analysis_completed_at": now,
                "updated_at": now,
            },
        )


async def get_analysis_status(repository_id: str, owner_id: str) -> dict:
    repository = await get_user_repository(repository_id, owner_id)
    header = await get_current_model_header(repository_id)

    return {
        "repository_id": repository_id,
        "status": repository["status"],
        "error": repository.get("analysis_error"),
        "started_at": repository.get("analysis_started_at"),
        "completed_at": repository.get("analysis_completed_at"),
        "model_version": header["version"] if header else None,
    }


async def _get_header_or_raise(repository_id: str, owner_id: str) -> dict:
    await get_user_repository(repository_id, owner_id)
    header = await get_current_model_header(repository_id)

    if header is None:
        raise AnalysisNotFound("This repository has not been analyzed yet")

    return header


async def get_analysis_summary(repository_id: str, owner_id: str) -> dict:
    header = await _get_header_or_raise(repository_id, owner_id)
    info = header["repository"]
    stats = header["stats"]

    return {
        "repository_id": repository_id,
        "repository_name": info["name"],
        "model_version": header["version"],
        "schema_version": header["schema_version"],
        "analyzed_at": info["analyzed_at"],
        "languages": info["languages"],
        "frameworks": info["frameworks"],
        "file_count": stats["file_count"],
        "node_count": stats["node_count"],
        "relationship_count": stats["relationship_count"],
        "node_counts": header["node_counts"],
        "relationship_counts": header["relationship_counts"],
    }


async def get_analysis_model(repository_id: str, owner_id: str) -> dict:
    header = await _get_header_or_raise(repository_id, owner_id)

    return {
        "schema_version": header["schema_version"],
        "repository": header["repository"],
        "nodes": await get_model_nodes(header["_id"]),
        "relationships": await get_model_relationships(header["_id"]),
        "stats": header["stats"],
    }