// Kinect v1 bridge: streams RGB + depth frames and tilt state on stdout;
// takes commands on stdin ("tilt <deg>", "led <0-6>").
// Frame format: 1 byte type ('V' rgb24 640x480, 'D' uint16 mm 640x480, 'T' json), u32 LE length, payload.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <pthread.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include <math.h>
#include <libfreenect/libfreenect.h>

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static int has_tilt = 0, want_led = -1;
static volatile int quit = 0;
static double tilt_target = 0;
static volatile double last_video = 0, last_depth = 0;
static double now(void);

static void emit(char type, const void *buf, uint32_t len) {
    fputc(type, stdout);
    uint8_t l[4] = {len, len >> 8, len >> 16, len >> 24};
    fwrite(l, 1, 4, stdout);
    fwrite(buf, 1, len, stdout);
    fflush(stdout);
}

static void on_video(freenect_device *d, void *b, uint32_t t) { last_video = now(); emit('V', b, 640 * 480 * 3); }
static void on_depth(freenect_device *d, void *b, uint32_t t) { last_depth = now(); emit('D', b, 640 * 480 * 2); }


static void *read_cmds(void *arg) {
    char line[128];
    while (fgets(line, sizeof line, stdin)) {
        double v;
        pthread_mutex_lock(&lock);
        if (sscanf(line, "tilt %lf", &v) == 1 && !isnan(v)) { tilt_target = v < -27 ? -27 : v > 27 ? 27 : v; has_tilt = 1; }
        else if (sscanf(line, "led %lf", &v) == 1 && v >= 0 && v <= 6) want_led = (int)v;
        pthread_mutex_unlock(&lock);
    }
    quit = 1; // parent closed stdin
    return NULL;
}

// Monotonic: a clock adjustment must not look like a stalled stream.
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }

int main(void) {
    freenect_context *ctx;
    freenect_device *dev;
    if (freenect_init(&ctx, NULL) < 0) { fprintf(stderr, "init failed\n"); return 1; }
    freenect_set_log_level(ctx, FREENECT_LOG_ERROR);
    freenect_select_subdevices(ctx, FREENECT_DEVICE_MOTOR | FREENECT_DEVICE_CAMERA);
    // Right after another run the camera often answers the first commands out of step; trying again fixes it.
    int tries = 0;
    while (freenect_open_device(ctx, &dev, 0) < 0) {
        if (++tries == 5) { fprintf(stderr, "no kinect found (or busy)\n"); return 1; }
        fprintf(stderr, "could not open the Kinect, trying again\n");
        sleep(2);
    }

    freenect_set_video_mode(dev, freenect_find_video_mode(FREENECT_RESOLUTION_MEDIUM, FREENECT_VIDEO_RGB));
    freenect_set_depth_mode(dev, freenect_find_depth_mode(FREENECT_RESOLUTION_MEDIUM, FREENECT_DEPTH_MM));
    freenect_set_video_callback(dev, on_video);
    freenect_set_depth_callback(dev, on_depth);
    freenect_start_video(dev);
    freenect_start_depth(dev);
    freenect_set_led(dev, LED_GREEN);

    pthread_t th;
    pthread_create(&th, NULL, read_cmds, NULL);

    struct timeval tmo = {0, 30000};
    double last_state = 0;
    last_video = last_depth = now();
    while (!quit && freenect_process_events_timeout(ctx, &tmo) >= 0) {
        pthread_mutex_lock(&lock);
        int do_tilt = has_tilt, led = want_led; double target = tilt_target;
        has_tilt = 0; want_led = -1;
        pthread_mutex_unlock(&lock);
        if (do_tilt) freenect_set_tilt_degs(dev, target);
        if (led >= 0) freenect_set_led(dev, (freenect_led_options)led);

        // Watchdog: the iso streams sometimes fail to start on macOS; restart a stalled one.
        if (now() - last_video > 3) { fprintf(stderr, "restarting color stream\n"); freenect_stop_video(dev); freenect_start_video(dev); last_video = now(); }
        if (now() - last_depth > 3) { fprintf(stderr, "restarting depth stream\n"); freenect_stop_depth(dev); freenect_start_depth(dev); last_depth = now(); }

        if (now() - last_state > 0.3) {
            last_state = now();
            freenect_update_tilt_state(dev);
            freenect_raw_tilt_state *s = freenect_get_tilt_state(dev);
            double x, y, z;
            freenect_get_mks_accel(s, &x, &y, &z);
            char js[160];
            int n = snprintf(js, sizeof js, "{\"angle\":%.1f,\"status\":%d,\"accel\":[%.2f,%.2f,%.2f]}",
                             freenect_get_tilt_degs(s), s->tilt_status, x, y, z);
            emit('T', js, n);
        }
    }
    freenect_stop_video(dev);
    freenect_stop_depth(dev);
    freenect_set_led(dev, LED_OFF);
    freenect_close_device(dev);
    freenect_shutdown(ctx);
    return 0;
}
