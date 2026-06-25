"""FastAPI application entry point for the MediPath drug interaction checker.

Exposes REST endpoints that orchestrate the multi-agent Graph RAG pipeline:
drug resolution → graph retrieval → traversal → triage → explanation → verification.
"""

from __future__ import annotations

from backend.env import load_project_env, llm_env_status

load_project_env()

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.agents.orchestrator import MediPathOrchestrator
from backend.graph.builder import build_sample_graph

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load the knowledge graph and orchestrator on startup."""
    llm_status = llm_env_status()
    logger.info("Loading sample knowledge graph")
    logger.info(
        "LLM config: provider=%s model=%s key=%s env_file=%s exists=%s",
        llm_status["provider"],
        llm_status["model"],
        llm_status["key_fingerprint"],
        llm_status["env_file"],
        llm_status["env_file_exists"],
    )
    graph = build_sample_graph()
    app.state.graph = graph
    app.state.orchestrator = MediPathOrchestrator(graph=graph)
    logger.info(
        "MediPath ready — %d drugs in graph",
        sum(1 for _, data in graph.nodes(data=True) if data.get("node_type") == "Drug"),
    )
    yield


app = FastAPI(
    title="MediPath",
    description="Multi-agent Graph RAG system for drug interaction checking",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class InteractionCheckRequest(BaseModel):
    """Request body for a drug interaction check."""

    user_text: str = Field(
        ...,
        min_length=1,
        description="Free-text description of the patient's medications.",
    )


class PathStepModel(BaseModel):
    """A single step in an interaction graph path."""

    source: str
    edge_type: str
    target: str


class InteractionModel(BaseModel):
    """A discovered interaction between two or more drugs."""

    drugs: list[str]
    severity: str
    pattern_type: str = ""


class InteractionSummaryModel(BaseModel):
    """Unified explanation and combined graph paths for all interactions."""

    explanation: str
    verified: bool
    overall_severity: str
    paths: list[list[PathStepModel]]
    verification_issues: list[str] | None = None


class InteractionCheckResponse(BaseModel):
    """Response body for a drug interaction check."""

    resolved_drugs: list[str]
    summary: InteractionSummaryModel | None = None
    interactions: list[InteractionModel]
    needs_clarification: bool
    clarification_message: str | None = None


class HealthResponse(BaseModel):
    """Health check response."""

    status: str


class ErrorResponse(BaseModel):
    """Error response for failed requests."""

    detail: str


@app.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    """Simple health check endpoint."""
    return HealthResponse(status="ok")


@app.get("/health/llm")
def llm_health_check() -> dict[str, str]:
    """Return which LLM provider and key fingerprint the server loaded."""
    return llm_env_status()


@app.post(
    "/check-interactions",
    response_model=InteractionCheckResponse,
    responses={500: {"model": ErrorResponse}},
)
def check_interactions(request: InteractionCheckRequest) -> InteractionCheckResponse:
    """Run the full MediPath pipeline for a free-text medication query.

    Orchestrates: drug resolution → graph retrieval → traversal →
    severity triage → explanation → verification.

    Args:
        request: Patient medication description in natural language.

    Returns:
        Resolved drugs, interaction explanations, and optional clarification.
    """
    orchestrator: MediPathOrchestrator = app.state.orchestrator

    try:
        result: dict[str, Any] = orchestrator.run(request.user_text)
        return InteractionCheckResponse(**result)
    except Exception as exc:
        logger.exception("Interaction check failed")
        raise HTTPException(
            status_code=500,
            detail=f"Interaction check failed: {exc}",
        ) from exc
