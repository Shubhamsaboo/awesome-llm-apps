"""Exercise the upload and chart path without calling a model."""

from datetime import datetime
from io import BytesIO
from pathlib import Path

import pytest
from agno.tools.duckdb import DuckDbTools
from openpyxl import Workbook
from streamlit.testing.v1 import AppTest


def test_switch_from_line_to_bar_after_upload(monkeypatch, tmp_path):
    def uploaded_csv(*args, **kwargs):
        file = BytesIO(b"group,total\nA,1\nB,3\n")
        file.name = "example.csv"
        return file

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("streamlit.file_uploader", uploaded_csv)
    app = AppTest.from_file(str(Path(__file__).with_name("ai_data_analyst.py")), default_timeout=30).run()
    app.text_input[0].input("offline").run()
    assert not app.exception and not app.error
    assert app.selectbox[0].value == "total"
    app.selectbox[1].select("group")
    app.radio[0].set_value("Bar").run()
    assert not app.exception and not app.error
    assert app.selectbox[1].value == "group"
    assert app.radio[0].value == "Bar"


def _run_upload(monkeypatch, tmp_path, upload):
    upload.seek(0)

    tools = DuckDbTools()
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("streamlit.file_uploader", lambda *args, **kwargs: upload)
    monkeypatch.setattr("agno.tools.duckdb.DuckDbTools", lambda: tools)
    app = AppTest.from_file(str(Path(__file__).with_name("ai_data_analyst.py")), default_timeout=30).run()
    app.text_input[0].input("offline").run()

    assert not app.exception and not app.error
    return app, tools.connection


@pytest.mark.parametrize("extension", ["xlsx", "csv"])
def test_year_headers_match_in_preview_chart_and_query(monkeypatch, tmp_path, extension):
    upload = BytesIO()
    upload.name = f"visits.{extension}"
    if extension == "xlsx":
        workbook = Workbook()
        workbook.active.append(["Region", 2024, 2025])
        workbook.active.append(["East", 12, 15])
        workbook.active.append(["West", 18, 22])
        workbook.save(upload)
    else:
        upload.write(b"Region,2024,2025\nEast,12,15\nWest,18,22\n")

    app, connection = _run_upload(monkeypatch, tmp_path, upload)
    assert app.dataframe[0].value.columns.tolist() == ["Region", "2024", "2025"]
    assert app.selectbox[0].options == ["2024", "2025"]
    table = connection.table("uploaded_data")
    assert table.columns == ["Region", "2024", "2025"]
    assert table.order("Region").fetchall() == [("East", 12, 15), ("West", 18, 22)]


@pytest.mark.parametrize("extension", ["xlsx", "csv"])
def test_compact_dates_match_in_preview_and_yearly_totals(monkeypatch, tmp_path, extension):
    upload = BytesIO()
    upload.name = f"visits.{extension}"
    if extension == "xlsx":
        workbook = Workbook()
        workbook.active.append(["visit_date", "visits"])
        workbook.active.append([20241231, 12])
        workbook.active.append([20250101, 8])
        workbook.active.append([None, 1])  # A blank cell makes pandas infer floats.
        workbook.save(upload)
    else:
        upload.write(b"visit_date,visits\n20241231,12\n20250101,8\n20230229,1\n")

    app, connection = _run_upload(monkeypatch, tmp_path, upload)
    dates = app.dataframe[0].value["visit_date"]
    assert dates.dt.strftime("%Y-%m-%d").fillna("").tolist() == ["2024-12-31", "2025-01-01", ""]
    totals = connection.sql(
        "SELECT year(visit_date), sum(visits) FROM uploaded_data GROUP BY 1 ORDER BY 1 NULLS LAST"
    )
    assert totals.fetchall() == [(2024, 12), (2025, 8), (None, 1)]


def _fill(upload, extension, header, rows):
    if extension == "xlsx":
        workbook = Workbook()
        for row in [header] + rows:
            workbook.active.append(row)
        workbook.save(upload)
    else:
        for row in [header] + rows:
            upload.write((",".join("" if cell is None else str(cell) for cell in row) + "\n").encode())


@pytest.mark.parametrize("extension", ["xlsx", "csv"])
def test_date_shaped_identifiers_and_counts_are_not_dates(monkeypatch, tmp_path, extension):
    upload = BytesIO()
    upload.name = f"votes.{extension}"
    header = ["update_count", "date_count", "candidate_id", "update_id", "candidate", "visits"]
    _fill(upload, extension, header, [[20241231] * 5 + [12], [20250101] * 5 + [8]])

    app, connection = _run_upload(monkeypatch, tmp_path, upload)
    preview = app.dataframe[0].value
    for column in header[:5]:
        assert preview[column].tolist() == [20241231, 20250101]
    assert app.selectbox[0].options == header
    kept = connection.sql(
        "SELECT count(update_count), count(date_count), count(candidate_id), count(update_id), count(candidate),"
        " sum(update_count), sum(date_count), max(candidate_id), typeof(candidate_id), typeof(update_id)"
        " FROM uploaded_data GROUP BY ALL"
    )
    assert kept.fetchall() == [(2, 2, 2, 2, 2, 40491332, 40491332, 20250101, "BIGINT", "BIGINT")]


@pytest.mark.parametrize("column", ["VisitDate", "Visit Date", "visitdate", "updated_at", "CreatedOn"])
def test_compact_dates_in_every_kind_of_date_column(monkeypatch, tmp_path, column):
    upload = BytesIO()
    upload.name = "visits.csv"
    _fill(upload, "csv", [column, "visits"], [[20241231, 12], [20250101, 8], [None, 1]])

    app, connection = _run_upload(monkeypatch, tmp_path, upload)
    dates = app.dataframe[0].value[column]
    assert dates.dt.strftime("%Y-%m-%d").fillna("").tolist() == ["2024-12-31", "2025-01-01", ""]
    totals = connection.sql(f'SELECT year("{column}"), sum(visits) FROM uploaded_data GROUP BY 1 ORDER BY 1 NULLS LAST')
    assert totals.fetchall() == [(2024, 12), (2025, 8), (None, 1)]


@pytest.mark.parametrize("extension", ["xlsx", "csv"])
@pytest.mark.parametrize(
    "numbers",
    [
        [45000, 45001],  # Excel day numbers
        [20241231, 5],  # not eight digits throughout
        [99999999, 12345678],  # eight digits, but no date among them
        [1704067200, 1704153600],  # seconds since 1970
    ],
)
def test_other_numbers_in_a_date_column_are_kept(monkeypatch, tmp_path, extension, numbers):
    upload = BytesIO()
    upload.name = f"visits.{extension}"
    _fill(upload, extension, ["visit_date", "visits"], [[numbers[0], 12], [numbers[1], 8]])

    app, connection = _run_upload(monkeypatch, tmp_path, upload)
    assert app.dataframe[0].value["visit_date"].tolist() == numbers
    kept = connection.sql("SELECT visit_date, typeof(visit_date) FROM uploaded_data ORDER BY visits DESC")
    assert kept.fetchall() == [(numbers[0], "BIGINT"), (numbers[1], "BIGINT")]


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
@pytest.mark.parametrize("reverse", [False, True])
def test_iso_timestamps_with_optional_milliseconds(monkeypatch, tmp_path, extension, reverse):
    upload = BytesIO()
    upload.name = f"visits.{extension}"
    rows = [["2025-01-02T09:30:00", 1], ["2025-01-03T10:45:00.123", 2]]
    if reverse:
        rows.reverse()
    rows.append(["2025-02-30T12:00:00", 3])
    _fill(upload, extension, ["created_at", "visits"], rows)

    app, connection = _run_upload(monkeypatch, tmp_path, upload)
    dates = app.dataframe[0].value.sort_values("visits")["created_at"]
    expected = [datetime(2025, 1, 2, 9, 30), datetime(2025, 1, 3, 10, 45, 0, 123000)]
    assert dates.iloc[:2].tolist() == expected
    assert dates.isna().tolist() == [False, False, True]
    result = connection.sql("SELECT created_at FROM uploaded_data ORDER BY visits")
    assert result.fetchall() == [(expected[0],), (expected[1],), (None,)]
