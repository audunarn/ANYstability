"""The ``stability`` provider, called directly; no real geometry owner is imported."""
import json
from pathlib import Path

import pytest

from anystability import workflow as w
from anystability.conventions import Pose
from anystability.errors import ErrorCode, StabilityError
from anystability.mcp_provider import provider
from anystability.services import analyze, example_project
from test_workflow import AnalyticProvider, study

BOX = dict(length_m=20.0, breadth_m=10.0, height_m=4.0)
MASSES = [dict(item_id="all", mass_kg=410000.0, cg_body_m=[0.0, 0.0, 2.0], source="declared",
               covers=["everything"])]
PROJECT = dict(box=BOX, masses=MASSES, water_density_kg_m3=1025.0, gravity_m_s2=9.80665,
               allow_reference=True)


def session(root: Path | None = None):
    def resolve_read(path):
        resolved = (root / path).resolve()
        if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
            raise StabilityError(ErrorCode.IO_ERROR, "outside the root")
        return resolved

    return provider().open({"resolve_read": resolve_read})


def test_reference_box_matches_hand_calculation_and_the_owner():
    # Box 20 x 10 m, 410 t in 1025 kg/m^3: T = 410000/(1025*200) = 2 m, BM = B^2/(12 T).
    made = session().call("reference_equilibrium", PROJECT)
    assert made["draft_m"] == pytest.approx(2.0, abs=1e-6)
    owner = analyze(example_project(), allow_reference=True).to_dict()["output"]
    assert made["draft_m"] == owner["draft_m"] and made["settings_used"]["max_queries"] == 128
    hydro = session().call("reference_hydrostatics", {**PROJECT, "draft_m": 2.0})
    volume = hydro["properties"]["volume_m3"]
    assert volume["lower"] <= 400.0 <= volume["upper"]
    bm = hydro["properties"]["geometric_BM_m"]["about_u"]
    assert bm["lower"] == pytest.approx(10.0 ** 2 / (12 * 2.0)) == bm["upper"]


def test_project_file(tmp_path):
    from anystability.validation import canonical_bytes

    (tmp_path / "p.json").write_bytes(canonical_bytes(example_project().to_dict()))
    made = session(tmp_path).call("reference_equilibrium", {"project_path": "p.json", "allow_reference": True})
    assert made["input_hash"] == example_project().identity


def test_capabilities_reports_the_package_status():
    assert session().call("capabilities", {})["production_geometry"]["available"] is False


@pytest.fixture()
def saved_study(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "_OwnerProvider", AnalyticProvider)
    wheel = tmp_path / "owner.whl"
    wheel.write_bytes(b"not read by the analytic provider")
    data = study().to_dict()
    data["owner_wheel"] = str(wheel)
    w.save_stability_study(w.EngineeringStudy.from_dict(data), tmp_path / "s.json")
    return tmp_path


def test_gz_curve_matches_the_owner_and_pages(saved_study):
    one = session(saved_study)
    arguments = dict(study_path="s.json", profile="preview", mode="free_trim",
                     heels_rad=[-0.1, 0.0, 0.1], limit=2)
    made = one.call("gz_curve", arguments)
    owner = w.calculate_gz_curve(w.load_stability_study(saved_study / "s.json")[0],
                                 heels_rad=[-0.1, 0.0, 0.1], profile="preview").to_dict()
    assert made["status"] == owner["status"] and made["points"]["total"] == len(owner["points"])
    expected = sorted(owner["points"], key=lambda point: point["heel_rad"])
    assert made["points"]["items"][0]["gz_m"] == expected[0]["gz_m"]
    rest = one.call("result", {"offset": 2})
    assert rest["points"]["items"][0]["gz_m"] == expected[2]["gz_m"]
    assert rest["result_identity"] == made["result_identity"]


def test_equilibrium(saved_study):
    made = session(saved_study).call("equilibrium", {"study_path": "s.json"})
    assert made["status"] == "complete"
    assert made["equilibrium"]["hydrostatic_GM_m"] == pytest.approx(4 / 3)


class AbsentProvider(AnalyticProvider):
    def query(self, name, pose, offset, identity):
        raise StabilityError(ErrorCode.PROVIDER_UNAVAILABLE, "install the pinned ANYgeometry wheel")


def test_missing_owner_is_a_typed_refusal(saved_study, monkeypatch):
    monkeypatch.setattr(w, "_OwnerProvider", AbsentProvider)
    with pytest.raises(ValueError) as caught:
        session(saved_study).call("equilibrium", {"study_path": "s.json"})
    assert caught.value.code == "PROVIDER_UNAVAILABLE"


def test_wheel_outside_the_root_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(w, "_OwnerProvider", AnalyticProvider)
    root = tmp_path / "root"
    root.mkdir()
    data = study().to_dict()
    data["owner_wheel"] = str(tmp_path / "elsewhere.whl")
    w.save_stability_study(w.EngineeringStudy.from_dict(data), root / "s.json")
    with pytest.raises(StabilityError, match="outside"):
        session(root).call("equilibrium", {"study_path": "s.json"})


def test_unadmitted_owner_is_a_typed_refusal(tmp_path):
    wheel = tmp_path / "owner.whl"
    wheel.write_bytes(b"not the pinned wheel")
    data = study().to_dict()
    data["owner_wheel"] = str(wheel)
    w.save_stability_study(w.EngineeringStudy.from_dict(data), tmp_path / "s.json")
    with pytest.raises(StabilityError) as caught:
        session(tmp_path).call("equilibrium", {"study_path": "s.json"})
    assert caught.value.code == "INTEGRITY_ERROR"  # not the pinned owner delivery


@pytest.mark.parametrize("name, arguments, code", [
    ("reference_equilibrium", {**PROJECT, "surprise": 1}, "BAD_ARGUMENTS"),
    ("reference_equilibrium", {**PROJECT, "box": {**BOX, "length_m": True}}, "BAD_ARGUMENTS"),
    ("reference_equilibrium", {"allow_reference": True, "box": BOX}, "BAD_ARGUMENTS"),
    ("reference_equilibrium", {**PROJECT, "allow_reference": False}, "CAPABILITY_UNSUPPORTED"),
    ("h1_query", {"draft_m": 1.0, "heel_rad": 0.0, "trim_rad": 0.0, "allow_development": True}, "BAD_ARGUMENTS"),
    ("h1_query", {"b1": True, "draft_m": 1.0, "heel_rad": 0.0, "trim_rad": 0.0, "allow_development": False},
     "CAPABILITY_UNSUPPORTED"),
    ("result", {}, "NO_RESULT"),
])
def test_refusals(name, arguments, code):
    with pytest.raises((ValueError, StabilityError)) as caught:
        session().call(name, arguments)
    assert caught.value.code == code


def test_conforms_to_the_host():
    check = pytest.importorskip("anyxmcp.check")
    assert check.check_target("stability", "anystability.mcp_provider:provider") == []


@pytest.mark.parametrize("content", ["null", "[]", "3", '"b1"', "false"])
def test_a_snapshot_that_is_not_an_object_is_refused(tmp_path, monkeypatch, content):
    from anystability.providers import h1_worker

    jobs = []
    monkeypatch.setattr(h1_worker, "run_job", jobs.append)
    (tmp_path / "snap.json").write_text(content)
    with pytest.raises(ValueError) as caught:
        session(tmp_path).call("h1_query", {"snapshot_path": "snap.json", "draft_m": 1.0, "heel_rad": 0.0,
                                            "trim_rad": 0.0, "allow_development": True})
    assert caught.value.code == "BAD_ARGUMENTS" and not jobs


def save_study(root, name="s.json", result=None, **changes):
    wheel = root / "owner.whl"
    wheel.write_bytes(b"not the pinned wheel")
    data = study(openings=changes.pop("openings", [])).to_dict()
    data.update(owner_wheel=str(wheel), **changes)
    made = w.EngineeringStudy.from_dict(data)
    w.save_stability_study(made, root / name, result=result(made) if result else None)


def test_a_large_equilibrium_is_paged(saved_study):
    openings = [dict(name=f"opening-{index:04d}", point_body_m=[0.0, 0.0, -5.0], closing_status="open",
                     limits_intact=True) for index in range(600)]
    save_study(saved_study, "many.json", openings=openings)
    one = session(saved_study)
    made = one.call("gz_curve", dict(study_path="many.json", profile="preview", mode="free_trim",
                                     heels_rad=[-0.1, 0.1], limit=1))
    assert len(json.dumps(made)) < 10000
    assert made["equilibrium"]["openings"]["total"] == 600 == made["equilibrium"]["openings_immersed"]
    assert made["metrics"]["branches"]["positive"]["downflooding"]["openings"]["total"] == 600
    later = one.call("result", {"limit": 1, "offset": 599})["equilibrium"]["openings"]["items"]
    assert [item["name"] for item in later] == ["opening-0599"]


def test_gz_curve_never_trusts_the_saved_result(tmp_path, monkeypatch):
    heels = [-0.001, 0.001]
    with monkeypatch.context() as patch:
        patch.setattr(w, "_OwnerProvider", AnalyticProvider)
        save_study(tmp_path, result=lambda made: w.calculate_gz_curve(made, heels_rad=heels, profile="preview"))
    saved = w.load_stability_study(tmp_path / "s.json")[1]
    assert saved.to_dict()["status"] == "complete"
    # The real owner now: the file named as the wheel is not the pinned one.
    with pytest.raises(StabilityError) as caught:
        session(tmp_path).call("gz_curve", dict(study_path="s.json", profile="preview", mode="free_trim",
                                                heels_rad=heels))
    assert caught.value.code == "INTEGRITY_ERROR"


@pytest.mark.parametrize("extra", [{"mode": "free_trim", "fixed_trim_rad": 0.05},
                                   {"mode": "free_trim", "fixed_trim_rad": 0.0},
                                   {"mode": "fixed_trim"}])
def test_conflicting_or_missing_trim_is_refused(saved_study, extra):
    with pytest.raises(ValueError) as caught:
        session(saved_study).call("gz_curve", dict(study_path="s.json", profile="preview",
                                                   heels_rad=[-0.1, 0.1], **extra))
    assert caught.value.code == "BAD_ARGUMENTS"


def test_an_oversized_integer_is_a_bad_argument():
    with pytest.raises(ValueError) as caught:
        session().call("reference_hydrostatics", {**PROJECT, "draft_m": 10**400})
    assert caught.value.code == "BAD_ARGUMENTS"


# -- result: the latest run, and every earlier one by its identity -----------
def _failing_runs(root):
    """Runs that answer less than a good one: refused, unresolved, no points, equilibrium point only."""

    save_study(root, "no.json", allow_development=False)
    save_study(root, "off.json", pose_bounds=[[0.9, 1.0], [-0.5, 0.5], [-0.3, 0.3]],
               initial_pose={**study().to_dict()["initial_pose"], "origin_z_m": 0.95})
    curve = dict(study_path="s.json", profile="preview")
    return [("equilibrium", {"study_path": "no.json"}), ("equilibrium", {"study_path": "off.json"}),
            ("gz_curve", dict(curve, mode="fixed_trim", fixed_trim_rad=0.25, heels_rad=[-0.001, 0.001])),
            ("gz_curve", dict(curve, mode="free_trim", heels_rad=[-0.5, 0.5]))]


def test_no_later_run_can_lose_a_complete_result(saved_study):
    one = session(saved_study)
    good = one.call("gz_curve", dict(study_path="s.json", profile="preview", mode="free_trim", heels_rad=[-0.001, 0.001]))
    assert good["status"] == "complete"
    for name, arguments in _failing_runs(saved_study):
        made = one.call(name, arguments)
        assert made["status"] != "complete" and made["result_identity"] != good["result_identity"]
        assert one.call("result", {}) == made  # the latest run, and not a byte more
        assert one.call("result", {"result_identity": good["result_identity"]}) == good
    held = one.call("result", {"list_runs": True})["results_held"]
    assert [item["result_identity"] for item in held][0] == good["result_identity"] and len(held) == 5
    assert held[0] == {"result_identity": good["result_identity"], "operation": "gz_curve", "status": "complete",
                       "points": good["points"]["total"], "failures": 0}


def test_results_are_held_up_to_a_limit_and_a_dropped_one_is_named(saved_study):
    one = session(saved_study)
    ask = dict(study_path="s.json", profile="preview", mode="free_trim")
    runs = [one.call("gz_curve", dict(ask, heels_rad=[-0.001 * n, 0.001 * n]))["result_identity"] for n in range(1, 11)]
    assert len(set(runs)) == 10
    held = [item["result_identity"] for item in one.call("result", {"list_runs": True})["results_held"]]
    assert held == runs[-8:]
    with pytest.raises(ValueError) as caught:
        one.call("result", {"result_identity": runs[0]})
    assert caught.value.code == "NO_RESULT" and caught.value.details["results_held"][-1]["result_identity"] == runs[-1]


def test_repeating_a_run_keeps_both(saved_study):
    one = session(saved_study)
    runs = [one.call("equilibrium", {"study_path": "s.json"}) for _ in range(2)]
    made = one.call("result", {})
    assert made["result_identity"] == runs[1]["result_identity"]
    for run in runs:
        assert one.call("result", {"result_identity": run["result_identity"]})["equilibrium"] == run["equilibrium"]


def test_result_without_a_run_or_with_two_sources_is_refused(saved_study):
    assert session(saved_study).call("result", {"list_runs": True}) == {"results_held": []}
    for arguments, code in (({}, "NO_RESULT"), ({"result_identity": "sha256:0"}, "NO_RESULT"),
                            ({"list_runs": True, "study_path": "s.json"}, "BAD_ARGUMENTS"),
                            ({"list_runs": True, "result_identity": "sha256:0"}, "BAD_ARGUMENTS"),
                            ({"list_runs": True, "limit": 1}, "BAD_ARGUMENTS"),
                            ({"study_path": "s.json", "result_identity": "sha256:0"}, "BAD_ARGUMENTS")):
        with pytest.raises(ValueError) as caught:
            session(saved_study).call("result", arguments)
        assert caught.value.code == code
