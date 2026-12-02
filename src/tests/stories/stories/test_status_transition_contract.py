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

"""Service-level transition contract.

The differential harness in ``validation/`` proves that ``status_policy`` and
the pre-refactor rules agree on a 21-case matrix. These tests additionally pin
the *seam* between the policy and the Django service: which values end up in
the ``update`` dict, which repository lookups happen, and which historical
exception escapes.

They use the same no-database factory/mocking style as ``test_services.py`` so
they run in the normal suite (``--reuse-db`` still needs PostgreSQL).
"""

from unittest.mock import patch

import pytest

from stories.stories import services
from stories.stories.services import exceptions as ex
from tests.utils import factories as f
from workflows.models import Workflow, WorkflowStatus


async def test_new_status_in_the_same_workflow_writes_status_and_order_only():
    user = f.build_user()
    project = f.build_project()
    workflow = f.build_workflow(project=project)
    current = f.build_workflow_status(workflow=workflow)
    target = f.build_workflow_status(workflow=workflow)
    story = f.build_story(project=project, workflow=workflow, status=current)
    latest = f.build_story(status=target, order=42)

    with (
        patch(
            "stories.stories.services.workflows_repositories", autospec=True
        ) as fake_workflows_repo,
        patch(
            "stories.stories.services.get_latest_story_order", autospec=True
        ) as fake_get_latest_story_order,
    ):
        fake_workflows_repo.get_workflow_status.return_value = target
        fake_get_latest_story_order.return_value = latest.order

        values = await services._validate_and_process_values_to_update(
            story=story,
            updated_by=user,
            values={"status_id": target.id},
        )

    assert values["status"] is target
    assert values["order"] == services.DEFAULT_ORDER_OFFSET + latest.order
    assert "workflow" not in values
    # invariant:status.belongs-to-workflow: the resulting status belongs to the story's workflow.
    assert values["status"].workflow_id == story.workflow_id


async def test_workflow_change_lands_on_the_first_status():
    user = f.build_user()
    project = f.build_project()
    workflow1 = f.build_workflow(project=project)
    story = f.build_story(project=project, workflow=workflow1)
    first = f.build_workflow_status()
    workflow2 = f.build_workflow(project=project, statuses=[first])
    f.build_workflow_status(workflow=workflow2)

    with (
        patch(
            "stories.stories.services.workflows_repositories", autospec=True
        ) as fake_workflows_repo,
        patch(
            "stories.stories.services.get_latest_story_order", autospec=True
        ) as fake_get_latest_story_order,
    ):
        fake_workflows_repo.get_workflow.return_value = workflow2
        fake_get_latest_story_order.return_value = 7

        values = await services._validate_and_process_values_to_update(
            story=story,
            updated_by=user,
            values={"workflow_id": workflow2.id},
        )

    assert values["workflow"] is workflow2
    assert values["status"] is first
    assert values["order"] == services.DEFAULT_ORDER_OFFSET + 7


async def test_both_ids_are_rejected_before_any_lookup():
    user = f.build_user()
    story = f.build_story()

    with (
        patch(
            "stories.stories.services.workflows_repositories", autospec=True
        ) as fake_workflows_repo,
        patch(
            "stories.stories.services.stories_repositories", autospec=True
        ) as fake_stories_repo,
    ):
        with pytest.raises(ex.InvalidStatusError) as exc_info:
            await services._validate_and_process_values_to_update(
                story=story,
                updated_by=user,
                values={"status_id": story.status_id, "workflow_id": story.workflow_id},
            )

        fake_workflows_repo.get_workflow_status.assert_not_awaited()
        fake_workflows_repo.get_workflow.assert_not_awaited()
        fake_stories_repo.list_stories_qs.assert_not_called()

    assert str(exc_info.value) == (
        "Can't set workflow_id and status_id at the same time."
    )


async def test_create_story_with_missing_status_keeps_the_legacy_error_and_chain():
    project = f.build_project()
    workflow = f.build_workflow(project=project)
    user = f.build_user()

    with patch(
        "stories.stories.services.workflows_repositories", autospec=True
    ) as fake_workflows_repo:
        fake_workflows_repo.get_workflow_status.side_effect = (
            WorkflowStatus.DoesNotExist
        )

        with pytest.raises(ex.InvalidStatusError) as exc_info:
            await services.create_story(
                project=project,
                workflow=workflow,
                status_id=WorkflowStatus().id,
                user=user,
                title="Story",
                description=None,
            )

    assert str(exc_info.value) == "The provided status is not valid."
    assert isinstance(exc_info.value.__cause__, WorkflowStatus.DoesNotExist)


async def test_workflow_lookup_error_is_chained_on_update():
    user = f.build_user()
    story = f.build_story()

    with patch(
        "stories.stories.services.workflows_repositories", autospec=True
    ) as fake_workflows_repo:
        fake_workflows_repo.get_workflow.side_effect = Workflow.DoesNotExist

        with pytest.raises(ex.InvalidWorkflowError) as exc_info:
            await services._validate_and_process_values_to_update(
                story=story,
                updated_by=user,
                values={"workflow_id": f.build_workflow().id},
            )

    assert str(exc_info.value) == "The provided workflow is not valid."
    assert isinstance(exc_info.value.__cause__, Workflow.DoesNotExist)
