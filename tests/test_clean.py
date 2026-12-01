import pandas as pd
import pytest

from pofp.data.clean import (add_scope_flags, build_jobs, clean_voltage, model_family,
                             parse_faults, parse_types, pseudonymise)


def test_pseudonymise_is_stable_and_salted():
    s = pd.Series(["ABC123", "ABC123", "XYZ9"])
    a = pseudonymise(s, "salt1")
    assert a[0] == a[1]                      # same terminal -> same code
    assert a[0] != a[2]                      # different terminals differ
    assert len(a[0]) == 12
    assert pseudonymise(s, "salt2")[0] != a[0]   # salt changes the code
    assert "ABC123" not in a.tolist()        # original value is gone


def test_pseudonymise_keeps_missing():
    out = pseudonymise(pd.Series(["A1", None]), "salt")
    assert out.isna().tolist() == [False, True]


def test_pseudonymise_rejects_empty_salt():
    with pytest.raises(ValueError):
        pseudonymise(pd.Series(["A1"]), "")


@pytest.mark.parametrize("raw, family, cell", [
    ("VX520-IP-CTL", "VX520", "CR2450"),
    (" vx520-c ", "VX520", "CR2450"),        # spaces and lower case
    ("VX675-3G", "VX675", "CR2032"),
    ("VX680-3G", "VX680", "CR2450"),
    ("X990PRO", "X990", "CR2430"),
    ("DPP250", "other", None),
    ("NOT", "other", None),
    (None, "other", None),                  # missing model
])
def test_model_family(raw, family, cell):
    out = model_family(pd.Series([raw]))
    assert out.loc[0, "model_family"] == family
    if cell is None:
        assert pd.isna(out.loc[0, "coin_cell"])
    else:
        assert out.loc[0, "coin_cell"] == cell

def test_clean_voltage():
    out = clean_voltage(pd.Series(["3.05", "0", "47", "abc", None, "-1"]))
    assert out[0] == 3.05
    assert out[1] == 0.0
    assert out[2:].isna().all()               # out of range, text, missing, negative


FMAP = {"out of paper": "printer", "port fail restart": "comms",
        "investigation": "no_fault_found"}     # small made-up map, already normalised


def test_parse_faults_tamper_and_flags():
    row = parse_faults(pd.Series(["Tamper-2000000; Out of Paper"]), FMAP).iloc[0]
    assert row["tamper"] and row["printer"]
    assert not row["comms"]
    assert row["tamper_code"] == "2000000"


def test_parse_faults_several_codes_and_case():
    out = parse_faults(pd.Series(["tamper-c10; Tamper-7FFFFF"]), FMAP)
    assert out.loc[0, "tamper_code"] == "C10; 7FFFFF"


def test_parse_faults_normalises_names():
    garbled = "Port Fail \u00e2\u0080\u0093 Restart"   # the broken dash from the database
    out = parse_faults(pd.Series([garbled, "PORT FAIL - RESTART"]), FMAP)
    assert out["comms"].tolist() == [True, True]


def test_parse_faults_missing_is_not_false():
    out = parse_faults(pd.Series([None, "Investigation"]), FMAP)
    assert out.loc[0].isna().all()            # no record -> missing
    assert out.loc[1, "tamper"] == False      # recorded, not a tamper -> False
    assert pd.isna(out.loc[1, "tamper_code"])


def test_parse_faults_warns_on_unknown():
    with pytest.warns(UserWarning, match="Brand new fault"):
        parse_faults(pd.Series(["Brand new fault"]), FMAP)

def test_add_scope_flags():
    out = add_scope_flags(pd.Series(["GP", "ntb ", "EPIC", "STORE", "BOC", None]))
    assert out["exclude_climate"].tolist() == [True, True, False, False, False, False]
    assert out["is_internal"].tolist() == [False, False, True, True, False, False]


def test_parse_types_dates_ints_ages():
    df = pd.DataFrame({
        "in_date": ["2024-03-10 09:00:00", "2024-03-11 10:00:00"],
        "released": ["2024-03-15 00:00:00", None],
        "install_date": ["2023-01-01", None],
        "first_seen_date": ["2022-03-10", "2024-03-01"],
        "prev_coin_replaced_date": ["2023-03-10 09:00:00", None],
        "prev_repair_date": [None, None],
        "release_before_install": [None, None],
        "jobcard_no": ["101", "102"], "prev_repairs": ["2", "0"],
        "storage_days": ["30", None], "zone_id": [None, "5"],
        "coin_cell_replaced": ["1", "0"],
    })
    out = parse_types(df)
    assert out["cell_age_days"].tolist()[0] == 366          # 2024 is a leap year
    assert pd.isna(out["cell_age_days"][1])
    assert out["age_lower_bound_days"].tolist() == [731, 10]
    assert str(out["storage_days"].dtype) == "Int64"
    assert out["coin_cell_replaced"].tolist() == [True, False]


def test_build_jobs_end_to_end(tmp_path):
    cols = ["jobcard_no", "in_date", "released", "bank", "serialno", "model", "tid",
            "location_source", "zone_id", "install_date", "first_seen_date",
            "prev_coin_replaced_date", "prev_repair_date", "prev_repairs", "coin_cell_v",
            "coin_cell_replaced", "faults", "release_before_install", "storage_days",
            "town", "district", "province"]
    rows = [  # made-up jobs: X990 coin tamper, VX520 with the same code, a job with no faults
        ["1", "2024-01-02 10:00:00", "NULL", "BOC", "SER001", "X990", "T1", "jobcard", "NULL",
         "2023-01-01", "2023-01-01", "NULL", "NULL", "0", "1.9", "1", "Tamper-2000000",
         "NULL", "NULL", "Galle", "Galle", "Southern"],
        ["2", "2024-01-03 10:00:00", "NULL", "GP", "SER002", "VX520-C", "NULL", "none", "NULL",
         "NULL", "2022-01-01", "NULL", "NULL", "0", "3.1", "0", "Tamper-2000000",
         "NULL", "NULL", "NULL", "NULL", "NULL"],
        ["3", "2024-01-04 10:00:00", "NULL", "EPIC", "SER001", "X990", "T1", "jobcard", "NULL",
         "NULL", "2023-01-01", "2024-01-02 10:00:00", "2024-01-02 10:00:00", "1", "47", "0",
         "NULL", "NULL", "NULL", "NULL", "NULL", "NULL"],
    ]
    src = tmp_path / "export_district.csv"
    pd.DataFrame(rows, columns=cols).to_csv(src, index=False)
    fmap = tmp_path / "fault_map.csv"
    pd.DataFrame({"fault_name": ["Out of Paper"], "flag": ["printer"]}).to_csv(fmap, index=False)
    out = tmp_path / "jobs.parquet"

    build_jobs(src, out, fmap, "test-salt")
    back = pd.read_parquet(out)

    assert len(back) == 3
    assert "serialno" not in back.columns and "tid" not in back.columns
    assert not back.isin(["SER001", "SER002"]).any().any()          # raw IDs gone everywhere
    assert back["serial_hash"][0] == back["serial_hash"][2]           # same terminal, same hash
    assert back["tamper_coin_x990"].tolist()[:2] == [True, False]     # code counts only on X990
    assert pd.isna(back["tamper_coin_x990"][2])                       # no fault record
    assert pd.isna(back["coin_cell_v"][2])                            # 47 V dropped
    assert back["exclude_climate"].tolist() == [False, True, False]
    assert back["is_internal"].tolist() == [False, False, True]