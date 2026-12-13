"""Offline reports expose recorded results without changing or inventing evidence."""
import hashlib
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path

import pytest


SPEC = importlib.util.spec_from_file_location(
    "mission_report", Path(__file__).resolve().parents[2] / "onboard/python/mission_report.py")
report = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(report)


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.text, self.tags, self.svg_labels = [], [], []
        self.plot_segments, self.current_svg = {}, None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag == "svg":
            self.current_svg = dict(attrs)["aria-label"]
            self.svg_labels.append(self.current_svg)
        elif tag == "polyline" and self.current_svg:
            self.plot_segments.setdefault(self.current_svg, []).append(dict(attrs)["points"].split())

    def handle_endtag(self, tag):
        if tag == "svg":
            self.current_svg = None

    def handle_data(self, text):
        self.text.append(text)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value))


def write_rows(path, values):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(value) + "\n" for value in values))


def row(t, phase, z=-.04, **state):
    return {"elapsed_s": t, "evaluated_monotonic_s": 100+t, "phase": phase,
            "state": {"position": [t/10, 0, z], "navigation_valid": True,
                      "receipts": {"position": 100+t},
                      "mode": "OFFBOARD", "armed": True, "landed": False, **state},
            "actions": [{"kind": "position", "position_ned_m": [t/10, 0, -1]}]}


def test_complete_fixture_renders_estimates_and_physics_separately_without_mutation(tmp_path):
    mission = {"passed": True, "phase": "COMPLETE", "elapsed_s": 3,
               "config": {"mission": {"initial_reference_height_m": .04, "state_ttl_s": .5}},
               "final_state": {"landed": True, "armed": False}}
    write_json(tmp_path / "summary.json", {"passed": True, "mission": mission, "profile": "flow",
               "fusion": {"passed": True, "armed_windows": [{"start_s": 100, "end_s": 103,
                   "flow": True, "range_height": True, "gps": False, "external_vision": False, "passed": True}]}})
    write_rows(tmp_path / "mission/trace.jsonl", [row(0, "PRIME"), row(1, "TAKEOFF", -.5),
              row(2, "HOLD", -1), row(3, "COMPLETE", armed=False, landed=True)])
    write_rows(tmp_path / "truth.jsonl", [
        {"timestamp": 200+t, "truth": {"position_nwu": [t/10, -.2, .04+t/4]}} for t in range(4)])
    (tmp_path / "parameters.txt").write_text("x + SYS_HAS_MAG [857,1562] : 1\nx SENS_FLOW_MINHGT [830,1361] : 0.0100\n")
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob("*") if p.is_file()}
    output = report.render_report(tmp_path)
    page = Page(output.read_text())
    text = " ".join(page.text)
    assert "首飛任務紀錄：PASS" in text and "未重飛、未重新驗收" in text
    assert "SYS_HAS_MAG" in text and "0.0100" in text
    assert "任務 elapsed (s)" in text and "Simulator timestamp (s)" in text
    assert "PX4 估測航跡（本地 NED）" in page.svg_labels
    assert "獨立物理航跡（NWU）" in page.svg_labels
    assert len(page.svg_labels) == 4
    assert "發送的位置目標" in text
    assert "script" not in page.tags
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == digest for p, digest in before.items())


def test_failed_mission_uses_first_abnormal_transition_and_preserves_failure_after_landing(tmp_path):
    write_json(tmp_path / "summary.json", {"passed": False, "phase": "FAILED",
        "reason": "tracking_deviation", "final_state": {"landed": True, "armed": False},
        "config": {"mission": {"initial_reference_height_m": .04, "state_ttl_s": .5}}})
    write_rows(tmp_path / "trace.jsonl", [row(0, "PRIME"), row(2.4, "ABORT_LAND"),
               row(6, "FAILED", armed=False, landed=True)])
    text = " ".join(Page(report.render_report(tmp_path).read_text()).text)
    assert "首飛任務紀錄：FAIL" in text
    assert "首個異常階段：ABORT_LAND，任務時間 2.400 s" in text
    assert "摘要記錄原因：tracking_deviation" in text
    assert "未提供獨立物理真值" in text


def test_position_plot_leaves_rejected_or_stale_records_empty(tmp_path):
    write_json(tmp_path / "summary.json", {"passed": False, "phase": "FAILED",
        "reason": "stale_position", "config": {"mission": {"initial_reference_height_m": .04, "state_ttl_s": .5}}})
    write_rows(tmp_path / "trace.jsonl", [row(0, "PRIME"),
        row(1, "HOLD", receipts={"position": 100.}), row(2, "HOLD"),
        row(3, "HOLD", receipts={"position": float("nan")}),
        row(4, "HOLD", position=[float("nan"), 0., 0.]),
        row(5, "FAILED", position=[0., 0., 0.], receipts={}, armed=False, landed=True)])
    page = Page(report.render_report(tmp_path).read_text())
    # Two genuine positions survive as separate segments. The rejected state's
    # default zero and stale/nonfinite samples must never become plotted points.
    segments = page.plot_segments["PX4 估測航跡（本地 NED）"]
    assert [len(segment) for segment in segments] == [1, 1]
    text = " ".join(page.text)
    assert "FAILED OFFBOARD 否 是 否" in text
    assert "定位資料可用" in text and "缺失或過期樣本留空" in text


def test_fixture_failure_before_trace_is_readable_and_escaped(tmp_path):
    reason = '<script>alert("not executed")</script>'
    write_json(tmp_path / "summary.json", {"passed": False, "failure": reason, "scope": "<b>preflight</b>"})
    page = Page(report.render_report(tmp_path).read_text())
    text = " ".join(page.text)
    assert "首飛任務紀錄：FAIL" in text and reason in text
    assert "BLOCKED" in text and "不能推定發生時間" in text
    assert "script" not in page.tags and "b" not in page.tags
    assert not page.svg_labels


def test_missing_or_truncated_trace_cannot_look_like_complete_report(tmp_path):
    write_json(tmp_path / "summary.json", {"passed": True, "phase": "COMPLETE"})
    (tmp_path / "trace.jsonl").write_text('{"elapsed_s":')
    text = " ".join(Page(report.render_report(tmp_path).read_text()).text)
    assert "報告資料不完整（BLOCKED）" in text
    assert "無法讀取 trace.jsonl" in text
    assert "沒有足夠的任務紀錄判定第一個失敗" in text
    before = (tmp_path / "summary.json").read_bytes()
    with pytest.raises(ValueError, match=".html"):
        report.render_report(tmp_path, tmp_path / "summary.json")
    assert (tmp_path / "summary.json").read_bytes() == before


def test_visual_report_separates_pipeline_from_mission_and_deduplicates_input_frames(tmp_path):
    mission = {"passed": False, "phase": "FAILED", "reason": "visual_timeout", "config": {
        "visual": {"target_map": {"position_ned_m": [3., 0., -1.],
            "front_normal_ned": [-1., 0., 0.], "stand_off_m": 1.},
            "input": {"source_id": "camera-A", "epoch": 0, "clock_domain": "linux_monotonic", "clock_epoch": "boot-A"}}}}
    sensor = {"passed": True, "accepted": 9, "rejected": 2, "camera": {"captured_frames": 12,
              "synthetic_marker_light": {"geom_name": "visual_116", "original_emission": 0., "emission": 1.,
                  "provenance": "renderer-only synthetic lamp state; not calibrated physical illumination"}},
              "observer": {"completed": 11}, "rejection_reasons": {"missing_capture_attitude": 2}}
    write_json(tmp_path / "summary.json", {"passed": False, "mission": mission, "visual_sensor": sensor})
    write_json(tmp_path / "model.json", {"native_scene": {"field_path": "/assets/native.xml",
        "field_source_commit": "abc123", "route_bounds_nwu_m": [[8., -1., -.5], [13., 1., 2.]],
        "ground_z_m": .0015, "range_surface_z_m": -.001, "target_world": {"name": "visual_116"}},
        "visual_scene": {"marker_light": {"geom_name": "visual_116", "emission": 1.}}})
    samples = []
    for elapsed, sequence, captured, ready in ((1., 10, 100.95, True), (1.1, 10, 100.95, True),
                                               (2., 11, 101.2, False), (2.5, 11, 101.2, False), (3., 11, 101.2, False)):
        phase = "FAILED" if elapsed == 3 else "RETREAT" if elapsed == 2.5 else "APPROACH"
        sample = row(elapsed, phase)
        sample.update(evaluated_monotonic_s=100+elapsed,
            goal_ned_m=[2., 0., -1.] if phase == "APPROACH" else [0., 0., -1.],
            visual_observation={"epoch": 0, "sequence": sequence, "captured_monotonic_s": captured, "ready": ready},
            visual_input={"received": 11, "accepted": 11, "rejected": 0})
        samples.append(sample)
    write_rows(tmp_path / "mission/trace.jsonl", samples)
    text = " ".join(Page(report.render_report(tmp_path).read_text()).text)
    assert "視覺管線：PASS；任務：FAIL" in text
    assert "camera-A / 0" in text and "linux_monotonic / boot-A" in text
    assert "已記錄停留目標（local NED m） [2.0, 0.0, -1.0]" in text and "不由像素大小估距" in text
    assert "APPROACH 1 2 2 / 3 800" in text
    assert "決策前的輸入快照" in text and "無方位通知" in text
    assert "原生場地走廊（裁切範圍）" in text and "/assets/native.xml" in text
    assert "visual_116" in text and "renderer-only synthetic lamp state" in text
    assert "沒有實際照明校準" in text and "擷取記錄的合成照明" in text


@pytest.mark.parametrize("commands", [0, 149])
def test_reference_report_separates_landing_output_and_original_hold_accuracy(tmp_path, commands):
    mission = {"passed": True, "phase": "COMPLETE", "final_state": {"landed": True, "armed": False},
        "config": {"mission": {"initial_reference_height_m": .04, "state_ttl_s": .5},
            "reference": {"displacement_saved_m": [0., -.04, 0.], "motion_duration_s": 1.,
                "hold_duration_s": 2., "position_tolerance_m": .01, "expected_trace_sha256": "a" * 64}},
        "reference": {"body_rate_commands": commands, "candidate": {"adoption_s": 8.89},
            "handover_body_rate_commands": 17,
            "rate_handover": {"released": {"received_monotonic_s": 121.5}}}}
    physics = {"status": "BLOCKED", "reason": "incomplete_mission_coverage"}
    if commands:
        physics = {"status": "FAIL", "reference_terminal_hold": {"passed": False,
            "max_position_error_m": .014, "wall_duration_s": 2.01, "physical_duration_s": 2.002, "samples": 40}}
    write_json(tmp_path / "summary.json", {"passed": False, "mission": mission, "sampled_physics": physics})
    rejected = row(22.5, "REFERENCE", -1.)
    rejected["reference_observation"] = {"native_error": "clock_uncertainty_reaches_future",
        "native_age_bounds_s": [-.009, .030], "tracking": None}
    write_rows(tmp_path / "mission/trace.jsonl", [row(0., "PRIME"), rejected,
        row(45.5, "COMPLETE", armed=False, landed=True)])
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob("*") if p.is_file()}
    text = " ".join(Page(report.render_report(tmp_path).read_text()).text)
    assert "任務生命週期：PASS / COMPLETE" in text
    assert "[0.0, -0.04, 0.0] / 4.0" in text and "運動／保持（s） [1.0, 2.0]" in text
    assert "獨立三維容差（m） 0.01" in text
    assert "交接零角速度命令筆數 17" in text and "控制層釋放心跳（主機 monotonic s） 121.5" in text
    assert "clock_uncertainty_reaches_future" in text and "[-0.009, 0.03]" in text
    assert "未記錄；不能由主機決策時間補造" in text
    if commands:
        assert "CTBR 輸出：已記錄；獨立末端保持：FAIL" in text
        assert "最大三維誤差（m） 0.014" in text and "[2.01, 2.002]" in text
    else:
        assert "CTBR 輸出：NOT_RUN；獨立末端保持：BLOCKED" in text
        assert "CTBR 命令筆數 0" in text and "incomplete_mission_coverage" in text
    assert "落地與 disarmed 不代表參考追蹤通過" in text
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == digest for p, digest in before.items())
def test_sih_report_scopes_workflow_pass_and_preserves_unknown(tmp_path):
    (tmp_path / "summary.json").write_text(json.dumps({
        "verification": "PX4 SIH synthetic-map workflow", "passed": True, "phase": "LAND"}))
    (tmp_path / "trace.jsonl").write_text("{}\n")
    text = report.render_report(tmp_path).read_text()
    assert "SIH 配方流程：PASS" in text and "獨立物理驗收需另查" in text
    assert "首飛任務紀錄：PASS" not in text


def test_sih_hold_uses_joint_consecutive_samples_and_refuses_gaps():
    from rm27.experiments.sih_review import residence

    path = [(0, 0., 0., 0.)] + [(t, 0., 0., -.6) for t in range(100000, 3300000, 100000)]
    assert residence(path, 100000, 3200000, .6, 3)["sampled_home_requirement"] == "MET"
    path[16] = (1600000, .16, 0., -.6)
    result = residence(path, 100000, 3200000, .6, 3)
    assert result["height_only_s"] == 3 and result["joint_s"] == 1.4
    assert result["sampled_home_requirement"] == "FAIL"
    with pytest.raises(ValueError, match="incomplete"):
        residence(path[:16] + path[17:], 100000, 3200000, .6, 3)
    with pytest.raises(ValueError, match="unordered"):
        residence(path[:16] + path[15:], 100000, 3200000, .6, 3)
