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


def run_app(monkeypatch, tmp_path, file):
    from pathlib import Path
    from agno.tools.duckdb import DuckDbTools
    from streamlit.testing.v1 import AppTest

    made = []
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("streamlit.file_uploader", lambda *args, **kwargs: file)
    # The app opens a new database on every rerun.
    monkeypatch.setattr("agno.tools.duckdb.DuckDbTools", lambda make=DuckDbTools: made.append(make()) or made[-1])
    app = AppTest.from_file(str(Path(__file__).with_name("ai_data_analyst.py")), default_timeout=30).run()
    app.text_input[0].input("offline").run()
    assert not app.exception and not app.error
    return app, made


def csv_file(text):
    file = BytesIO(text.encode("utf-8"))
    file.name = "sample.csv"
    return file


@pytest.mark.parametrize("column", [
    "id", "ID", "customerID", "CustomerId", "Customer ID", "customer-id", "candidate_id", "update_id",
    "zip", "ZipCode", "postal_code", "PostalCode", "Postal Code", "post_code", "sku", "ssn", "uuid",
    "account_number", "AccountNo", "id_number",
])
def test_identifier_spellings_keep_leading_zeros(monkeypatch, tmp_path, column):
    app, made = run_app(monkeypatch, tmp_path, csv_file(f"{column},marks\n00123,85\n,92\n20241231,70\n"))
    assert app.dataframe[0].value[column].fillna("").tolist() == ["00123", "", "20241231"]
    assert app.selectbox[0].options == ["marks"]
    rows = made[-1].connection.sql(f'SELECT "{column}", typeof("{column}") FROM uploaded_data ORDER BY marks DESC')
    assert rows.fetchall() == [(None, "VARCHAR"), ("00123", "VARCHAR"), ("20241231", "VARCHAR")]

    app.radio[0].set_value("Bar").run()  # A rerun reuses the prepared upload.
    assert not app.exception and not app.error
    again = made[-1].connection.sql(f'SELECT "{column}" FROM uploaded_data ORDER BY marks DESC')
    assert len(made) == 2 and again.fetchall() == [(None,), ("00123",), ("20241231",)]


@pytest.mark.parametrize("column, numbers", [
    ("student_id", [123, 456, 9]),
    ("candidate_id", [202511, 202512, 20241231]),
    ("zip", [90210, 10001, 0]),
    ("PassengerId", [10, 9, 100]),
])
def test_identifiers_without_leading_zeros_stay_numbers(monkeypatch, tmp_path, column, numbers):
    rows = "".join(f"{number},{marks}\n" for number, marks in zip(numbers, [85, 92, 70]))
    app, made = run_app(monkeypatch, tmp_path, csv_file(f"{column},marks\n{rows}"))
    assert app.dataframe[0].value[column].tolist() == numbers
    assert app.selectbox[0].options == [column, "marks"]
    connection = made[-1].connection
    assert connection.sql(f'SELECT typeof("{column}") FROM uploaded_data LIMIT 1').fetchall() == [("BIGINT",)]
    # Numbers sort and compare as numbers. As text, 9 would come after 100.
    ordered = connection.sql(f'SELECT "{column}" FROM uploaded_data WHERE "{column}" >= 0 ORDER BY 1')
    assert ordered.fetchall() == [(number,) for number in sorted(numbers)]


@pytest.mark.parametrize("values", [
    ["00123", "456", "789"],
    ["456", "789", "00123"],
    ["-007", "12", "13"],
    ["00", "0", "1"],
    ["0123.5", "A1", "B2"],
])
def test_one_leading_zero_keeps_the_whole_column_as_text(monkeypatch, tmp_path, values):
    rows = "".join(f"{value},{marks}\n" for value, marks in zip(values, [70, 85, 92]))
    app, made = run_app(monkeypatch, tmp_path, csv_file(f"order_id,marks\n{rows}"))
    assert app.dataframe[0].value["order_id"].tolist() == values
    rows = made[-1].connection.sql("SELECT order_id, typeof(order_id) FROM uploaded_data ORDER BY marks")
    assert rows.fetchall() == [(value, "VARCHAR") for value in values]


def test_text_ids_stay_text_and_other_columns_stay_numeric(monkeypatch, tmp_path):
    upload = csv_file(
        "id_count,order_number,student_id,product_id,sku\n"
        "007,0012,A1,2024-12-01,true\n"
        "010,0013,B2,2024-12-02,false\n"
    )
    app, made = run_app(monkeypatch, tmp_path, upload)
    assert app.selectbox[0].options == ["id_count", "order_number"]
    preview = app.dataframe[0].value
    assert preview["product_id"].tolist() == ["2024-12-01", "2024-12-02"]
    assert preview["sku"].tolist() == ["true", "false"]
    rows = made[-1].connection.sql(
        "SELECT sum(id_count), max(order_number), min(student_id), min(product_id), max(sku) FROM uploaded_data"
    )
    assert rows.fetchall() == [(17, 13, "A1", "2024-12-01", "true")]


def test_measures_named_after_identifiers_stay_numbers(monkeypatch, tmp_path):
    header = "id_count,zip_distance,amount_paid,bid,count_customer_id,num_ids,is_valid_id,order_number,status_code"
    app, made = run_app(monkeypatch, tmp_path, csv_file(header + "\n3,1.5,10,7,2,4,1,1001,200\n4,2.5,20,8,3,5,0,1002,404\n"))
    assert app.selectbox[0].options == header.split(",")
    totals = made[-1].connection.sql(
        "SELECT sum(id_count), sum(zip_distance), sum(amount_paid), sum(bid), sum(count_customer_id), sum(num_ids),"
        " sum(is_valid_id), max(order_number), count(*) FILTER (status_code >= 400) FROM uploaded_data"
    )
    assert totals.fetchall() == [(7, 4.0, 30, 15, 5, 9, 1, 1002, 1)]


@pytest.mark.parametrize("extension", ["csv", "xlsx"])
def test_dates_named_after_identifiers_stay_dates(monkeypatch, tmp_path, extension):
    from openpyxl import Workbook

    rows = [["id_issue_date", "zip_updated_at", "id_date", "visits"], ["2024-12-31", "2024-12-31", "2024-12-31", 12],
            ["2025-01-01", "2025-01-01", "2025-01-01", 8]]
    file = BytesIO()
    file.name = f"sample.{extension}"
    if extension == "xlsx":
        workbook = Workbook()
        for row in rows:
            workbook.active.append(row)
        workbook.save(file)
    else:
        file.write("".join(",".join(map(str, row)) + "\n" for row in rows).encode())
    file.seek(0)

    app, made = run_app(monkeypatch, tmp_path, file)
    preview = app.dataframe[0].value
    assert all(pd.api.types.is_datetime64_any_dtype(preview[column]) for column in rows[0][:3])
    years = made[-1].connection.sql(
        "SELECT year(id_issue_date), year(zip_updated_at), year(id_date), sum(visits) FROM uploaded_data"
        " GROUP BY ALL ORDER BY 1"
    )
    assert years.fetchall() == [(2024, 2024, 2024, 12), (2025, 2025, 2025, 8)]


def test_excel_numbers_in_identifier_columns_become_text(monkeypatch, tmp_path):
    from openpyxl import Workbook

    workbook = Workbook()
    for row in [["customerID", "id_count", 2024], [123, 3, 10], [None, 4, 20], ["00456", 5, 30]]:
        workbook.active.append(row)
    file = BytesIO()
    workbook.save(file)
    file.seek(0)
    file.name = "customers.xlsx"

    app, made = run_app(monkeypatch, tmp_path, file)
    assert app.dataframe[0].value["customerID"].fillna("").tolist() == ["123", "", "00456"]
    assert app.selectbox[0].options == ["id_count", "2024"]
    rows = made[-1].connection.sql('SELECT customerID, id_count, "2024" FROM uploaded_data ORDER BY id_count')
    assert rows.fetchall() == [("123", 3, 10), (None, 4, 20), ("00456", 5, 30)]


@pytest.mark.parametrize("header, names", [
    ("Customer ID ,marks", ["Customer ID", "marks"]),
    (" id,marks", ["id", "marks"]),
    ("ID,marks,id", ["ID", "marks", "id_1"]),
    ("id,marks,id", ["id", "marks", "id.1"]),
    ('"my ""id""",marks', ['my "id"', "marks"]),
    ("Kunden-ID,marks", ["Kunden-ID", "marks"]),
])
def test_headers_that_duckdb_renames_still_load(monkeypatch, tmp_path, header, names):
    cells = len(names) - 2
    text = header + "\n00123,85" + ",00777" * cells + "\n00456,92" + ",00888" * cells + "\n"
    app, made = run_app(monkeypatch, tmp_path, csv_file(text))
    table = made[-1].connection.table("uploaded_data")
    assert table.columns == names
    assert table.order("marks").fetchall() == [("00123", 85) + ("00777",) * cells, ("00456", 92) + ("00888",) * cells]


def test_excel_columns_line_up_when_the_sheet_starts_with_an_empty_column(monkeypatch, tmp_path):
    from openpyxl import Workbook

    workbook = Workbook()
    for row in [[None, "marks", "student_id"], [None, 85, "00123"], [None, 92, 456]]:
        workbook.active.append(row)
    file = BytesIO()
    workbook.save(file)
    file.seek(0)
    file.name = "students.xlsx"

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    path, columns, df = preprocess_and_save(file)
    assert columns == ["Unnamed: 0", "marks", "student_id"]
    assert df["student_id"].tolist() == ["00123", "456"]
    assert df["marks"].tolist() == [85, 92]
    assert pd.read_csv(path, dtype=str)["student_id"].tolist() == ["00123", "456"]
