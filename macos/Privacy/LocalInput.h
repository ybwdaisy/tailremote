#import <IOKit/IOKitLib.h>
#import <CoreGraphics/CoreGraphics.h>
#import "PointerIntent.h"
// Quartz input alone is never sufficient. Only devices enumerated from
// physical HID transports can supply the second half of the evidence.
static NSSet<NSNumber *> *bluetoothPointers;
static id regValue(io_registry_entry_t node, CFStringRef key) {
    return CFBridgingRelease(IORegistryEntryCreateCFProperty(node,key,NULL,0));
}
static NSDictionary<NSNumber *,NSNumber *> *findDevices(void) {
    io_iterator_t it=0;
    if (IOServiceGetMatchingServices(kIOMainPortDefault,IOServiceMatching("IOHIDEventService"),&it)!=KERN_SUCCESS) return nil;
    NSMutableSet *pointers=[NSMutableSet set];
    NSMutableDictionary *result=[NSMutableDictionary dictionary];
    io_registry_entry_t dev;
    while ((dev=IOIteratorNext(it))) {
        int page=[regValue(dev,CFSTR("PrimaryUsagePage")) intValue];
        int usage=[regValue(dev,CFSTR("PrimaryUsage")) intValue];
        if ((page==1 && (usage==6 || usage==2 || usage==1 || usage==7)) || (page==13 && usage==5)) {
            NSString *t=regValue(dev,CFSTR("Transport"));
            io_iterator_t clients=0;
            if (([t isEqual:@"USB"] || [t isEqual:@"Bluetooth"] || [t isEqual:@"Bluetooth Low Energy"] || [t isEqual:@"SPI"]) &&
                IORegistryEntryGetChildIterator(dev,kIOServicePlane,&clients)==KERN_SUCCESS) {
                io_registry_entry_t node;
                while ((node=IOIteratorNext(clients))) {
                    uint64_t ident=0;
                    NSDictionary *stats=regValue(node,CFSTR("DebugState"));
                    NSNumber *count=stats[@"EnqueueEventCount"];
                    if ([count isKindOfClass:[NSNumber class]] && !IORegistryEntryGetRegistryEntryID(node,&ident)) {
                        if (page==1 && (usage==1 || usage==2) &&
                            ([t isEqual:@"Bluetooth"] || [t isEqual:@"Bluetooth Low Energy"]))
                            [pointers addObject:@(ident)];
                        result[@(ident)]=@(node);
                        IOObjectRetain(node);
                    }
                    IOObjectRelease(node);
                }
                IOObjectRelease(clients);
            }
        }
        IOObjectRelease(dev);
    }
    IOObjectRelease(it);
    bluetoothPointers=[pointers copy];
    return result;
}
static NSDictionary *deviceCounts(void) {
    static NSDictionary *nodes;
    static NSTimeInterval refresh;
    NSTimeInterval now=NSProcessInfo.processInfo.systemUptime;
    if (!nodes || now>=refresh) {
        NSDictionary *fresh=findDevices();
        if (fresh) {
            for (NSNumber *node in nodes.allValues) IOObjectRelease(node.unsignedIntValue);
            nodes=fresh;
        }
        refresh=now+1;
    }
    NSMutableDictionary *counts=[NSMutableDictionary dictionary];
    for (NSNumber *ident in nodes) {
        NSDictionary *stats=regValue([nodes[ident] unsignedIntValue],CFSTR("DebugState"));
        NSNumber *n=stats[@"EnqueueEventCount"];
        if (n) counts[ident]=n;
        else refresh=0;
    }
    return counts;
}
static InputDelta physicalDelta(NSDictionary *previous,NSDictionary *current,NSSet *pointers) {
    InputDelta delta={};
    for (NSNumber *key in current) {
        NSNumber *prior=previous[key];
        uint64_t count=[current[key] unsignedLongLongValue];
        // Initial sample, hot-plug and reset are baselines, never gestures.
        if (!prior || count<=prior.unsignedLongLongValue) continue;
        if ([pointers containsObject:key]) delta.bluetooth=true;
        else delta.direct=true;
    }
    return delta;
}

static MouseCounters mouseCounters(void) {
    const CGEventSourceStateID hid=kCGEventSourceStateHIDSystemState;
    return (MouseCounters){
        .motion=CGEventSourceCounterForEventType(hid,kCGEventMouseMoved),
        .button=(uint64_t)CGEventSourceCounterForEventType(hid,kCGEventLeftMouseDown)
               +CGEventSourceCounterForEventType(hid,kCGEventRightMouseDown)
               +CGEventSourceCounterForEventType(hid,kCGEventOtherMouseDown)
               +CGEventSourceCounterForEventType(hid,kCGEventLeftMouseDragged)
               +CGEventSourceCounterForEventType(hid,kCGEventRightMouseDragged)
               +CGEventSourceCounterForEventType(hid,kCGEventOtherMouseDragged)
               +CGEventSourceCounterForEventType(hid,kCGEventScrollWheel)
    };
}

static Intent localIntent(NSDictionary *previous,NSDictionary *current,PointerFilter *filter) {
    InputDelta delta=physicalDelta(previous,current,bluetoothPointers);
    MouseCounters counters=mouseCounters();
    double now=NSProcessInfo.processInfo.systemUptime;
    CGPoint point=CGPointZero;
    bool valid=false;
    // Sample only on a matching Bluetooth movement. No event tap, raw
    // input stream, stored path or coordinate logging.
    if (delta.bluetooth && counters.motion>filter->previous.motion) {
        CGEventRef sample=CGEventCreate(NULL);
        if (sample) {
            point=CGEventGetLocation(sample);
            valid=isfinite(point.x) && isfinite(point.y);
            CFRelease(sample);
        }
    }
    return classifyInput(filter,delta,counters,now,valid,point);
}
