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


def test_reruns_keep_one_temp_file(monkeypatch, tmp_path):
    uploads = [b"group,total\nA,1\nB,3\n"]

    def uploaded_csv(*args, **kwargs):
        file = BytesIO(uploads[-1])
        file.name = "example.csv"
        return file

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("streamlit.file_uploader", uploaded_csv)
    app = AppTest.from_file(str(Path(__file__).with_name("ai_data_analyst.py")), default_timeout=30).run()
    app.text_input[0].input("offline").run()
    app.radio[0].set_value("Bar").run()
    app.radio[0].set_value("Line").run()
    assert not app.exception and not app.error
    assert len(list(tmp_path.glob("*.csv"))) == 1

    # Same file name, new content: the new data replaces the old file.
    uploads.append(b"group,total\nA,5\nB,7\nC,9\n")
    app.run()
    assert not app.exception and not app.error
    assert len(app.session_state["prepared"][2]) == 3
    assert list(tmp_path.glob("*.csv")) == [Path(app.session_state["prepared"][0])]


def test_a_change_the_model_makes_in_one_question_does_not_reach_the_next(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from agno.agent import Agent

    def uploaded_csv(*args, **kwargs):
        file = BytesIO(b"group,total\nA,1\nB,3\nC,5\nD,7\n")
        file.name = "example.csv"
        return file

    def run_sql(self, query):
        # Stands in for the model, which can write through the run_query tool.
        return SimpleNamespace(content=[self.tools[0].run_query(sql) for sql in query.split(";")][-1])

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setattr("streamlit.file_uploader", uploaded_csv)
    monkeypatch.setattr(Agent, "run", run_sql)
    app = AppTest.from_file(str(Path(__file__).with_name("ai_data_analyst.py")), default_timeout=30).run()
    app.text_input[0].input("offline").run()

    answers = []
    for query in ["SELECT COUNT(*) FROM uploaded_data",
                  "DELETE FROM uploaded_data WHERE total = 1; SELECT COUNT(*) FROM uploaded_data",
                  "SELECT COUNT(*) FROM uploaded_data"]:
        app.text_area[0].input(query)
        app.button[0].click().run()
        assert not app.exception and not app.error
        answers.append(app.markdown[-1].value.split()[-1])
    assert answers == ["4", "3", "4"]
    assert len(list(tmp_path.glob("*.csv"))) == 1
