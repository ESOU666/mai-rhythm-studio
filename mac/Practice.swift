import SwiftUI

struct PracticeLoop:Codable,Equatable {
    var a:Double?
    var b:Double?
    var enabled=false
    var hasPoint:Bool {a != nil || b != nil}
    var range:Range<Double>? {
        guard let a,let b,a>=0,b-a>=0.01-1e-9 else {return nil}
        return a..<b
    }
    var active:Range<Double>? {enabled ? range : nil}

    mutating func normalize(duration:Double) {
        a=a.map{min(max(0,$0),duration)}
        b=b.map{min(max(0,$0),duration)}
        if let a,let b,a>b {self.a=b;self.b=a}
        if range==nil {enabled=false}
    }
}

// Bit assignments match studio/notes.py. Only the mask travels on frame
// requests. Export commands use names so they remain readable in a shell.
enum ChartElement:Int,CaseIterable,Identifiable {
    case tap=1,hold=2,slide=4,touch=8,brk=16,guides=32,effects=64
    var id:Int {rawValue}
    var name:String {
        switch self {
        case .tap:return "TAP"
        case .hold:return "HOLD"
        case .slide:return "SLIDE"
        case .touch:return "TOUCH"
        case .brk:return "BREAK"
        case .guides:return "引导线"
        case .effects:return "击打特效"
        }
    }
    var key:String {
        switch self {
        case .guides:return "guides"
        case .effects:return "effects"
        default:return name.lowercased()
        }
    }
    static let notes:[ChartElement]=[.tap,.hold,.slide,.touch,.brk]
    static let noteMask=notes.reduce(0){$0 | $1.rawValue}
    static let allMask=allCases.reduce(0){$0 | $1.rawValue}
}

// Store the input URL, never the temporary maidata.txt inside an unpacked
// archive. The player, decoder, export tasks and fullscreen window are transient.
struct ChartSession:Codable {
    static let key="studio.lastChart.v1"
    var source:URL
    var slot:Int?
    var time:Double
    var audio,art,clip,marks,skin,sounds:URL?
    var layout,mode,adjustment,skip,speed:String
    var countIn:String?
    var clockCount:Int?
    var strict,locked,muted,repeating,excerpt:Bool
    var start,end:String
    var ab:PracticeLoop
    var hidden:Int
    var noteScale,laneScale,hitVolume,answerVolume:Double
    var tapSpeed,touchSpeed,laneSpeed,slideDelay,slideOffset:Double?
    var previewHeight,previewFPS,height,fps:Int

    init(_ m:StudioModel,source:URL,slot:Int?,position:Double) {
        self.source=source;self.slot=slot;time=position
        audio=m.audio;art=m.art;clip=m.clip;marks=m.marks;skin=m.skin;sounds=m.sounds
        layout=m.layout;mode=m.mode
        countIn=m.countIn;clockCount=m.clockCount
        adjustment=Double(m.adjustment)?.isFinite==true ? m.adjustment : "0"
        skip=Double(m.skip)?.isFinite==true ? m.skip : "0"
        speed=m.exportSpeed==nil ? "1.00" : m.exportSpeedText
        strict=m.strict;locked=m.keepNoteSpeed;muted=m.muted;repeating=m.repeatPlayback
        excerpt=m.isExcerpt;start=m.rangeStart;end=m.rangeEnd
        ab=m.practice;hidden=m.hiddenElements
        noteScale=m.noteScale;laneScale=m.laneScale
        hitVolume=m.hitVolume;answerVolume=m.answerVolume
        tapSpeed=m.tapSpeed;touchSpeed=m.touchSpeed;laneSpeed=m.laneSpeed
        slideDelay=m.slideDelay;slideOffset=m.slideOffset
        previewHeight=m.previewHeight;previewFPS=m.previewFPS;height=m.height;fps=m.rate
    }
    func apply(to m:StudioModel)->[String] {
        var missing=[String]()
        func available(_ url:URL?,_ title:String)->URL? {
            guard let url else {return nil}
            guard url.isFileURL,FileManager.default.isReadableFile(atPath:url.path) else {
                missing.append(title)
                return nil
            }
            return url
        }
        m.source=source;m.difficulty=slot ?? 5;m.time=time
        m.audio=available(audio,"音乐");m.art=available(art,"曲绘")
        m.clip=available(clip,"确认视频");m.marks=available(marks,"标注")
        m.skin=available(skin,"皮肤");m.sounds=available(sounds,"音效")
        m.layout=layout;m.mode=(audio != nil && m.audio==nil) ? "auto" : mode
        m.countIn=countIn ?? "auto";m.clockCount=clockCount
        m.adjustment=adjustment;m.skip=skip;m.exportSpeedText=speed
        m.strict=strict;m.keepNoteSpeed=locked;m.muted=muted;m.repeatPlayback=repeating
        m.isExcerpt=excerpt;m.rangeStart=start;m.rangeEnd=end
        m.practice=ab;m.hiddenElements=hidden & ChartElement.allMask
        m.noteScale=noteScale;m.laneScale=laneScale
        m.hitVolume=hitVolume;m.answerVolume=answerVolume
        m.tapSpeed=tapSpeed;m.touchSpeed=touchSpeed;m.laneSpeed=laneSpeed
        m.slideDelay=slideDelay;m.slideOffset=slideOffset
        m.previewHeight=previewHeight;m.previewFPS=previewFPS;m.height=height;m.rate=fps
        return missing
    }
}

private let loopEnd=Color(red:1,green:0.78,blue:0.48)

struct LoopMarkers:View {
    let loop:PracticeLoop
    let duration:Double
    var body:some View {
        if loop.hasPoint && duration>0 {
            Canvas { context,size in
                let unit=max(0,size.width-16)/duration
                let left=8+unit*(loop.a ?? 0)
                let right=8+unit*(loop.b ?? 0)
                if loop.range != nil {
                    context.opacity=loop.enabled ? 1:0.5
                    let bar=CGRect(x:left,y:0,width:max(1,right-left),height:2)
                    context.fill(Path(bar),with:.color(accent))
                }
                // Flags extend away from one another even for a one-beat loop.
                for (point,x,dx,color) in [(loop.a,left,-7.0,accent),(loop.b,right,7.0,loopEnd)] {
                    guard point != nil else {continue}
                    var flag=Path()
                    flag.move(to:CGPoint(x:x,y:0))
                    flag.addLine(to:CGPoint(x:x+dx,y:0))
                    flag.addLine(to:CGPoint(x:x,y:7))
                    flag.closeSubpath()
                    context.fill(flag,with:.color(color))
                }
            }.offset(y:-7).allowsHitTesting(false).accessibilityHidden(true)
        }
    }
}

struct LoopReadout:View {
    let loop:PracticeLoop
    var body:some View {
        HStack(spacing:7) {
            Text("起").foregroundColor(accent)
            Text(loop.a.map(displayTime) ?? "—")
            Image(systemName:"arrow.right").foregroundColor(quiet)
            Text("止").foregroundColor(loopEnd)
            Text(loop.b.map(displayTime) ?? "—")
        }.font(.system(size:12,weight:.medium,design:.monospaced)).fixedSize()
    }
}

struct PracticeControls:View {
    @ObservedObject var m:StudioModel
    @State private var filtering=false
    private var repeating:Bool {m.practice.enabled || m.repeatPlayback}
    private func point(_ start:Bool)->some View {
        let at=start ? m.practice.a : m.practice.b
        let title=start ? "起" : "止"
        let hint=start ? "设为循环起点（[）" : "设为循环终点（]）"
        let color=start ? accent : loopEnd
        return Button {
            m.surface.view?.focusPreview()
            m.markLoop(start)
        } label: {
            Text(title).font(.system(size:12,weight:.semibold))
                .foregroundColor(at==nil ? quiet:color)
                .frame(width:26,height:23)
                .background(at==nil ? Color.white.opacity(0.07):color.opacity(0.17),in:RoundedRectangle(cornerRadius:5))
        }.buttonStyle(.plain)
            .help(hint+(at.map{" · "+displayTime($0)} ?? ""))
            .accessibilityLabel("设为循环"+(start ? "起点" : "终点"))
    }
    var body:some View {
        HStack(spacing:4) {
            point(true)
            point(false)
            Button(action:m.toggleRepeat) {
                Image(systemName:"repeat").foregroundColor(repeating ? accent : quiet)
                    .frame(width:24,height:22).contentShape(Rectangle())
            }.buttonStyle(.plain)
                .accessibilityLabel(repeating ? "关闭循环":"开启循环")
                .help(m.practice.hasPoint ? "开关区间循环（L）" : "循环当前片段或整曲（L）")
            if m.practice.hasPoint {
                Button(action:m.clearLoop){
                    Image(systemName:"xmark").font(.system(size:10,weight:.semibold))
                        .frame(width:18,height:22).foregroundColor(quiet).contentShape(Rectangle())
                }.buttonStyle(.plain).help("清除起止点（\\）").accessibilityLabel("清除起止点")
            }
        }.fixedSize()
        .contextMenu {
            Button("设为循环起点"){m.markLoop(true)}
            Button("设为循环终点"){m.markLoop(false)}
            Button("用作导出片段",action:m.copyLoopToExcerpt).disabled(m.practice.range==nil)
            Button("清除起止点",action:m.clearLoop).disabled(!m.practice.hasPoint)
        }
        .disabled(m.busy || m.info?.ready != true)
        Button {filtering.toggle()} label:{
            Image(systemName:m.hiddenElements==0 ? "line.3.horizontal.decrease.circle" : "line.3.horizontal.decrease.circle.fill")
                .font(.system(size:16)).foregroundColor(m.hiddenElements==0 ? quiet : accent)
                .frame(width:22,height:22).contentShape(Rectangle())
        }.buttonStyle(.plain)
            .accessibilityLabel("谱面过滤")
            .help(m.externalPreview ? "外部确认视频无法过滤" : "选择预览和导出时显示的谱面元素")
            .disabled(m.busy || m.externalPreview || m.info==nil)
            .popover(isPresented:$filtering,arrowEdge:.top){FilterPanel(m:m)}
    }
}

private extension ChartElement {
    var color:Color {
        switch self {
        case .tap:return Color(red:1,green:0.46,blue:0.71)
        case .hold:return Color(red:1,green:0.71,blue:0.85)
        case .slide:return accent
        case .touch:return Color(red:0.36,green:0.73,blue:1)
        case .brk:return Color(red:1,green:0.54,blue:0.26)
        default:return quiet
        }
    }
}

struct FilterPanel:View {
    @ObservedObject var m:StudioModel
    var body:some View {
        VStack(alignment:.leading,spacing:11) {
            HStack {
                Text("谱面过滤").font(.headline)
                Spacer()
                Button("全部显示"){m.setHidden(0)}.buttonStyle(.plain).foregroundColor(accent)
            }
            ForEach(ChartElement.allCases) { e in
                if e == .guides {Divider()}
                HStack {
                    Toggle(isOn:Binding(get:{m.hiddenElements & e.rawValue == 0},
                                        set:{show in m.setHidden(show ? m.hiddenElements & ~e.rawValue : m.hiddenElements | e.rawValue)})){
                        HStack(spacing:7) {
                            Circle().fill(e.color).frame(width:7,height:7)
                            Text(e.name).font(.system(size:12,weight:.medium))
                        }
                    }.toggleStyle(.checkbox)
                    Spacer()
                    if ChartElement.notes.contains(e) {
                        Button("只看"){m.setHidden((m.hiddenElements | ChartElement.noteMask) & ~e.rawValue)}
                            .controlSize(.small).accessibilityLabel("只看 "+e.name)
                    }
                }
            }
            Divider()
            Text("星星头归 TAP，滑条归 SLIDE。绝赞单独归 BREAK，触摸长按归 HOLD。")
            Text("预览和导出同步过滤。音效、计数和容错保留全谱。").foregroundColor(accent)
        }.font(.system(size:12)).foregroundColor(quiet).lineSpacing(3)
            .fixedSize(horizontal:false,vertical:true).padding(16).frame(width:260)
    }
}

struct ChartStatistics:View {
    @ObservedObject var m:StudioModel
    let info:Summary
    @State private var details=false

    private func statistic(_ title:String,_ n:Int,_ symbol:String?=nil)->some View {
        VStack(alignment:.leading,spacing:5){
            HStack(spacing:5){
                Text(title).font(.system(size:12,weight:.medium))
                if let symbol {Image(systemName:symbol).font(.system(size:11))}
            }.foregroundColor(quiet)
            Text(String(n)).font(.system(size:18,weight:.medium,design:.monospaced))
        }.frame(maxWidth:.infinity,alignment:.leading).contentShape(Rectangle())
    }
    var body:some View {
        let c=info.counts
        HStack {
            statistic("分段",info.segments)
            ForEach(Array(zip(ChartElement.notes,[c.tap,c.hold,c.slide,c.touch,c.brk])),id:\.0) { element,count in
                let hidden=m.hiddenElements & element.rawValue != 0
                Button {m.setHidden(m.hiddenElements ^ element.rawValue)} label:{
                    statistic(element.name,count,hidden ? "eye.slash":nil).opacity(hidden ? 0.52:1)
                }.buttonStyle(.plain).disabled(m.busy || m.externalPreview)
                    .help((hidden ? "显示 " : "隐藏 ")+element.name+" · 右键可单独查看")
                    .contextMenu {
                        Button("只看 "+element.name){m.setHidden((m.hiddenElements | ChartElement.noteMask) & ~element.rawValue)}
                        Button("全部显示"){m.setHidden(0)}
                    }
            }
            Button {details=true} label:{statistic("总计",c.total,"info.circle")}
                .buttonStyle(.plain).help("查看 SSS+容错和扣分")
                .popover(isPresented:$details){ScorePanel(score:info.score_details)}
        }.padding(14).background(surface).cornerRadius(9)
    }
}

struct ScorePanel:View {
    let score:Summary.Score
    private func row(_ label:String,_ value:Double?,_ color:Color)->some View {
        HStack(spacing:7) {
            Circle().fill(color).frame(width:6,height:6)
            Text(label).foregroundColor(.white).lineLimit(1).minimumScaleFactor(0.85)
            Spacer(minLength:3)
            Text(value.map{String(format:"−%.4f%%",$0)} ?? "—")
                .foregroundColor(color).font(.system(size:16,design:.monospaced)).fixedSize()
        }.font(.system(size:12,design:.monospaced))
    }
    var body:some View {
        VStack(alignment:.leading,spacing:12) {
            HStack {
                Text("SSS+容错").font(.system(size:16,weight:.medium)).foregroundColor(.white)
                Spacer()
                Text(score.whole_greats.map{"\($0) 粉"} ?? "—")
                    .foregroundColor(accent).font(.system(size:23,weight:.medium,design:.monospaced))
            }.padding(.bottom,-7)
            Text(score.sss_plus.map{"折合 \($0.formatted(.number.precision(.fractionLength(0...3)))) 粉"} ?? "无 BREAK")
                .frame(maxWidth:.infinity,alignment:.trailing)
            Divider()
            row("TAP GREAT",score.tap_great,Color(red:1,green:0.63,blue:0.78))
            row("BREAK PERFECT · 50 落",score.break_50,loopEnd)
        }.font(.system(size:12)).foregroundColor(quiet).fixedSize(horizontal:false,vertical:true)
            .padding(17).frame(width:314)
    }
}
