"""Stroke numerals for the scrolling readout. Dimensions are in a 100-unit em."""
from functools import lru_cache
import skia as sk

# Straight-sided counters, round bowls and a diagonal zero remain distinct in
# the moving lower lane. Independent paths avoid host-specific font fallback.
STROKES={
 '0':((29,-68),(11,-68,10,-51,10,-36),(10,-17,14,-4,29,-4),
      (44,-4,48,-17,48,-36),(48,-51,46,-68,29,-68),(11,-25),(47,-46)),
 '1':((9,-55),(31,-66),(31,-5),(10,-5),(51,-5)),
 '2':((11,-53),(18,-73,47,-73,47,-53),(47,-44,41,-37,34,-29),(11,-5),(50,-5)),
 '3':((10,-55),(16,-73,45,-73,45,-53),(45,-42,37,-37,26,-37),
      (21,-37),(26,-37),(40,-37,49,-31,49,-20),(49,2,13,1,8,-15)),
 '4':((40,-1),(40,-67),(35,-67),(7,-24),(7,-21),(52,-21)),
 '5':((49,-66),(16,-66),(12,-37),(27,-46,48,-42,48,-23),
      (48,1,15,2,9,-15)),
 '6':((40,-69),(17,-40),(4,-23,9,-4,28,-4),(53,-4,55,-42,29,-42),(20,-42,14,-36,11,-30)),
 '7':((6,-66),(50,-66),(50,-63),(18,-1)),
 '8':((29,-38),(7,-38,7,-68,29,-68),(51,-68,51,-38,29,-38),
      (3,-38,3,-4,29,-4),(55,-4,55,-38,29,-38)),
 '9':((17,-3),(41,-34),(54,-53,45,-68,28,-68),(4,-68,3,-30,28,-30),(38,-30,44,-36,47,-42)),
 '/':((9,3),(49,-71)),
 '-':((7,-30),(51,-30)),
 '.':(),':':()
}
WIDTH=.576

@lru_cache(maxsize=300)
def stroke(char,size):
    path=sk.Path()
    if char in '.:':
        for y in ([-7] if char=='.' else [-9,-42]):
            path.addCircle(size*.288,size*y/100,size*.077)
        return path
    for j,p in enumerate(STROKES[char]):
        coords=tuple(size*v/100 for v in p)
        if not j or (char=='0' and j==5) or (char=='1' and j==3):
            path.moveTo(*coords)
        elif len(p)==2:
            path.lineTo(*coords)
        else:
            path.cubicTo(*coords)
    return path

# Millisecond timecodes almost never repeat. Keep only a short working set
# of complete paths while retaining the reusable per-digit strokes above.
@lru_cache(maxsize=256)
def line(value,size):
    outline,solid=sk.Path(),sk.Path()
    for j,c in enumerate(value):
        if c==' ':continue
        p=solid if c in '.:' else outline
        p.addPath(stroke(c,size),j*size*WIDTH,0.)
    return outline,solid

@lru_cache(maxsize=2048)
def pen(size,col,alpha):
    return sk.Paint(Color=(alpha<<24)|col,AntiAlias=True,Style=sk.Paint.kStroke_Style,
                    StrokeWidth=size*(.086 if 26<=size<=29 else .079),
                    StrokeCap=sk.Paint.kButt_Cap,StrokeJoin=sk.Paint.kMiter_Join)

def numbers(canvas,x,y,value,size,col,align,limit,alpha):
    if not value or not all(c==' ' or c in STROKES for c in value):
        return None
    if limit:
        size=min(size,limit/(len(value)*WIDTH))
    width=size*WIDTH*len(value)
    if align=='right':x-=width
    if align=='center':x-=width/2
    outline,solid=line(value,size)
    canvas.save()
    canvas.translate(x,y)
    if not outline.isEmpty():canvas.drawPath(outline,pen(size,col,alpha))
    if not solid.isEmpty():canvas.drawPath(solid,sk.Paint(Color=(alpha<<24)|col,AntiAlias=True))
    canvas.restore()
    return x+width
