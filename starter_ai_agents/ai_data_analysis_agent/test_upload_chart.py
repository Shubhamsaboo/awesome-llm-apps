"""Exercise the upload and chart path without calling a model."""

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
