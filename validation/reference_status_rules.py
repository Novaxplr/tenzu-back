# -*- coding: utf-8 -*-
"""Frozen oracle for the pre-refactor story status rules.

This module is a line-by-line transcription of the decision logic that lived in
``src/stories/stories/services/__init__.py`` at commit ``97e8d27`` (before the
contract-driven refactor):

* ``create_story`` lines 59-64,
* ``_validate_and_process_values_to_update`` lines 281-323.

It intentionally keeps the old shape (nested ``if / elif``, truthiness tests,
repository filters applied outside the branch) instead of reusing the new
policy module. That duplication is the point: an oracle that imports the code
under test cannot detect a behaviour change.

The oracle returns data, not exceptions, so the differential harness can
compare accepted moves and rejections in one table. Exception types and
messages are part of that data because they are observable through the HTTP
error envelope (``detail`` slug + ``msg``).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


BOTH_MESSAGE = "Can't set workflow_id and status_id at the same time."
INVALID_STATUS_MESSAGE = "The provided status is not valid."
INVALID_WORKFLOW_MESSAGE = "The provided workflow is not valid."
NO_STATUSES_MESSAGE = "The provided workflow hasn't any statuses."


@dataclass(frozen=True)
class Status:
    id: UUID
    workflow_id: UUID
    name: str


@dataclass(frozen=True)
class Workflow:
    id: UUID
    project_id: UUID
    statuses: tuple[Status, ...]


@dataclass(frozen=True)
class Story:
    id: UUID
    project_id: UUID
    workflow_id: UUID
    status_id: UUID


@dataclass(frozen=True)
class Case:
    """One request against one story, with a human-readable intent."""

    name: str
    story: Story
    requested_status_id: UUID | str | None = None
    requested_workflow_id: UUID | str | None = None


@dataclass(frozen=True)
class Outcome:
    """Normalised result: no error, or one of the historical rejections."""

    error: str | None = None
    message: str | None = None
    workflow_written: UUID | None = None
    status_written: UUID | None = None
    order_target: UUID | None = None


def _ok(
    workflow_written: UUID | None = None,
    status_written: UUID | None = None,
) -> Outcome:
    return Outcome(
        workflow_written=workflow_written,
        status_written=status_written,
        order_target=status_written,
    )


def _error(kind: str, message: str) -> Outcome:
    return Outcome(error=kind, message=message)


def reference_update(
    case: Case,
    statuses: dict[UUID, Status],
    workflows: dict[UUID, Workflow],
) -> Outcome:
    """The old ``_validate_and_process_values_to_update`` decision."""

    story = case.story
    status_id = case.requested_status_id
    workflow_id = case.requested_workflow_id

    if status_id:
        if workflow_id:
            return _error("both", BOTH_MESSAGE)

        # Old repository call:
        # get_workflow_status(status_id=status_id,
        #                     filters={"workflow_id": story.workflow_id})
        # A status of another workflow is therefore not found.
        status = statuses.get(status_id) if isinstance(status_id, UUID) else None
        if status is None or status.workflow_id != story.workflow_id:
            return _error("invalid_status", INVALID_STATUS_MESSAGE)

        if status.id != story.status_id:
            return _ok(status_written=status.id)
        return _ok()

    elif workflow_id:
        # Old repository call:
        # get_workflow(filters={"project_id": story.project_id,
        #                       "id": workflow_id},
        #              prefetch_related=["statuses"])
        workflow = (
            workflows.get(workflow_id) if isinstance(workflow_id, UUID) else None
        )
        if workflow is None or workflow.project_id != story.project_id:
            return _error("invalid_workflow", INVALID_WORKFLOW_MESSAGE)

        if workflow.id != story.workflow_id:
            first_status = workflow.statuses[0] if workflow.statuses else None
            if first_status is None:
                return _error("no_statuses", NO_STATUSES_MESSAGE)
            return _ok(
                workflow_written=workflow.id,
                status_written=first_status.id,
            )
        return _ok()

    return _ok()


def reference_create(
    *,
    workflow_id: UUID,
    status_id: UUID | str | None,
    statuses: dict[UUID, Status],
) -> Outcome:
    """The old ``create_story`` validation (lines 59-64)."""

    status = statuses.get(status_id) if isinstance(status_id, UUID) else None
    if status is None or status.workflow_id != workflow_id:
        return _error("invalid_status", INVALID_STATUS_MESSAGE)
    return _ok(status_written=status.id)
