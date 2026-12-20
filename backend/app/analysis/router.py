from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status

from app.analysis.schemas import AnalysisStatusResponse, AnalysisSummaryResponse
from app.analysis.service import (
    AnalysisConflict,
    AnalysisNotFound,
    get_analysis_model,
    get_analysis_status,
    get_analysis_summary,
    run_analysis,
    start_analysis,
)
from app.auth.dependencies import get_current_user_id
from app.system_model.schemas import UnifiedSystemModel

router = APIRouter(
    prefix="/repositories/{repository_id}/analysis",
    tags=["Analysis"],
)


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status.HTTP_403_FORBIDDEN, "You do not own this repository")
    if isinstance(exc, AnalysisConflict):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, AnalysisNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    return HTTPException(status.HTTP_404_NOT_FOUND, "Repository not found")


@router.post(
    "",
    response_model=AnalysisStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_repository_analysis(
    repository_id: str,
    background_tasks: BackgroundTasks,
    response: Response,
    force: bool = False,
    user_id: str = Depends(get_current_user_id),
):
    try:
        repository, job = await start_analysis(repository_id, user_id, force)
    except (ValueError, PermissionError, AnalysisConflict) as exc:
        raise _http_error(exc)

    if job is None:
        response.status_code = status.HTTP_200_OK
        return {
            "repository_id": repository_id,
            "status": repository["status"],
            "message": "Already analyzed. Use force=true to analyze again.",
        }

    background_tasks.add_task(run_analysis, job)

    return {
        "repository_id": repository_id,
        "status": repository["status"],
        "started_at": repository.get("analysis_started_at"),
        "message": "Analysis started",
    }


@router.get("", response_model=AnalysisStatusResponse)
async def get_repository_analysis_status(
    repository_id: str,
    user_id: str = Depends(get_current_user_id),
):
    try:
        return await get_analysis_status(repository_id, user_id)
    except (ValueError, PermissionError) as exc:
        raise _http_error(exc)


@router.get("/summary", response_model=AnalysisSummaryResponse)
async def get_repository_analysis_summary(
    repository_id: str,
    user_id: str = Depends(get_current_user_id),
):
    try:
        return await get_analysis_summary(repository_id, user_id)
    except (ValueError, PermissionError, AnalysisNotFound) as exc:
        raise _http_error(exc)


@router.get("/model", response_model=UnifiedSystemModel)
async def get_repository_system_model(
    repository_id: str,
    user_id: str = Depends(get_current_user_id),
):
    try:
        return await get_analysis_model(repository_id, user_id)
    except (ValueError, PermissionError, AnalysisNotFound) as exc:
        raise _http_error(exc)