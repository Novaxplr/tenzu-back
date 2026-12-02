# -*- coding: utf-8 -*-
# Copyright (C) 2024-2026 BIRU
#
# This file is part of Tenzu.
#
# Tenzu is free software: you can redistribute it and/or modify it
# under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
# See the GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
#
# You can contact BIRU at ask@biru.sh

"""Pure decision policy for story status and workflow transitions.

This module deliberately imports nothing from Django (or from any project app).
It is the executable form of the status invariants documented in
``docs/agent/api/repo/invariants.yaml`` (the ``invariant:status.*`` and
``invariant:workflow.*`` entries) and can therefore be tested without a
database, a settings module or a running server.

The service layer remains responsible for:

* fetching the rows (``workflows_repositories``),
* translating a rejection into the historical exception type and message,
* calculating the destination order and writing the update.

Splitting "what is allowed" from "how it is fetched" is what makes the
pre-refactor behaviour mechanically comparable: the frozen oracle in
``validation/reference_status_rules.py`` describes the old branch structure,
and ``validation/status_policy_matrix.py`` requires this module to agree with
it on every combination of request shape and lookup result.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class RequestShape(str, Enum):
    """How a PATCH payload asks the story to move."""

    NO_CHANGE = "no_change"
    EXPLICIT_STATUS = "explicit_status"
    WORKFLOW_CHANGE = "workflow_change"
    BOTH = "both"


class RejectionReason(str, Enum):
    """Stable, transport-agnostic reasons why a transition is refused."""

    BOTH_STATUS_AND_WORKFLOW = "both_status_and_workflow"
    STATUS_NOT_FOUND = "status_not_found"
    WORKFLOW_NOT_FOUND = "workflow_not_found"
    WORKFLOW_HAS_NO_STATUSES = "workflow_has_no_statuses"


@dataclass(frozen=True)
class StatusRef:
    """The two facts the policy needs about a resolved workflow status."""

    id: UUID
    workflow_id: UUID


@dataclass(frozen=True)
class WorkflowRef:
    """The facts the policy needs about a resolved target workflow.

    ``statuses`` is ordered exactly like ``Workflow.statuses.all()`` (the model
    orders by ``order`` then ``name``), so ``statuses[0]`` is the landing status
    the legacy code selected.
    """

    id: UUID
    project_id: UUID
    statuses: tuple[StatusRef, ...]


@dataclass(frozen=True)
class TransitionPlan:
    """An accepted move (targets filled) or a refused one (reason filled)."""

    accepted: bool
    rejection: RejectionReason | None = None
    workflow_id: UUID | None = None
    status_id: UUID | None = None
    workflow_changed: bool = False
    status_changed: bool = False


def _reject(reason: RejectionReason) -> TransitionPlan:
    return TransitionPlan(accepted=False, rejection=reason)


def _accept(
    *,
    workflow_id: UUID | None = None,
    status_id: UUID | None = None,
    workflow_changed: bool = False,
    status_changed: bool = False,
) -> TransitionPlan:
    return TransitionPlan(
        accepted=True,
        workflow_id=workflow_id,
        status_id=status_id,
        workflow_changed=workflow_changed,
        status_changed=status_changed,
    )


def classify_request(
    requested_status_id: UUID | str | None,
    requested_workflow_id: UUID | str | None,
) -> RequestShape:
    """Classify a request without touching the database.

    Truthiness is intentional. The pre-refactor service used ``:=`` and ``if``
    checks, so ``None`` and the empty string both meant "not supplied". API
    clients cannot send an empty string through the Pydantic validator, but
    internal callers and existing tests rely on this legacy sentinel. Using
    ``is not None`` here would silently turn those calls into a lookup of an
    empty identifier.
    """

    if requested_status_id and requested_workflow_id:
        return RequestShape.BOTH
    if requested_status_id:
        return RequestShape.EXPLICIT_STATUS
    if requested_workflow_id:
        return RequestShape.WORKFLOW_CHANGE
    return RequestShape.NO_CHANGE


def plan_update(
    *,
    current_workflow_id: UUID,
    current_status_id: UUID,
    requested_status_id: UUID | str | None = None,
    requested_workflow_id: UUID | str | None = None,
    resolved_status: StatusRef | None = None,
    resolved_workflow: WorkflowRef | None = None,
) -> TransitionPlan:
    """Decide the outcome of an ``update_story`` status/workflow request.

    ``resolved_*`` is ``None`` when the corresponding row was not found. The
    caller only needs to resolve the side selected by :func:`classify_request`;
    the other argument is ignored, mirroring the old ``if / elif`` structure.
    """

    shape = classify_request(requested_status_id, requested_workflow_id)

    if shape is RequestShape.BOTH:
        # invariant:status.single-target: one request may move the status or the workflow, not both.
        return _reject(RejectionReason.BOTH_STATUS_AND_WORKFLOW)

    if shape is RequestShape.NO_CHANGE:
        return _accept()

    if shape is RequestShape.EXPLICIT_STATUS:
        if resolved_status is None:
            return _reject(RejectionReason.STATUS_NOT_FOUND)
        # The service only reaches this point after a repository lookup filtered
        # by ``workflow_id=current_workflow_id``, so the row is trusted exactly
        # like the legacy code trusted it (invariant:status.belongs-to-workflow
        # is enforced by that filter and asserted by the API contract tests).
        if resolved_status.id == current_status_id:
            # invariant:status.noop: re-selecting the current status is a no-op; the
            # service must not rewrite status or order.
            return _accept(status_id=current_status_id)
        return _accept(status_id=resolved_status.id, status_changed=True)

    # shape is WORKFLOW_CHANGE
    if resolved_workflow is None:
        return _reject(RejectionReason.WORKFLOW_NOT_FOUND)
    if resolved_workflow.id == current_workflow_id:
        # invariant:status.noop again: moving to the current workflow is a no-op.
        return _accept(workflow_id=current_workflow_id)
    if not resolved_workflow.statuses:
        # invariant:workflow.has-statuses: a workflow without statuses cannot receive stories.
        return _reject(RejectionReason.WORKFLOW_HAS_NO_STATUSES)

    landing = resolved_workflow.statuses[0]

    # invariant:workflow.landing-first: the landing status is the first status of the target
    # workflow (lowest order), never a caller-supplied guess.
    return _accept(
        workflow_id=resolved_workflow.id,
        status_id=landing.id,
        workflow_changed=True,
        status_changed=True,
    )


def plan_creation(
    *,
    workflow_id: UUID,
    resolved_status: StatusRef | None,
) -> TransitionPlan:
    """Decide whether a new story may start in the requested status.

    As with :func:`plan_update`, the caller resolves the status through
    ``get_workflow_status(filters={"workflow_id": workflow_id})``; ``None``
    therefore means "not found in this workflow".
    """

    if resolved_status is None:
        return _reject(RejectionReason.STATUS_NOT_FOUND)
    return _accept(
        workflow_id=workflow_id,
        status_id=resolved_status.id,
        status_changed=True,
    )
