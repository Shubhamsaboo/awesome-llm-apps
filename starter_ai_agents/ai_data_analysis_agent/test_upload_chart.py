"""Exercise the upload and chart path without calling a model."""

from io import BytesIO
from pathlib import Path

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
