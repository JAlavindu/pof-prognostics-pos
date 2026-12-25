"""Tests for data/repair_status.py on a tiny made-up dump."""
import pandas as pd
import pytest

from pofp.data import repair_status as rs

DUMP = """CREATE TABLE `hw_repair` (...);
INSERT INTO `hw_repair` VALUES (1,100,'SER-1',7,NULL,3.05,3,'2021-01-01 10:00:00'),(2,100,'SER-1',7,NULL,3.05,10,'2021-01-04 10:00:00'),(3,101,'O\\'X),(',7,NULL,NULL,4,'2021-02-01 09:00:00');
INSERT INTO `hw_repair_fault` VALUES (1,2,'x',3,'2021-01-01 10:00:00');
INSERT INTO `hw_repair` VALUES (4,102,NULL,7,NULL,2.4,6,'2021-03-01 09:00:00');
"""


@pytest.fixture
def status(tmp_path):
    path = tmp_path / "dump.sql"
    path.write_text(DUMP, encoding="latin1")
    return rs.read_status(path)


def test_last_row_of_a_job_is_its_final_status(status):
    assert dict(zip(status["jobcard_no"], status["repair_status"])) == {
        100: "done", 101: "quote_refused", 102: "dismantled"}
    assert status.set_index("jobcard_no").loc[100, "status_date"] == pd.Timestamp("2021-01-04 10:00")


def test_serials_and_officers_never_leave_the_reader(status):
    assert list(status.columns) == ["jobcard_no", "repair_status", "status_date"]


def test_adding_twice_changes_nothing_and_unknown_counts_as_repaired(status):
    jobs = pd.DataFrame({"jobcard_no": pd.array([102, 100, 999, 101], dtype="Int64"), "x": range(4)})
    once = rs.add_repair_status(jobs, status)
    pd.testing.assert_frame_equal(once, rs.add_repair_status(once, status))
    assert list(once["x"]) == [0, 1, 2, 3]                     # same rows, same order
    assert list(rs.not_repaired(once)) == [True, False, False, True]
    assert not rs.not_repaired(jobs).any()                     # no column: the fake fleet
