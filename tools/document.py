"""Generate one page per chapter using Pandoc, PyMuPDF and Noto Sans CJK SC."""
from pathlib import Path
import subprocess
import re
import tempfile
import pymupdf as pdf
from fontTools.ttLib import TTFont
from fontTools import subset

CSS="""
@font-face{font-family:Noto;src:url(Regular.otf)}
@font-face{font-family:Noto;src:url(Bold.otf);font-weight:bold}
@font-face{font-family:Mono;src:url(Mono.ttf)}
body{margin:0;color:#153341;font-family:Noto,sans-serif;font-size:11pt;line-height:1.58}
h1,h2,h3{font-family:Noto,sans-serif;font-weight:bold;line-height:1.3;margin:0}
h1{font-size:45pt;color:white;margin:34pt 0 10pt}
h2{font-size:22pt;color:#113849;margin:0 0 17pt}
h3{font-size:13.6pt;margin:14pt 0 6pt;color:#03736a}
p{margin:0 0 9pt}
table{border-collapse:collapse;width:100%;font-size:9.7pt;margin:9pt 0 13pt;line-height:1.45}
th,td{padding:4pt 5pt;text-align:left;border-bottom:.6pt solid #c4dcd9;vertical-align:top}
th{background-color:#164759;color:#ffffff;font-weight:bold}
td{background-color:#f2f7f7}
pre,code{font-family:Mono,monospace;font-size:9.5pt;color:#005957;line-height:1.37}
pre{background-color:#e9f5f3;padding:9pt;margin:9pt 0}
a{color:#00746d}
blockquote{margin:12pt 0;padding:7pt 9pt 1pt;border-left:2pt solid #df9345;background-color:#fff5e9}
li{margin-bottom:5pt}ul,ol{padding-left:17pt}
"""
cover="""
body{color:#dcf2f0;font-size:11pt}
strong{color:#fff;font-size:19pt}
h3{color:#75dac4;margin:18pt 0 9pt}
td,th{background-color:#133f51;color:#f2faf8;border-bottom:.5pt solid #436878}
th{color:#88e0d0}
blockquote{color:#ffcc8b;background-color:#103546;margin:13pt 0 22pt}
"""

def edition(fonts,lang):
    stem="docs/AER-NC-4.0-"+lang
    parts=re.split(r'(?m)(?=^## )',Path(stem+'.md').read_text())
    doc=pdf.open()
    toc=[]
    for i,part in enumerate(parts):
        page=doc.new_page(width=595.28,height=841.89)
        body=subprocess.check_output(["pandoc","-f","gfm","-t","html","--no-highlight","--wrap=none"],input=part.encode()).decode()
        body=re.sub(r'<colgroup>.*?</colgroup>','',body,flags=re.S)
        body=re.sub(r'[⁰¹²³⁴⁵⁶⁷⁸⁹]+',lambda m:'<sup>'+m[0].translate(str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹","0123456789"))+'</sup>',body)
        body=body.replace('₂','<sub>2</sub>')
        toc.append([1,part.splitlines()[0].lstrip('# '),i+1])
        ink=pdf.utils.getColor('white') if not i else (0.074,0.30,0.33)
        line=(.24,.45,.48) if not i else (.68,.81,.8)
        if i==0:
            page.draw_rect(page.rect,color=None,fill=(.063,.208,.275))
            page.draw_rect((0,0,595.28,10),color=None,fill=(.21,.78,.67))
        for y in (46,796):
            page.draw_line((49,y),(546,y),width=.55,color=line)
        page.insert_text((49,36),'AER-NC     /     BINARY FORMAT SPECIFICATION',fontsize=9,fontname="hebo",color=ink)
        page.insert_text((481,36),'REV. 04    /    '+lang,fontsize=8.5,fontname="hebo",color=ink)
        page.insert_text((49,814),'AER-NC 4.0     /     2026-12-16',fontsize=8.5,fontname="hebo",color=ink)
        page.insert_text((511,814),f'{i+1:02}  /  {len(parts):02}',fontsize=8.5,fontname="hebo",color=ink)
        spare,scale=page.insert_htmlbox((49,65,546,779),body,css=CSS+('' if i else cover),archive=fonts)
        print(lang,i+1,round(spare,1),round(scale,3))
        if scale<.73 or spare<0:
            raise ValueError("layout")
    doc.set_toc(toc)
    doc.set_metadata({"title":"AER-NC 4.0 · "+("分层科学数组无损归档二进制规范" if lang=="CN" else "Binary Format Specification"),"subject":"Wire revision 4"})

    doc.save(stem+".pdf",garbage=4,deflate=True)
    doc.close()

with tempfile.TemporaryDirectory(dir=".") as d:
    for weight in ("Regular","Bold"):
        font=TTFont("/usr/share/fonts/opentype/noto/NotoSansCJK-"+weight+".ttc",fontNumber=2)
        chars="".join(p.read_text() for p in Path("docs").glob("*.md"))+"•‘’“”–—"
        opts=subset.Options()
        opts.retain_gids=True
        sub=subset.Subsetter(options=opts)
        sub.populate(text=chars+"".join(map(chr,range(32,127))))
        sub.subset(font)
        font.save(Path(d)/(weight+".otf"))
    (Path(d)/"Mono.ttf").write_bytes(Path('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf').read_bytes())
    archive=pdf.Archive(d)
    for lang in ("CN","EN"):
        edition(archive,lang)
