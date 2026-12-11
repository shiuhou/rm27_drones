/* Bounded bring-up diagnostic using the pinned TDK portable driver.
 * Not a calibrated VIO producer. Build instructions: carrier_v0/README.md. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/spi/spidev.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "imu/inv_imu_driver.h"

#define MAX_LOG_BYTES (8 * 1024 * 1024)
#define MAX_SAMPLES 24000
#define SPI_SPEED 1000000

struct capture {
    int fd;
    FILE *spi, *fifo, *samples, *registers;
    uint64_t read_start, read_end, raw_bytes;
    bool cleanup, polling;
};
static volatile sig_atomic_t stopped;
static void on_signal(int sig) { stopped = sig; }
static uint64_t now_ns(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
static void sleep_us(uint32_t us)
{
    struct timespec t = {us / 1000000, (long)(us % 1000000) * 1000};
    while (nanosleep(&t, &t) && errno == EINTR && !stopped) {}
}
static int transfer(struct capture *c, uint8_t reg, uint8_t *buf, uint32_t n, bool read)
{
    uint8_t tx[2049] = {0}, rx[2049] = {0};
    if (n > 2048 || (!c->cleanup && ftello(c->spi) >= MAX_LOG_BYTES)) return -1;
    tx[0] = read ? reg | 0x80 : reg & 0x7f;
    if (!read) memcpy(tx + 1, buf, n);
    struct spi_ioc_transfer x = {
        .tx_buf = (uintptr_t)tx, .rx_buf = (uintptr_t)rx,
        .len = n + 1, .speed_hz = SPI_SPEED, .bits_per_word = 8,
    };
    uint64_t start = now_ns();
    int result = ioctl(c->fd, SPI_IOC_MESSAGE(1), &x);
    int saved_errno = result < 0 ? errno : 0;
    uint64_t end = now_ns();
    if (!c->polling || reg == FIFO_DATA || result != (int)n + 1) {
        fprintf(c->spi, "{\"start_monotonic_ns\":%" PRIu64 ",\"end_monotonic_ns\":%" PRIu64
                ",\"read\":%s,\"reg\":%u,\"length\":%u,\"rc\":%d,\"errno\":%d,\"tx\":\"",
                start, end, read ? "true" : "false", reg, n, result, saved_errno);
        for (unsigned i = 0; i <= n; i++) fprintf(c->spi, "%02x", tx[i]);
        fputs("\",\"rx\":\"", c->spi);
        for (unsigned i = 0; i <= n; i++) fprintf(c->spi, "%02x", rx[i]);
        fputs("\"}\n", c->spi);
    }
    if (result != (int)n + 1 || ferror(c->spi)) return -1;
    if (read) memcpy(buf, rx + 1, n);
    if (read && reg == FIFO_DATA) {
        c->read_start = start;
        c->read_end = end;
        if (fwrite(buf, 1, n, c->fifo) != n) return -1;
        c->raw_bytes += n;
    }
    return 0;
}
static int read_reg(void *p, uint8_t reg, uint8_t *buf, uint32_t n)
{ return transfer(p, reg, buf, n, true); }
static int write_reg(void *p, uint8_t reg, const uint8_t *buf, uint32_t n)
{ return transfer(p, reg, (uint8_t *)buf, n, false); }

static FILE *new_file(const char *dir, const char *name)
{
    char path[4096];
    if (snprintf(path, sizeof(path), "%s/%s", dir, name) >= (int)sizeof(path)) return NULL;
    return fopen(path, "wx");
}
static int snapshot(inv_imu_device_t *imu, FILE *out, const char *stage)
{
    const uint32_t regs[] = {WHO_AM_I, PWR_MGMT0, ACCEL_CONFIG0, GYRO_CONFIG0,
        FIFO_CONFIG0, FIFO_CONFIG1_0, FIFO_CONFIG1_1, FIFO_CONFIG2, FIFO_CONFIG3,
        FIFO_CONFIG4, TMST_WOM_CONFIG, SMC_CONTROL_0, SREG_CTRL,
        IPREG_SYS1_REG_172, IPREG_SYS2_REG_131};
    for (unsigned i = 0; i < sizeof(regs) / sizeof(regs[0]); i++) {
        uint8_t value = 0;
        int rc = inv_imu_read_reg(imu, regs[i], 1, &value);
        fprintf(out, "{\"stage\":\"%s\",\"reg\":%u,\"value\":%u,\"rc\":%d}\n",
                stage, regs[i], value, rc);
        if (rc || ferror(out)) return -1;
    }
    return 0;
}
#define CHECK(call) do { if ((call) != 0) { failure = #call; goto finish; } } while (0)

int main(int argc, char **argv)
{
    if (argc != 5) {
        fprintf(stderr, "usage: %s SPIDEV NEW_OUTPUT_DIR SECONDS(1..60) ODR_HZ(200|400)\n", argv[0]);
        return 2;
    }
    char *tail;
    errno = 0;
    long seconds = strtol(argv[3], &tail, 10);
    if (errno || *tail || seconds < 1 || seconds > 60) return 2;
    long odr = strtol(argv[4], &tail, 10);
    if (*tail || (odr != 200 && odr != 400)) return 2;
    if (mkdir(argv[2], 0700)) { perror("new output directory"); return 2; }
    struct capture c = {.fd = -1};
    inv_imu_device_t imu = {0};
    const char *failure = NULL;
    unsigned count = 0, full_events = 0, max_fifo = 0;
    uint64_t start = 0, end = 0;
    bool touched = false;
    int shutdown_rc = 0;
    uint8_t who = 0, tmst_value = 0;
    c.spi = new_file(argv[2], "spi.jsonl");
    c.fifo = new_file(argv[2], "fifo.bin");
    c.samples = new_file(argv[2], "samples.csv");
    c.registers = new_file(argv[2], "registers.jsonl");
    if (!c.spi || !c.fifo || !c.samples || !c.registers) { failure = "create files"; goto finish; }
    fprintf(c.samples, "sequence,host_read_start_ns,host_read_end_ns,header,device_tick_u16,"
            "ax_raw,ay_raw,az_raw,gx_raw,gy_raw,gz_raw,temp_raw,startup,valid\n");
    signal(SIGINT, on_signal); signal(SIGTERM, on_signal); signal(SIGHUP, on_signal);
    c.fd = open(argv[1], O_RDWR | O_CLOEXEC);
    if (c.fd < 0) { failure = "open spidev"; goto finish; }
    uint8_t mode = SPI_MODE_3, bits = 8;
    uint32_t speed = SPI_SPEED;
    CHECK(ioctl(c.fd, SPI_IOC_WR_MODE, &mode));
    CHECK(ioctl(c.fd, SPI_IOC_WR_BITS_PER_WORD, &bits));
    CHECK(ioctl(c.fd, SPI_IOC_WR_MAX_SPEED_HZ, &speed));
    imu.transport = (inv_imu_transport_t){.context = &c, .read_reg = read_reg,
        .write_reg = write_reg, .sleep_us = sleep_us, .serif_type = UI_SPI4};
    CHECK(inv_imu_get_who_am_i(&imu, &who));
    if (who != INV_IMU_WHOAMI) { failure = "WHO_AM_I mismatch"; goto finish; }
    CHECK(snapshot(&imu, c.registers, "before_reset"));
    touched = true;
    CHECK(inv_imu_soft_reset(&imu));
    CHECK(inv_imu_set_accel_fsr(&imu, ACCEL_CONFIG0_ACCEL_UI_FS_SEL_4_G));
    CHECK(inv_imu_set_gyro_fsr(&imu, GYRO_CONFIG0_GYRO_UI_FS_SEL_2000_DPS));
    CHECK(inv_imu_set_accel_frequency(&imu, odr == 200 ? ACCEL_CONFIG0_ACCEL_ODR_200_HZ : ACCEL_CONFIG0_ACCEL_ODR_400_HZ));
    CHECK(inv_imu_set_gyro_frequency(&imu, odr == 200 ? GYRO_CONFIG0_GYRO_ODR_200_HZ : GYRO_CONFIG0_GYRO_ODR_400_HZ));
    CHECK(inv_imu_set_accel_ln_bw(&imu, IPREG_SYS2_REG_131_ACCEL_UI_LPFBW_DIV_4));
    CHECK(inv_imu_set_gyro_ln_bw(&imu, IPREG_SYS1_REG_172_GYRO_UI_LPFBW_DIV_4));
    /* Absolute counter, nominal 16 us ticks. No FSYNC or host mapping claimed. */
    tmst_wom_config_t tmst = {0};
    CHECK(inv_imu_read_reg(&imu, TMST_WOM_CONFIG, 1, (uint8_t *)&tmst));
    tmst.tmst_resol = TMST_WOM_CONFIG_TMST_RESOL_16_US;
    tmst.tmst_delta_en = 0;
    CHECK(inv_imu_write_reg(&imu, TMST_WOM_CONFIG, 1, (uint8_t *)&tmst));
    CHECK(inv_imu_read_reg(&imu, TMST_WOM_CONFIG, 1, &tmst_value));
    if (tmst_value != *(uint8_t *)&tmst) { failure = "timestamp config readback"; goto finish; }
    inv_imu_fifo_config_t fifo = {.gyro_en = 1, .accel_en = 1, .hires_en = 0,
        .fifo_wm_th = 1, .fifo_mode = FIFO_CONFIG0_FIFO_MODE_SNAPSHOT,
        .fifo_depth = FIFO_CONFIG0_FIFO_DEPTH_MAX};
    CHECK(inv_imu_set_fifo_config(&imu, &fifo));
    CHECK(inv_imu_set_accel_mode(&imu, PWR_MGMT0_ACCEL_MODE_LN));
    CHECK(inv_imu_set_gyro_mode(&imu, PWR_MGMT0_GYRO_MODE_LN));
    start = now_ns();
    CHECK(snapshot(&imu, c.registers, "configured"));
    c.polling = true;
    while (!stopped && now_ns() - start < (uint64_t)seconds * 1000000000 && count < MAX_SAMPLES) {
        uint16_t frames = 0;
        uint8_t status = 0;
        CHECK(inv_imu_read_reg(&imu, INT1_STATUS0, 1, &status));
        if (status & 1) full_events++;
        CHECK(inv_imu_get_frame_count(&imu, &frames));
        if (frames > max_fifo) max_fifo = frames;
        if (frames > 1024) { failure = "implausible FIFO count"; goto finish; }
        if (!frames) { sleep_us(1000); continue; }
        for (unsigned i = 0; i < frames && count < MAX_SAMPLES && !stopped; i++) {
            inv_imu_fifo_data_t sample = {0};
            CHECK(inv_imu_get_fifo_frame(&imu, &sample));
            bool startup = count < (GYR_STARTUP_TIME_US / (1000000 / odr) + 1);
            bool valid = !startup && sample.header.bits.accel_bit && sample.header.bits.gyro_bit
                && sample.header.bits.timestamp_bit && !sample.header.bits.twentybits_bit
                && !sample.header.bits.ext_header && !sample.header.bits.fsync_bit;
            for (unsigned j = 0; j < 3; j++)
                valid = valid && sample.byte_16.accel_data[j] != INVALID_VALUE_FIFO
                    && sample.byte_16.gyro_data[j] != INVALID_VALUE_FIFO;
            fprintf(c.samples, "%u,%" PRIu64 ",%" PRIu64 ",%u,%u,%d,%d,%d,%d,%d,%d,%d,%d,%d\n",
                count++, c.read_start, c.read_end, sample.header.Byte, sample.byte_16.timestamp,
                sample.byte_16.accel_data[0], sample.byte_16.accel_data[1], sample.byte_16.accel_data[2],
                sample.byte_16.gyro_data[0], sample.byte_16.gyro_data[1], sample.byte_16.gyro_data[2],
                sample.byte_16.temp_data, startup, valid);
            if (ferror(c.samples)) { failure = "write samples"; goto finish; }
        }
    }
    if (stopped) failure = "interrupted";
    else if (count >= MAX_SAMPLES) failure = "sample limit";
    else if (!count) failure = "no samples";
finish:
    end = now_ns();
    c.cleanup = true;
    c.polling = false;
    if (touched) {
        inv_imu_fifo_config_t off = {.fifo_mode = FIFO_CONFIG0_FIFO_MODE_BYPASS,
            .fifo_depth = FIFO_CONFIG0_FIFO_DEPTH_MAX};
        shutdown_rc |= inv_imu_set_fifo_config(&imu, &off);
        shutdown_rc |= inv_imu_set_accel_mode(&imu, PWR_MGMT0_ACCEL_MODE_OFF);
        shutdown_rc |= inv_imu_set_gyro_mode(&imu, PWR_MGMT0_GYRO_MODE_OFF);
        shutdown_rc |= snapshot(&imu, c.registers, "shutdown");
    }
    if (c.fd >= 0) close(c.fd);
    FILE *files[] = {c.spi, c.fifo, c.samples, c.registers};
    for (unsigned i = 0; i < 4; i++) if (files[i] && fclose(files[i]) && !failure) failure = "close files";
    FILE *summary = new_file(argv[2], "capture.json");
    if (!summary) return 1;
    fprintf(summary, "{\"schema\":\"rm27.icm45686.diagnostic/1\",\"complete\":%s,"
        "\"failure\":\"%s\",\"whoami\":%u,\"odr_hz_requested\":%ld,\"accel_fsr_g\":4,"
        "\"gyro_fsr_dps\":2000,\"bandwidth\":\"ODR/4\",\"frame_bytes\":16,"
        "\"endianness\":%u,\"tmst_wom_config\":%u,\"tick_nominal_ns\":16000,"
        "\"device_clock\":\"icm45686_internal\",\"timestamp_semantics\":\"FIFO device counter, absolute mode\","
        "\"host_clock\":\"CLOCK_MONOTONIC\",\"host_mapping_valid\":false,\"calibration_valid\":false,"
        "\"axes\":\"sensor native, body transform unknown\",\"requested_spi_hz\":%u,"
        "\"spi_log_scope\":\"configuration I/O and FIFO reads; poll count/status summarized\","
        "\"sample_limit\":24000,\"spi_log_limit_bytes\":8388608,"
        "\"requested_duration_s\":%ld,\"start_monotonic_ns\":%" PRIu64 ",\"end_monotonic_ns\":%" PRIu64
        ",\"sample_count\":%u,\"raw_bytes\":%" PRIu64 ",\"fifo_full_status_observations\":%u,"
        "\"max_fifo_frames_observed\":%u,\"shutdown_rc\":%d}\n",
        !failure && !shutdown_rc ? "true" : "false", failure ? failure : "", who,
        odr, imu.endianness_data, tmst_value, SPI_SPEED, seconds, start, end, count,
        c.raw_bytes, full_events, max_fifo, shutdown_rc);
    int rc = fclose(summary);
    fprintf(stderr, "samples=%u complete=%s shutdown_rc=%d failure=%s\n", count,
        !failure && !shutdown_rc ? "true" : "false", shutdown_rc, failure ? failure : "none");
    return failure || shutdown_rc || rc ? 1 : 0;
}
