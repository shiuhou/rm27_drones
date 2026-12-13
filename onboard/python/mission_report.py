"""Render existing first-flight evidence as one offline HTML report; never connect."""
import argparse
import hashlib
from html import escape
import json
import math
from pathlib import Path
import re


MAX_BYTES = 32 * 1024 * 1024
MAX_ROWS = 10000
COLORS = ("#1864ab", "#d9480f", "#087f5b")


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _read(path, issues, *, rows=False):
    if not path.is_file():
        issues.append(f"缺少 {path.name}")
        return [] if rows else {}
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("超過 32 MiB 讀取上限")
        text = path.read_text()
        if rows:
            lines = text.splitlines()
            if len(lines) > MAX_ROWS:
                raise ValueError("超過 10000 筆讀取上限")
            value = [json.loads(line) for line in lines]
            if not all(isinstance(row, dict) for row in value):
                raise ValueError("紀錄必須是 JSON object")
        else:
            value = json.loads(text)
            if not isinstance(value, dict):
                raise ValueError("摘要必須是 JSON object")
        return value
    except (OSError, UnicodeError, ValueError) as error:
        issues.append(f"無法讀取 {path.name}: {error}")
        return [] if rows else {}


def _show(value):
    if value is None:
        return "未記錄"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and math.isfinite(value):
        return f"{value:.6g}"
    if isinstance(value, (dict, list)):
        return escape(json.dumps(value, ensure_ascii=False))
    return escape(str(value))


def _status(value):
    if value.get("passed") is True:
        return "PASS"
    if value.get("status") in ("PASS", "FAIL", "BLOCKED", "NOT_RUN"):
        return value["status"]
    return "FAIL" if value.get("passed") is False else "NOT_RECORDED"


def _table(headers, rows):
    head = "".join(f"<th>{_show(cell)}</th>" for cell in headers)
    body = "".join("<tr>" + "".join(f"<td>{_show(cell)}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<div class='table'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def _vector(value):
    return isinstance(value, (list, tuple)) and len(value) == 3 and all(_finite(v) for v in value)


def _position_available(row, ttl):
    state = row.get("state", {})
    receipt = state.get("receipts", {}).get("position")
    decision = row.get("evaluated_monotonic_s")
    return (_vector(state.get("position")) and state.get("navigation_valid") is True
            and _finite(receipt) and _finite(decision) and _finite(ttl) and ttl > 0
            and 0 <= decision-receipt <= ttl)


def _plot(title, series, xlabel, ylabel, *, equal=False):
    """Plot every finite recorded point; None creates a visible gap."""
    valid = [point for _, points in series for point in points if point is not None]
    if not valid:
        return f"<section><h3>{escape(title)}</h3><p>沒有可繪製的有效樣本。</p></section>"
    xs, ys = zip(*valid)
    xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
    dx, dy = max(xmax-xmin, .1), max(ymax-ymin, .1)
    if equal:
        dx = max(dx, dy * 620 / 170)
        dy = dx * 170 / 620
    cx, cy = (xmin+xmax)/2, (ymin+ymax)/2
    xmin, xmax, ymin, ymax = cx-dx*.55, cx+dx*.55, cy-dy*.55, cy+dy*.55

    def coordinate(point):
        x, y = point
        return f"{65+(x-xmin)/(xmax-xmin)*620:.2f},{220-(y-ymin)/(ymax-ymin)*170:.2f}"

    content = ["<path d='M65 50V220H685' fill='none' stroke='#adb5bd'/>"]
    for index in range(5):
        x, y = 65+155*index, 220-42.5*index
        content.append(f"<text x='{x}' y='238' text-anchor='middle'>{xmin+(xmax-xmin)*index/4:.2f}</text>")
        content.append(f"<text x='58' y='{y+4}' text-anchor='end'>{ymin+(ymax-ymin)*index/4:.2f}</text>")
    for index, (label, points) in enumerate(series):
        color = COLORS[index % len(COLORS)]
        content.append(f"<text x='{65+index*225}' y='25' fill='{color}'>{escape(label)}</text>")
        segment = []
        for point in (*points, None):
            if point is not None:
                segment.append(coordinate(point))
            elif segment:
                content.append(f"<polyline points='{' '.join(segment)}' fill='none' stroke='{color}' stroke-width='1.6'/>")
                segment = []
        ends = [point for point in points if point is not None]
        if ends:
            for point, name in ((ends[0], "開始"), (ends[-1], "結束")):
                x, y = coordinate(point).split(",")
                content.append(f"<circle cx='{x}' cy='{y}' r='3' fill='{color}'><title>{escape(label)} {name}</title></circle>")
    content.append(f"<text x='375' y='263' text-anchor='middle'>{escape(xlabel)}</text>")
    content.append(f"<text transform='translate(14 138) rotate(-90)' text-anchor='middle'>{escape(ylabel)}</text>")
    return (f"<section><h3>{escape(title)}</h3><svg xmlns='http://www.w3.org/2000/svg' "
            f"viewBox='0 0 720 275' role='img' aria-label='{escape(title, quote=True)}'>"
            + "".join(content) + "</svg></section>")


def _first_failure(summary, mission, trace):
    abnormal = next((r for r in trace if r.get("phase") in ("ABORT_LAND", "FAILED", "TAKEOVER")), None)
    reason = mission.get("reason") or summary.get("failure") or summary.get("evidence_error")
    if abnormal:
        stamp = abnormal.get("elapsed_s")
        when = f"{stamp:.3f} s" if _finite(stamp) else "時間未記錄"
        return f"首個異常階段：{abnormal['phase']}，任務時間 {when}。摘要記錄原因：{reason or '未記錄'}。"
    if reason:
        return f"摘要記錄原因：{reason}；trace 沒有可定位的異常階段，不能推定發生時間。"
    for key in ("visual_sensor", "sampled_physics", "fusion"):
        evidence = summary.get(key, {})
        if evidence and _status(evidence) != "PASS":
            return f"{key}：{evidence.get('failure') or evidence.get('reason') or _status(evidence)}；不是已確認的飛行根因。"
    if mission.get("passed") is True and trace:
        return "紀錄未報告異常退出。這是已保存結果的展示，沒有重新執行任務。"
    return "沒有足夠的任務紀錄判定第一個失敗。"


def _visual_section(mission, sensor, trace):
    visual = mission.get("config", {}).get("visual", {})
    if not visual and not sensor:
        return ""
    incoming, target = visual.get("input", {}), visual.get("target_map", {})
    camera, observer = sensor.get("camera", {}), sensor.get("observer", {})
    position, normal, distance = (target.get(key) for key in
                                  ("position_ned_m", "front_normal_ned", "stand_off_m"))
    goal = next((r["goal_ned_m"] for r in trace if r.get("phase") in ("APPROACH", "OBSERVE")
                 and _vector(r.get("goal_ned_m"))), None)
    received = next((r["visual_input"] for r in reversed(trace) if r.get("visual_input")), {})
    parts = ["<h2>視覺輸入與任務</h2>",
        f"<p>已保存的視覺管線：{_status(sensor)}；任務：{_status(mission)}。管線通過只表示取像、偵測與傳送的執行結果。</p>",
        _table(("項目", "已記錄內容"), [
            ("來源 ID／epoch", f"{incoming.get('source_id') or sensor.get('source_id', '未記錄')} / {incoming.get('epoch', '未記錄')}"),
            ("時鐘／host boot ID", f"{incoming.get('clock_domain', '未記錄')} / {incoming.get('clock_epoch') or sensor.get('clock_epoch', '未記錄')}"),
            ("相機擷取幀／detector 完成幀", f"{camera.get('captured_frames', '未記錄')} / {observer.get('completed', '未記錄')}"),
            ("來源有效方位／無方位幀", f"{sensor.get('accepted', '未記錄')} / {sensor.get('rejected', '未記錄')}"),
            ("來源拒收原因", sensor.get("rejection_reasons")),
            ("任務端收到／接受／拒收封包", " / ".join(str(received.get(k, "未記錄")) for k in ("received", "accepted", "rejected"))),
            ("傳送丟棄／被替換輸入幀", f"{sensor.get('send_drops', '未記錄')} / {observer.get('replaced_frames', '未記錄')}"),
            ("登記標記（local NED m）", position),
            ("登記平面法向（local NED）", normal),
            ("已記錄停留目標（local NED m）", goal),
            ("規劃有向平面間距（地圖 m）", distance),
        ]),
        "<p>停留目標由登記標記平面與 stand_off_m 決定，並保持起飛後的懸停高度；上表位置沿用 APPROACH／OBSERVE 的記錄。影像只提供水平方位，不由像素大小估距，也不代表完整板面姿態。</p>"]
    groups = []
    for row in trace:
        if "visual_observation" not in row:
            continue
        if not groups or groups[-1][0] != row.get("phase"):
            groups.append((row.get("phase"), []))
        groups[-1][1].append(row)
    rows = []
    for phase, samples in groups:
        observations = [r["visual_observation"] for r in samples]
        identities = {(v.get("epoch"), v.get("sequence")) for v in observations
                      if type(v.get("epoch")) is int and type(v.get("sequence")) is int}
        ages = [(r["evaluated_monotonic_s"]-r["visual_observation"]["captured_monotonic_s"])*1000
                for r in samples if incoming.get("clock_domain") == "linux_monotonic"
                and _finite(r.get("evaluated_monotonic_s"))
                and _finite(r["visual_observation"].get("captured_monotonic_s"))]
        rows.append((phase, samples[0].get("elapsed_s"), len(identities),
                     f"{sum(v.get('ready') is True for v in observations)} / {len(samples)}",
                     max(ages) if ages else None))
    if rows:
        parts.append(_table(("階段", "開始秒數", "輸入幀數（去重）", "就緒決策／採樣", "最大影像年齡 ms"), rows))
        parts.append("<p class='muted'>視覺欄位是決策前的輸入快照，階段名稱是該次決策後的結果。幀數按各階段的 epoch／sequence 去重；年齡使用保存的同機 monotonic 擷取與決策時間。接受封包可包含無方位通知，不能當作看見標記的幀數。</p>")
    return "".join(parts)


def _reference_section(summary, mission, trace):
    reference = mission.get("config", {}).get("reference")
    if reference is None:
        return ""
    evidence = mission.get("reference", {})
    candidate = evidence.get("candidate", {})
    physics = summary.get("sampled_physics", {})
    hold = physics.get("reference_terminal_hold", {})
    commands = evidence.get("body_rate_commands")
    executed = type(commands) is int and commands > 0
    command_status = "已記錄" if executed else "NOT_RUN" if commands == 0 else "未記錄"
    hold_status = _status(hold) if executed and hold else "BLOCKED"
    displacement = reference.get("displacement_saved_m")
    distance_cm = math.dist(displacement, (0., 0., 0.)) * 100 if _vector(displacement) else None
    released = (evidence.get("rate_handover") or {}).get("released") or {}
    first = next((r for r in trace if r.get("phase") in ("RATE_HANDOVER", "REFERENCE", "ABORT_LAND", "FAILED")
                  and (r.get("reference_observation") or {}).get("native_error")), None)
    parts = ["<h2>保存參考的 PX4 追蹤</h2>",
        f"<p>任務生命週期：{_status(mission)} / {_show(mission.get('phase'))}；"
        f"參考 CTBR 輸出：{command_status}；獨立末端保持：{hold_status}。</p>",
        _table(("項目", "已記錄內容"), [
            ("原參考採納時間（s）", candidate.get("adoption_s")),
            ("原座標位移（m）／距離（cm）", f"{displacement} / {distance_cm}"),
            ("運動／保持（s）", [reference.get("motion_duration_s"), reference.get("hold_duration_s")]),
            ("參考 CTBR 命令筆數", commands),
            ("交接零角速度命令筆數", evidence.get("handover_body_rate_commands")),
            ("控制層釋放心跳（主機 monotonic s）", released.get("received_monotonic_s")),
            ("原參考 trace SHA-256", reference.get("expected_trace_sha256")),
            ("獨立三維容差（m）", reference.get("position_tolerance_m")),
            ("保持窗最大三維誤差（m）", hold.get("max_position_error_m")),
            ("保持窗主機／物理時長（s）", [hold.get("wall_duration_s"), hold.get("physical_duration_s")]),
            ("保持窗取樣數", hold.get("samples")),
            ("獨立評價缺失原因", None if hold else physics.get("reason") or "reference_terminal_hold 未記錄"),
        ])]
    if first is not None:
        observation = first["reference_observation"]
        stamp = (observation.get("tracking") or {}).get("acquisition_stamp")
        parts.append(_table(("首次追蹤狀態拒收", "原始紀錄"), [
            ("原因", observation["native_error"]),
            ("任務 elapsed（s）", first.get("elapsed_s")),
            ("主機決策 monotonic（s）", str(first.get("evaluated_monotonic_s"))),
            ("原生樣本 age 下界／上界（s）", observation.get("native_age_bounds_s")),
            ("原生取得時戳與映射", stamp or "未記錄；不能由主機決策時間補造"),
        ]))
    parts.append("<p>交接零角速度命令不計為保存參考輸出。CTBR 筆數只證明已記錄輸出；落地與 disarmed 不代表參考追蹤通過。"
                 "獨立評價使用原保持窗與保存的三維容差，後續 SETTLE 不代替它。"
                 "這是取樣末端保持結果，不是整條曲線、原接觸／恢復或真機資格。</p>")
    return "".join(parts)


def render_report(run_directory, output=None):
    """Read a fixture root or direct mission directory and write only an HTML file."""
    directory = Path(run_directory).resolve()
    if not directory.is_dir():
        raise FileNotFoundError(directory)
    destination = Path(output).resolve() if output is not None else directory / "report.html"
    if destination.suffix.lower() != ".html":
        raise ValueError("Report output must have the .html extension")
    issues = []
    summary = _read(directory / "summary.json", issues)
    nested = (directory / "mission").is_dir() or isinstance(summary.get("mission"), dict)
    mission_dir = directory / "mission" if nested else directory
    mission = summary.get("mission", {}) if nested else summary
    if nested and (mission_dir / "summary.json").is_file():
        mission = _read(mission_dir / "summary.json", issues)
    trace = _read(mission_dir / "trace.jsonl", issues, rows=True)
    if trace and mission.get("phase") in ("COMPLETE", "FAILED", "TAKEOVER") and trace[-1].get("phase") != mission["phase"]:
        issues.append("trace 未包含摘要記錄的終止階段")
    truth = _read(directory / "truth.jsonl", issues, rows=True) if (directory / "truth.jsonl").is_file() else []
    model = _read(directory / "model.json", issues) if (directory / "model.json").is_file() else {}
    sensor = summary.get("visual_sensor", {})
    if not sensor and (directory / "visual/summary.json").is_file():
        sensor = _read(directory / "visual/summary.json", issues)
    settings = mission.get("config", {}).get("mission", {})
    position_ttl = settings.get("state_ttl_s")
    reference = next((r["state"]["position"] for r in trace
                      if r.get("phase") in ("PRIME", "OFFBOARD", "ARM", "TAKEOFF")
                      and _position_available(r, position_ttl)), None)
    offset = settings.get("initial_reference_height_m")
    height_origin = reference[2]+offset if reference is not None and _finite(offset) else None
    positions, heights, goals, timeline = [], [], [], []
    last_event = None
    for row in trace:
        state, t = row.get("state", {}), row.get("elapsed_s")
        point = state.get("position")
        valid = _position_available(row, position_ttl)
        positions.append((point[0], point[1]) if valid else None)
        heights.append((t, height_origin-point[2]) if valid and _finite(t) and height_origin is not None else None)
        goal = next((a.get("position_ned_m") for a in row.get("actions", []) if a.get("kind") == "position"), None)
        goals.append((t, height_origin-goal[2]) if _vector(goal) and _finite(t) and height_origin is not None else None)
        event = (row.get("phase"), state.get("mode"), state.get("armed"), state.get("landed"), valid)
        if event != last_event:
            timeline.append((round(t, 3) if _finite(t) else None, *event))
            last_event = event
    physical_xy, physical_height = [], []
    for row in truth:
        point, t = row.get("truth", {}).get("position_nwu"), row.get("timestamp")
        physical_xy.append((point[0], point[1]) if _vector(point) else None)
        physical_height.append((t, point[2]) if _vector(point) and _finite(t) else None)
    final = mission.get("final_state", {})
    workflow = str(summary.get("verification", "")).startswith("PX4 SIH")
    title = "SIH 配方流程" if workflow else "首飛任務紀錄"
    parts = [f"<h1>{title}：{_status(summary)}</h1>",
             f"<p class='muted'>{escape(str(directory))}</p>",
             "<p>離線展示已保存的紀錄；未重飛、未重新驗收。估測、物理真值與 ULog 時間分開顯示。</p>",
             f"<p class='notice'>{escape(_first_failure(summary, mission, trace))}</p>"]
    if workflow:
        parts.append("<p class='notice'>這項結果只反映流程。獨立物理驗收需另查同趟紀錄。</p>")
    if issues:
        parts.append("<p class='notice'>報告資料不完整（BLOCKED）：" + escape("；".join(issues)) + "。</p>")
    parts.append(_table(("項目", "已記錄內容"), [
        ("場景／範圍", summary.get("scope") or mission.get("run_type")),
        ("感測 profile", summary.get("profile")),
        ("任務結果／階段", f"{_status(mission)} / {mission.get('phase', '未記錄')}"),
        ("任務秒數", mission.get("elapsed_s")),
        ("落地／armed", f"{_show(final.get('landed'))} / {_show(final.get('armed'))}"),
        ("實機資格", mission.get("qualification", "未提供實機資格")),
        ("PX4 commit", summary.get("firmware_commit")),
        ("binary SHA-256", summary.get("binary_sha256")),
        ("身份准入", mission.get("identity_admission", {}).get("status")),
        ("trace／物理樣本數", f"{len(trace)} / {len(truth)}"),
    ]))
    native = model.get("native_scene", {})
    configured_light = model.get("visual_scene", {}).get("marker_light")
    captured_light = sensor.get("camera", {}).get("synthetic_marker_light")
    if native or configured_light or captured_light:
        parts.append("<h2>場景與標記照明</h2>")
        scene_rows = []
        if native:
            scene_rows.extend([
                ("場景幾何", "原生場地走廊（裁切範圍）"),
                ("場地來源", native.get("field_path")),
                ("場地 commit", native.get("field_source_commit")),
                ("保留範圍（NWU m）", native.get("route_bounds_nwu_m")),
                ("接觸地面／可見測距面 Z（m）", [native.get("ground_z_m"), native.get("range_surface_z_m")]),
                ("原生標記", native.get("target_world", {}).get("name")),
            ])
        scene_rows.extend([
            ("合成標記照明設定", configured_light),
            ("擷取記錄的合成照明", captured_light),
        ])
        parts.append(_table(("項目", "已記錄內容"), scene_rows))
        parts.append("<p>原生幾何只涵蓋上列保留範圍，不代表完整場地或真機驗收。"
                     "合成標記照明僅設定渲染場景的 emission；幾何與碰撞不變，沒有實際照明校準。"
                     "設定與擷取紀錄分列，未記錄的狀態不推定為已套用。</p>")
    parts.append("<h2>航跡與高度</h2><div class='plots'>")
    parts.append(_plot("PX4 估測航跡（本地 NED）", [("有效定位樣本", positions)], "North / local X (m)", "East / local Y (m)", equal=True))
    parts.append(_plot("PX4 估測離地高度", [("估測", heights), ("發送的位置目標", goals)], "任務 elapsed (s)", "高度 (m)"))
    if truth:
        parts.append(_plot("獨立物理航跡（NWU）", [("物理真值", physical_xy)], "North / X (m)", "West / Y (m)", equal=True))
        parts.append(_plot("獨立物理高度", [("物理真值", physical_height)], "Simulator timestamp (s)", "World Z (m)"))
    parts.append("</div><p class='muted'>定位曲線要求有限位置、navigation_valid，且保存的 position receipt 到決策時間不超過配置的 state_ttl_s；缺失或過期樣本留空。估測高度由初始位置與配置的離地偏移換算。物理圖使用自己的座標原點及模擬時間，不能由圖間時間差推定延遲。</p>")
    if height_origin is None:
        parts.append("<p>估測離地高度未繪製：缺少有效初始位置或 initial_reference_height_m。</p>")
    if not truth:
        parts.append("<p>未提供獨立物理真值；估測航跡不等於真實位置精度。</p>")
    parts.append(_visual_section(mission, sensor, trace))
    parts.append(_reference_section(summary, mission, trace))
    parts.append("<h2>階段與模式變化</h2>")
    parts.append(_table(("任務秒數", "階段", "模式", "armed", "landed", "定位資料可用"), timeline)
                 if timeline else "<p>缺少可用 trace；沒有重建或補造模式歷史。</p>")
    fusion = summary.get("fusion", {})
    parts.append(f"<h2>ULog 融合證據：{_status(fusion)}</h2><p>沿用摘要內已保存的 ULog 分析，這個報告不重新解析原 ULog。</p>")
    windows = fusion.get("armed_windows", [])
    parts.append(_table(("ULog 開始 s", "結束 s", "光流", "測距高度", "GNSS", "外部視覺", "原判定"),
                        [(w.get("start_s"), w.get("end_s"), w.get("flow"), w.get("range_height"),
                          w.get("gps"), w.get("external_vision"), _status(w)) for w in windows])
                 if windows else f"<p>{_show(fusion.get('reason') or '沒有已分析的完整 armed window。')}</p>")
    for entry in fusion.get("files", []):
        parts.append(f"<p class='muted'>ULog：{_show(entry.get('path'))}<br>SHA-256：{_show(entry.get('sha256'))}；dropouts：{_show(entry.get('dropouts'))}</p>")
    selected = {}
    parameters = directory / "parameters.txt"
    if parameters.is_file() and parameters.stat().st_size <= MAX_BYTES:
        names = {"SYS_HAS_MAG", "EKF2_MAG_TYPE", "SENS_FLOW_MINHGT", "EKF2_GPS_CTRL", "EKF2_EV_CTRL", "EKF2_OF_CTRL", "EKF2_RNG_CTRL"}
        for line in parameters.read_text().splitlines():
            match = re.search(r"\b([A-Z0-9_]+)\s+\[[^]]+\]\s*:\s*(.+)$", line)
            if match and match[1] in names:
                selected[match[1]] = match[2]
    if selected:
        parts.append("<h3>該次 parameters.txt 的感測設定</h3>" + _table(("參數", "紀錄值"), sorted(selected.items())))
    physics = summary.get("sampled_physics", {})
    parts.append(f"<h2>獨立取樣評價：{_status(physics)}</h2>")
    endpoints = physics.get("endpoints", {})
    if endpoints:
        parts.append(_table(("穩定窗口終點", "最大 XY 誤差 m", "最大高度誤差 m", "最大速度 m/s", "窗口物理秒數", "原判定"),
                     [(phase, e.get("horizontal_error_m"), e.get("height_error_m"), e.get("speed_m_s"),
                       e.get("physical_duration_s"), _status(e)) for phase, e in endpoints.items()]))
        parts.append("<p>上述誤差只屬具名穩定窗口，不是全程最大誤差或真機精度。</p>")
    else:
        parts.append(f"<p>{_show(physics.get('reason') or '未提供獨立物理評價。')}</p>")
    renderer_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    parts.append(f"<hr><footer class='muted'>離線展示程式 SHA-256：{renderer_sha256}。"
                 "原始任務結果未改寫；此雜湊標識本次 HTML 的產生程式。</footer>")
    document = """<!doctype html><html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>RM27 首飛任務報告</title>
<style>body{font:16px/1.6 system-ui,sans-serif;color:#172b3a;background:#f5f7fa;margin:0}main{max-width:1180px;margin:32px auto;padding:28px;background:white;border-radius:12px}h1{font-size:27px}h2{margin-top:32px;font-size:22px}h3{font-size:17px}.muted{color:#52616b;font-size:14px;overflow-wrap:anywhere}.notice{padding:12px 16px;background:#fff4da;border-left:4px solid #d69e2e}.table{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px}th,td{text-align:left;padding:9px 12px;border-bottom:1px solid #dde4e9;overflow-wrap:anywhere}th{background:#edf2f7}svg{width:100%;height:auto}svg text{font:15px system-ui,sans-serif}.plots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}@media(max-width:600px){main{padding:16px;margin:0}.plots{display:block}}</style><main>""" + "".join(parts) + "</main></html>\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(document)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    path = render_report(args.run_directory, args.output)
    print(json.dumps({"report": str(path)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
