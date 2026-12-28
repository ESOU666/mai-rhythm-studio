// SPDX-License-Identifier: GPL-3.0-only
// Minimal two-dimensional host for the upstream MonoBehaviour frame methods.
// These are value/transform sinks. The movement rules live in MajdataPlay.
using MajdataPlay.Scenes.Game.Notes;
using MajdataPlay.IO;

namespace UnityEngine.Scripting { internal sealed class PreserveAttribute : Attribute { } }
namespace MajdataPlay.Scenes.Game.Notes.Behaviours { internal interface IFrame { } }
namespace MajdataPlay.Scenes.Game.Notes.Slide { internal interface IFramePath { } }

// Studio parses Simai itself. Only these fields cross the boundary into
// MajdataPlay's Scale extension. A row can be reused for every note of an EACH.
internal sealed class SimaiChart
{
    internal sealed class Note
    {
        internal double HoldTime, SlideStartTime, SlideTime;
    }
    internal sealed class TimingPoint
    {
        internal double Timing, Bpm;
        internal readonly Note[] Notes = [new()];
    }
    internal readonly TimingPoint[] NoteTimings = [new()];
}

internal static class Mathf
{
    public const float PI = MathF.PI;
    public static float Abs(float x) => MathF.Abs(x);
    public static float Cos(float x) => MathF.Cos(x);
    public static float Sin(float x) => MathF.Sin(x);
    public static float Pow(float x, float y) => MathF.Pow(x,y);
    public static float Exp(float x) => MathF.Exp(x);
    public static float Clamp(this float x,float lo,float hi) => Math.Clamp(x,lo,hi);
    public static bool InRange(this int x,int lo,int hi) => x>=lo && x<=hi;
}

internal record struct Vector2(float x,float y);
internal record struct Vector3(float x,float y,float z=0)
{
    public static Vector3 zero => default;
    public static Vector3 operator *(Vector3 a,float s) => new(a.x*s,a.y*s,a.z*s);
    public static Vector3 operator *(float s,Vector3 a) => a*s;
    public static Vector3 operator +(Vector3 a,Vector3 b) => new(a.x+b.x,a.y+b.y,a.z+b.z);
    public static Vector3 LerpUnclamped(Vector3 a,Vector3 b,float f) => a*(1-f)+b*f;
    public static Vector3 Lerp(Vector3 a,Vector3 b,float f) => LerpUnclamped(a,b,Math.Clamp(f,0,1));
}

// The camera only sees rotations about z. Shortest-arc interpolation around
// that axis is equivalent to the two quaternions' spherical interpolation.
internal readonly record struct Quaternion(float degrees)
{
    public static Quaternion Euler(Vector3 p) => new(p.z);
    public static Quaternion operator *(Quaternion a,Quaternion b) => new(a.degrees+b.degrees);
    public static Quaternion SlerpUnclamped(Quaternion a,Quaternion b,float t)
        => new(a.degrees+t*MathF.IEEERemainder(b.degrees-a.degrees,360));
}

internal record struct Color(float r,float g,float b,float a)
{
    public static Color white => new(1,1,1,1);
}

internal sealed class Transform
{
    internal Vector3 localScale, localPosition, position;
    internal Quaternion rotation;
    internal void Rotate(float x,float y,float z) => rotation *= new Quaternion(z);
}

internal sealed class SpriteRenderer
{
    internal Color color;
    internal Vector2 size;
    internal bool enabled = true;
}

internal static partial class NoteHelper
{
    internal static class Sorting
    {
        internal static void SetPosition(Transform t,Vector3 p) => t.position=p;
    }
}

internal static class UnityProfiler
{
    internal readonly struct Timer : IDisposable { public void Dispose() {} }
    internal static Timer Create(string _) => default;
}

internal static class MajEnv
{
    internal static MajdataPlay.Settings.ExportPreferences UserSettings => null;
    internal const float FRAME_LENGTH_SEC=1f/60;
    internal const int DEFAULT_LAYER=0;
}

internal partial class NoteDrop
{
    protected float ThisFrameSec, Timing=0, Speed, Length;
    protected NoteStatus State;
    protected readonly Transform Transform = new();
    protected virtual float GetRemainingTimeWithoutOffset() => MathF.Max(Length-GetTimeSpanToArriveTiming(),0);

    protected void Reset(float age,float speed,float length=0)
    {
        State=NoteStatus.Inited;
        ThisFrameSec=age;
        Length=length;
        Speed=speed;
        Transform.localScale=default;
        Transform.rotation=default;
        Transform.position=default;
    }
}

internal static partial class Settings
{
    [ThreadStatic] static float temporary;
    internal static class _noteLoader { public static float NoteSpeed { get => temporary; set => temporary=value; } }
}
