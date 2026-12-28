import AppKit
import SwiftUI
import Metal
import QuartzCore

struct MonitorFrame {
    let rgba:Data
    let height:Int
    let time:Double
    var texture:MTLTexture?
    var width:Int {height*16/9}
    func drawableSize(for pixels:CGSize)->CGSize {
        // Above source resolution let the window compositor scale once.
        // Retain all source pixels without writing a larger intermediate.
        if pixels.width>=CGFloat(width) && pixels.height>=CGFloat(height) {
            return CGSize(width:width,height:height)
        }
        return CGSize(width:pixels.width.rounded(),height:pixels.height.rounded())
    }
}

// Keep the last frame available when switching from an exported movie back to
// editing. Pixels do not participate in SwiftUI's change propagation.
final class MonitorSurface {
    weak var view:MonitorView? {
        didSet {if view !== oldValue {onViewChange?()}}
    }
    var onViewChange:(()->Void)?
    var last:MonitorFrame?
    var measuredFPS:Int? {view?.measuredFPS}
    func resetStatistics(){view?.resetStatistics()}
    var occluded:Bool {
        // SwiftUI briefly detaches the surface while switching full screen.
        guard let view,let window=view.window else {return false}
        return window.isMiniaturized || !window.occlusionState.contains(.visible) || view.isHiddenOrHasHiddenAncestor
    }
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

// Let Metal allocate an on-screen target before the audio clock selects a
// frame. A separate refresh timer followed by nextDrawable() can block for
// more than a refresh interval, particularly on a large Retina display.
@available(macOS 14.0,*)
final class PreviewMetalLink:NSObject,CAMetalDisplayLinkDelegate {
    private weak var view:MonitorView?
    private let link:CAMetalDisplayLink
    private var tick:(()->Void)?
    private var dirty=false

    init(view:MonitorView,layer:CAMetalLayer){
        self.view=view
        link=CAMetalDisplayLink(metalLayer:layer)
        super.init()
        link.isPaused=true
        link.delegate=self
        link.preferredFrameLatency=2
        link.add(to:.main,forMode:.common)
    }
    func start(fps:Int,tick:@escaping ()->Void){
        self.tick=tick
        let hz=Float(fps)
        link.preferredFrameRateRange=CAFrameRateRange(minimum:hz,maximum:hz,preferred:hz)
        // SwiftUI can bind the new full-screen view before it is laid out.
        // Its first redraw resumes the link once the drawable has a size.
        link.isPaused=view?.canPresent != true
    }
    func stop(){
        tick=nil
        if !dirty {link.isPaused=true}
    }
    // Once a layer has a CAMetalDisplayLink, even paused seeks and resizes
    // must obtain a target through that link. Never call nextDrawable on it.
    func redraw(){
        dirty=true
        if link.isPaused {link.isPaused=false}
    }
    func metalDisplayLink(_ link:CAMetalDisplayLink,needsUpdate update:CAMetalDisplayLink.Update){
        guard let view,view.canPresent else {link.isPaused=true;return}
        tick?()
        if dirty {
            dirty=false
            view.presentCurrent(to:update.drawable)
        }
        if tick==nil {link.isPaused=true}
    }
    deinit {link.invalidate()}
}

struct PreviewPanel:NSViewRepresentable {
    let surface:MonitorSurface
    let onPracticeKey:(UInt16)->Bool
    let onStep:(Int,Bool)->Bool
    func makeNSView(context:Context)->MonitorView {
        let v=MonitorView(frame:.zero)
        v.onPracticeKey=onPracticeKey
        v.onStep=onStep
        surface.view=v
        return v
    }
    func updateNSView(_ view:MonitorView,context:Context) {
        view.onPracticeKey=onPracticeKey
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

// Full screen replaces the NSView and its layer, but the compiled pipeline
// is immutable and can be shared by all the views on the default device.
private final class PreviewPipeline {
    static let shared=PreviewPipeline()
    let device:MTLDevice
    let pipeline:MTLRenderPipelineState
    private init?(){
        guard let gpu=MTLCreateSystemDefaultDevice() else {return nil}
        device=gpu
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
        guard let shared=PreviewPipeline.shared,let commands=shared.device.makeCommandQueue() else {return nil}
        device=shared.device
        pipeline=shared.pipeline
        queue=commands
        layer.device=device
        layer.pixelFormat = .bgra8Unorm
        layer.magnificationFilter = .linear
        layer.colorspace=CGColorSpace(name:CGColorSpace.sRGB)
        layer.isOpaque=true
        layer.displaySyncEnabled=true
        layer.maximumDrawableCount=3
        layer.framebufferOnly=true
    }
    // Bound the display queue even when the window is being resized or hidden.
    // A later frame always replaces a stale one that hasn't reached the GPU.
    func submit(_ frame:MonitorFrame,to target:CAMetalDrawable?=nil) {
        if let target {
            render(frame,to:target)
            return
        }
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
    private func render(_ frame:MonitorFrame,to target:CAMetalDrawable?=nil) {
        autoreleasepool {
            let width=frame.width,height=frame.height
            guard let drawable=target ?? layer.nextDrawable(),let buffer=queue.makeCommandBuffer() else {return}
            let input:MTLTexture
            if let shared=frame.texture,shared.device.registryID==device.registryID,
               shared.width==width,shared.height==height {
                input=shared
                // Holding the Data lease until GPU completion prevents the
                // worker from writing the next frame into a texture in use.
                buffer.addCompletedHandler { [lease=frame.rgba] _ in withExtendedLifetime(lease){} }
            } else {
                index=(index+1)%slots.count
                if slots[index]?.width != width {
                    let desc=MTLTextureDescriptor.texture2DDescriptor(pixelFormat:.rgba8Unorm,width:width,height:height,mipmapped:false)
                    desc.usage = .shaderRead
                    desc.storageMode = .shared
                    slots[index]=device.makeTexture(descriptor:desc)
                }
                guard let copy=slots[index] else {return}
                frame.rgba.withUnsafeBytes {
                    copy.replace(region:MTLRegionMake2D(0,0,width,height),mipmapLevel:0,withBytes:$0.baseAddress!,bytesPerRow:width*4)
                }
                input=copy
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
    private var displaySource:NSObject?
    @available(macOS 14.0,*)
    var metalLink:PreviewMetalLink? {displaySource as? PreviewMetalLink}
    fileprivate var canPresent:Bool {
        window != nil && bounds.width>0 && bounds.height>0
    }
    fileprivate func presentCurrent(to target:CAMetalDrawable){
        if let current {metal?.submit(current,to:target)}
    }
    private func redraw(){
        guard let current,canPresent else {return}
        if #available(macOS 14.0,*) {metalLink?.redraw()}
        else {metal?.submit(current)}
    }
    var measuredFPS:Int? {metal?.meter.value}
    func resetStatistics(){metal?.meter.reset()}
    private(set) var current:MonitorFrame?
    var onStep:((Int,Bool)->Bool)?
    var onPracticeKey:((UInt16)->Bool)?
    private var keyMonitor:Any?
    override var acceptsFirstResponder:Bool {true}
    func focusPreview() {window?.makeFirstResponder(self)}
    override func mouseDown(with event:NSEvent) {focusPreview()}
    func clearFrame() {
        current=nil
        onStep=nil
        onPracticeKey=nil
        metal?.meter.reset()
        if metal==nil {layer?.contents=nil}
    }
    func handleArrow(_ event:NSEvent)->Bool {
        guard event.type == .keyDown,
              event.modifierFlags.intersection([.command,.control,.option,.shift]).isEmpty,
              let window,window.isKeyWindow,event.window===window,
              !isHiddenOrHasHiddenAncestor,window.attachedSheet==nil,NSApp.modalWindow==nil,
              !(window.firstResponder is NSText),!(window.firstResponder is NSControl)
        else {return false}
        if event.keyCode != 123 && event.keyCode != 124 {
            return !event.isARepeat && onPracticeKey?(event.keyCode)==true
        }
        return onStep?(event.keyCode==123 ? -1 : 1,event.isARepeat) ?? false
    }
    override init(frame:NSRect){
        super.init(frame:frame)
        layer=metal?.layer ?? CALayer()
        wantsLayer=true
        layer?.contentsGravity = .resizeAspect
        if #available(macOS 14.0,*),let metal {
            displaySource=PreviewMetalLink(view:self,layer:metal.layer)
        }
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
        guard canPresent,let current else {return}
        let pixels=convertToBacking(bounds).size
        let size=current.drawableSize(for:pixels)
        if let metal,metal.layer.drawableSize != size {
            metal.layer.drawableSize=size
            redraw()
        }
    }
    func show(_ frame:MonitorFrame){
        guard frame.rgba.count==frame.width*frame.height*4 else {return}
        let resolutionChanged=current?.height != frame.height
        current=frame
        if metal != nil {
            if resolutionChanged {resizePixels()}
            redraw()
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
