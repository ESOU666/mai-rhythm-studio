// SPDX-License-Identifier: GPL-3.0-only
// Local array and table backings for the original SlideTables lookup.
// Autoplay needs the zone order and arrow boundaries, without device events.
using MajdataPlay.IO;
using MajdataPlay.Scenes.Game.Parsing.Slide;
using MajdataPlay.Buffers;

namespace MajdataPlay.Collections
{
    internal static class Arrays
    {
        internal static T Find<T>(this T[] values,Predicate<T> filter) => Array.Find(values,filter);
    }
}

namespace MajdataPlay.Utils { internal interface IOffline {} }
namespace MajdataPlay.Settings
{
    internal enum JudgeModeOption { Modern }
    internal sealed class ExportPreferences
    {
        public ExportPreferences Judge=>this;
        public JudgeModeOption Mode=>JudgeModeOption.Modern;
    }
}

namespace MajdataPlay.Buffers
{
    public sealed class PooledArray<T>(int n) : IDisposable
    {
        readonly T[] data=new T[n];
        public T this[int index] { get=>data[index]; set=>data[index]=value; }
        public Memory<T> AsMemory(int begin,int length) => data.AsMemory(begin,length);
        public void Dispose() {}
    }
    internal static class Pool<T>
    {
        public static PooledArray<T> Rent(int n,bool clear)=>new(n);
    }
}

namespace MajdataPlay.Scenes.Game.Notes.Slide
{
    public struct SlideArea
    {
        SensorArea a;
        SensorArea? b;
        int on, finish;
        public bool IsSkippable { get; init; }
        public SlideArea(ReadOnlySpan<(SensorArea, bool)> areas,int push,int end)
        {
            a=areas[0].Item1;
            b=areas.Length>1?areas[1].Item1:null;
            on=push;
            finish=end;
        }
        public void Diff(int steps) { a=a.Diff(steps); b=b?.Diff(steps); }
        public void Mirror(SensorArea axis) { a=a.Mirror(axis); b=b?.Mirror(axis); }
        public void Dispose() {}
        internal readonly ParsingSlideArea Read() => new(on,finish,a,b);
    }
    public sealed class WifiTable
    {
        public string Name { get; init; }
        public float Const { get; init; }
        public readonly Memory<SlideArea>[] Lanes;
        public WifiTable(PooledArray<SlideArea> l,PooledArray<SlideArea> c,PooledArray<SlideArea> r,
                         int nl,int nc,int nr)
        {
            Lanes=[l.AsMemory(0,nl),c.AsMemory(0,nc),r.AsMemory(0,nr)];
        }
        public void Diff(int steps)
        {
            foreach(var lane in Lanes)
                foreach(ref var area in lane.Span) area.Diff(steps);
        }
    }
}
