"""The suite's own setup: the windows a test leaves behind are deleted.

pyLabKit's ``delete_windows_left_behind`` (``labkit.testing``) deletes them when
each test ends, and pySurv turns it on for every test with ``usefixtures`` in
``pyproject.toml``. Without it the suite can end in a segmentation fault after
every test has passed (the fixture's docstring says why).
"""

from __future__ import annotations


def test_every_test_deletes_the_windows_it_leaves_behind(request):
    assert "delete_windows_left_behind" in request.fixturenames


def test_pysurv_keeps_no_copy_of_the_library_fixture():
    from tests import conftest

    assert not hasattr(conftest, "_delete_windows_left_behind")
    assert not hasattr(conftest, "_top_level_windows")
