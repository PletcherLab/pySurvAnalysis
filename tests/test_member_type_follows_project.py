"""A member config that names no Experiment Type follows its Project's.

The type is chosen once, for the Project, under **Experiment type:** in the
dialog **Initialize existing directory…** opens, and LabData is to write no
``experiment_type`` in the member configs it makes (the Lab Hub's
``docs/PYSURV_WIZARDS_PLAN.md``, decision 3, and its package PW1). When a
Project loads, such a member already resolves against the Project's
``defaults:`` (``merge_defaults``); the check before a config is copied over a
member (``Project.type_problems_for``) must read it the same way, or a
Starvation Project refuses a config that would load as Starvation.
"""

from __future__ import annotations

import pytest

from pysurvanalysis.domain import Project, config as cfgmod

from conftest import write_cohort


def _config_naming_no_type() -> dict:
    """A member config as LabData writes it: no ``experiment_type``."""
    return {"input": {"format": "long", "time_col": "Age", "event_col": "Event"}}


def _project(tmp_path, type_key: str) -> Project:
    return Project.create(tmp_path / "proj", name="Typed project", type_key=type_key)


def test_a_config_naming_no_type_passes_the_copy_check_of_a_starvation_project(tmp_path):
    project = _project(tmp_path, "starvation")
    assert project.type_problems_for(_config_naming_no_type(), "M1.yaml") == []


@pytest.mark.parametrize("project_type, config_type, message", [
    ("starvation", "standard_lifespan",
     "M1.yaml is a Standard Lifespan but the Project's type is Starvation. "
     "Every Member Experiment must share it — the type describes the data "
     "source: the input shape, time unit, censoring and report sections."),
    ("standard_lifespan", "starvation",
     "M1.yaml is a Starvation but the Project's type is Standard Lifespan. "
     "Every Member Experiment must share it — the type describes the data "
     "source: the input shape, time unit, censoring and report sections."),
], ids=["starvation-project", "standard-project"])
def test_a_config_naming_another_type_is_still_refused(tmp_path, project_type,
                                                       config_type, message):
    project = _project(tmp_path, project_type)
    config = dict(_config_naming_no_type(), experiment_type=config_type)
    assert project.type_problems_for(config, "M1.yaml") == [message]


def test_a_config_naming_no_type_passes_the_copy_check_of_a_standard_project(tmp_path):
    project = _project(tmp_path, "standard_lifespan")
    assert project.type_problems_for(_config_naming_no_type(), "M1.yaml") == []


def test_a_member_naming_no_type_loads_as_the_projects_type(tmp_path):
    """What already works when a Project loads, kept as it is."""
    root = _project(tmp_path, "starvation").directory
    member_dir = root / "M1"
    write_cohort(member_dir / "data" / "cohort.csv", seed=1)
    cfgmod.save_config(member_dir, _config_naming_no_type())

    project = Project(root)
    member = project.member("M1")

    assert "experiment_type" not in member.raw_config
    assert member.type.key == "starvation"
    assert member.config["global"]["time_unit"] == "hours"
    assert member.type.resolve_time_unit(member.config) == "hours"
    assert [p for p in project.validate() if "Project's type" in p] == []
