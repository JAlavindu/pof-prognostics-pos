import pandas as pd
import pytest

from pofp.data.clean import model_family, pseudonymise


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