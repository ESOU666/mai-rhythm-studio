"""The five scoring categories are also the preview's visibility switches."""

TAP,HOLD,SLIDE,TOUCH,BREAK,GUIDES,EFFECTS=(1<<i for i in range(7))
FLAGS={"tap":TAP,"hold":HOLD,"slide":SLIDE,"touch":TOUCH,"break":BREAK,
       "guides":GUIDES,"effects":EFFECTS}
ALL=sum(FLAGS.values())
HEADS=TAP|HOLD|TOUCH|BREAK


def hidden_mask(names):
    mask=0
    for name in names:
        key=name.strip().lower()
        if key not in FLAGS:
            raise ValueError("未知的谱面元素 "+name)
        mask|=FLAGS[key]
    return mask


def category(hit):
    # A star head has a separate judgement from the path. TOUCH HOLD
    # contributes to HOLD, and a BREAK overrides the underlying type.
    return BREAK if hit.brk else HOLD if hit.held else TOUCH if hit.touch else TAP


def score_details(counts):
    """Achievement losses in percentage points. Round only at presentation."""
    weight=counts["tap"]+counts["touch"]+2*counts["hold"]+3*counts["slide"]+5*counts["brk"]
    breaks=counts["brk"]
    # A GREAT loses 1/5 of a TAP. The SSS+ budget is 0.5/100 of the
    # weighted chart. A custom chart with no BREAK has no bonus pool.
    return dict(tap_great=20/weight if weight else None,
                break_50=.25/breaks if breaks else None,
                break_100=.5/breaks if breaks else None,
                sss_plus=weight/40 if breaks else None,
                whole_greats=weight//40 if breaks else None)
