"""Contract validity, bounded source admission and structured observation behavior."""
from dataclasses import replace
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "onboard/python"))
from runtime_contracts import (SourceIdentity, Timestamp, Status, VehicleState, VIOState,
    PerceptionMeasurement, TelemetryState, ClockMapping, SynchronizedTimestamp,
    timestamp_age, contract_to_dict, contract_from_dict)
from runtime_state import StateBuilder, ObservationBuilder, CombinedState, ChannelState
from monitor import HealthState, ModuleHealth, SystemHealth


def stamp(ns=1_000_000_000, domain="linux_monotonic", epoch="boot0", semantic="acquisition"):
    return Timestamp(ns, domain, epoch, semantic)


def source(sequence=0, epoch=0, kind="estimator", name="fixture"):
    return SourceIdentity(name, epoch, sequence, kind)


def vehicle(**changes):
    values = dict(source=source(), stamp=stamp(), position_m=(1., 2., 3.),
                  orientation_wxyz=(1., 0., 0., 0.), linear_velocity_m_s=(0., 0., 0.),
                  estimator_id="fixture-estimator", validity=Status.VALID)
    values.update(changes)
    return VehicleState(**values)


def perception(**changes):
    values = dict(source=source(kind="sensor"), stamp=stamp(), receipt_stamp=stamp(1_010_000_000, semantic="receipt"),
        processing_stamp=stamp(1_020_000_000, semantic="processing_complete"), image_width=1280,
        image_height=720, pixel=(640., 360.), tracking_status="TRACKING", validity=Status.VALID)
    values.update(changes)
    return PerceptionMeasurement(**values)


def vio(**changes):
    values = dict(source=source(), stamp=stamp(), position_m=(1., 2., 3.),
        orientation_wxyz=(1., 0., 0., 0.), linear_velocity_m_s=(0., 0., 0.),
        estimator_id="openvins", validity=Status.VALID, initialized=True, tracking_health="TRACKING")
    values.update(changes)
    return VIOState(**values)


@pytest.mark.parametrize("item", [vehicle(), perception(), vio(), TelemetryState(source(), stamp()),
                                   SourceIdentity("usb", 3, 8, "sensor"), stamp()])
def test_contract_serialization_roundtrip(item):
    encoded = json.loads(json.dumps(contract_to_dict(item), allow_nan=False))
    assert contract_from_dict(encoded) == item


@pytest.mark.parametrize("changes", [{"position_m": None}, {"orientation_wxyz": (0., 0., 0., 0.)},
    {"position_m": (float("nan"), 0., 0.)}, {"frame": ""}, {"schema_version": 2},
    {"linear_velocity_m_s": (False, 0., 0.)}])
def test_vehicle_contract_rejects_malformed_valid_data(changes):
    with pytest.raises(ValueError):
        vehicle(**changes)


def test_contract_owns_immutable_vector_snapshot():
    values = [1., 2., 3.]
    item = vehicle(position_m=values)
    values[0] = 88.
    assert item.position_m == (1., 2., 3.)


@pytest.mark.parametrize("changes", [{"pixel": None}, {"pixel": (-1., 0.)}, {"pixel": (1280., 0.)},
    {"pixel": (float("inf"), 0.)}, {"image_width": 0}, {"image_height": True},
    {"processing_stamp": stamp(1_000_000_000)}, {"covariance_px2": (-1., 0., 0., 1.)}])
def test_perception_validation(changes):
    with pytest.raises(ValueError):
        perception(**changes)


@pytest.mark.parametrize("changes", [{"initialized": False}, {"tracking_health": "LOST"},
                                      {"orientation_wxyz": None}, {"frame": ""}])
def test_vio_validation(changes):
    with pytest.raises(ValueError):
        vio(**changes)


def test_partial_estimator_preserves_null_and_not_initialized():
    item = VIOState(source(), stamp(), validity=Status.NOT_INITIALIZED, reason="waiting for initialization")
    builder = StateBuilder()
    assert builder.update("vio", item).accepted
    result = builder.snapshot(stamp())
    assert result.vio.validity is Status.NOT_INITIALIZED
    assert result.vio.value.position_m is None
    assert result.vehicle.validity is Status.SOURCE_UNAVAILABLE


@pytest.mark.parametrize("domain,epoch", [("px4_boot", "boot0"), ("linux_monotonic", "boot1")])
def test_unmapped_clock_or_epoch_rejected_without_receipt_substitution(domain, epoch):
    builder = StateBuilder()
    value = perception(stamp=stamp(domain=domain, epoch=epoch))
    builder.update("perception", value)
    combined = builder.snapshot(stamp(1_030_000_000))
    assert combined.perception.validity is Status.TIME_INCOMPATIBLE
    assert combined.perception.age_s is None
    assert combined.perception.value.receipt_stamp.timestamp_ns == 1_010_000_000


def clock_proof():
    return ClockMapping(source_clock_epoch="fixture:boot=0", host_clock_epoch="boot0",
        h0_ns=10_000_000_000, fc_ns=2_000_000_000, h2_ns=10_020_000_000,
        source_quantum_ns=1_000_000, max_rate_error_ppm=1000,
        expires_host_ns=11_020_000_000, revision=3, accepted_samples=3)


def test_mapped_state_preserves_native_time_and_roundtrips_with_proof():
    native = SynchronizedTimestamp(2_100_000_000, "px4_boot", "fixture:boot=0",
                                   "px4_odometry_timestamp_sample_us", clock_proof())
    builder = StateBuilder({name: .1 for name in ("vehicle", "vio", "perception", "telemetry")})
    assert builder.update("vehicle", vehicle(stamp=native)).accepted
    combined = builder.snapshot(stamp(10_190_000_000))
    assert combined.vehicle.validity is Status.VALID
    assert combined.vehicle.age_s == pytest.approx(.08)
    assert combined.vehicle.value.stamp is native
    assert (native.timestamp_ns, native.clock_domain, native.clock_epoch) == (
        2_100_000_000, "px4_boot", "fixture:boot=0")
    nominal, lower, upper, error = timestamp_age(native, stamp(10_190_000_000))
    assert (nominal, lower, upper) == pytest.approx((.08, .067898, .092102))
    assert error is None
    observation = ObservationBuilder().build(combined)
    wire = json.loads(json.dumps(contract_to_dict(observation), allow_nan=False))
    assert contract_from_dict(wire) == observation


@pytest.mark.parametrize("now,status,reason", [
    (10_120_000_000, Status.TIME_INCOMPATIBLE, "clock_uncertainty_reaches_future"),
    (10_200_000_000, Status.STALE, "freshness_limit_exceeded"),
])
def test_mapping_uncertainty_can_reject_an_otherwise_fresh_nominal_age(now, status, reason):
    native = SynchronizedTimestamp(2_100_000_000, "px4_boot", "fixture:boot=0", "sample", clock_proof())
    builder = StateBuilder({name: .1 for name in ("vehicle", "vio", "perception", "telemetry")})
    builder.update("vehicle", vehicle(stamp=native))
    channel = builder.snapshot(stamp(now)).vehicle
    assert 0 < channel.age_s < .1
    assert channel.validity is status and channel.reason == reason


def test_clock_bound_includes_quantization_of_sample_and_timesync_response():
    proof = replace(clock_proof(), h2_ns=10_000_000_000, max_rate_error_ppm=500_000)
    native = SynchronizedTimestamp(proof.fc_ns, "px4_boot", proof.source_clock_epoch, "sample", proof)
    now = stamp(10_002_500_000)
    # Two equal reported readings can be 2 ms apart within their declared
    # +/-1 ms bounds. At 50% offset growth, the sample may be 3 ms after h0.
    nominal, lower, upper, error = timestamp_age(native, now)
    assert (nominal, lower, upper) == pytest.approx((.0025, -.0005, .0055))
    assert error == "clock_uncertainty_reaches_future"
    builder = StateBuilder()
    builder.update("vehicle", vehicle(stamp=native))
    assert builder.snapshot(now).vehicle.validity is Status.TIME_INCOMPATIBLE


@pytest.mark.parametrize("now", [stamp(10_019_000_000), stamp(11_020_000_000),
                                  stamp(10_190_000_000, epoch="boot1")])
def test_mapping_requires_current_proof_in_the_same_host_epoch(now):
    native = SynchronizedTimestamp(2_100_000_000, "px4_boot", "fixture:boot=0", "sample", clock_proof())
    builder = StateBuilder()
    builder.update("vehicle", vehicle(stamp=native))
    channel = builder.snapshot(now).vehicle
    assert channel.validity is Status.TIME_INCOMPATIBLE
    assert channel.age_s is None


def test_source_reset_cannot_reuse_a_previous_clock_mapping():
    proof = clock_proof()
    native = SynchronizedTimestamp(2_100_000_000, "px4_boot", "fixture:boot=0", "sample", proof)
    with pytest.raises(ValueError, match="source epoch"):
        replace(native, clock_epoch="fixture:boot=1")
    with pytest.raises(ValueError, match="three replies"):
        replace(proof, accepted_samples=2)
    builder = StateBuilder()
    builder.update("vehicle", vehicle(stamp=native))
    reset = replace(native, timestamp_ns=100_000_000, clock_epoch="fixture:boot=1", mapping=None)
    assert builder.update("vehicle", vehicle(source=source(epoch=1), stamp=reset)).accepted
    channel = builder.snapshot(stamp(10_190_000_000)).vehicle
    assert channel.value.stamp is reset
    assert channel.validity is Status.TIME_INCOMPATIBLE and channel.age_s is None


def test_plain_timestamp_keeps_its_original_v1_wire_shape():
    original = {"contract_type": "Timestamp", "timestamp_ns": 1_000_000_000,
                "clock_domain": "linux_monotonic", "clock_epoch": "boot0", "semantic": "acquisition"}
    assert contract_to_dict(stamp()) == original
    assert contract_to_dict(contract_from_dict(original)) == original
    with pytest.raises(ValueError, match="schema fields differ"):
        contract_from_dict({**original, "mapping": None})


def test_latest_buffer_order_source_epoch_and_bound():
    builder = StateBuilder()
    assert builder.update("vehicle", vehicle()).accepted
    assert builder.update("vehicle", vehicle()).reason == "out_of_order_sequence"
    assert builder.update("vehicle", vehicle(source=source(1), stamp=stamp(999_999_999))).reason == "out_of_order_timestamp"
    assert builder.update("vehicle", vehicle(source=source(0, 1), stamp=stamp(1, epoch="boot1"))).accepted
    assert builder.update("vehicle", vehicle(source=source(8, 0))).reason == "old_source_epoch"
    assert builder.update("vehicle", vehicle(source=source(2, 1, name="other"))).reason == "source_changed_requires_reset"
    builder.reset("vehicle")
    assert builder.update("vehicle", vehicle(source=source(2, 1, name="other"))).accepted
    builder.update("vio", vio())
    builder.update("perception", perception())
    builder.update("telemetry", TelemetryState(source(), stamp()))
    assert builder.depth == 4


def test_clock_swap_without_source_epoch_is_rejected():
    builder = StateBuilder()
    builder.update("vehicle", vehicle())
    result = builder.update("vehicle", vehicle(source=source(1), stamp=stamp(domain="simulation")))
    assert not result.accepted and result.reason == "clock_changed_without_source_epoch"


def test_freshness_missing_target_and_estimator_remain_independent():
    builder = StateBuilder({name: .1 for name in ("vehicle", "vio", "perception", "telemetry")})
    builder.update("vehicle", vehicle())
    builder.update("perception", perception(pixel=None, validity=Status.INVALID, reason="target absent"))
    combined = builder.snapshot(stamp(1_050_000_000))
    assert combined.vehicle.validity is Status.VALID
    assert combined.perception.validity is Status.INVALID
    assert combined.perception.value.pixel is None
    stale = builder.snapshot(stamp(1_100_000_001))
    assert stale.vehicle.validity is Status.STALE
    assert stale.perception.validity is Status.INVALID
    assert builder.snapshot(stamp(999_999_999)).vehicle.validity is Status.TIME_INCOMPATIBLE


def test_coordinate_frames_are_not_implicitly_converted():
    builder = StateBuilder()
    builder.update("vio", vio(frame="local_enu"))
    result = builder.snapshot(stamp())
    assert result.vio.validity is Status.INVALID
    assert result.vio.reason == "coordinate_frame_incompatible"


def test_observation_with_existing_health_roundtrip_and_masks():
    builder = StateBuilder()
    builder.update("vehicle", vehicle())
    builder.update("perception", perception(pixel=None, validity=Status.INVALID, reason="lost"))
    health = SystemHealth(1, 1_000_000_000, "linux_monotonic", "boot0", {
        "vision": ModuleHealth(HealthState.LIVE, True, 1_000_000_000, "boot0", "receipt", 0., 1., None)})
    result = ObservationBuilder().build(builder.snapshot(stamp()), health, context={"experiment": "fixture"})
    assert result.validity_mask == {"vehicle": True, "visual": False, "estimator": False, "telemetry": False}
    assert result.normalization["position"]["unit"] == "m"
    assert contract_from_dict(json.loads(json.dumps(contract_to_dict(result)))) == result
    with pytest.raises(ValueError):
        replace(result, validity_mask={**result.validity_mask, "visual": True})
    with pytest.raises(ValueError):
        replace(result, schema_version=3)


def test_ground_truth_cannot_enter_state_or_observation():
    builder = StateBuilder()
    truth = vehicle(source=source(kind="ground_truth"))
    assert builder.update("vehicle", truth).reason == "evaluation_ground_truth"
    assert builder.depth == 0
    channel = ChannelState(truth, Status.VALID, 0., None)
    missing = ChannelState(None, Status.SOURCE_UNAVAILABLE, None, "missing")
    with pytest.raises(ValueError, match="ground truth"):
        CombinedState(stamp(), channel, missing, missing, missing)


def test_wire_schema_rejects_unknown_fields_and_invalid_versions():
    encoded = contract_to_dict(vehicle())
    with pytest.raises(ValueError):
        contract_from_dict({**encoded, "unexpected": True})
    with pytest.raises(ValueError):
        contract_from_dict({**encoded, "schema_version": 2})
    with pytest.raises(ValueError):
        contract_from_dict({**encoded, "contract_type": "OldPPOVector"})


def test_unreviewed_openvins_frame_retains_raw_coordinates_and_missing_orientation():
    item = VIOState(source(), stamp(domain="euroc_dataset"), frame="openvins_G",
                    position_m=(1., 2., 3.), linear_velocity_m_s=(0., 0., 0.),
                    orientation_wxyz=None, initialized=True, tracking_health="TRACKING",
                    validity=Status.INVALID, reason="reviewed JPL quaternion/frame mapping unavailable")
    assert item.frame == "openvins_G" and item.orientation_wxyz is None
    builder = StateBuilder()
    builder.update("vio", item)
    assert builder.snapshot(stamp()).vio.validity is Status.TIME_INCOMPATIBLE
    same_clock = builder.snapshot(stamp(domain="euroc_dataset"))
    assert same_clock.vio.reason == "coordinate_frame_incompatible"


def test_combined_state_cannot_promote_or_retimestamp_sources():
    invalid = vehicle(position_m=None, validity=Status.INVALID)
    with pytest.raises(ValueError, match="promote"):
        ChannelState(invalid, Status.VALID, 0., None)
    missing = ChannelState(None, Status.SOURCE_UNAVAILABLE, None, "missing")
    valid = ChannelState(vehicle(), Status.VALID, 0., None)
    with pytest.raises(ValueError, match="age disagrees"):
        CombinedState(stamp(1_100_000_000), valid, missing, missing, missing)
    incompatible = ChannelState(vehicle(stamp=stamp(domain="px4_boot")), Status.VALID, 0., None)
    with pytest.raises(ValueError):
        CombinedState(stamp(), incompatible, missing, missing, missing)


def test_source_time_semantic_cannot_silently_change_to_receipt():
    builder = StateBuilder()
    builder.update("vehicle", vehicle())
    result = builder.update("vehicle", vehicle(source=source(1), stamp=stamp(1_010_000_000, semantic="receipt")))
    assert not result.accepted and result.reason == "timestamp_semantic_changed_without_source_epoch"


@pytest.mark.parametrize("context", [[], False, "", {"truth": "evaluation"},
    {"mode": 1}, {"source": True}, {"mode": {}}, {"mode": []},
    {"mode": ""}, {"mode": "x" * 129}, {1: "label"}])
def test_observation_rejects_unbounded_or_state_context(context):
    with pytest.raises(ValueError):
        ObservationBuilder().build(StateBuilder().snapshot(stamp()), context=context)


def test_observation_context_snapshot_and_decoder_validation():
    context = {"mode": "replay", "experiment": "fixture"}
    observation = ObservationBuilder().build(StateBuilder().snapshot(stamp()), context=context)
    context["mode"] = "mutated"
    assert observation.context["mode"] == "replay"
    with pytest.raises(TypeError):
        observation.context["truth"] = "injected"
    encoded = contract_to_dict(observation)
    assert contract_from_dict(encoded) == observation
    encoded["context"] = {"vehicle_position": [1., 2., 3.]}
    with pytest.raises(ValueError):
        contract_from_dict(encoded)


def test_angular_velocity_requires_explicit_basis_and_roundtrips():
    with pytest.raises(ValueError, match="coordinate frame"):
        vehicle(angular_velocity_rad_s=(.1, .2, .3))
    result = vehicle(angular_velocity_rad_s=(.1, .2, .3), angular_velocity_frame="body_frd")
    assert result.frame == "local_ned"
    assert result.angular_velocity_frame == "body_frd"
    assert contract_from_dict(contract_to_dict(result)) == result
    with pytest.raises(ValueError):
        replace(result, angular_velocity_frame="")


def test_navigation_and_arbitration_common_codec_registration():
    from runtime_interfaces import NavigationCommand, PassiveArbiter
    command = NavigationCommand(source(name="navigation", kind="interface"), stamp(),
        expires_at_ns=2_000_000_000, frame="local_ned", position_m=(0., 0., -1.),
        yaw_rad=0., validity=Status.VALID)
    decision = PassiveArbiter({"navigation": 1}).select([command], stamp())
    for value in (command, decision):
        wire = json.loads(json.dumps(contract_to_dict(value), allow_nan=False))
        assert contract_from_dict(wire) == value
