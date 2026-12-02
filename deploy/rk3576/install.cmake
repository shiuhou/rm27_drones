# Runtime allowlist. Paths are relative to one release directory.
set(RM27_CONFIG "${RM27_ROOT}/configs/rk3576/onboard.json")
install(TARGETS rm27-onboard RUNTIME DESTINATION bin COMPONENT Runtime)
install(FILES "${RM27_CONFIG}" DESTINATION configs COMPONENT Runtime)

if(RM27_MONITOR)
    set(RM27_TRACKING "${RM27_ROOT}/components/rm27_tracking_rk3576")
    set(RM27_GREEN "${RM27_TRACKING}/detector")
    set(RM27_MAVLINK_DIR "" CACHE PATH "Pinned generated MAVLink dialect and license")
    set(RM27_DETECTOR_BINARY "" CACHE FILEPATH "Native RK3576 dart_rgb_stream-arm64")
    if(NOT EXISTS "${RM27_DETECTOR_BINARY}" OR
       NOT EXISTS "${RM27_MAVLINK_DIR}/rm27_mavlink.py" OR
       NOT EXISTS "${RM27_MAVLINK_DIR}/pymavlink-COPYING")
        message(FATAL_ERROR "RM27_MONITOR requires the ARM64 detector and pinned MAVLink inputs")
    endif()
    set(RM27_BUILD_ARTIFACTS
        "--artifact=bin/dart_rgb_stream=${RM27_DETECTOR_BINARY}"
        "--artifact=lib/rm27_mavlink.py=${RM27_MAVLINK_DIR}/rm27_mavlink.py"
        "--artifact=share/pymavlink-COPYING=${RM27_MAVLINK_DIR}/pymavlink-COPYING"
        "--components=${RM27_TRACKING}")
    set(RM27_MONITOR_CONFIGS
        "${RM27_ROOT}/configs/rk3576/monitor.json" "${RM27_ROOT}/configs/rk3576/green.conf")
    set(RM27_MONITOR_PYTHON)
    foreach(module monitor telemetry timesync vision runtime_contracts runtime_state runtime_interfaces runtime_adapters runtime_events runtime_coordinator)
        list(APPEND RM27_MONITOR_PYTHON "${RM27_ROOT}/onboard/python/${module}.py")
    endforeach()
    set(RM27_TRACKING_PYTHON)
    foreach(module __init__ camera formats pipeline recording runtime)
        list(APPEND RM27_TRACKING_PYTHON "${RM27_TRACKING}/src/rm27_tracking/${module}.py")
    endforeach()
    file(GLOB detector_headers CONFIGURE_DEPENDS "${RM27_GREEN}/main/include/dart/*.hpp")
    set(RM27_MONITOR_INPUTS ${RM27_MONITOR_CONFIGS} ${RM27_MONITOR_PYTHON}
        ${RM27_TRACKING_PYTHON} ${detector_headers}
        "${RM27_DEPLOY}/rm27-monitor.service" "${RM27_ROOT}/tests/onboard/test_p1.py")
    foreach(module config green_detector green_detector_core target_fusion target_json visual_motion)
        list(APPEND RM27_MONITOR_INPUTS "${RM27_GREEN}/main/src/${module}.cpp")
    endforeach()
    foreach(file CMakeLists.txt rgb_stream.cpp video_replay.cpp maix_image.hpp maix_image_opencv.cpp)
        list(APPEND RM27_MONITOR_INPUTS "${RM27_GREEN}/tools/video_replay/${file}")
    endforeach()

    install(PROGRAMS "${RM27_DETECTOR_BINARY}" DESTINATION bin RENAME dart_rgb_stream COMPONENT Runtime)
    install(FILES ${RM27_MONITOR_CONFIGS} DESTINATION configs COMPONENT Runtime)
    install(FILES ${RM27_MONITOR_PYTHON} "${RM27_MAVLINK_DIR}/rm27_mavlink.py"
        DESTINATION lib COMPONENT Runtime)
    install(FILES ${RM27_TRACKING_PYTHON} DESTINATION lib/rm27_tracking COMPONENT Runtime)
    install(FILES "${RM27_MAVLINK_DIR}/pymavlink-COPYING"
        "${RM27_DEPLOY}/rm27-monitor.service" DESTINATION share COMPONENT Runtime)
endif()
