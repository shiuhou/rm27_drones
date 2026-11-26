#include "build_version.hpp"

#include <json/json.h>

#include <array>
#include <cerrno>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits.h>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#include <sys/stat.h>
#include <unistd.h>

namespace {

constexpr std::size_t max_config_bytes = 4096;

std::string release_path() {
    std::array<char, PATH_MAX> path{};
    const auto length = readlink("/proc/self/exe", path.data(), path.size());
    if (length < 0) {
        throw std::runtime_error(std::string("cannot resolve executable: ") + std::strerror(errno));
    }
    if (static_cast<std::size_t>(length) == path.size()) {
        throw std::runtime_error("executable path exceeds PATH_MAX");
    }
    const std::string executable(path.data(), length);
    const auto bin = executable.rfind('/');
    return executable.substr(0, executable.rfind('/', bin - 1));
}

void check_config(const std::string& path) {
    struct stat file_status {};
    if (stat(path.c_str(), &file_status) != 0) {
        throw std::runtime_error("cannot access config " + path + ": " + std::strerror(errno));
    }
    if (!S_ISREG(file_status.st_mode)) {
        throw std::runtime_error("config must be a regular file: " + path);
    }

    std::ifstream input(path, std::ios::binary);
    if (!input) {
        throw std::runtime_error("cannot open config: " + path);
    }
    std::array<char, max_config_bytes + 1> data{};
    input.read(data.data(), data.size());
    if (input.bad() || input.gcount() > static_cast<std::streamsize>(max_config_bytes)) {
        throw std::runtime_error("cannot read config or exceeds 4096 bytes: " + path);
    }

    Json::CharReaderBuilder builder;
    Json::CharReaderBuilder::strictMode(&builder.settings_);
    builder["collectComments"] = false;
    builder["stackLimit"] = 16;
    std::unique_ptr<Json::CharReader> reader(builder.newCharReader());
    Json::Value config;
    const auto* end = data.data() + input.gcount();
    if (std::memchr(data.data(), '\0', input.gcount()) ||
        !reader->parse(data.data(), end, &config, nullptr) || !config.isObject()) {
        throw std::runtime_error("expected one strict JSON config object: " + path);
    }
    const auto& schema = config["schema_version"];
    if (schema.type() != Json::intValue || schema.asInt64() != 1) {
        throw std::runtime_error("schema_version must be the integer 1");
    }
    if (config["profile"] != "rk3576_p0" || config["mavlink_mode"] != "receive_only") {
        throw std::runtime_error("P0 requires profile rk3576_p0 and mavlink_mode receive_only");
    }
    if (config.size() != 3) {
        throw std::runtime_error("unknown P0 config fields");
    }
}

void usage(std::ostream& out) {
    out << "Usage: rm27-onboard --version | doctor [--config FILE] | --help\n";
#ifdef RM27_MONITOR
    out << "       rm27-onboard run | record | replay | status | stop | replay-events | check-monitor [--help]\n";
#endif
}

}  // namespace

int main(int argc, char** argv) {
    const std::string command = argc > 1 ? argv[1] : "";
    if (argc == 2 && command == "--help") {
        usage(std::cout);
        return 0;
    }
    if (argc == 2 && command == "--version") {
        std::cout << rm27::version_line << '\n';
        return 0;
    }
#ifdef RM27_MONITOR
    if (command == "run" || command == "record" || command == "replay" ||
        command == "status" || command == "stop" || command == "replay-events" || command == "check-monitor") {
        try {
            auto script = release_path() + "/lib/monitor.py";
            std::string version = rm27::version_line;
            std::vector<char*> arguments{const_cast<char*>("/usr/bin/python3"),
                                         const_cast<char*>("-IB"), script.data()};
            for (int i = 1; i < argc; ++i) arguments.push_back(argv[i]);
            if (command == "run" || command == "record" || command == "replay") {
                arguments.push_back(const_cast<char*>("--release"));
                arguments.push_back(version.data());
            }
            arguments.push_back(nullptr);
            execv(arguments.front(), arguments.data());
            throw std::runtime_error(std::strerror(errno));
        } catch (const std::exception& error) {
            std::cerr << "FAIL monitor: " << error.what() << '\n';
            return 1;
        }
    }
#endif
    if (command != "doctor" || (argc != 2 && !(argc == 4 && std::string(argv[2]) == "--config"))) {
        usage(std::cerr);
        return 2;
    }
    try {
        const auto config = argc == 4 ? std::string(argv[3]) : release_path() + "/configs/onboard.json";
        check_config(config);
        std::cout << "PASS config " << config << " (rk3576_p0, receive_only)\n"
                  << "NOT_CONFIGURED camera, tracking, MAVLink transport\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "FAIL doctor: " << error.what() << '\n';
        return 1;
    }
}
