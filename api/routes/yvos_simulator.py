"""Simulated test callers for the agent editor (fork, add-only).

The browser drives a test: it opens a normal text chat with the agent, asks
here for the caller's next line, sends that line to the chat, and at the end
asks for a pass/fail check. No phone call or audio is involved.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from api.db import db_client
from api.db.models import UserModel
from api.db.yvos_launch_client import yvos_launch_db
from api.services.authz.context import require
from api.services.authz.permissions import Perm
from api.services.yvos import simulator

router = APIRouter(
    prefix="/yvos/workflows/{workflow_id}/simulator", tags=["yourvoiceos-simulator"]
)

MAX_CASES = 50


def _clean_criteria(value: list[str]) -> list[str]:
    cleaned = [item.strip() for item in value if item.strip()]
    if any(len(item) > 500 for item in cleaned):
        raise ValueError("Keep each check under 500 characters")
    return cleaned


class TestCaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    persona: str = Field(min_length=1, max_length=4000)
    criteria: list[str] = Field(default_factory=list, max_length=10)
    max_turns: int = Field(default=10, ge=1, le=simulator.MAX_TURNS)

    @field_validator("name", "persona")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Must not be blank")
        return value.strip()

    _criteria = field_validator("criteria")(_clean_criteria)


class CriterionResult(BaseModel):
    criterion: str
    passed: bool
    reason: str = ""


class SimulationVerdict(BaseModel):
    passed: bool
    results: list[CriterionResult]
    summary: str = ""
    workflow_run_id: int | None = None


class TestCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    persona: str
    criteria: list[str]
    max_turns: int
    last_result: SimulationVerdict | None = None
    last_run_at: datetime | None = None


class NextLineIn(BaseModel):
    persona: str = Field(min_length=1, max_length=4000)


class NextLineOut(BaseModel):
    text: str
    ends_call: bool


class EvaluateIn(BaseModel):
    criteria: list[str] = Field(min_length=1, max_length=10)
    test_case_id: int | None = None

    _criteria = field_validator("criteria")(_clean_criteria)


async def _workflow(workflow_id: int, user: UserModel) -> int:
    organization_id = user.selected_organization_id
    if (
        await db_client.get_workflow(workflow_id, organization_id=organization_id)
        is None
    ):
        raise HTTPException(status_code=404, detail="Agent not found")
    return organization_id


def _http(exc: simulator.SimulatorError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/cases", response_model=list[TestCaseOut])
async def list_test_cases(
    workflow_id: int, user: Annotated[UserModel, Depends(require(Perm.CALLS_CREATE))]
) -> Any:
    organization_id = await _workflow(workflow_id, user)
    return await yvos_launch_db.list_test_cases(organization_id, workflow_id)


@router.post("/cases", response_model=TestCaseOut)
async def create_test_case(
    workflow_id: int,
    body: TestCaseIn,
    user: Annotated[UserModel, Depends(require(Perm.CALLS_CREATE))],
) -> Any:
    organization_id = await _workflow(workflow_id, user)
    if await yvos_launch_db.count_test_cases(organization_id, workflow_id) >= MAX_CASES:
        raise HTTPException(
            status_code=400, detail=f"An agent can have at most {MAX_CASES} tests."
        )
    return await yvos_launch_db.create_test_case(
        organization_id=organization_id,
        workflow_id=workflow_id,
        created_by=user.id,
        **body.model_dump(),
    )


@router.put("/cases/{case_id}", response_model=TestCaseOut)
async def update_test_case(
    workflow_id: int,
    case_id: int,
    body: TestCaseIn,
    user: Annotated[UserModel, Depends(require(Perm.CALLS_CREATE))],
) -> Any:
    organization_id = await _workflow(workflow_id, user)
    row = await yvos_launch_db.update_test_case(
        organization_id, workflow_id, case_id, **body.model_dump()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Test not found")
    return row


@router.delete("/cases/{case_id}")
async def delete_test_case(
    workflow_id: int,
    case_id: int,
    user: Annotated[UserModel, Depends(require(Perm.CALLS_CREATE))],
) -> dict[str, bool]:
    organization_id = await _workflow(workflow_id, user)
    if not await yvos_launch_db.delete_test_case(organization_id, workflow_id, case_id):
        raise HTTPException(status_code=404, detail="Test not found")
    return {"deleted": True}


@router.post("/runs/{run_id}/next-line", response_model=NextLineOut)
async def next_line(
    workflow_id: int,
    run_id: int,
    body: NextLineIn,
    user: Annotated[UserModel, Depends(require(Perm.CALLS_CREATE))],
) -> NextLineOut:
    try:
        text, ends_call = await simulator.next_caller_line(
            workflow_id=workflow_id,
            run_id=run_id,
            organization_id=user.selected_organization_id,
            persona=body.persona,
        )
    except simulator.SimulatorError as exc:
        raise _http(exc) from exc
    return NextLineOut(text=text, ends_call=ends_call)


@router.post("/runs/{run_id}/evaluate", response_model=SimulationVerdict)
async def evaluate_run(
    workflow_id: int,
    run_id: int,
    body: EvaluateIn,
    user: Annotated[UserModel, Depends(require(Perm.CALLS_CREATE))],
) -> SimulationVerdict:
    if not body.criteria:
        raise HTTPException(status_code=422, detail="Add at least one check.")
    try:
        verdict = await simulator.evaluate(
            workflow_id=workflow_id,
            run_id=run_id,
            organization_id=user.selected_organization_id,
            criteria=body.criteria,
        )
    except simulator.SimulatorError as exc:
        raise _http(exc) from exc
    out = SimulationVerdict(**verdict, workflow_run_id=run_id)
    if body.test_case_id is not None:
        await yvos_launch_db.update_test_case(
            user.selected_organization_id,
            workflow_id,
            body.test_case_id,
            last_result=out.model_dump(),
            last_run_at=datetime.now(UTC),
        )
    return out
