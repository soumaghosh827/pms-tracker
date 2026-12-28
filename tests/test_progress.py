from pathlib import Path

from pmsgains import app
from pmsgains.service import flow
from tests.test_flow import fake, setup


def test_a_run_reports_its_stages_in_order(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")
    stages = []
    flow.run(store, 1, 2026, 2, tmp_path / "s.pdf", tmp_path / "a.pdf", progress=stages.append)
    assert stages == ["Transaction PDF", "Appraisal PDF", "Calculation and checks", "Saving results"]


def test_the_app_keeps_the_stages_and_returns_the_checks(tmp_path, monkeypatch):
    store = setup(tmp_path)
    fake(monkeypatch, "passed")
    calculate = flow.run_quarter

    def with_checks(request):
        report = calculate(request)
        (Path(request.out) / "q2_review.html").write_text("")
        report.checks = (("securities held back", 0),)
        return report

    monkeypatch.setattr(flow, "run_quarter", with_checks)
    api = app.Api(store)
    api._picked = {"statement": str(tmp_path / "s.pdf"), "appraisal": str(tmp_path / "a.pdf")}
    reply = api.run(1, 2026, 2, "")
    assert reply["passed"] and reply["checks"] == [("securities held back", 0)]
    assert api.stages()[-1] == "Saving results"