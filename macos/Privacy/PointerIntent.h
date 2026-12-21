#pragma once
#import <CoreGraphics/CoreGraphics.h>

// The filter lives only for one remote session, sampled every 25 ms.
typedef struct { bool direct, bluetooth; } InputDelta;
typedef struct { uint64_t motion, button; } MouseCounters;
typedef enum { Ignore, DirectInput, ClickOrScroll, DeliberateMotion } Intent;
typedef struct {
    MouseCounters previous;
    double lastReport, lastButton;
    double began, lastMotion;
    unsigned samples;
    CGPoint anchor;
} PointerFilter;

static Intent classifyInput(PointerFilter *f,InputDelta d,MouseCounters c,
                            double now,bool valid,CGPoint point) {
    MouseCounters old=f->previous;
    f->previous=c;
    if (d.direct) return DirectInput;
    if (c.motion<old.motion || c.button<old.button) {
        *f=(PointerFilter){.previous=c};
        return Ignore;
    }
    // The HID service and Quartz update independently. Allow one sample
    // of skew for a deliberate button press, drag or wheel action.
    bool button=c.button>old.button;
    if (d.bluetooth) f->lastReport=now;
    if (button) f->lastButton=now;
    if ((d.bluetooth && f->lastButton>0 && now-f->lastButton<=0.040) ||
        (button && f->lastReport>0 && now-f->lastReport<=0.040)) return ClickOrScroll;

    if (f->samples && (now-f->lastMotion>0.100 || now-f->began>0.320 ||
                       (c.motion>old.motion && !d.bluetooth))) {
        f->samples=0;
        f->anchor=CGPointZero;
    }
    if (!d.bluetooth || c.motion==old.motion || !valid) return Ignore;
    if (!f->samples) {
        f->anchor=point;
        f->began=now;
    }
    f->samples++;
    f->lastMotion=now;
    // Net travel rejects a sensor oscillating back and forth. Two samples
    // suffice for a fast sweep. Small movement needs sustained direction.
    double travel=hypot(point.x-f->anchor.x,point.y-f->anchor.y);
    if ((f->samples>=2 && travel>=40) ||
        (f->samples>=3 && travel>=14) ||
        (f->samples>=5 && travel>=8)) return DeliberateMotion;
    return Ignore;
}
