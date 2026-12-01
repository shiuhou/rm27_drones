"""Read-only PX4 identity admission; expected values come from a reviewed profile."""

from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import struct

from telemetry import mav


SOURCE_FILES = ("first_flight.py", "first_flight_mavlink.py", "first_flight_identity.py", "telemetry.py")
REFERENCE_FILES = ("reference_mission.py", "reference_tracking.py", "timesync.py",
                   "runtime_adapters.py", "runtime_contracts.py")
RATE_RESPONSE_FILES = ("rate_response_mission.py",)
FIRMWARE_FIELDS = {"flight_sw_version", "flight_custom_version_hex", "vendor_id", "product_id"}
INTEGER_FORMATS = {mav.MAV_PARAM_TYPE_UINT8: "B", mav.MAV_PARAM_TYPE_INT8: "b",
                   mav.MAV_PARAM_TYPE_UINT16: "H", mav.MAV_PARAM_TYPE_INT16: "h",
                   mav.MAV_PARAM_TYPE_UINT32: "I", mav.MAV_PARAM_TYPE_INT32: "i"}
# The explicit roll-model profile needs 81 read-only pins, including disabled
# filters and allocator assumptions. This bounds identity reads, not flight.
MAX_ADMISSION_PARAMETERS = 96


def digest_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def runner_source_hashes(*, visual=False, reference=False, rate_response=False):
    if sum((visual, reference, rate_response)) > 1:
        raise ValueError("Only one mission route extension may be selected")
    names = ((*SOURCE_FILES, "visual_mission.py") if visual else
             (*SOURCE_FILES, *REFERENCE_FILES) if reference else
             (*SOURCE_FILES, *RATE_RESPONSE_FILES) if rate_response else SOURCE_FILES)
    return {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in names}


def sources_match(expected):
    try:
        visual = isinstance(expected, dict) and set(expected) == {*SOURCE_FILES, "visual_mission.py"}
        reference = isinstance(expected, dict) and set(expected) == {*SOURCE_FILES, *REFERENCE_FILES}
        rate_response = isinstance(expected, dict) and set(expected) == {*SOURCE_FILES, *RATE_RESPONSE_FILES}
        actual = (runner_source_hashes(rate_response=True) if rate_response else
                  runner_source_hashes(reference=True) if reference else
                  runner_source_hashes(visual=True) if visual else runner_source_hashes())
        return actual == expected
    except (OSError, ValueError):
        return False


def mission_hash(settings, *, visual=None, reference=None, rate_response=None):
    if sum(value is not None for value in (visual, reference, rate_response)) > 1:
        raise ValueError("Only one mission route extension may be selected")
    content = ({"mission": asdict(settings), "rate_response": rate_response} if rate_response is not None else
               {"mission": asdict(settings), "reference": reference} if reference is not None else
               asdict(settings) if visual is None else {"mission": asdict(settings), "visual": visual})
    return digest_json(content)


def validate_profile(profile, settings, *, visual=None, reference=None, rate_response=None):
    """Validate configuration before opening a transport. Never learn expected values live."""
    required = {"profile_id", "firmware", "parameters", "source_sha256", "mission_sha256", "timeout_s"}
    if not isinstance(profile, dict) or set(profile) != required:
        raise ValueError("Execution requires an explicit identity admission profile")
    if not isinstance(profile["profile_id"], str) or not profile["profile_id"].strip():
        raise ValueError("Identity profile_id must be named")
    firmware = profile["firmware"]
    if not isinstance(firmware, dict) or set(firmware) != FIRMWARE_FIELDS:
        raise ValueError("Firmware identity fields are incomplete")
    if any(type(firmware[key]) is not int or not 0 <= firmware[key] < 2 ** (32 if key == "flight_sw_version" else 16)
           for key in FIRMWARE_FIELDS - {"flight_custom_version_hex"}):
        raise ValueError("Firmware identity values are out of range")
    version = firmware["flight_custom_version_hex"]
    if (not isinstance(version, str) or len(version) != 16 or
            any(char not in "0123456789abcdef" for char in version)):
        raise ValueError("Firmware custom version must be exactly eight bytes, lowercase hex")
    if (not isinstance(profile["parameters"], dict)
            or not 1 <= len(profile["parameters"]) <= MAX_ADMISSION_PARAMETERS):
        raise ValueError(f"Admission requires 1..{MAX_ADMISSION_PARAMETERS} explicitly typed parameters")
    for name, expected in profile["parameters"].items():
        if not isinstance(name, str) or not name.isascii() or not 1 <= len(name) <= 16 or "\x00" in name:
            raise ValueError("Invalid MAVLink parameter name")
        if not isinstance(expected, dict) or set(expected) != {"type", "value"}:
            raise ValueError("Expected parameter needs type and value")
        kind, value = expected["type"], expected["value"]
        if type(kind) is not int or kind not in {*INTEGER_FORMATS, mav.MAV_PARAM_TYPE_REAL32}:
            raise ValueError("Unsupported MAVLink parameter type")
        if kind in INTEGER_FORMATS:
            if type(value) is not int:
                raise ValueError("Integer parameter expectation must be an integer")
            try:
                struct.pack("<" + INTEGER_FORMATS[kind], value)
            except struct.error as error:
                raise ValueError("Integer parameter is out of range") from error
        elif type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("REAL32 parameter must be finite")
        else:
            try:
                struct.pack("<f", value)
            except (OverflowError, struct.error) as error:
                raise ValueError("REAL32 parameter is out of range") from error
    if reference is not None:
        adapter = reference.get('rate_adapter')
        model = adapter.get('model_identity') if isinstance(adapter, dict) else None
        if (not isinstance(model, dict) or digest_json(model) != adapter.get('model_sha256')
                or not isinstance(model.get('parameters'), dict) or not model['parameters']):
            raise ValueError('Reference adapter requires its complete declared model identity')
        commit = model.get('firmware_commit')
        if (not isinstance(commit, str) or len(commit) != 40 or
                any(char not in '0123456789abcdef' for char in commit)):
            raise ValueError('Reference adapter requires its pinned firmware commit')
        # This checks PX4's advertised commit field only. The owned local
        # fixture separately checks the complete binary hash before launch.
        custom_version = (int(commit[:16], 16) & 0xFFFFFFFFFF000000).to_bytes(8, 'little').hex()
        if firmware['flight_custom_version_hex'] != custom_version:
            raise ValueError('Reference adapter firmware expectation differs from its model')
        for name, required in model['parameters'].items():
            admitted = profile['parameters'].get(name)
            if (not isinstance(required, dict) or set(required) != {'type', 'value'} or
                    admitted is None or admitted['type'] != required['type']):
                raise ValueError('Reference adapter parameter expectation missing or mismatched:' + name)
            try:
                matches = (struct.pack('<f', admitted['value']) == struct.pack('<f', required['value'])
                           if admitted['type'] == mav.MAV_PARAM_TYPE_REAL32 else
                           type(required['value']) is int and admitted['value'] == required['value'])
            except (TypeError, OverflowError, struct.error):
                matches = False
            if not matches:
                raise ValueError('Reference adapter parameter expectation missing or mismatched:' + name)
    if profile["source_sha256"] != runner_source_hashes(visual=visual is not None, reference=reference is not None,
                                                       rate_response=rate_response is not None):
        raise ValueError("Runner source identity mismatch")
    if profile["mission_sha256"] != mission_hash(settings, visual=visual, reference=reference, rate_response=rate_response):
        raise ValueError("Mission configuration identity mismatch")
    timeout = profile["timeout_s"]
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or not .1 <= timeout <= 30:
        raise ValueError("Identity timeout must be in [0.1,30] seconds")
    return profile


class IdentityAdmission:
    def __init__(self, profile):
        # Own a snapshot; callers cannot silently change the expected identity mid-run.
        self.profile = json.loads(json.dumps(profile, allow_nan=False))
        self.reset(0)

    def reset(self, epoch):
        self.epoch = epoch
        self.firmware = None
        self.parameters = {}
        self.last_request_s = None
        self.last_source_check_s = None
        self.source_matches = True

    def observe(self, message, received_s):
        if message.get_type() == "AUTOPILOT_VERSION":
            self.firmware = {"flight_sw_version": message.flight_sw_version,
                             "flight_custom_version_hex": bytes(message.flight_custom_version).hex(),
                             "vendor_id": message.vendor_id, "product_id": message.product_id,
                             "capabilities": message.capabilities, "received_s": received_s, "epoch": self.epoch}
        elif message.get_type() == "PARAM_VALUE":
            name = message.param_id
            if isinstance(name, bytes):
                name = name.decode("ascii", errors="replace")
            name = name.rstrip("\x00")
            if name in self.profile["parameters"]:
                packet = bytes(message.get_msgbuf())
                # Integer PARAM_VALUE uses float storage as bits. Decoding/repacking a
                # Python float can quiet NaNs and corrupt negative integer bit patterns.
                offset = 10 if packet and packet[0] == 253 else 6
                raw = packet[offset:offset + 4] if packet else struct.pack("<f", message.param_value)
                self.parameters[name] = {"type": message.param_type, "wire_hex": raw.hex(),
                                         "received_s": received_s, "epoch": self.epoch}

    def _value(self, parameter):
        kind = parameter["type"]
        raw = bytes.fromhex(parameter["wire_hex"])
        if kind == mav.MAV_PARAM_TYPE_REAL32:
            value = struct.unpack("<f", raw)[0]
        elif kind in INTEGER_FORMATS and self.firmware:
            capabilities = self.firmware["capabilities"]
            bytewise = bool(capabilities & mav.MAV_PROTOCOL_CAPABILITY_PARAM_ENCODE_BYTEWISE)
            c_cast = bool(capabilities & mav.MAV_PROTOCOL_CAPABILITY_PARAM_ENCODE_C_CAST)
            if bytewise == c_cast:
                raise ValueError("ambiguous_integer_encoding")
            if bytewise:
                fmt = "<" + INTEGER_FORMATS[kind]
                value = struct.unpack(fmt, raw[:struct.calcsize(fmt)])[0]
            else:
                value = struct.unpack("<f", raw)[0]
                if not math.isfinite(value) or not value.is_integer():
                    raise ValueError("invalid_integer_encoding")
                value = int(value)
                try:
                    struct.pack("<" + INTEGER_FORMATS[kind], value)
                except struct.error as error:
                    raise ValueError("integer_out_of_range") from error
        else:
            raise ValueError("unsupported_parameter_type_or_missing_firmware")
        if not math.isfinite(value):
            raise ValueError("nonfinite_parameter")
        return value

    def status(self, now_s, *, heartbeat_fresh):
        errors = []
        if self.last_source_check_s is None or now_s - self.last_source_check_s >= 1:
            self.source_matches = sources_match(self.profile["source_sha256"])
            self.last_source_check_s = now_s
        if not self.source_matches:
            errors.append("runner_source_changed")
        if not heartbeat_fresh:
            errors.append("heartbeat_not_fresh")
        if self.firmware is None:
            errors.append("firmware_not_received")
        elif any(self.firmware[name] != value for name, value in self.profile["firmware"].items()):
            errors.append("firmware_identity_mismatch")
        elif not 0 <= now_s - self.firmware["received_s"] <= self.profile["timeout_s"]:
            errors.append("firmware_evidence_stale")
        observed = {}
        for name, expected in self.profile["parameters"].items():
            parameter = self.parameters.get(name)
            if parameter is None:
                errors.append("parameter_missing:" + name)
                continue
            observed[name] = dict(parameter)
            if not 0 <= now_s - parameter["received_s"] <= self.profile["timeout_s"]:
                errors.append("parameter_evidence_stale:" + name)
            try:
                value = self._value(parameter)
                observed[name]["value"] = value
                expected_value = (struct.unpack("<f", struct.pack("<f", expected["value"]))[0]
                                  if expected["type"] == mav.MAV_PARAM_TYPE_REAL32 else expected["value"])
                if parameter["type"] != expected["type"] or value != expected_value:
                    errors.append("parameter_mismatch:" + name)
            except ValueError as error:
                errors.append(str(error) + ":" + name)
        return {"status": "PASS" if not errors else "BLOCKED", "errors": errors,
                "profile_id": self.profile["profile_id"], "profile_sha256": digest_json(self.profile),
                "epoch": self.epoch, "firmware": self.firmware, "parameters": observed}

    def requests(self, system, component, now_s):
        # Periodically re-read the allowlisted subset, including after initial admission.
        interval = min(2., self.profile["timeout_s"] / 2)
        if self.last_request_s is not None and now_s - self.last_request_s < interval:
            return []
        self.last_request_s = now_s
        return [mav.MAVLink_command_long_message(system, component, mav.MAV_CMD_REQUEST_MESSAGE, 0,
                                                 mav.MAVLINK_MSG_ID_AUTOPILOT_VERSION, 0, 0, 0, 0, 0, 0),
                *(mav.MAVLink_param_request_read_message(system, component, name.encode("ascii"), -1)
                  for name in self.profile["parameters"])]
