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
    upload.seek(0)

    tools = DuckDbTools()
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("streamlit.file_uploader", lambda *args, **kwargs: upload)
    monkeypatch.setattr("agno.tools.duckdb.DuckDbTools", lambda: tools)
    app = AppTest.from_file(str(Path(__file__).with_name("ai_data_analyst.py")), default_timeout=30).run()
    app.text_input[0].input("offline").run()

    assert not app.exception and not app.error
    assert app.dataframe[0].value.columns.tolist() == ["Region", "2024", "2025"]
    assert app.selectbox[0].options == ["2024", "2025"]
    table = tools.connection.table("uploaded_data")
    assert table.columns == ["Region", "2024", "2025"]
    assert table.order("Region").fetchall() == [("East", 12, 15), ("West", 18, 22)]
