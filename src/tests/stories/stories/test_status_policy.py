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

"""Unit tests for the pure story status policy.

These tests need neither Django nor a database:

    pytest -c validation/pytest-pure.ini src/tests/stories/stories/test_status_policy.py

They are the fast half of the validation baseline. The slower half
(``test_status_transition_contract.py`` and ``test_status_api_contract.py``)
exercises the same decisions through the service and the HTTP API in CI.
"""

from uuid import uuid4

import pytest

from stories.stories import status_policy
from stories.stories.status_policy import (
    RejectionReason,
    RequestShape,
    StatusRef,
    TransitionPlan,
    WorkflowRef,
)


def status_in(workflow_id):
    return StatusRef(id=uuid4(), workflow_id=workflow_id)


def workflow_with(project_id, workflow_id, statuses):
    return WorkflowRef(
        id=workflow_id, project_id=project_id, statuses=tuple(statuses)
    )


class TestClassifyRequest:
    @pytest.mark.parametrize(
        "status_id, workflow_id, expected",
        [
            (None, None, RequestShape.NO_CHANGE),
            ("", "", RequestShape.NO_CHANGE),
            ("", None, RequestShape.NO_CHANGE),
            (None, "", RequestShape.NO_CHANGE),
            (uuid4(), None, RequestShape.EXPLICIT_STATUS),
            (uuid4(), "", RequestShape.EXPLICIT_STATUS),
            (None, uuid4(), RequestShape.WORKFLOW_CHANGE),
            ("", uuid4(), RequestShape.WORKFLOW_CHANGE),
            (uuid4(), uuid4(), RequestShape.BOTH),
        ],
    )
    def test_classification(self, status_id, workflow_id, expected):
        assert status_policy.classify_request(status_id, workflow_id) is expected

    def test_empty_string_is_the_legacy_not_supplied_sentinel(self):
        # The pre-refactor service used ``if status_id := ...``. Switching to
        # ``is not None`` here would make internal callers look up "".
        assert (
            status_policy.classify_request("", uuid4()) is RequestShape.WORKFLOW_CHANGE
        )
        assert status_policy.classify_request("", "") is RequestShape.NO_CHANGE


class TestPlanUpdate:
    def test_no_change_is_accepted_without_targets(self):
        plan = status_policy.plan_update(
            current_workflow_id=uuid4(),
            current_status_id=uuid4(),
        )
        assert plan == TransitionPlan(accepted=True)

    def test_both_ids_are_rejected_before_lookups(self):
        workflow_id = uuid4()
        plan = status_policy.plan_update(
            current_workflow_id=workflow_id,
            current_status_id=uuid4(),
            requested_status_id=uuid4(),
            requested_workflow_id=workflow_id,
            resolved_status=status_in(workflow_id),
            resolved_workflow=workflow_with(uuid4(), workflow_id, []),
        )
        assert plan == TransitionPlan(
            accepted=False, rejection=RejectionReason.BOTH_STATUS_AND_WORKFLOW
        )

    def test_unknown_status_is_rejected(self):
        plan = status_policy.plan_update(
            current_workflow_id=uuid4(),
            current_status_id=uuid4(),
            requested_status_id=uuid4(),
            resolved_status=None,
        )
        assert plan.rejection is RejectionReason.STATUS_NOT_FOUND
        assert not plan.accepted

    def test_same_status_is_a_noop_but_accepted(self):
        current_status_id = uuid4()
        workflow_id = uuid4()
        plan = status_policy.plan_update(
            current_workflow_id=workflow_id,
            current_status_id=current_status_id,
            requested_status_id=current_status_id,
            resolved_status=StatusRef(id=current_status_id, workflow_id=workflow_id),
        )
        assert plan.accepted
        assert plan.status_id == current_status_id
        # no-op means the service must not rewrite status/order
        assert plan.status_changed is False
        assert plan.workflow_changed is False

    def test_new_status_in_same_workflow_is_accepted(self):
        workflow_id = uuid4()
        target = status_in(workflow_id)
        plan = status_policy.plan_update(
            current_workflow_id=workflow_id,
            current_status_id=uuid4(),
            requested_status_id=target.id,
            resolved_status=target,
        )
        assert plan.accepted
        assert plan.status_id == target.id
        assert plan.status_changed is True
        assert plan.workflow_changed is False

    def test_unknown_workflow_is_rejected(self):
        plan = status_policy.plan_update(
            current_workflow_id=uuid4(),
            current_status_id=uuid4(),
            requested_workflow_id=uuid4(),
            resolved_workflow=None,
        )
        assert plan.rejection is RejectionReason.WORKFLOW_NOT_FOUND

    def test_same_workflow_is_a_noop(self):
        workflow_id, project_id = uuid4(), uuid4()
        plan = status_policy.plan_update(
            current_workflow_id=workflow_id,
            current_status_id=uuid4(),
            requested_workflow_id=workflow_id,
            resolved_workflow=workflow_with(project_id, workflow_id, []),
        )
        assert plan.accepted
        assert plan.workflow_id == workflow_id
        assert plan.workflow_changed is False
        assert plan.status_changed is False

    def test_workflow_without_statuses_is_rejected(self):
        project_id = uuid4()
        target = workflow_with(project_id, uuid4(), [])
        plan = status_policy.plan_update(
            current_workflow_id=uuid4(),
            current_status_id=uuid4(),
            requested_workflow_id=target.id,
            resolved_workflow=target,
        )
        assert plan.rejection is RejectionReason.WORKFLOW_HAS_NO_STATUSES

    def test_workflow_change_lands_on_first_status(self):
        project_id = uuid4()
        target_id = uuid4()
        first, second = status_in(target_id), status_in(target_id)
        target = workflow_with(project_id, target_id, [first, second])
        plan = status_policy.plan_update(
            current_workflow_id=uuid4(),
            current_status_id=uuid4(),
            requested_workflow_id=target_id,
            resolved_workflow=target,
        )
        assert plan.accepted
        assert plan.workflow_id == target_id
        assert plan.status_id == first.id
        assert plan.workflow_changed is True
        assert plan.status_changed is True

class TestPlanCreation:
    def test_status_in_target_workflow_is_accepted(self):
        workflow_id = uuid4()
        target = status_in(workflow_id)
        plan = status_policy.plan_creation(
            workflow_id=workflow_id, resolved_status=target
        )
        assert plan.accepted
        assert plan.status_id == target.id
        assert plan.workflow_id == workflow_id

    def test_unknown_status_is_rejected(self):
        plan = status_policy.plan_creation(workflow_id=uuid4(), resolved_status=None)
        assert plan.rejection is RejectionReason.STATUS_NOT_FOUND
