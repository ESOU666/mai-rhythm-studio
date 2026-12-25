// Stereo float32 / 48 kHz. The live player and offline exporter share the
// same pitch-preserving processor and cumulative input sample positions.
#include <cassert>
#include <cstdint>
#include "signalsmith-stretch.h"

namespace {
constexpr int block=4096;
struct Tempo {
    signalsmith::stretch::SignalsmithStretch<float> engine{42};
    float in[2][block*4], out[2][block];
    double rate;
    int ahead;
    int64_t pos=0;
    explicit Tempo(double r) : rate(r) {
        engine.configure(2,2048,384);
        ahead=engine.outputSeekLength(float(r));
    }
    int64_t input(int64_t i) const { return std::llround(i*rate); }
    int needed(int n) const {
        return (pos==0 ? ahead : 0) + int(input(pos+n)-input(pos));
    }
    template<class Read>
    void run(Read read, float *dest, int n) {
        auto feed=[&](int count) {
            for(int k=0;k<count;++k)
                for(int c=0;c<2;++c) in[c][k]=read(c);
        };
        if (pos==0) {
            feed(ahead);
            engine.outputSeek(in,ahead);
        }
        int take=int(input(pos+n)-input(pos));
        feed(take);
        engine.process(in,take,out,n);
        for(int k=0;k<n;++k) for(int c=0;c<2;++c)
            dest[k*2+c]=out[c][k];
        pos+=n;
    }
};
bool valid(double rate){return std::isfinite(rate) && rate>=.25 && rate<=4.;}
}

extern "C" int stretch_music(const float *src,int64_t frames,int64_t start,
                             float *dest,int64_t count,double rate){
    if(!src || !dest || !valid(rate) || frames<0 || count<1) return 1;
    try {
        Tempo tempo(rate);
        if(tempo.ahead>block*4) return 2;
        int64_t cursor=start;
        auto read=[&](int c){
            float v=(cursor>=0 && cursor<frames) ? src[cursor*2+c] : 0.f;
            if(c==1) ++cursor;
            return v;
        };
        while(tempo.pos<count)
            tempo.run(read,dest+tempo.pos*2,int(std::min<int64_t>(block,count-tempo.pos)));
        return 0;
    } catch(...) {return 4;}
}

extern "C" void *tempo_create(double rate) {
    if (!valid(rate)) return nullptr;
    try {return new Tempo(rate);} catch(...) {return nullptr;}
}
extern "C" void tempo_delete(void *p) {delete static_cast<Tempo *>(p);}
extern "C" int tempo_needed(void *p,int n) {
    auto *t=static_cast<Tempo *>(p);
    if(!t || n<1 || n>block || t->ahead>block*4) return -1;
    return t->needed(n);
}
extern "C" int tempo_push(void *p,const float *src,int available,float *dst,int n) {
    if(!src || !dst || available<0 || available!=tempo_needed(p,n)) return 1;
    try {
        static_cast<Tempo *>(p)->run([&](int){return *src++;},dst,n);
        return 0;
    } catch(...) {return 2;}
}
