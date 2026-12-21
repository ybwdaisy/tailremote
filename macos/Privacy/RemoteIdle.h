#import <CoreGraphics/CoreGraphics.h>
#import <time.h>

// Only unlocked remote sessions have a deadline.
static const double remoteTimeout=180.0;

typedef struct {
    double deadline;
    uint64_t events;
} RemoteIdle;

// TailRemote posts Quartz input events. Use counts, never the key values or
// pointer coordinates. Do not use IOPM wake requests or video/network traffic.
static uint64_t sessionEvents(void) {
    static const CGEventType kinds[]={
        kCGEventKeyDown,kCGEventKeyUp,kCGEventFlagsChanged,
        kCGEventMouseMoved,kCGEventScrollWheel,
        kCGEventLeftMouseDown,kCGEventLeftMouseUp,kCGEventLeftMouseDragged,
        kCGEventRightMouseDown,kCGEventRightMouseUp,kCGEventRightMouseDragged,
        kCGEventOtherMouseDown,kCGEventOtherMouseUp,kCGEventOtherMouseDragged
    };
    uint64_t count=0;
    for (size_t i=0;i<sizeof(kinds)/sizeof(*kinds);i++)
        count+=CGEventSourceCounterForEventType(kCGEventSourceStateCombinedSessionState,kinds[i]);
    return count;
}

static Action applyTimeout(RemoteIdle *timer,Connection *s,Action action,
                           int locked,double now,uint64_t events) {
    if (!s->active || s->local || s->pending || action!=Cover || locked==1) {
        *timer=(RemoteIdle){};
        return action;
    }
    if (!timer->deadline || timer->events!=events) {
        timer->deadline=now+remoteTimeout;
        timer->events=events;
    }
    if (now<timer->deadline) return Cover;
    *timer=(RemoteIdle){};
    s->pending=true; // completeLock keeps the panel covered during a live session.
    return Secure;
}

static Action remotePolicy(RemoteIdle *timer,Connection *s,Action action) {
    if (action!=Cover) {
        *timer=(RemoteIdle){};
        return action;
    }
    double now=clock_gettime_nsec_np(CLOCK_MONOTONIC)/1e9;
    return applyTimeout(timer,s,action,lockState(),now,sessionEvents());
}
