// Session-scoped helper. The lifetime pipe also closes if the host crashes.
#import "Privacy/Policy.h"
#import <poll.h>
#import <errno.h>

// The host never writes to this pipe. EOF follows synchronous shutdown of
// all WebRTC transports, or termination of the host process itself.
static bool hostEnded(int timeout) {
    struct pollfd fd={.fd=STDIN_FILENO,.events=POLLIN};
    int result;
    do { result=poll(&fd,1,timeout); } while (result<0 && errno==EINTR);
    if (result<=0) return false;
    if (fd.revents&POLLHUP) return true;
    char byte;
    return (fd.revents&POLLIN) && read(STDIN_FILENO,&byte,1)==0;
}

int main(int argc,const char **argv) {
    if (argc==2 && !strcmp(argv[1],"--self-test")) return lifecycleTest()?0:1;
    if (argc==2 && !strcmp(argv[1],"--probe")) {
        @autoreleasepool {
            printf("idle=%.0fs lockAvailable=%d locked=%d devices=%lu\n",remoteTimeout,!!lockFunction(),lockState(),(unsigned long)deviceCounts().count);
            return probe();
        }
    }
    if (argc!=2 || strcmp(argv[1],"--session")) return 64;
    @autoreleasepool {
        int reply=dup(STDOUT_FILENO);
        if (reply<0 || dup2(STDERR_FILENO,STDOUT_FILENO)<0) return 1;
        signal(SIGPIPE,SIG_IGN);
        signal(SIGTERM,stop); signal(SIGINT,stop); signal(SIGHUP,stop);
        if (viewerState()!=0 || lockState()!=1 || !target()) return 1;
        Connection state={};
        RemoteIdle timer={};
        NSDictionary *previous=deviceCounts();
        PointerFilter filter={.previous=mouseCounters()};
        bool ready=false, localReported=false;
        while (!hostEnded(0)) {
            @autoreleasepool {
                Intent intent=Ignore;
                if (!state.local) {
                    NSDictionary *now=deviceCounts();
                    intent=localIntent(previous,now,&filter);
                    previous=now;
                    if (intent!=Ignore) filter=(PointerFilter){};
                }
                Action next=transition(&state,1,intent!=Ignore || quitting);
                if (state.local && lockState()!=1) {
                    state.pending=true;
                    next=Secure;
                }
                performAction(&state,remotePolicy(&timer,&state,next));
                if (state.local && !state.pending && !localReported && lockState()==1) {
                    // L means locked and still covered. Do not reveal on send.
                    if (write(reply,"L",1)!=1) { usleep(25000); continue; }
                    localReported=true;
                }
                if (!state.local && !state.pending) {
                    Ramp ramp={};
                    if (!covered || !readRamp(covered,&ramp) || peak(&ramp)!=0) {
                        quitting=1; // lock and drain the host on a failed cover
                        continue;
                    }
                    if (!ready) {
                        if (lockState()!=1 || write(reply,"R",1)!=1) { quitting=1; continue; }
                        ready=true;
                    }
                }
                if (hostEnded(25)) break;
            }
        }
        close(reply);
        // Never use a lock observation from before transport teardown.
        // Recheck immediately before restoring even on a normal disconnect.
        state.active=false;
        state.pending=true;
        while (state.pending) {
            performAction(&state,Secure);
            if (state.pending) usleep(50000);
        }
        return ready ? 0 : 1;
    }
}
