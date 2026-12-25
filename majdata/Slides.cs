// SPDX-License-Identifier: GPL-3.0-only
using MajdataPlay.Scenes.Game.Parsing;
using MajdataPlay.Scenes.Game.Parsing.Slide;
using MajdataPlay.Scenes.Game.Utils;
using MajdataPlay.Scenes.Game.Notes;
using MajdataPlay.Settings;
using MajdataPlay.IO;
using MajdataPlay.Scenes.Game.Notes.Slide.Utils;

internal partial class NoteLoader
{
    internal sealed class Head { public float RotateSpeed; }
    internal sealed class CreateSlideResult<T> { public Head[] StarInfos=[new()]; }
    internal SlidePathStyle SlidePathStyle = SlidePathStyle.Classic;
    static NoteLoader() => SlideDataBuilder.InitializeSlideAreaLookup();

    internal static float Rotation(float seconds,float count)
    {
        var result=new CreateSlideResult<SingleSlideBase>();
        new NoteLoader().UpdateStarRotateSpeed(result,seconds,count);
        return result.StarInfos[0].RotateSpeed;
    }

    internal SlideBase Build(string description)
    {
        var segments=description.Split('/');
        if (segments.Length==1 && description.Contains('w'))
        {
            SimaiSlideTranslator.ValidateWifi(description);
            return new WifiDrop(description[0]-'0',description[^1]-'0');
        }
        var code=SimaiSlideTranslator.TranslateChain(segments);
        return new SingleSlideBase(CreateSlideMetadata(code,segments,0),code);
    }
}

internal abstract partial class SlideBase : NoteDrop
{
    protected enum OffsetUnitOption { Second, Frame }
    protected sealed class Options
    {
        internal Options Judge=>this;
        internal Options Game=>this;
        internal float SlideFadeInOffset;
        internal OffsetUnitOption OffsetUnit => OffsetUnitOption.Second;
    }
    protected readonly Options UserSettings = new();
    protected float FadeInTiming, FadeInCutoffTiming, FadeInDurationTimeSec, FadeInCompletedTiming;
    protected float FadeInMaxAlpha=.5f;
    protected int SlideBarFadeInFlag, LastHiddenSlideBarIndex;
    protected bool IsInited => true;
    protected bool IsEnded => false;
    protected bool IsSlideNoHead => false;
    protected bool IsSlideNoTrack => false;
    protected bool IsClassic => false;
    protected bool IsMirror => false;
    protected bool IsBreak=false;
    protected object BreakMaterial => null;
    protected const int SLIDE_BAR_MODE_SET_ALPHA=1, SLIDE_BAR_MODE_SET_ALPHA_AND_MATERIAL=3;
    protected float StartTiming;
    protected float ArriveTiming=>StartTiming+Length;
    protected readonly List<SpriteRenderer> SlideBars=new();
    protected SpriteRenderer[] SlideBarRenderers;
    protected Memory<Transform> StarTransforms;
    protected Memory<SpriteRenderer> StarRenderers;
    protected Memory<object> Stars;
    protected SpriteRenderer StarRenderer => StarRenderers.Span[0];
    protected bool active;
    protected float alpha;
    internal abstract void SetFade();
    protected abstract void UpdateFrame();
    internal abstract float RotateLength { get; }
    internal SlidePose[] Arrows=[];
    internal ParsingSlideArea[] Areas=[];
    internal bool Predefined;
    internal SlidePose[] Guides=[];

    protected void SetSlideBarRender(float a,object material,int command) => alpha=a;
    protected void SetStarActive(bool visible) => active=visible;
    protected void DestroyStars() => active=false;
    protected void HideAllBar() => HideBar(SlideBars.Count);

    // The autoplay queue, including its discrete hide points, runs unchanged.
    // We submit ideal input. No cabinet I/O or real-time audio is required.
    protected enum JudgeGrade { Perfect=7 }
    protected JudgeGrade AutoplayGrade => JudgeGrade.Perfect;
    protected JudgeGrade JudgeResult;
    protected float JudgeDiff, LastWaitTimeSec, AutoplayProgress;
    protected bool IsJudged;
    protected int AutoplayLastAreaIndex, JudgeQueueLength;
    protected int QueueRemaining => JudgeQueues[0].Length;
    protected static readonly Random Randomizer=new(1);
    protected readonly record struct Area(int ArrowProgressWhenFinished);
    protected Memory<Area>[] JudgeQueues;
    Area[] source;
    float lastTime;
    protected abstract void Autoplay();
    protected void SensorCheck() {}
    protected void MineCheck() {}
    protected void PlaySFX() {} // Rendered on a separate PCM clock.
    protected void Init(int stars, int arrows, Area[] areas)
    {
        StarTransforms=Enumerable.Range(0,stars).Select(_=>new Transform()).ToArray();
        StarRenderers=Enumerable.Range(0,stars).Select(_=>new SpriteRenderer()).ToArray();
        Stars=Enumerable.Range(0,stars).Select(_=>new object()).ToArray();
        for(int i=0;i<arrows;i++) SlideBars.Add(new SpriteRenderer());
        SlideBarRenderers=SlideBars.ToArray();
        source=areas;
        JudgeQueueLength=source.Length;
        JudgeQueues=new Memory<Area>[stars];
        ResetQueue();
    }
    void ResetQueue()
    {
        for(int i=0;i<JudgeQueues.Length;i++) JudgeQueues[i]=source;
        foreach (var arrow in SlideBarRenderers) arrow.enabled=true;
        LastHiddenSlideBarIndex=0;
        AutoplayLastAreaIndex=-1;
        lastTime=StartTiming;
        IsJudged=false;
    }
    protected void AutoplayUpdate()
    {
        // In Unity the caller ticks all intermediate frames. A jump in an
        // editor must also visit every intervening autoplay area, even for a
        // 1/64 slide. This leaves both random access and linear export stable.
        float target=ThisFrameSec;
        if (target<lastTime) ResetQueue();
        if (target<=StartTiming) return;
        // Keep the replay step strictly smaller than a full area. Sampling
        // exactly on consecutive boundaries can round in opposite directions
        // and make the queue miss one transition on a long connection slide.
        int steps=Math.Clamp((int)MathF.Ceiling(2*(target-lastTime)*JudgeQueueLength/Length),
                             1,2*JudgeQueueLength+1);
        for(int i=1;i<steps;i++)
        {
            ThisFrameSec=lastTime+(target-lastTime)*i/steps;
            Autoplay();
        }
        ThisFrameSec=target;
        Autoplay();
        lastTime=target;
    }

    internal unsafe void Frame(float age,float wait,float duration,float speed,float offset,float* outp)
    {
        bool changed=Length!=duration || StartTiming!=wait;
        Reset(age,speed,duration);
        StartTiming=wait;
        if(changed) ResetQueue();
        SlideBarFadeInFlag=0;
        UserSettings.SlideFadeInOffset=offset;
        SetFade();
        alpha=0;
        // A requested late preview cannot suppress an already launched guide.
        if (age>=wait)
            alpha=1;
        else if (FadeInDurationTimeSec==0 && ThisFrameSec==FadeInTiming)
            alpha=1;
        else
            SlideBarFadeIn();
        active=false;
        UpdateFrame();
        outp[0]=alpha;
        outp[1]=LastHiddenSlideBarIndex;
        outp[2]=active && age<ArriveTiming ? Stars.Length : 0;
        outp[3]=StarRenderer.color.a;
        outp[4]=StarTransforms.Span[0].localScale.x;
        for (int i=0;i<Stars.Length;i++)
        {
            var t=StarTransforms.Span[i];
            outp[5+3*i]=t.position.x;
            outp[6+3*i]=t.position.y;
            outp[7+3*i]=t.rotation.degrees;
        }
        outp[14]=FadeInTiming;
        outp[15]=FadeInCompletedTiming;
    }
}

internal partial class SingleSlideBase : SlideBase
{
    sealed class Chain
    {
        internal bool IsConnSlide=>false; // ExtendSlide combines all connected poses in one entry.
        internal bool IsGroupPartHead=>true;
        internal bool IsGroupPartEnd=>true;
    }
    readonly Chain ConnectInfo=new();
    readonly List<Vector3> StarPositions=new();
    readonly List<Quaternion> StarRotations=new();
    readonly Quaternion s_Z180Rotation=new(180);
    internal override float RotateLength=>SlideBars.Count+1;

    internal SingleSlideBase(ExtendSlideMetadata metadata,string code)
    {
        Guides=metadata.StarPoses;
        using var predefined=SlideTables.FindTableBySlideCode(code);
        Predefined=predefined!=null;
        Areas=Predefined ? predefined.JudgeQueue.ToArray().Select(a=>a.Read()).ToArray()
                         : metadata.JudgeAreaQueue;
        int end=metadata.ArrowPoses.Length-(metadata.ConditionalLastArrow?2:1);
        Arrows=metadata.ArrowPoses[1..end];
        SetStarPath(metadata);
        Init(1,Arrows.Length,Areas.Select(a=>new Area(a.ArrowProgressFinish)).ToArray());
    }

    protected override void UpdateFrame() => OnUpdate();
}

internal partial class WifiDrop : SlideBase
{
    readonly Vector3[] _starStartPositions=new Vector3[3], _starEndPositions=new Vector3[3];
    readonly int StartPos,EndPos;
    internal override float RotateLength=>20;
    internal WifiDrop(int start,int end)
    {
        StartPos=start;
        EndPos=end;
        var table=SlideTables.GetWifiTable(start);
        Predefined=true;
        Areas=table.Lanes[1].ToArray().Select(a=>a.Read()).ToArray();
        Init(3,11,Areas.Select(a=>new Area(a.ArrowProgressFinish)).ToArray());
        SetStarPath();
        for(int i=0;i<3;i++)
        {
            var p=_starStartPositions[i];
            var q=_starEndPositions[i];
            StarTransforms.Span[i].rotation=new Quaternion(MathF.Atan2(q.y-p.y,q.x-p.x)*180/MathF.PI-90);
        }
    }
    protected override void UpdateFrame() => OnUpdate();
}
