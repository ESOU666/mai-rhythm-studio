// SPDX-License-Identifier: GPL-3.0-only
using MajdataPlay.IO;
using MajdataPlay.Scenes.Game.Notes;

// Each request starts with a clean transform. The upstream switches use
// fall-through transitions, so a seek produces the same pose as playback.
internal abstract class Radial : NoteDrop
{
    protected float _noteAppearRate;
    protected Vector3 _innerPos, _outerPos;
    protected readonly Transform _tapLineTransform = new();
    protected float Distance;
    internal bool Arc, Active, Ex;
    protected void SetTapLineActive(bool on) => Arc=on;
    protected void SetNoteRendererActive(bool on) => Active=on;
    protected void SetExRendererActive(bool on) => Ex=on;

    protected void Begin(int position,float age,float duration,float speed,float rate)
    {
        Reset(age,speed,duration);
        _noteAppearRate=rate;
        _innerPos=NoteHelper.GetTapPosition(position,1.225f);
        _outerPos=NoteHelper.GetTapPosition(position,4.8f);
        Active=Ex=Arc=false;
        Distance=0;
    }
    protected unsafe void Export(float* dst)
    {
        dst[0]=Transform.position.x;
        dst[1]=Transform.position.y;
        dst[2]=Transform.localScale.x;
        dst[3]=Transform.rotation.degrees;
        dst[4]=Arc?_tapLineTransform.localScale.x:0;
        dst[5]=Distance;
    }
}

internal partial class TapDrop : Radial
{
    const float USERSETTING_TAP_SCALE=1;
    static class NoteController { public static bool IsStart => true; }
    sealed class FrameTime { internal float DeltaTime; }
    readonly FrameTime MajTimeline = new();
    bool _isStarRotation=true, IsStar;
    float RotateSpeed;

    internal unsafe void Frame(int pad,float age,float speed,float rate,float rotation,float elapsed,float* dst)
    {
        Begin(pad,age,0,speed,rate);
        RotateSpeed=rotation;
        IsStar=rotation!=0;
        MajTimeline.DeltaTime=elapsed;
        OnUpdate();
        Export(dst);
    }
}

internal partial class HoldDrop : Radial
{
    const float USERSETTING_HOLD_SCALE=1;
    readonly Transform _endPointTransform=new();
    readonly SpriteRenderer _thisRenderer=new(), _exRenderer=new();
    bool endVisible;
    void SetEndPointActive(bool on) => endVisible=on;
    internal unsafe void Frame(int pad,float age,float duration,float speed,float rate,float* dst)
    {
        Begin(pad,age,duration,speed,rate);
        endVisible=false;
        OnUpdate();
        Export(dst);
        dst[6]=_thisRenderer.size.x;
        dst[7]=_thisRenderer.size.y;
        dst[8]=endVisible ? 1 : 0;
        dst[9]=_endPointTransform.localPosition.y;
    }
}

internal partial class EachLineDrop : NoteDrop
{
    enum RendererStatus { Off, On }
    class Source
    {
        internal bool IsAnyNoteEnded => false;
        internal float Distance;
    }
    readonly Source _distanceProvider=new();
    static class GameObject { public static int layer; }
    bool IsDestroyed => false;
    float _noteAppearRate;
    RendererStatus RendererState;
    void End() => State=NoteStatus.End;
    internal float Frame(float distance,float rate)
    {
        Reset(0,0);
        _noteAppearRate=rate;
        _distanceProvider.Distance=distance;
        RendererState=RendererStatus.Off;
        OnLateUpdate();
        return RendererState==RendererStatus.On ? Transform.localScale.x : 0;
    }
}

internal abstract class Touch : NoteDrop
{
    protected readonly Transform[] _fanTransforms = [new(),new(),new(),new()];
    protected readonly SpriteRenderer[] _fanRenderers = [new(),new(),new(),new()];
    protected SensorArea SensorPos;
    protected bool IsEach=false, IsBreak=false;
    protected bool Active, Border;
    protected float Progress;
    protected static class _multTouchHandler
    {
        // Overlapping borders are composited by the offline stage.
        public static void Register(SensorArea sensor,bool each,bool brk) {}
    }
    protected void SetPointActive(bool on) => Active=on;
    protected void SetFanActive(bool on) => Active=on;
    protected void SetJustBorderActive(bool on) => Border=on;
    protected void SetBorderActive(bool on) => Border=on;
    protected void SetBorderProgress(float f) => Progress=f;
    protected abstract void Step();
    internal abstract float Duration(float speed);

    internal unsafe void Frame(SensorArea pad,float age,float length,float speed,float* dst)
    {
        Reset(age,speed,length);
        SensorPos=pad;
        Active=Border=false;
        Progress=0;
        Step();
        var point=NoteHelper.GetTouchAreaPosition(SensorPos);
        dst[0]=point.x;
        dst[1]=point.y;
        dst[2]=Active ? _fanRenderers[0].color.a : 0;
        dst[3]=Active ? 1 : 0;
        dst[4]=Border ? 1 : 0;
        dst[5]=Progress;
        for (int i=0;i<4;i++)
        {
            dst[6+i*2]=_fanTransforms[i].localPosition.x;
            dst[7+i*2]=_fanTransforms[i].localPosition.y;
        }
    }
}

internal partial class TouchDrop : Touch
{
    float _wholeDuration, _moveDuration, _displayDuration;
    internal override float Duration(float speed)
    {
        Speed=speed;
        SetDurations();
        return _wholeDuration;
    }
    protected override void Step()
    {
        SetDurations();
        SetFansPosition(TouchFanStartDistance);
        OnUpdate();
    }
}

internal partial class TouchHoldDrop : Touch
{
    float wholeDuration, moveDuration, displayDuration;
    internal override float Duration(float speed)
    {
        Speed=speed;
        SetDurations();
        return wholeDuration;
    }
    protected override void Step()
    {
        SetDurations();
        SetFansPosition(TouchFanStartDistance);
        OnUpdate();
    }
}
