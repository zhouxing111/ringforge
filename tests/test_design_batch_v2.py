import csv
import io
import json
import math
import shutil
from pathlib import Path

import pytest

from scripts.validate_design_batch_v2 import (
    BundleReader,
    ProtocolError,
    perimeter,
    validate_bundle,
    width_context,
)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/design_batch_v2"


@pytest.fixture
def bundle(tmp_path):
    target = tmp_path / "batch"
    shutil.copytree(EXAMPLE, target)
    return target


def change_json(folder, name, mutate):
    path = folder / name
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def change_row(folder, index, changes, filename="designs.csv"):
    path = folder / filename
    reader = csv.DictReader(io.StringIO(path.read_text()))
    fields = reader.fieldnames
    rows = list(reader)
    rows[index].update(changes)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(stream.getvalue(), encoding="utf-8")


def test_example_contract_covers_three_shapes_and_width_modes_without_writes(bundle):
    before = {p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()}
    report, designs = validate_bundle(bundle)
    assert report["design_count"] == 6
    assert report["corner_count"] == 7
    assert report["expanded_case_count"] == 42
    assert report["geometry_status"] == "not_evaluated"
    assert report["database_committed"] is False
    assert report["simulation_submitted"] is False
    assert not report["solver_ready"]
    assert all(d["optical"]["band"] == "C-band" for d in designs)
    assert all(d["optical"]["wavelength_center_nm"] == 1550 for d in designs)
    assert {d["geometry"]["centerline"]["type"] for d in designs} == {
        "circle",
        "ellipse",
        "racetrack",
    }
    assert {d["geometry"]["width_profile"]["mode"] for d in designs} == {
        "uniform",
        "control_points",
        "segments",
    }
    assert not (bundle / ".ringforge").exists()
    assert before == {
        p.relative_to(bundle): p.read_bytes() for p in bundle.rglob("*") if p.is_file()
    }


@pytest.mark.parametrize(
    "changes,message",
    [
        ({"design_id": "C001"}, "重复 design_id"),
        ({"width_profile_id": "MISSING_PROFILE"}, "找不到线宽配方"),
        ({"ring_width_nm": "450"}, "必须且只能"),
        ({"radius_um": "8 nm"}, "不含单位"),
        ({"radius_um": "NaN"}, "NaN / Inf"),
    ],
)
def test_design_row_errors_include_line_and_id(bundle, changes, message):
    change_row(bundle, 1, changes)
    with pytest.raises(ProtocolError, match=message) as exc:
        validate_bundle(bundle)
    assert "designs.csv:3" in str(exc.value)


def test_irrelevant_shape_columns_cannot_be_zero_filled(bundle):
    change_row(bundle, 2, {"radius_um": "0"})
    with pytest.raises(ProtocolError, match="无关形状"):
        validate_bundle(bundle)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p["points"].__setitem__(0, {"u": 0.01, "width_nm": 450}),
        lambda p: p["points"][1].__setitem__("u", 0),
        lambda p: p["points"][-1].__setitem__("u", 1),
        lambda p: p["points"][0].__setitem__("width_nm", -1),
    ],
)
def test_bad_periodic_control_points_rejected(bundle, mutate):
    change_json(bundle, "widths/asymmetric_points.json", lambda data: mutate(data["profile"]))
    with pytest.raises(ProtocolError):
        validate_bundle(bundle)


def test_profile_id_must_match_manifest(bundle):
    change_json(
        bundle, "widths/asymmetric_points.json", lambda data: data.update(profile_id="OTHER")
    )
    with pytest.raises(ProtocolError, match="profile_id"):
        validate_bundle(bundle)


def test_named_racetrack_segments_not_applied_to_circle(bundle):
    change_row(bundle, 1, {"width_profile_id": "WP_RACE"})
    with pytest.raises(ProtocolError, match="只能用于 racetrack"):
        validate_bundle(bundle)


def test_transition_lengths_use_physical_span_not_number_of_points(bundle):
    change_json(
        bundle,
        "widths/racetrack_segments.json",
        lambda data: data["profile"]["segments"][0].update(
            transition_in_um=20, transition_out_um=20
        ),
    )
    with pytest.raises(ProtocolError, match="超过区间弧长"):
        validate_bundle(bundle)


def test_curved_span_and_wrapping_top_straight_are_resolved_without_overlap():
    centerline = {"type": "racetrack", "bend_radius_um": 8, "straight_length_um": 6}
    profile = {
        "mode": "segments",
        "base_width_nm": 450,
        "segments": [
            {
                "name": "top",
                "span": {
                    "coordinate": "segment",
                    "segment": "top_straight",
                    "start_t": 0,
                    "stop_t": 1,
                },
                "width_nm": 500,
                "transition_in_um": 2,
                "transition_out_um": 2,
            },
            {
                "name": "left",
                "span": {
                    "coordinate": "segment",
                    "segment": "left_bend",
                    "start_t": 0,
                    "stop_t": 1,
                },
                "width_nm": 650,
                "transition_in_um": 2,
                "transition_out_um": 2,
            },
        ],
    }
    width_context(profile, centerline)
    profile["segments"][1]["span"] = {
        "coordinate": "normalized_arclength",
        "start_u": 0.98,
        "stop_u": 0.02,
        "wrap": True,
    }
    profile["segments"][1].update(transition_in_um=0.1, transition_out_um=0.1)
    with pytest.raises(ProtocolError, match="重叠"):
        width_context(profile, centerline)


def test_zero_length_straight_cannot_bind_width_segment():
    profile = {
        "mode": "segments",
        "base_width_nm": 450,
        "segments": [
            {
                "name": "top",
                "span": {
                    "coordinate": "segment",
                    "segment": "top_straight",
                    "start_t": 0,
                    "stop_t": 1,
                },
                "width_nm": 500,
                "transition_in_um": 1,
                "transition_out_um": 1,
            }
        ],
    }
    with pytest.raises(ProtocolError, match="零长度"):
        width_context(profile, {"type": "racetrack", "bend_radius_um": 8, "straight_length_um": 0})


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("cd_bias_nm", "200", "参考间隙非正"),
        ("etch_bias_nm", "200", "刻蚀深度不能超过"),
    ],
)
def test_bad_corner_is_identified_with_design_and_corner(bundle, field, value, message):
    change_row(bundle, 2, {field: value}, "variations.csv")
    with pytest.raises(ProtocolError, match=message) as exc:
        validate_bundle(bundle)
    assert "C001 / P02_CD_PLUS" in str(exc.value)


def test_exactly_one_nominal_corner_required(bundle):
    change_row(bundle, 1, {"cd_bias_nm": "0"}, "variations.csv")
    with pytest.raises(ProtocolError, match="有且仅有一个"):
        validate_bundle(bundle)


def test_draft_import_cannot_request_automatic_simulation(bundle):
    change_json(
        bundle, "manifest.json", lambda data: data["import_policy"].update(dispatch="automatic")
    )
    with pytest.raises(ProtocolError):
        validate_bundle(bundle)


@pytest.mark.parametrize(
    "relative",
    ["../outside.json", "/tmp/outside.json", "C:/outside.json", "profiles\\outside.json"],
)
def test_package_references_are_portable_relative_paths(bundle, relative):
    change_json(
        bundle, "manifest.json", lambda data: data["profiles"]["width"].update(WP_ASYM=relative)
    )
    with pytest.raises(ProtocolError):
        validate_bundle(bundle)


def test_duplicate_csv_column_cannot_silently_override_a_parameter(bundle):
    path = bundle / "designs.csv"
    lines = path.read_text().splitlines()
    lines[0] = lines[0].replace("centerline_type", "design_id")
    path.write_text("\n".join(lines))
    with pytest.raises(ProtocolError, match="重复列名"):
        validate_bundle(bundle)


def test_scalar_perimeter_checks_match_analytic_circular_limits():
    assert perimeter({"type": "circle", "radius_um": 8}) == pytest.approx(16 * math.pi)
    assert perimeter({"type": "ellipse", "a_um": 8, "b_um": 8}) == pytest.approx(16 * math.pi)
    assert perimeter(
        {"type": "racetrack", "bend_radius_um": 8, "straight_length_um": 6}
    ) == pytest.approx(16 * math.pi + 12)


def test_expanded_design_example_matches_contract(bundle):
    reader = BundleReader(bundle)
    design = reader.json("resolved_racetrack.json", "design")
    _, designs = validate_bundle(bundle)
    assert design == next(d for d in designs if d["design_id"] == "R002")


def test_sampling_settings_are_resolved_from_explicit_manifest_defaults(bundle):
    change_json(
        bundle,
        "manifest.json",
        lambda data: data["defaults"]["geometry_sampling"].update(max_chord_error_nm=0.25),
    )
    report, designs = validate_bundle(bundle)
    assert all(d["geometry"]["sampling"]["max_chord_error_nm"] == 0.25 for d in designs)
    assert "sidewall_angle_deg" in report["unconfirmed_process_fields"]["P_SOI220_DEMO"]


def test_csv_error_location_accounts_for_quoted_multiline_records(bundle):
    path = bundle / "designs.csv"
    reader = csv.DictReader(io.StringIO(path.read_text()))
    fields = [*reader.fieldnames, "notes"]
    rows = list(reader)
    rows[0]["notes"] = "first line\nsecond line"
    rows[1]["radius_um"] = "bad radius"
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(stream.getvalue(), encoding="utf-8")
    with pytest.raises(ProtocolError) as exc:
        validate_bundle(bundle)
    assert "designs.csv:4 / C002" in str(exc.value)
