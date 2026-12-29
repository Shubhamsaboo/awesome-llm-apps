"""Only columns that hold dates are parsed as dates, whatever their name contains."""

from io import BytesIO

import pandas as pd
import pytest

from ai_data_analyst import preprocess_and_save


def prepare(monkeypatch, tmp_path, text):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    upload = BytesIO(text.encode())
    upload.name = "upload.csv"
    path, _, df = preprocess_and_save(upload)
    return df, pd.read_csv(path)


@pytest.mark.parametrize(
    "column, values",
    [
        ("candidate", ["Ana Silva", "Bo Chen"]),
        ("updated", ["yes", "no"]),
        ("candidate_id", [202511, 202512]),
        ("candidate_phone", [5551234567, 5551234568]),
    ],
)
def test_other_columns_keep_their_values(monkeypatch, tmp_path, column, values):
    text = f"{column},votes\n{values[0]},3\n{values[1]},5\n"
    df, saved = prepare(monkeypatch, tmp_path, text)
    assert df[column].tolist() == values
    assert saved[column].tolist() == values


@pytest.mark.parametrize("column, pending", [("order_date", 20), ("OrderDate", 2)])
def test_date_columns_are_still_parsed(monkeypatch, tmp_path, column, pending):
    df, _ = prepare(monkeypatch, tmp_path, f"{column}\n2025-01-05\n" + "Pending\n" * pending)
    assert df[column][0] == pd.Timestamp("2025-01-05")
    assert df[column][1:].isna().all()
