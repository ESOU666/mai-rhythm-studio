// Composite a 2x premultiplied RGBA playfield over opaque RGBA. Sampling
// phases come from the actual Skia canvas, in sixteenths of a source pixel.
#include <cstdint>
#if defined(__aarch64__)
#include <arm_neon.h>

namespace {
inline uint16x8_t pair(uint8x8_t l,uint8x8_t r,uint8x8_t x) {
    return vmlal_u8(vmull_u8(l,vsub_u8(vdup_n_u8(16),x)),r,x);
}

inline uint8x8_t sample(uint8x8_t tl,uint8x8_t tr,uint8x8_t bl,uint8x8_t br,
                        uint8x8_t x,unsigned y) {
    auto top=pair(tl,tr,x),bottom=pair(bl,br,x);
    return vshrn_n_u16(vmlaq_n_u16(vmulq_n_u16(top,16-y),bottom,y),8);
}

inline uint8x8_t attenuate(uint8x8_t dst,uint8x8_t inverse) {
    // Rounded division by 255, including both transparent and opaque endpoints.
    auto n=vmlal_u8(vdupq_n_u16(128),dst,inverse);
    return vshrn_n_u16(vaddq_u16(n,vshrq_n_u16(n,8)),8);
}
}
#endif

extern "C" void composite_rgba_2x(const uint8_t *src,int side,uint8_t *dst,
                                  int stride,const uint8_t *wx,const uint8_t *wy) {
    if(!src || !dst || !wx || !wy || side<1 || side>4096 || stride<4*side)return;
    for(int row=0;row<side;++row) {
        const auto *a=src+row*side*16;
        const auto *b=a+side*8;
        auto *out=dst+row*stride;
        unsigned y=wy[row];
        int j=0;
#if defined(__aarch64__)
        constexpr uint8x16_t alpha={3,3,3,3,7,7,7,7,11,11,11,11,15,15,15,15};
        for(;j+4<=side;j+=4) {
            auto top=vld2q_u32(reinterpret_cast<const uint32_t*>(a+j*8));
            auto bottom=vld2q_u32(reinterpret_cast<const uint32_t*>(b+j*8));
            auto bits=vorrq_u32(vorrq_u32(top.val[0],top.val[1]),
                                vorrq_u32(bottom.val[0],bottom.val[1]));
            if(!vmaxvq_u32(bits))continue;
            auto tl=vreinterpretq_u8_u32(top.val[0]),tr=vreinterpretq_u8_u32(top.val[1]);
            auto bl=vreinterpretq_u8_u32(bottom.val[0]),br=vreinterpretq_u8_u32(bottom.val[1]);
            auto x=vld1q_u8(wx+j*4);
            auto lo=sample(vget_low_u8(tl),vget_low_u8(tr),vget_low_u8(bl),vget_low_u8(br),vget_low_u8(x),y);
            auto hi=sample(vget_high_u8(tl),vget_high_u8(tr),vget_high_u8(bl),vget_high_u8(br),vget_high_u8(x),y);
            auto rgba=vcombine_u8(lo,hi);
            auto inv=vqtbl1q_u8(vmvnq_u8(rgba),alpha);
            auto bg=vld1q_u8(out+j*4);
            auto l=attenuate(vget_low_u8(bg),vget_low_u8(inv));
            auto r=attenuate(vget_high_u8(bg),vget_high_u8(inv));
            vst1q_u8(out+j*4,vqaddq_u8(rgba,vcombine_u8(l,r)));
        }
#endif
        for(;j<side;++j) {
            unsigned x=wx[j*4];
            auto channel=[&](int k){
                int i=j*8+k;
                return (((16-x)*a[i]+x*a[i+4])*(16-y)+((16-x)*b[i]+x*b[i+4])*y)>>8;
            };
            unsigned inv=255-channel(3);
            for(int k=0;k<4;++k) {
                auto &v=out[j*4+k];
                unsigned result=channel(k)+(v*inv+127)/255;
                v=result>255 ? 255 : result;
            }
        }
    }
}
