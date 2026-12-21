static bool pointerTests(void) {
    #define CHECK(x) do { if (!(x)) { fprintf(stderr,"pointer test failed at %d\n",__LINE__); return false; } } while(0)
    NSDictionary *before=@{@1:@10,@2:@10};
    NSSet *bt=[NSSet setWithObject:@2];
    InputDelta initial=physicalDelta(nil,before,bt);
    CHECK(!initial.direct && !initial.bluetooth);
    InputDelta reset=physicalDelta(before,@{@1:@2,@2:@0,@3:@250},bt);
    CHECK(!reset.direct && !reset.bluetooth);
    InputDelta key=physicalDelta(before,@{@1:@11,@2:@10},bt);
    InputDelta mouse=physicalDelta(before,@{@1:@10,@2:@11},bt);
    CHECK(key.direct && !key.bluetooth && mouse.bluetooth && !mouse.direct);
    PointerFilter f={};
    InputDelta none={};
    #define STEP(delta,t,m,b,x) classifyInput(&f,delta,(MouseCounters){m,b},100+(t),true,CGPointMake(x,10))
    CHECK(STEP(key,0,0,0,0)==DirectInput);
    CHECK(STEP(mouse,0.01,0,0,0)==Ignore);
    CHECK(STEP(mouse,0.02,0,1,0)==ClickOrScroll);
    f=(PointerFilter){};
    CHECK(STEP(none,0,1,1,0)==Ignore);
    CHECK(STEP(mouse,0.025,1,1,0)==ClickOrScroll);
    f=(PointerFilter){};
    CHECK(STEP(mouse,0,0,0,0)==Ignore);
    CHECK(STEP(none,0.025,0,1,0)==ClickOrScroll);
    f=(PointerFilter){};
    for (int i=0;i<100;i++) CHECK(STEP(none,i*0.025,i,i,i*50)==Ignore);
    f=(PointerFilter){};
    for (int i=0;i<400;i++) CHECK(STEP(mouse,i*0.025,i*3,0,10+(i%2)*3)==Ignore);
    f=(PointerFilter){};
    CHECK(STEP(mouse,0,9,0,1)==Ignore);
    CHECK(STEP(mouse,0.15,12,0,80)==Ignore);
    CHECK(STEP(none,0.18,13,0,140)==Ignore);
    CHECK(STEP(mouse,0.2,14,0,150)==Ignore);
    CHECK(STEP(mouse,0.225,17,0,205)==DeliberateMotion);
    f=(PointerFilter){};
    CHECK(STEP(mouse,0,1,0,0)==Ignore);
    CHECK(STEP(mouse,0.025,4,0,7)==Ignore);
    CHECK(STEP(mouse,0.050,7,0,14)==DeliberateMotion);
    f=(PointerFilter){};
    for (int i=0;i<4;i++) CHECK(STEP(mouse,0.06*i,i+1,0,2*i)==Ignore);
    CHECK(STEP(mouse,0.240,5,0,8)==DeliberateMotion);
    CHECK(STEP(mouse,0.30,0,0,200)==Ignore);
    CHECK(STEP(mouse,0.33,1,0,200)==Ignore);
    CHECK(STEP(key,0.34,1,0,200)==DirectInput);
    #undef STEP
    #undef CHECK
    puts("passed: physical priority, click/wheel skew, remote-only input, device restart, jitter, short bursts, slow and fast movement");
    return true;
}
