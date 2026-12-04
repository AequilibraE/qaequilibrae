"""Open or reuse AequilibraE projects."""

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from qgis.core import QgsProcessingException


@contextmanager
def open_project(project_folder: str | Path, *, scenario: str | None = None) -> Iterator[Any]:
    """Open an AequilibraE project and close it when the context exits."""
    try:
        from aequilibrae import Project
    except ImportError as error:
        raise QgsProcessingException("The AequilibraE Python package is not available") from error

    from aequilibrae.context import activate_project, get_active_project

    active = get_active_project(must_exist=False)
    try:
        project = Project(project_folder)
    except Exception as error:
        raise QgsProcessingException(f"Could not open AequilibraE project {project_folder}: {error}") from error
    try:
        if scenario is not None and project.scenario.name != scenario:
            project.use_scenario(scenario)
        yield project
    finally:
        try:
            project.close()
        finally:
            activate_project(active)


@contextmanager
def borrow_project(project_or_folder: Any) -> Iterator[Any]:
    """Reuse a project or open one, then restore the active project."""
    from aequilibrae import Project
    from aequilibrae.context import get_active_project

    if isinstance(project_or_folder, Project):
        yield project_or_folder
        return

    active = get_active_project(must_exist=False)
    if active is not None and Path(active.project_base_path).resolve() == Path(project_or_folder).resolve():
        yield active
        return

    with open_project(project_or_folder) as project:
        yield project
