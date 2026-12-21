#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#import <IOKit/pwr_mgt/IOPMLib.h>
#import <libproc.h>
#import <unistd.h>
#import <signal.h>

static NSString *const viewerName = @"Active TailRemote remote desktop session";
static const char *host = "/Applications/TailRemote.app/Contents/MacOS/TailRemote";
static int viewerState(void) {
    CFDictionaryRef raw = NULL;
    if (IOPMCopyAssertionsByProcess(&raw) != kIOReturnSuccess || !raw) return -1;
    NSDictionary *owners = CFBridgingRelease(raw);
    for (NSNumber *pid in owners) {
        for (NSDictionary *item in owners[pid]) {
            if (![item[(__bridge NSString *)kIOPMAssertionNameKey] isEqual:viewerName] ||
                ![item[(__bridge NSString *)kIOPMAssertionTypeKey] isEqual:(__bridge NSString *)kIOPMAssertionTypePreventUserIdleDisplaySleep]) continue;
            char path[PROC_PIDPATHINFO_MAXSIZE] = {};
            if (proc_pidpath(pid.intValue, path, sizeof(path)) <= 0) return -1;
            if (!strcmp(path, host)) return 1;
        }
    }
    return 0;
}

typedef struct {
    uint32_t n;
    float r[4096], g[4096], b[4096];
} Ramp;

static bool readRamp(CGDirectDisplayID d, Ramp *r) {
    unsigned cap = CGDisplayGammaTableCapacity(d);
    return cap && cap <= 4096 && CGGetDisplayTransferByTable(d, cap, r->r, r->g, r->b, &r->n) == kCGErrorSuccess && r->n && r->n <= cap;
}
static float peak(const Ramp *r) {
    float m = 0;
    for (unsigned i=0; i<r->n; i++) m = fmaxf(m, fmaxf(r->r[i], fmaxf(r->g[i], r->b[i])));
    return m;
}
static int probe(void) {
    CGDirectDisplayID ids[16]; uint32_t count = 0;
    CGGetActiveDisplayList(16, ids, &count);
    printf("active displays=%u viewer=%d screen-capture-access=%d\n", count, viewerState(), CGPreflightScreenCaptureAccess());
    for (unsigned i=0; i<count; i++) {
        CGDirectDisplayID d=ids[i]; Ramp r={};
        bool ok=readRamp(d,&r);
        printf("vendor=%04x product=%04x builtin=%d gamma-cap=%u sample-count=%u peak=%.4f\n",CGDisplayVendorNumber(d),CGDisplayModelNumber(d),CGDisplayIsBuiltin(d),CGDisplayGammaTableCapacity(d),r.n,ok?peak(&r):-1);
    }
    return count ? 0 : 1;
}

static CGDirectDisplayID target(void) {
    CGDirectDisplayID ids[16], found=0;
    uint32_t count=0;
    if (CGGetActiveDisplayList(16, ids, &count) != kCGErrorSuccess) return 0;
    for (unsigned i=0; i<count; i++) {
        CGDirectDisplayID d=ids[i];
        if (CGDisplayVendorNumber(d)==0x61a9 && CGDisplayModelNumber(d)==0x300b && !CGDisplayIsBuiltin(d)) {
            if (found) return 0; // Ambiguous if a second identical monitor is added.
            found=d;
        }
    }
    return found;
}
static Ramp saved;
static CGDirectDisplayID covered;
static volatile sig_atomic_t quitting;
static void stop(int sig) { (void)sig; quitting=1; }

static bool restore(void) {
    if (!covered) return true;
    CGDirectDisplayID d=covered;
    if (CGDisplayIsOnline(d) && CGDisplayVendorNumber(d)==0x61a9 && CGDisplayModelNumber(d)==0x300b) {
        Ramp check={};
        if (CGSetDisplayTransferByTable(d,saved.n,saved.r,saved.g,saved.b) ||
            !readRamp(d,&check) || peak(&check)<0.01f) {
            CGDisplayRestoreColorSyncSettings();
            if (!readRamp(d,&check) || peak(&check)<0.01f) return false;
        }
    }
    covered=0;
    puts("restored");
    return true;
}

static bool protect(void) {
    CGDirectDisplayID d=target();
    if (covered && covered!=d && !restore()) return false;
    if (!d) return false;
    Ramp now={};
    if (!readRamp(d,&now)) return false;
    if (!covered) {
        if (peak(&now)<0.01f) return false;
        saved=now;
        covered=d;
    } else if (peak(&now)==0) return true;
    static const float zeros[4096]={};
    CGError result=CGSetDisplayTransferByTable(d,now.n,zeros,zeros,zeros);
    if (result || !readRamp(d,&now) || peak(&now)>0.0f) {
        fprintf(stderr,"cannot verify zero output (result=%d peak=%f)\n",result,peak(&now));
        return false;
    }
    puts("output RGB zeroed");
    return true;
}
