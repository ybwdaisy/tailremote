#import <dlfcn.h>

// macOS has no public session-lock call. Resolve the login framework at runtime.
// Its return code is NOT evidence that the desktop has been secured.
typedef int (*LockCall)(void);
static LockCall lockFunction(void) {
    static LockCall fn;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        void *handle=dlopen("/System/Library/PrivateFrameworks/login.framework/Versions/Current/login", RTLD_LAZY|RTLD_LOCAL);
        if (handle) fn=(LockCall)dlsym(handle,"SACLockScreenImmediate");
    });
    return fn;
}
static int lockState(void) {
    NSDictionary *s=CFBridgingRelease(CGSessionCopyCurrentDictionary());
    if (!s) return -1;
    return [s[@"CGSSessionScreenIsLocked"] boolValue] ? 1 : 0;
}

typedef struct {
    bool active, local, pending;
    unsigned errors;
} Connection;
typedef enum { Hold, Cover, Secure, Reveal } Action;

static Action transition(Connection *s, int viewer, bool input) {
    if (viewer>=0) s->errors=0;
    if (viewer==1) {
        // Gate the observed 0 -> 1 edge once. Further polls must not
        // re-lock a desktop that the remote user just authenticated.
        if (!s->active) s->pending=true;
        s->active=true;
    } else if (s->active && (viewer==0 || ++s->errors>=5)) {
        // The parent closes the lifetime pipe only after the last transport closes.
        s->active=false;
        s->local=false;
        s->pending=true;
    }
    if (input && s->active && !s->local) {
        s->local=true;
        s->pending=true;
    }
    if (s->pending) return Secure;
    if (s->active) return Cover;
    return Hold;
}

// Only a positive OS lock observation can release the privacy cover.
// A new remote connection during a pending lock keeps the cover in place.
static Action completeLock(Connection *s,int status) {
    if (!s->pending || status!=1) return Hold;
    s->pending=false;
    // Local takeover keeps the cover until the host has killed every session.
    return s->active ? Cover : Reveal;
}
