import AppKit
import SwiftUI
import Metal
import QuartzCore

struct MonitorFrame {
    let rgba:Data
    let height:Int
    let time:Double
    var width:Int {height*16/9}
}

// Keep the last frame available when switching from an exported movie back to
// editing. Pixels do not participate in SwiftUI's change propagation.
final class MonitorSurface {
    weak var view:MonitorView?
    var last:MonitorFrame?
    var measuredFPS:Int? {view?.measuredFPS}
    func resetStatistics(){view?.resetStatistics()}
    var screenFPS:Int {max(1,view?.window?.screen?.maximumFramesPerSecond ?? NSScreen.main?.maximumFramesPerSecond ?? 60)}
    func show(_ pic:MonitorFrame) {
        last=pic
        view?.show(pic)
    }
    func clear() {
        last=nil
        view?.clearFrame()
        view=nil
    }
}

struct PreviewPanel:NSViewRepresentable {
    let surface:MonitorSurface
    let onStep:(Int,Bool)->Bool
    func makeNSView(context:Context)->MonitorView {
        let v=MonitorView(frame:.zero)
        v.onStep=onStep
        surface.view=v
        return v
    }
    func updateNSView(_ view:MonitorView,context:Context) {
        view.onStep=onStep
        if surface.view !== view {surface.view=view}
        if view.current == nil,let frame=surface.last {view.show(frame)}
    }
}

private final class PresentationMeter {
    private let lock=NSLock()
    private var count=0
    private var fps:Int?
    private var first:CFTimeInterval=0
    var value:Int? {lock.lock();defer{lock.unlock()};return fps}
    func reset(){
        lock.lock();defer{lock.unlock()}
        first=0;count=0;fps=nil
    }
    func record(_ now:CFTimeInterval){
        lock.lock();defer{lock.unlock()}
        guard now>first else {return}
        if first==0 {first=now;return}
        count+=1
        if now-first>=1.0 {
            fps=Int((Double(count)/(now-first)).rounded())
            count=0;first=now
        }
    }
}

private final class MetalBlitter {
    let meter=PresentationMeter()
    let device:MTLDevice
    let queue:MTLCommandQueue
    let pipeline:MTLRenderPipelineState
    let layer=CAMetalLayer()
    let thread=DispatchQueue(label:"local.mairhythm.present",qos:.userInteractive)
    private let lock=NSLock()
    private var pending:MonitorFrame?
    private var busy=false
    private var slots=[MTLTexture?](repeating:nil,count:3)
    private var index=0
    init?(){
        guard let gpu=MTLCreateSystemDefaultDevice(),let commands=gpu.makeCommandQueue() else {return nil}
        device=gpu;queue=commands
        let shader="""
        #include <metal_stdlib>
        using namespace metal;
        struct V { float4 position [[position]]; float2 uv; };
        vertex V screenVertex(uint id [[vertex_id]]) {
            float2 uv = float2((id << 1) & 2, id & 2);
            return V{float4(uv * float2(2,-2) + float2(-1,1),0,1),uv};
        }
        fragment half4 sampleFrame(V v [[stage_in]],texture2d<half> tex [[texture(0)]]) {
            constexpr sampler s(coord::normalized, address::clamp_to_edge, filter::linear);
            return half4(tex.sample(s,v.uv).rgb,1.0h);
        }
        """
        guard let library=try? gpu.makeLibrary(source:shader,options:nil) else {return nil}
        let descriptor=MTLRenderPipelineDescriptor()
        descriptor.vertexFunction=library.makeFunction(name:"screenVertex")
        descriptor.fragmentFunction=library.makeFunction(name:"sampleFrame")
        descriptor.colorAttachments[0].pixelFormat = .bgra8Unorm
        guard let state=try? gpu.makeRenderPipelineState(descriptor:descriptor) else {return nil}
        pipeline=state
        layer.device=gpu
        layer.pixelFormat = .bgra8Unorm
        layer.colorspace=CGColorSpace(name:CGColorSpace.sRGB)
        layer.isOpaque=true
        layer.displaySyncEnabled=true
        layer.maximumDrawableCount=3
        layer.framebufferOnly=true
    }
    // Bound the display queue even when the window is being resized or hidden.
    // A later frame always replaces a stale one that hasn't reached the GPU.
    func submit(_ frame:MonitorFrame) {
        lock.lock()
        pending=frame
        if busy {lock.unlock();return}
        busy=true
        lock.unlock()
        thread.async { [self] in
            while true {
                lock.lock()
                guard let frame=pending else {busy=false;lock.unlock();break}
                pending=nil
                lock.unlock()
                render(frame)
            }
        }
    }
    private func render(_ frame:MonitorFrame) {
        autoreleasepool {
            let width=frame.width,height=frame.height
            guard let drawable=layer.nextDrawable(),let buffer=queue.makeCommandBuffer() else {return}
            index=(index+1)%slots.count
            if slots[index]?.width != width {
                let desc=MTLTextureDescriptor.texture2DDescriptor(pixelFormat:.rgba8Unorm,width:width,height:height,mipmapped:false)
                desc.usage = .shaderRead
                desc.storageMode = .shared
                slots[index]=device.makeTexture(descriptor:desc)
            }
            guard let input=slots[index] else {return}
            frame.rgba.withUnsafeBytes {
                input.replace(region:MTLRegionMake2D(0,0,width,height),mipmapLevel:0,withBytes:$0.baseAddress!,bytesPerRow:width*4)
            }
            let pass=MTLRenderPassDescriptor()
            pass.colorAttachments[0].texture=drawable.texture
            pass.colorAttachments[0].loadAction = .dontCare
            pass.colorAttachments[0].storeAction = .store
            guard let encoder=buffer.makeRenderCommandEncoder(descriptor:pass) else {return}
            encoder.setRenderPipelineState(pipeline)
            encoder.setFragmentTexture(input,index:0)
            encoder.drawPrimitives(type:.triangle,vertexStart:0,vertexCount:3)
            encoder.endEncoding()
            drawable.addPresentedHandler { [meter] d in meter.record(d.presentedTime) }
            buffer.present(drawable)
            buffer.commit()
        }
    }
}

final class MonitorView:NSView {
    private let metal=MetalBlitter()
    var measuredFPS:Int? {metal?.meter.value}
    func resetStatistics(){metal?.meter.reset()}
    private(set) var current:MonitorFrame?
    var onStep:((Int,Bool)->Bool)?
    private var keyMonitor:Any?
    override var acceptsFirstResponder:Bool {true}
    func focusPreview() {window?.makeFirstResponder(self)}
    override func mouseDown(with event:NSEvent) {focusPreview()}
    func clearFrame() {
        current=nil
        onStep=nil
        metal?.meter.reset()
        if metal==nil {layer?.contents=nil}
    }
    func handleArrow(_ event:NSEvent)->Bool {
        guard event.type == .keyDown,event.keyCode==123 || event.keyCode==124,
              event.modifierFlags.intersection([.command,.control,.option,.shift]).isEmpty,
              let window,window.isKeyWindow,event.window===window,
              !isHiddenOrHasHiddenAncestor,window.attachedSheet==nil,NSApp.modalWindow==nil,
              !(window.firstResponder is NSText),!(window.firstResponder is NSControl)
        else {return false}
        return onStep?(event.keyCode==123 ? -1 : 1,event.isARepeat) ?? false
    }
    override init(frame:NSRect){
        super.init(frame:frame)
        layer=metal?.layer ?? CALayer()
        wantsLayer=true
        layer?.contentsGravity = .resizeAspect
    }
    required init?(coder:NSCoder){fatalError()}
    override func layout(){super.layout();resizePixels()}
    override func viewDidChangeBackingProperties(){super.viewDidChangeBackingProperties();resizePixels()}
    override func viewDidMoveToWindow(){
        super.viewDidMoveToWindow()
        if let keyMonitor {NSEvent.removeMonitor(keyMonitor);self.keyMonitor=nil}
        if window != nil {
            keyMonitor=NSEvent.addLocalMonitorForEvents(matching:.keyDown) { [weak self] event in
                self?.handleArrow(event)==true ? nil : event
            }
        }
        resizePixels()
    }
    deinit {if let keyMonitor {NSEvent.removeMonitor(keyMonitor)}}
    private func resizePixels(){
        guard window != nil, bounds.width>0,bounds.height>0 else {return}
        let pixels=convertToBacking(bounds).size
        let size=CGSize(width:pixels.width.rounded(),height:pixels.height.rounded())
        if let metal,metal.layer.drawableSize != size {
            metal.layer.drawableSize=size
            if let current {metal.submit(current)}
        }
    }
    func show(_ frame:MonitorFrame){
        current=frame
        guard frame.rgba.count==frame.width*frame.height*4 else {return}
        if let metal {
            if bounds.width>0 && window != nil {metal.submit(frame)}
        } else if let provider=CGDataProvider(data:frame.rgba as CFData) {
            let cg=CGImage(width:frame.width,height:frame.height,bitsPerComponent:8,bitsPerPixel:32,
                           bytesPerRow:frame.width*4,space:CGColorSpaceCreateDeviceRGB(),
                           bitmapInfo:CGBitmapInfo(rawValue:CGImageAlphaInfo.noneSkipLast.rawValue),
                           provider:provider,decode:nil,shouldInterpolate:true,intent:.defaultIntent)
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            layer?.contents=cg
            CATransaction.commit()
        }
    }
}
