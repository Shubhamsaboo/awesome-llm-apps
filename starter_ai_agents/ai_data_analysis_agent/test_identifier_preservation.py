
import os
from io import BytesIO

import duckdb
import pandas as pd
import pytest

from ai_data_analyst import preprocess_and_save


@pytest.mark.parametrize("column,values", [
    ("student_id", ["00123", "00456"]),
    ("employee_id", ["00001", "00002"]),
    ("product_id", ["00098", "00105"]),
    ("zip_code", ["01234", "05678"]),
    ("postcode", ["01234", "05678"]),
    ("student_id", ["A001", "B002"]),
])
def test_preserve_identifiers(column, values):
    content = (
        f"{column},marks\n"
        f"{values[0]},85\n"
        f"{values[1]},92"
    )

    file = BytesIO(content.encode("utf-8"))
    file.name = "sample.csv"

    path, columns, df = preprocess_and_save(file)

    try:
        assert df is not None
        assert df[column].tolist() == values
        assert df["marks"].tolist() == [85, 92]
        assert pd.api.types.is_numeric_dtype(df["marks"])

        with duckdb.connect() as conn:
            rows = conn.read_csv(
                path, header=True
            ).fetchall()

        assert rows == [
            (values[0], 85),
            (values[1], 92)
        ]

    finally:
        if path and os.path.exists(path):
            os.remove(path)

def test_excel_identifier_preservation():
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active

    sheet.append(["student_id", "marks"])
    sheet.append(["00123", 85])
    sheet.append(["00456", 92])

    file = BytesIO()
    workbook.save(file)
    file.seek(0)
    file.name = "students.xlsx"

    path, columns, df = preprocess_and_save(file)

    try:
        assert df is not None
        assert df["student_id"].tolist() == [
            "00123", "00456"
        ]
        assert df["marks"].tolist() == [85, 92]

        with duckdb.connect() as conn:
            rows = conn.read_csv(
                path, header=True
            ).fetchall()

        assert rows == [
            ("00123", 85),
            ("00456", 92)
        ]

    finally:
        if path and os.path.exists(path):
            os.remove(path)
            
def test_database_preserves_numeric_identifiers(monkeypatch, tmp_path):
    from pathlib import Path
    from agno.tools.duckdb import DuckDbTools
    from streamlit.testing.v1 import AppTest

    file = BytesIO(
        b"student_id,marks\n123,85\n456,92"
    )
    file.name = "students.csv"

    tools = DuckDbTools()

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr(
        "streamlit.file_uploader",
        lambda *args, **kwargs: file
    )
    monkeypatch.setattr(
        "agno.tools.duckdb.DuckDbTools",
        lambda: tools
    )

    app = AppTest.from_file(
        str(Path(__file__).with_name("ai_data_analyst.py")),
        default_timeout=30
    ).run()

    app.text_input[0].input("offline").run()

    assert not app.exception
    assert not app.error

    rows = tools.connection.table(
        "uploaded_data"
    ).order("student_id").fetchall()

    assert rows == [("123", 85), ("456", 92)]
