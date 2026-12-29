"""Offline physical checks for completed flights."""
from types import SimpleNamespace
import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation
from rm27_non_rl.sensor_mission.assets import read, sha
from rm27_non_rl.sensor_mission.evaluate import require, groups, first_hold, final_hold
from rm27_non_rl.sensor_mission.native_record import solver_contacts
from rm27_sim.simulation import asm2
from ..roof import load_roof
from .evidence import records


def physical_run(scene, roof, folder, setup, physical, decisions, fresh, Q, start):
    """Reuse native contact reconstruction, handle the two registered timesteps explicitly."""
    side = folder/"native"
    seal = read(side/"seal.json")
    require(set(seal["hashes"]) == {"intervals.npz", "contacts.jsonl"} and
            all(sha(side/f) == digest for f, digest in seal["hashes"].items()), "broken interval seal")
    m, mapping, identity = load_roof(roof, scene)
    meta = read(asm2.ROOT/"data/shared_aircraft/v1.0.0/models/plant.json")
    cfg = read(asm2.ROOT/"configs/asm2_integrated.json")
    cfg["contact_outcome_profile"] = asm2.ContactOutcomePolicy.OUTCOME
    require(cfg == read(folder/"gates.json") and identity["compiled_sha256"] == setup["model_sha256"]
            and mapping == setup["target"], "gate or scene mismatch")
    route = read(folder/"route.json")
    plant = asm2.Plant(m, meta, {})
    scorer = asm2.ContactScorer(plant, mapping, meta, cfg)
    require(seal["rotors"] == plant.motors.tolist() and seal["body"] == plant.body
            and seal["mask"] == int(mj.mjtState.mjSTATE_INTEGRATION), "invalid recorder")
    with np.load(side/"intervals.npz", allow_pickle=False) as data:
        native, end, motors, warnings, counts = (data[k] for k in
            ("inputs", "kinematics", "motors", "warnings", "counts"))
    length = seal["count"]
    require(length > 0 and all(len(a) == length and np.isfinite(a).all() for a in
            (native, end, motors, warnings, counts)), "bad archive")
    t = np.r_[native[0, 0], end[:, 0]]-.5
    dt = np.diff(t)
    ticks = np.rint(t*1e4).astype(int)
    ci = ticks[:-1]//50
    fine = np.array([r["phase"] in ("TERMINAL", "RELEASE", "RECOVERY") or r["index"] < 600
                     for r in decisions])
    require(ticks[0] == 28000 and ticks[-1] == (len(decisions)-1)*50 and
            np.all(np.abs(1e-4*ticks-t) < 1e-8) and np.all(np.diff(ticks) == np.where(fine[ci], 1, 10))
            and np.allclose(native[:, 0], t[:-1]+.5, rtol=0, atol=1e-9), "native clock")
    issued = np.array([r["motors"] for r in decisions[:-1]])
    require(np.array_equal(issued[ci], motors[:, :4]), "native actuation")
    initial = physical[560]
    p = np.vstack([initial["p"], end[:, 1:4]])
    v = np.vstack([initial["v"], end[:, 8:11]])
    w = np.vstack([initial["w"], end[:, 11:14]])
    R = np.concatenate([[initial["R"]], Rotation.from_quat(end[:, 4:8], scalar_first=True).as_matrix()])
    for key, value in (("p", p), ("v", v), ("R", R), ("w", w)):
        require(np.allclose(value[ticks % 50 == 0], [r[key] for r in physical[560:]], rtol=0, atol=1e-9),
                "physics snapshot mismatch")
    speed, rate = np.linalg.norm(v, axis=1), np.linalg.norm(w, axis=1)
    tilt = np.degrees(np.arccos(np.clip(R[:, 2, 2], -1., 1.)))
    plane = (p-scorer.center)@scorer.normal-scorer.pad_height
    contacts = []
    forbidden = []
    impulse = np.zeros(3)
    active = np.zeros(length, bool)
    # Recompute each recorded contact from the pre-step integration state.
    for i, (index, raw) in zip(np.flatnonzero(counts), records(side/"contacts.jsonl"), strict=True):
        require(i == index and counts[i] == len(raw), "contact count")
        m.opt.timestep = .0001 if fine[ci[i]] else .001
        d = plant.data
        mj.mj_setState(m, d, native[i], seal["mask"])
        d.ctrl[plant.motors] = motors[i, :4]
        mj.mj_forward(m, d)
        require(np.allclose(raw, solver_contacts(m, d), rtol=1e-9, atol=1e-9), "solver contact mismatch")
        before = SimpleNamespace(timestamp=t[i], position=p[i], rotation=R[i], velocity=v[i], omega_body=w[i])
        d.time = t[i+1]
        pairs = scorer.active(d, before)
        if not pairs:
            continue
        active[i] = True
        if scorer.policy.forbidden(pairs):
            forbidden.append(i)
        for pair in pairs:
            if "WRONG_SURFACE" in pair["rejected"]:
                continue
            j = pair["solver_contact_index"]
            c = d.contact[j]
            sign = 1 if m.geom_bodyid[c.geom[1]] == plant.body else -1
            force = np.zeros(6)
            mj.mj_contactForce(m, d, j, force)
            impulse += sign*(c.frame.reshape(3, 3).T@force[:3])*dt[i]
        contacts.append(pairs)

    def both(mask):
        return mask[:-1] & mask[1:]

    adopted = route["terminal_adopted_s"]
    is_terminal = np.zeros(length, bool) if adopted is None else t[:-1] >= adopted-1e-8
    lower, upper = np.array(cfg["flight_box_relative_m"])+scorer.center
    in_box = np.all((p >= lower) & (p <= upper), axis=1)
    envelope = both((speed <= cfg["maximum_speed_m_s"]) & (rate <= cfg["maximum_rate_rad_s"])) & ~warnings
    envelope &= np.where(is_terminal, both(in_box & (tilt <= cfg["maximum_tilt_deg"])), both(tilt <= 25.))
    # The historical 2 m entry box cannot describe a field-length transit.
    short_box = (np.abs(p[:, 2]-start[2]) <= .5) & (np.linalg.norm(p[:, :2]-start[:2], axis=1) <= 2.)
    out = dict(profile=scorer.policy.profile, scope="PRIVATE_FIELD_DIAGNOSTIC", formal_authority=False,
               source="sealed_native", checked_intervals=length, start_s=t[0], end_s=t[-1],
               legacy_short_entry_box=bool(np.all(both(short_box)[~is_terminal])),
               envelope_no_short_box=bool(np.all(envelope)),
               first_envelope_failure_s=None if envelope.all() else t[1:][~envelope][0],
               speed_peak_m_s=max(speed), tilt_peak_deg=max(tilt), rate_peak_rad_s=max(rate),
               first_forbidden_s=t[forbidden[0]] if forbidden else None,
               Q_contact="NOT_REACHED", Q_clearance="FAIL" if forbidden else "PASS",
               Q_separation="NOT_REACHED", Q_stable="NOT_REACHED", Q_complete="FAIL",
               imu_event_s=route["imu_event_s"], continuation="NOT_REACHED", hold="NOT_REACHED",
               minimum_plane_proxy_m=min(plane))
    if not contacts:
        return out
    spans = list(groups(active))
    first, stop = spans[0]
    last = np.maximum.accumulate(np.where(active, t[1:], -np.inf))
    ok = bool(is_terminal[first] and t[first] <= route["terminal_end_s"]+1e-8 and envelope[first]
              and scorer.policy.qualified(contacts[0]))
    normal = (p-p[first])@scorer.normal
    eligible = ~active & (last > 0) & (t[1:]-last >= .03-1e-9) & (plane[1:] >= cfg["separation_m"])
    separated = float(t[1:][eligible][0]) if np.any(eligible) else None
    stable = (~active & (last > 0) & (t[:-1]-last >= .03-1e-9) & fresh[ci]
              & both((plane >= cfg["separation_m"]) & (tilt <= cfg["recovery_tilt_deg"])
                     & (rate <= cfg["recovery_rate_rad_s"]) & (speed <= cfg["recovery_speed_m_s"])
                     & (p[:, 2] >= p[first, 2]-cfg["recovery_altitude_loss_m"])))
    stable &= t[:-1] >= (np.inf if separated is None else separated-1e-9)
    held = first_hold(stable, t, cfg["recovery_hold_s"])
    recovered = bool(held and held[0]-t[first+1] <= cfg["recovery_deadline_s"]+1e-9)
    out.update(first_contact_s=t[first+1], first_records=contacts[0], first_continuous_ms=(t[stop]-t[first])*1e3,
               active_ms=sum(dt[active])*1e3, segments=len(spans), last_contact_s=t[spans[-1][1]],
               plate_impulse_Ns=impulse@scorer.normal, peak_retreat_m=max(normal[first:]),
               separation_s=separated, stable_s=held, height_change_min_m=min(p[first:, 2])-p[first, 2],
               recovery_distance_m=None if not held else normal[np.searchsorted(t, held[0])],
               Q_contact="PASS" if ok else "FAIL", Q_separation="PASS" if separated is not None else "FAIL",
               Q_stable="NOT_REACHED" if separated is None else ("PASS" if recovered else "FAIL"),
               Q_complete="PASS" if ok and recovered and not forbidden and envelope.all() else "FAIL")
    moves = [row for row in route["events"] if row["phase"] == "CONTINUATION"]
    if moves:
        move, = moves
        if read(folder/"registration.json").get("plate_local"):
            query, = (row for row in route["events"] if row["phase"] == "QUERY")
            # Evaluate a fixed goal relative to the physical plate, with the
            # fixture heading. Never recenter on a measured final position.
            goal = scorer.center+Q@(np.array(move["goal"])-query["target"]["position"])
            out["goal_frame"] = "plate"
        else:
            goal = start+Q@move["goal"]
            out["goal_frame"] = "launch"
        err = np.linalg.norm(p-goal, axis=1)
        begin, end_idx = np.searchsorted(t, [move["t"]-1e-8, move["end"]-1e-8])
        final = final_hold(stable & both(err <= .04) & (t[:-1] >= move["end"]-1e-9), t, 2.)
        out.update(continuation="PASS" if np.any(err[end_idx:] <= .04) else "FAIL", hold_s=final,
                   hold="PASS" if final else "FAIL", final_error_m=err[-1],
                   actual_move_m=None if end_idx >= len(t) else Q.T@(p[end_idx]-p[begin]))
    return out
