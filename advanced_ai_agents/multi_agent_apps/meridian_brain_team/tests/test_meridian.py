import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from meridian_brain_team.client import OfflineClient
from meridian_brain_team.seats import run_team, SEATS
from meridian_brain_team.brain import claims_from, contradictions

def test_team_runs_all_seats_in_order():
    out = run_team("demo", OfflineClient())
    assert [n for n, _ in out] == [n for n, _ in SEATS]

def test_each_seat_sees_prior_output():
    seen = []
    class Spy(OfflineClient):
        def complete(self, system, user, model=None):
            seen.append(user); return "ok"
    run_team("demo", Spy())
    assert "Planner" in seen[1] and "Builder" in seen[2]

def test_money_normalization_no_false_flag(tmp_path):
    (tmp_path / "a.md").write_text("swarmed coin peaked at $35K mcap")
    (tmp_path / "b.md").write_text("swarmed coin peaked at $35000 mcap")
    assert contradictions(tmp_path) == []

def test_contradiction_flagged(tmp_path):
    (tmp_path / "a.md").write_text("swarmed coin peaked at $35K mcap")
    (tmp_path / "b.md").write_text("swarmed coin peaked at $1.5K mcap")
    assert len(contradictions(tmp_path)) == 1
