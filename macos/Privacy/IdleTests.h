// Deterministic time, no OS calls, no lock requests.
static bool idleTest(void) {
    if (remoteTimeout != 180.0) return false;
    RemoteIdle t={};
    Connection s={};
    #define STEP(seconds,viewer,input,locked,events,expected) do { \
        Action action=transition(&s,viewer,input); \
        if (applyTimeout(&t,&s,action,locked,seconds,events)!=(expected)) { \
            fprintf(stderr,"idle test failed at line %d\n",__LINE__); return false; \
        } \
    } while(0)
    const double t1=86401+remoteTimeout, reset=88000+remoteTimeout-1;
    STEP(0,0,false,0,0,Hold);
    STEP(86400,0,true,0,1,Hold);
    STEP(86400.5,1,false,0,0,Secure);
    if (completeLock(&s,1)!=Cover) return false;
    STEP(86401,1,false,0,1,Cover);
    STEP(t1-0.01,1,false,0,1,Cover);
    STEP(t1,1,false,0,1,Secure);
    if (completeLock(&s,0)!=Hold || completeLock(&s,1)!=Cover) return false;
    STEP(t1+0.1,1,false,1,1,Cover);
    STEP(87000,1,false,1,1,Cover);
    STEP(88000,1,false,0,2,Cover);
    STEP(reset,1,false,0,3,Cover);
    STEP(reset+remoteTimeout-0.01,1,false,0,3,Cover);
    STEP(reset+remoteTimeout,1,false,0,3,Secure);
    if (completeLock(&s,1)!=Cover) return false;
    STEP(89000,1,false,0,4,Cover);
    STEP(89000+remoteTimeout,1,true,0,5,Secure);
    if (completeLock(&s,1)!=Cover) return false;
    STEP(89001+remoteTimeout,1,false,0,6,Cover);
    STEP(99000,1,false,0,6,Cover);
    STEP(99001,0,false,0,6,Secure);
    if (completeLock(&s,1)!=Reveal) return false;
    STEP(99999,0,false,0,6,Hold);
    STEP(99999.5,1,false,0,0,Secure);
    if (completeLock(&s,1)!=Cover) return false;
    STEP(100000,1,false,0,6,Cover);
    STEP(100000+remoteTimeout-1,0,false,0,6,Secure);
    if (completeLock(&s,1)!=Reveal) return false;
    STEP(100199.5,1,false,0,0,Secure);
    if (completeLock(&s,1)!=Cover) return false;
    STEP(100200,1,false,0,6,Cover);
    STEP(100200+remoteTimeout-0.01,1,false,0,6,Cover);
    STEP(100200+remoteTimeout,1,false,0,6,Secure);
    #undef STEP
    printf("passed: idle %.2f/%.0fs, activity resets, locked wait, unlock, local takeover, local only, session reset\n",remoteTimeout-0.01,remoteTimeout);
    return true;
}
