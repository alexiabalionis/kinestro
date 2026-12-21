// Kinect microphones: writes level + direction packets ('A' + uint32 length + JSON) to stdout.
// Separate from bridge.c on purpose: sharing its USB loop with video froze the audio stream.
#include <math.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>
#include <libfreenect/libfreenect.h>
#include <libfreenect/libfreenect_audio.h>

static volatile int quit = 0;

static void emit(char type, const void *data, uint32_t len) {
    fwrite(&type, 1, 1, stdout); fwrite(&len, 4, 1, stdout); fwrite(data, 1, len, stdout); fflush(stdout);
}

// ---- Audio: per-mic level + direction from mic1/mic4 time delay ----
// mic1 = leftmost, mic4 = rightmost; Kinect SDK puts them at -113 mm and +113 mm.
#define AWIN 1600              // 100 ms at 16 kHz
#define MIC_SPAN 0.226         // metres between mic1 and mic4
#define MAXLAG 12              // > MIC_SPAN / 343 m/s * 16000 = 10.5 samples
static double abuf[4][AWIN];
static int an = 0;

static void analyse(void) {
    double rms[4];
    for (int c = 0; c < 4; c++) {
        double m = 0, e = 0;
        for (int i = 0; i < AWIN; i++) m += abuf[c][i];
        m /= AWIN;
        for (int i = 0; i < AWIN; i++) { double v = abuf[c][i] - m; e += v * v; }
        rms[c] = 10 * log10(e / AWIN / (2147483648.0 * 2147483648.0) + 1e-20);
    }
    // Cross-correlate high-passed (first difference) mic1 vs mic4 over physical lags.
    static double a[AWIN], b[AWIN];
    double ea = 0, eb = 0;
    for (int i = 1; i < AWIN; i++) {
        a[i] = abuf[0][i] - abuf[0][i - 1]; b[i] = abuf[3][i] - abuf[3][i - 1];
        ea += a[i] * a[i]; eb += b[i] * b[i];
    }
    double cc[2 * MAXLAG + 1], best = -1e300; int bl = 0;
    for (int l = -MAXLAG; l <= MAXLAG; l++) {
        double sum = 0;
        for (int i = 1 + MAXLAG; i < AWIN - MAXLAG; i++) sum += a[i] * b[i + l];
        cc[l + MAXLAG] = sum;
        if (sum > best) { best = sum; bl = l; }
    }
    double frac = 0;  // parabolic interpolation around the peak
    if (bl > -MAXLAG && bl < MAXLAG) {
        double y0 = cc[bl + MAXLAG - 1], y1 = cc[bl + MAXLAG], y2 = cc[bl + MAXLAG + 1];
        double den = y0 - 2 * y1 + y2;
        if (den != 0) frac = 0.5 * (y0 - y2) / den;
    }
    double conf = (ea > 0 && eb > 0) ? best / sqrt(ea * eb) : 0;
    // Positive lag: sound reached mic1 first (mic4 lags), i.e. source is on mic1's side.
    double sn = -((bl + frac) / 16000.0) * 343.0 / MIC_SPAN;
    if (sn > 1) sn = 1; if (sn < -1) sn = -1;
    double angle = asin(sn) * 180 / M_PI;   // negative = mic1 side, positive = mic4 side
    char js[200];
    int n = snprintf(js, sizeof js, "{\"rms\":[%.1f,%.1f,%.1f,%.1f],\"angle\":%.1f,\"conf\":%.2f}",
                     rms[0], rms[1], rms[2], rms[3], angle, conf);
    emit('A', js, n);
}

static void on_audio(freenect_device *d, int ns, int32_t *m1, int32_t *m2, int32_t *m3, int32_t *m4,
                     int16_t *cancelled, void *unknown) {
    int32_t *m[4] = {m1, m2, m3, m4};
    for (int i = 0; i < ns; i++) {
        for (int c = 0; c < 4; c++) abuf[c][an] = m[c][i];
        if (++an == AWIN) { analyse(); an = 0; }
    }
}

static void *wait_parent(void *arg) {
    while (getchar() != EOF) {}
    quit = 1;   // parent closed stdin
    sleep(2); _exit(0);
}

int main(void) {
    freenect_context *ctx;
    freenect_device *dev;
    if (freenect_init(&ctx, NULL) < 0) { fprintf(stderr, "mic: init failed\n"); return 1; }
    freenect_set_log_level(ctx, FREENECT_LOG_ERROR);
    freenect_select_subdevices(ctx, FREENECT_DEVICE_AUDIO);
    if (freenect_open_device(ctx, &dev, 0) < 0) { fprintf(stderr, "mic: could not open the microphones\n"); return 1; }
    freenect_set_audio_in_callback(dev, on_audio);
    if (freenect_start_audio(dev) < 0) { fprintf(stderr, "mic: audio failed to start (firmware in ~/.libfreenect?)\n"); return 1; }
    pthread_t th;
    pthread_create(&th, NULL, wait_parent, NULL);
    struct timeval tmo = {0, 30000};
    while (!quit && freenect_process_events_timeout(ctx, &tmo) >= 0) {}
    freenect_stop_audio(dev);
    freenect_close_device(dev);
    freenect_shutdown(ctx);
    return 0;
}
