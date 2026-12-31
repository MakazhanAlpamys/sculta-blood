"""Makes corpus/24-files/tiny.ttf, a small font of our own: straight, curved, joined and hollow letters."""
import sys
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
def poly(pen,*loops):
    for l in loops:
        pen.moveTo(l[0]); [pen.lineTo(p) for p in l[1:]]; pen.closePath()
def glyph(draw,parts=None):
    pen=TTGlyphPen(parts); draw(pen); return pen.glyph()
def ring(pen,cx,cy,r,back=False):
    pts=[(cx+r,cy+r),(cx-r,cy+r),(cx-r,cy-r),(cx+r,cy-r)]
    if back: pts.reverse()
    pen.qCurveTo(*pts,None); pen.closePath()
g={'.notdef':glyph(lambda p:poly(p,[(50,0),(50,700),(450,700),(450,0)],[(100,50),(400,50),(400,650),(100,650)])),
'space':glyph(lambda p:None),
'A':glyph(lambda p:poly(p,[(0,0),(250,700),(350,700),(600,0),(500,0),(440,180),(160,180),(100,0)],[(195,280),(300,590),(405,280)])),
'L':glyph(lambda p:poly(p,[(80,700),(180,700),(180,100),(500,100),(500,0),(80,0)])),
'o':glyph(lambda p:(ring(p,300,250,250,True),ring(p,300,250,150))),
'D':glyph(lambda p:(p.moveTo((80,0)),p.lineTo((80,700)),p.lineTo((300,700)),p.qCurveTo((600,700),(600,350)),p.qCurveTo((600,0),(300,0)),p.closePath())),
'acute':glyph(lambda p:poly(p,[(100,560),(180,720),(260,720),(160,560)]))}
g['oacute']=glyph(lambda p:(p.addComponent('o',(1,0,0,1,0,0)),p.addComponent('acute',(1,0,0,1,130,0))),g)
g['small']=glyph(lambda p:(p.addComponent('A',(0.5,0,0,0.5,0,0)),p.addComponent('A',(0.5,0.25,-0.25,0.5,400,10))),g)
fb=FontBuilder(1000,isTTF=True); fb.setupGlyphOrder(list(g))
fb.setupCharacterMap({32:'space',65:'A',68:'D',76:'L',111:'o',0xB4:'acute',0xF3:'oacute',0x2126:'small',0x1F600:'D'})
fb.setupGlyf(g); fb.setupHorizontalMetrics({k:({'space':300,'acute':300}.get(k,650),0) for k in g}); fb.setupHorizontalHeader(ascent=800,descent=-200)
fb.setupNameTable({'familyName':'Sculta Corpus','styleName':'Regular'}); fb.setupOS2(); fb.setupPost(); fb.save(sys.argv[1])
