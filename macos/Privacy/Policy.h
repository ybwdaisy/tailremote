#import "Panel.h"
#import "LocalInput.h"
#import "SessionLock.h"
#import "RemoteIdle.h"
#import "IdleTests.h"
#import "PointerTests.h"
static bool lifecycleTest(void) {
    Connection state={};
    if (!pointerTests()) return false;
    if (transition(&state,0,true)!=Hold || transition(&state,1,false)!=Secure ||
        completeLock(&state,0)!=Hold || transition(&state,1,false)!=Secure ||
        completeLock(&state,1)!=Cover || transition(&state,1,false)!=Cover) return false;
    if (transition(&state,1,true)!=Secure || completeLock(&state,0)!=Hold ||
        completeLock(&state,-1)!=Hold || transition(&state,1,true)!=Secure ||
        completeLock(&state,1)!=Cover) return false;
    for (int i=0;i<100;i++) if (transition(&state,1,true)!=Cover) return false;
    if (transition(&state,0,false)!=Secure || completeLock(&state,1)!=Reveal ||
        transition(&state,0,true)!=Hold) return false;
    if (transition(&state,1,false)!=Secure || completeLock(&state,1)!=Cover ||
        transition(&state,0,false)!=Secure ||
        transition(&state,0,false)!=Secure || completeLock(&state,0)!=Hold ||
        completeLock(&state,1)!=Reveal || transition(&state,0,false)!=Hold) return false;
    if (transition(&state,1,true)!=Secure || transition(&state,0,false)!=Secure ||
        transition(&state,1,false)!=Secure || completeLock(&state,1)!=Cover) return false;
    for (int i=0;i<4;i++) if (transition(&state,-1,false)!=Cover) return false;
    if (transition(&state,-1,false)!=Secure || completeLock(&state,1)!=Reveal) return false;
    puts("passed: first connection lock, local takeover, last viewer left, failed lock, no relock loop, reconnect, signal loss");
    return idleTest();
}

static void performAction(Connection *s,Action next) {
    static NSTimeInterval retry=0;
    if (next==Cover) { protect(); return; }
    if (next!=Secure) return;
    if (lockState()!=1) {
        if (!covered) protect();
        NSTimeInterval now=NSProcessInfo.processInfo.systemUptime;
        if (now>=retry) {
            retry=now+1;
            LockCall lock=lockFunction();
            if (lock) lock();
        }
    }
    int status=lockState();
    if (status!=1) { protect(); return; }
    retry=0;
    Action done=completeLock(s,status);
    if (done==Cover) protect();
    if (done==Reveal) {
        puts("macOS lock confirmed");
        if (!restore()) s->pending=true;
    }
}
