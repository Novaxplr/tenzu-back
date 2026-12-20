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

"""API-level contracts for the story status invariants.

These tests complement ``test_api.py`` instead of replacing it. The legacy
suite mostly checks "the request succeeds"; this file checks the *shape of the
state transition* that the refactor promises:

* a status belonging to another workflow or project is refused (400),
* moving to another workflow lands on its first status, not an arbitrary one,
* a workflow without statuses is refused with the documented error,
* after every accepted move ``story.status.workflow_id == story.workflow_id``.

They need PostgreSQL and the full Django stack, so they run in CI / Docker:

    task test  (or: pytest src/tests/stories/stories/test_status_api_contract.py)
"""

import pytest

from tests.utils import factories as f
from workflows.models import WorkflowStatus

pytestmark = pytest.mark.django_db


async def _story_in_first_workflow(project):
    """Return (workflow, status, story), creating the minimum fixture data.

    ``f.create_project`` applies the template, but a template is allowed to
    declare no workflows.  The helper therefore materialises one when needed
    instead of assuming that ``project.workflows`` is populated.
    """
    workflow = await project.workflows.afirst()
    if workflow is None:
        workflow = await f.create_workflow(project=project, statuses=2)
    status = await workflow.statuses.afirst()
    if status is None:
        status = await f.create_workflow_status(workflow=workflow)
    story = await f.create_story(project=project, workflow=workflow, status=status)
    return workflow, status, story


async def test_patch_status_of_another_workflow_is_rejected(client, project_template):
    project = await f.create_project(project_template)
    client.login(project.created_by)
    workflow, status, story = await _story_in_first_workflow(project)
    other_workflow = await f.create_workflow(project=project, statuses=2)
    foreign_status = await other_workflow.statuses.afirst()

    response = await client.patch(
        f"/projects/{project.b64id}/stories/{story.ref}",
        json={"version": story.version, "statusId": foreign_status.b64id},
    )

    assert response.status_code == 400, response.data
    error = response.data["error"]
    assert error["code"] == "bad-request"
    assert error["detail"] == "invalid-status-error"
    assert error["msg"] == "The provided status is not valid."


async def test_patch_status_of_another_project_is_rejected(client, project_template):
    project = await f.create_project(project_template)
    client.login(project.created_by)
    _, _, story = await _story_in_first_workflow(project)

    other_project = await f.create_project(project_template)
    _, foreign_status, _ = await _story_in_first_workflow(other_project)

    response = await client.patch(
        f"/projects/{project.b64id}/stories/{story.ref}",
        json={"version": story.version, "statusId": foreign_status.b64id},
    )

    assert response.status_code == 400, response.data
    assert response.data["error"]["detail"] == "invalid-status-error"


async def test_patch_workflow_lands_on_first_status(client, project_template):
    project = await f.create_project(project_template)
    client.login(project.created_by)
    _, _, story = await _story_in_first_workflow(project)
    target = await f.create_workflow(project=project, statuses=3)
    first_status = await target.statuses.afirst()
    last_status = await target.statuses.alast()

    response = await client.patch(
        f"/projects/{project.b64id}/stories/{story.ref}",
        json={"version": story.version, "workflowId": target.b64id},
    )

    assert response.status_code == 200, response.data
    data = response.data["data"]
    assert data["workflow"]["id"] == target.b64id
    assert data["status"]["id"] == first_status.b64id
    assert data["status"]["id"] != last_status.b64id

    await story.arefresh_from_db()
    assert story.workflow_id == target.id
    assert story.status_id == first_status.id
    # invariant:status.belongs-to-workflow: the story's status always belongs to
    # its workflow.  Query the row instead of touching the lazy FK in async code.
    status_row = await WorkflowStatus.objects.aget(id=story.status_id)
    assert status_row.workflow_id == story.workflow_id


async def test_patch_workflow_without_statuses_is_rejected(client, project_template):
    project = await f.create_project(project_template)
    client.login(project.created_by)
    _, _, story = await _story_in_first_workflow(project)
    empty_workflow = await f.create_workflow(project=project, statuses=0)

    response = await client.patch(
        f"/projects/{project.b64id}/stories/{story.ref}",
        json={"version": story.version, "workflowId": empty_workflow.b64id},
    )

    assert response.status_code == 400, response.data
    error = response.data["error"]
    assert error["detail"] == "workflow-has-not-statuses-error"
    assert error["msg"] == "The provided workflow hasn't any statuses."


async def test_patch_both_valid_ids_is_rejected_by_validation(
    client, project_template
):
    project = await f.create_project(project_template)
    client.login(project.created_by)
    workflow, _, story = await _story_in_first_workflow(project)
    other_workflow = await f.create_workflow(project=project, statuses=1)
    status = await other_workflow.statuses.afirst()

    response = await client.patch(
        f"/projects/{project.b64id}/stories/{story.ref}",
        json={
            "version": story.version,
            "statusId": status.b64id,
            "workflowId": other_workflow.b64id,
        },
    )

    assert response.status_code == 422, response.data
    assert response.data["error"]["code"] == "validation-error"


async def test_create_story_with_status_of_another_workflow_is_rejected(
    client, project_template
):
    project = await f.create_project(project_template)
    client.login(project.created_by)
    workflow, _, _ = await _story_in_first_workflow(project)
    other_workflow = await f.create_workflow(project=project, statuses=1)
    foreign_status = await other_workflow.statuses.afirst()

    response = await client.post(
        f"/workflows/{workflow.b64id}/stories",
        json={"title": "New story", "statusId": foreign_status.b64id},
    )

    assert response.status_code == 400, response.data
    assert response.data["error"]["detail"] == "invalid-status-error"


async def test_every_accepted_move_preserves_the_workflow_status_invariant(
    client, project_template
):
    """Walk a small transition matrix and assert the invariant after each step."""

    project = await f.create_project(project_template)
    client.login(project.created_by)
    workflow1, status1, story = await _story_in_first_workflow(project)
    status2 = await workflow1.statuses.alast()
    if status2.id == status1.id:
        # A template workflow may have a single status; add a second one so
        # that the first move in the matrix is a real transition.
        status2 = await f.create_workflow_status(workflow=workflow1)
    workflow2 = await f.create_workflow(project=project, statuses=2)
    status3 = await workflow2.statuses.afirst()
    status4 = await workflow2.statuses.alast()
    if status4.id == status3.id:
        status4 = await f.create_workflow_status(workflow=workflow2)

    # Every move must be a real transition. A workflow change lands on that
    # workflow's *first* status, so the next status move has to target a
    # *different* status (the last one) — a no-op PATCH ("set status to the one
    # the story already has") produces an empty update, which the repository
    # surfaces as the (misleadingly named) wrong-version 400.
    moves = [
        {"statusId": status2.b64id},
        {"workflowId": workflow2.b64id},
        {"statusId": status4.b64id},
        {"workflowId": workflow1.b64id},
    ]

    version = story.version
    for move in moves:
        response = await client.patch(
            f"/projects/{project.b64id}/stories/{story.ref}",
            json={"version": version, **move},
        )
        assert response.status_code == 200, response.data
        version = response.data["data"]["version"]

        await story.arefresh_from_db()
        status_row = await WorkflowStatus.objects.aget(id=story.status_id)
        assert status_row.workflow_id == story.workflow_id, move
