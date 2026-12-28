// SPDX-License-Identifier: GPL-3.0-only
using System.Runtime.InteropServices;
using MajdataPlay.IO;

// Each call writes a fixed-length vector into caller-owned storage. Slide
// handles are owned by a single export job. The host never loads external code
// from a chart or a skin. Only trusted Studio code calls this interface.
internal static unsafe class Exports
{
    [ThreadStatic] static TapDrop tap;
    [ThreadStatic] static HoldDrop hold;
    [ThreadStatic] static EachLineDrop each;
    [ThreadStatic] static TouchDrop touch;
    [ThreadStatic] static TouchHoldDrop touchHold;
    [ThreadStatic] static SimaiChart timingRow;
    [ThreadStatic] static string error;

    [UnmanagedCallersOnly(EntryPoint="mp_abi")]
    public static int Version() => 3;

    // Preserve the double-precision positions, including long songs and
    // fractional tempos. Scale mutates only the adapter's temporary row.
    [UnmanagedCallersOnly(EntryPoint="mp_scale")]
    public static void Scale(float rate,double timing,double bpm,double hold,double wait,
                             double travel,double* output)
    {
        var chart=timingRow??=new();
        var point=chart.NoteTimings[0];
        var note=point.Notes[0];
        point.Timing=timing;
        point.Bpm=bpm;
        note.HoldTime=hold;
        note.SlideStartTime=wait;
        note.SlideTime=travel;
        chart.Scale(rate);
        output[0]=point.Timing;
        output[1]=point.Bpm;
        output[2]=note.HoldTime;
        output[3]=note.SlideStartTime;
        output[4]=note.SlideTime;
    }

    [UnmanagedCallersOnly(EntryPoint="mp_metrics")]
    public static void Metrics(float level,float touchLevel,float* output)
    {
        output[0]=Settings.Velocity(level);
        output[1]=(touch??=new()).Duration(touchLevel);
        output[2]=Settings.NoteAppearRate;
        output[3]=Settings.TapSpeed;
        output[4]=Settings.TouchSpeed;
    }

    [UnmanagedCallersOnly(EntryPoint="mp_tap")]
    public static void Tap(int pad,float age,float speed,float rate,float rotation,float elapsed,float* output)
        => (tap??=new()).Frame(pad,age,speed,rate,rotation,elapsed,output);

    [UnmanagedCallersOnly(EntryPoint="mp_each")]
    public static float Each(float distance,float rate) => (each??=new()).Frame(distance,rate);

    [UnmanagedCallersOnly(EntryPoint="mp_hold")]
    public static void Hold(int pad,float age,float length,float speed,float rate,float* output)
        => (hold??=new()).Frame(pad,age,length,speed,rate,output);

    [UnmanagedCallersOnly(EntryPoint="mp_touch")]
    public static void TouchPose(int sensor,float age,float length,float speed,float* output)
    {
        Touch drop=length>0 ? (touchHold??=new()) : (touch??=new());
        drop.Frame((SensorArea)sensor,age,length,speed,output);
    }

    [UnmanagedCallersOnly(EntryPoint="mp_create")]
    public static nint Create(byte* text,float seconds,float* output)
    {
        try
        {
            var spec=Marshal.PtrToStringUTF8((nint)text);
            var slide=new NoteLoader().Build(spec);
            output[0]=slide.Arrows.Length;
            output[1]=slide.Guides.Length;
            output[2]=slide.Areas.Length;
            output[3]=NoteLoader.Rotation(seconds,slide.RotateLength);
            output[4]=slide.Predefined ? 1 : 0;
            return GCHandle.ToIntPtr(GCHandle.Alloc(slide));
        }
        catch(Exception e)
        {
            error=e.Message;
            return 0;
        }
    }

    [UnmanagedCallersOnly(EntryPoint="mp_error")]
    public static void Error(byte* buffer,int length)
    {
        var message=System.Text.Encoding.UTF8.GetBytes(error??"Invalid slide");
        int n=Math.Min(message.Length,length-1);
        Marshal.Copy(message,0,(nint)buffer,n);
        buffer[n]=0;
    }

    [UnmanagedCallersOnly(EntryPoint="mp_drop")]
    public static void Drop(nint handle) => GCHandle.FromIntPtr(handle).Free();

    [UnmanagedCallersOnly(EntryPoint="mp_rotation")]
    public static float Rotation(nint handle,float seconds)
    {
        var slide=(SlideBase)GCHandle.FromIntPtr(handle).Target;
        return NoteLoader.Rotation(seconds,slide.RotateLength);
    }

    [UnmanagedCallersOnly(EntryPoint="mp_describe")]
    public static void Describe(nint handle,int which,float* output)
    {
        var slide=(SlideBase)GCHandle.FromIntPtr(handle).Target;
        if (which==2)
        {
            foreach (var zone in slide.Areas)
            {
                *output++=(int)zone.SensorA;
                *output++=(int)(zone.SensorB??(SensorArea)255);
                *output++=zone.ArrowProgressPush;
                *output++=zone.ArrowProgressFinish;
            }
            return;
        }
        foreach (var pose in which==1 ? slide.Guides : slide.Arrows)
        {
            *output++=pose.X;
            *output++=pose.Y;
            *output++=pose.RotZ;
            *output++=pose.L;
        }
    }

    [UnmanagedCallersOnly(EntryPoint="mp_slide")]
    public static int Slide(nint handle,float age,float wait,float seconds,float speed,float offset,float* output)
    {
        try
        {
            ((SlideBase)GCHandle.FromIntPtr(handle).Target).Frame(age,wait,seconds,speed,offset,output);
            return 0;
        }
        catch(Exception e)
        {
            error=e.Message;
            return -1;
        }
    }
}
