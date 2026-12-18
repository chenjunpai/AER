"""Prepare small TrueType outline subsets for document.py from Noto Sans CJK TTC files."""
import argparse
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen


def make(path, out, style, chars):
    face = TTFont(path, fontNumber=2, recalcTimestamp=False)
    cmap = face.getBestCmap()
    missing = sorted(c for c in chars if ord(c) not in cmap)
    if missing:
        raise ValueError(f"Glyphs missing: {missing}")
    upm = face["head"].unitsPerEm
    cm = {ord(c): cmap[ord(c)] for c in sorted(chars)}
    names = [".notdef"] + sorted(set(cm.values()))
    src = face.getGlyphSet()
    glyphs = {}
    for name in names:
        pen = TTGlyphPen(None)
        src[name].draw(Cu2QuPen(pen, max_err=0.7, reverse_direction=True))
        glyphs[name] = pen.glyph()
    fb = FontBuilder(upm, isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap(cm)
    fb.setupGlyf(glyphs)
    fb.setupHorizontalMetrics({n: face["hmtx"][n] for n in names})
    fb.setupHorizontalHeader(ascent=880, descent=-120)
    fb.setupNameTable(dict(familyName="AER Document Subset", styleName=style,
        fullName="AER Document Subset " + style, psName="AERDocumentSubset-" + style,
        copyright=face["name"].getDebugName(0), licenseDescription="SIL Open Font License 1.1"))
    fb.setupOS2(sTypoAscender=880, sTypoDescender=-120, usWinAscent=1160, usWinDescent=288,
                usWeightClass=700 if style=="Bold" else 400)
    fb.setupPost()
    fb.font.recalcTimestamp = False
    fb.font["head"].created = fb.font["head"].modified = 3880310400
    fb.save(out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("noto_folder", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    docs = Path(__file__).resolve().parents[1] / "docs"
    chars = set(chr(i) for i in range(32,127)) | set("•—–")
    for lang in ("CN", "EN"):
        text = (docs / ("AER-NC-4.0-" + lang + ".md")).read_text(encoding="utf8")
        chars.update(c for c in text if c not in "\n\t\r⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉")
    args.out.mkdir(exist_ok=True, parents=True)
    for style in ("Regular", "Bold"):
        make(args.noto_folder / ("NotoSansCJK-" + style + ".ttc"), args.out / (style + ".ttf"), style, chars)


if __name__ == "__main__":
    main()
