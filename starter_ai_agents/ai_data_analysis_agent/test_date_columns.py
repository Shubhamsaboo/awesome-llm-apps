"""Only columns that hold dates are parsed as dates, whatever their name contains."""

from io import BytesIO
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from agno.tools.duckdb import DuckDbTools
from streamlit.testing.v1 import AppTest

from ai_data_analyst import preprocess_and_save

DATE_NAMES = [
    "order_date", "OrderDate", "orderDate", "Order Date", "ORDER_DATE", "orderdate", "updated_at",
    "UpdatedAt", "created_at", "CreatedOn", "Updated", "last_update", "timestamp", "id_issue_date",
]


def prepare(monkeypatch, tmp_path, text):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    upload = BytesIO(text.encode())
    upload.name = "upload.csv"
    path, _, df = preprocess_and_save(upload)
    return df, path


@pytest.mark.parametrize(
    "column, values",
    [
        ("candidate", ["Ana Silva", "Bo Chen"]),
        ("JobCandidate", ["Ana Silva", "Bo Chen"]),
        ("updated", ["yes", "no"]),
        ("updated", [True, False]),
        ("is_updated", ["Y", "N"]),
        ("updated_by", ["Ana Silva", "Bo Chen"]),
        ("date_format", ["YYYY-MM-DD", "DD/MM/YYYY"]),
        ("candidate_id", [202511, 202512]),
        ("candidate_id", [20241231, 20250101]),
        ("update_id", [20241231, 20250101]),
        ("candidate_phone", [5551234567, 5551234568]),
        ("date_count", [20241231, 20250101]),
        ("update_count", [3, 5]),
        ("days_to_due_date", [3, 5]),
        ("order_date", [45000, 45001]),
        ("timestamp", [964982703, 964982704]),
        ("order_date", ["Pending", "TBD"]),
    ],
)
def test_other_columns_keep_their_values(monkeypatch, tmp_path, column, values):
    text = f"{column},votes\n{values[0]},3\n{values[1]},5\n"
    df, path = prepare(monkeypatch, tmp_path, text)
    assert df[column].tolist() == values
    assert pd.read_csv(path)[column].tolist() == values


@pytest.mark.parametrize("column", ["date_count", "update_count", "days_to_due_date"])
def test_counts_can_still_be_added_up(monkeypatch, tmp_path, column):
    df, path = prepare(monkeypatch, tmp_path, f"{column}\n20241231\n20250101\n3\n")
    assert pd.api.types.is_integer_dtype(df[column])
    assert duckdb.read_csv(path, header=True).sum(f'"{column}"').fetchall() == [(40491335,)]


@pytest.mark.parametrize("column", ["candidate_name", "candidate", "updated_by", "update_notes"])
def test_names_survive_beside_values_that_look_like_dates(monkeypatch, tmp_path, column):
    values = ["2025-01-05", "2025-01-06"] + [f"Person {number}" for number in range(9)]
    df, path = prepare(monkeypatch, tmp_path, column + "\n" + "\n".join(values) + "\n")
    assert df[column].tolist() == values
    assert duckdb.read_csv(path, header=True).count(f'"{column}"').fetchall() == [(11,)]


@pytest.mark.parametrize("column, pending", [("order_date", 20), ("OrderDate", 2)])
def test_date_columns_are_still_parsed(monkeypatch, tmp_path, column, pending):
    df, _ = prepare(monkeypatch, tmp_path, f"{column}\n2025-01-05\n" + "Pending\n" * pending)
    assert df[column][0] == pd.Timestamp("2025-01-05")
    assert df[column][1:].isna().all()


@pytest.mark.parametrize("column", DATE_NAMES)
@pytest.mark.parametrize("date_first", [True, False])
def test_one_date_among_placeholders_is_enough(monkeypatch, tmp_path, column, date_first):
    rows = ["2025-01-05"] + ["Pending"] * 10
    df, path = prepare(monkeypatch, tmp_path, column + "\n" + "\n".join(rows if date_first else rows[::-1]) + "\n")
    assert df[column].dropna().tolist() == [pd.Timestamp("2025-01-05")]
    years = duckdb.read_csv(path, header=True).query("t", f'SELECT year("{column}"), count(*) FROM t GROUP BY 1 ORDER BY 1')
    assert years.fetchall() == [(2025, 1), (None, 10)]


def test_empty_date_column_stays_a_date_column(monkeypatch, tmp_path):
    df, _ = prepare(monkeypatch, tmp_path, "order_date,votes\n,3\n,5\n")
    assert pd.api.types.is_datetime64_any_dtype(df["order_date"])


def test_preview_chart_and_query_agree(monkeypatch, tmp_path):
    rows = ["2025-01-05,20241231,2025-01-06,3"] + [f"Pending,20250101,Person {number},5" for number in range(10)]
    upload = BytesIO(("OrderDate,date_count,candidate_name,votes\n" + "\n".join(rows) + "\n").encode())
    upload.name = "votes.csv"
    tools = DuckDbTools()
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("streamlit.file_uploader", lambda *args, **kwargs: upload)
    monkeypatch.setattr("agno.tools.duckdb.DuckDbTools", lambda: tools)
    app = AppTest.from_file(str(Path(__file__).with_name("ai_data_analyst.py")), default_timeout=30).run()
    app.text_input[0].input("offline").run()

    assert not app.exception and not app.error
    preview = app.dataframe[0].value
    assert preview["OrderDate"].notna().sum() == 1
    assert preview["candidate_name"].notna().all()
    assert app.selectbox[0].options == ["date_count", "votes"]
    assert app.selectbox[1].options == ["Row number", "OrderDate", "candidate_name", "votes"]
    totals = tools.connection.sql(
        "SELECT year(OrderDate), sum(date_count), count(candidate_name) FROM uploaded_data GROUP BY 1 ORDER BY 1"
    )
    assert totals.fetchall() == [(2025, 20241231, 1), (None, 202501010, 10)]
