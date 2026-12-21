from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from app.api.deps import get_current_user, get_user_supabase_client
from app.core.config import Settings, get_settings
from app.db.repositories import (
    AnalysisRepositoryInterface,
    DocumentRepositoryInterface,
    OwnershipViolationError,
    PoemRepositoryInterface,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    UserAnalysisRepository,
    UserDocumentRepository,
    UserPoemRepository,
)
from app.graph.checkpointer import CheckpointConfigurationError
from app.graph.nodes.stanza_analyzer import GeminiConfigurationError
from app.graph.workflow import (
    WorkflowConflictError,
    execute_analysis_workflow,
    get_poem_analysis_status,
    prepare_resume_poem_analysis_run,
    start_poem_analysis_run,
)
from app.schemas.auth import AuthenticatedUser
from app.schemas.poem import (
    AnalyzePoemRequest,
    AnalyzeStartResponse,
    AnalysisStatusResponse,
    PoemEntryResponse,
)
from app.services.supabase_client import SupabaseUserClient

router = APIRouter(tags=["poems"])


def get_poem_repository(
    current_user: AuthenticatedUser = Depends(get_current_user),
    user_client: SupabaseUserClient = Depends(get_user_supabase_client),
) -> PoemRepositoryInterface:
    return UserPoemRepository(current_user=current_user, client=user_client)


def get_document_repository(
    current_user: AuthenticatedUser = Depends(get_current_user),
    user_client: SupabaseUserClient = Depends(get_user_supabase_client),
) -> DocumentRepositoryInterface:
    return UserDocumentRepository(current_user=current_user, client=user_client)


def get_analysis_repository(
    current_user: AuthenticatedUser = Depends(get_current_user),
    user_client: SupabaseUserClient = Depends(get_user_supabase_client),
) -> AnalysisRepositoryInterface:
    return UserAnalysisRepository(current_user=current_user, client=user_client)


def _raise_for_analysis_error(exc: Exception) -> None:
    if isinstance(exc, RepositoryNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    if isinstance(exc, OwnershipViolationError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    if isinstance(exc, (WorkflowConflictError, RepositoryConflictError)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if isinstance(exc, (GeminiConfigurationError, CheckpointConfigurationError)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, RepositoryError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    raise exc


@router.post(
    "/poems/{poem_id}/analyze",
    response_model=AnalyzeStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_poem_analysis(
    poem_id: UUID,
    background_tasks: BackgroundTasks,
    request: AnalyzePoemRequest | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    poem_repo: PoemRepositoryInterface = Depends(get_poem_repository),
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
    analysis_repo: AnalysisRepositoryInterface = Depends(get_analysis_repository),
) -> AnalyzeStartResponse:
    """Start an asynchronous, evidence-grounded literary analysis workflow for a poem."""
    payload = request or AnalyzePoemRequest()
    try:
        start_response, initial_state = await start_poem_analysis_run(
            current_user=current_user,
            settings=settings,
            poem_id=poem_id,
            request=payload,
            poem_repo=poem_repo,
            doc_repo=doc_repo,
            analysis_repo=analysis_repo,
        )
    except Exception as exc:
        _raise_for_analysis_error(exc)

    background_tasks.add_task(
        execute_analysis_workflow,
        settings=settings,
        current_user=current_user,
        poem_id=poem_id,
        analysis_version_id=start_response.analysis_version_id,
        workflow_run_id=start_response.run_id,
        thread_id=start_response.thread_id,
        initial_state=initial_state,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        resume_from_checkpoint=False,
    )
    return start_response


@router.get(
    "/poems/{poem_id}/analysis/status",
    response_model=AnalysisStatusResponse,
)
async def get_analysis_status(
    poem_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    poem_repo: PoemRepositoryInterface = Depends(get_poem_repository),
    analysis_repo: AnalysisRepositoryInterface = Depends(get_analysis_repository),
) -> AnalysisStatusResponse:
    """Get the current literary analysis workflow and verification status for a poem."""
    try:
        return await get_poem_analysis_status(
            current_user=current_user,
            poem_id=poem_id,
            poem_repo=poem_repo,
            analysis_repo=analysis_repo,
        )
    except Exception as exc:
        _raise_for_analysis_error(exc)


@router.get(
    "/poems/{poem_id}/analysis",
    response_model=PoemEntryResponse,
)
async def get_poem_analysis(
    poem_id: UUID,
    analysis_repo: AnalysisRepositoryInterface = Depends(get_analysis_repository),
) -> PoemEntryResponse:
    """Retrieve the published, verified literary analysis in frontend PoemEntry shape."""
    try:
        return await analysis_repo.get_published_poem_entry(poem_id)
    except Exception as exc:
        _raise_for_analysis_error(exc)


@router.post(
    "/poems/{poem_id}/analysis/runs/{run_id}/resume",
    response_model=AnalyzeStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_poem_analysis(
    poem_id: UUID,
    run_id: UUID,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    poem_repo: PoemRepositoryInterface = Depends(get_poem_repository),
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
    analysis_repo: AnalysisRepositoryInterface = Depends(get_analysis_repository),
) -> AnalyzeStartResponse:
    """Resume an interrupted or failed literary analysis workflow from its checkpoint."""
    try:
        resume_response, fallback_state = await prepare_resume_poem_analysis_run(
            current_user=current_user,
            settings=settings,
            poem_id=poem_id,
            run_id=run_id,
            poem_repo=poem_repo,
            analysis_repo=analysis_repo,
        )
    except Exception as exc:
        _raise_for_analysis_error(exc)

    background_tasks.add_task(
        execute_analysis_workflow,
        settings=settings,
        current_user=current_user,
        poem_id=poem_id,
        analysis_version_id=resume_response.analysis_version_id,
        workflow_run_id=resume_response.run_id,
        thread_id=resume_response.thread_id,
        initial_state=fallback_state,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        resume_from_checkpoint=True,
    )
    return resume_response
