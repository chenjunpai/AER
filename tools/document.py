"""Build the HTML and PDF editions. Requires Markdown, WeasyPrint and Noto CJK fonts."""

from pathlib import Path
from weasyprint import HTML
import markdown

base = Path("docs/AER-NC-3.0")
sections = Path(str(base) + ".md").read_text().split("\n## ")
css = """
@page{size:A4;margin:0}
*{box-sizing:border-box}
body{margin:0;background:#fff;font:10.2pt/1.62 "Noto Sans CJK SC",sans-serif;color:#143242}
section{position:relative;width:210mm;min-height:296.7mm;margin:auto;background:white;padding:24mm 19mm 23mm;break-before:page}
section:first-child{break-before:auto}
header,footer{position:absolute;left:19mm;right:19mm;display:flex;justify-content:space-between;color:#296165;font:600 8pt/1.4 "DejaVu Sans","Noto Sans CJK SC";letter-spacing:.8pt}
header{top:11mm;padding-bottom:3mm;border-bottom:.55pt solid #98bbbc}
footer{bottom:10mm;padding-top:3mm;border-top:.55pt solid #98bbbc}
header b,footer b{color:#00786c}
h1{font:bold 47pt/1.1 "DejaVu Sans";letter-spacing:-2pt;margin:12mm 0 2mm;color:white}
h2{font-size:21pt;line-height:1.38;margin:1mm 0 6mm;color:#133847}
h3{font-size:13pt;line-height:1.4;margin:5.3mm 0 2.4mm;color:#007268}
p{margin:0 0 3.1mm;line-break:strict;overflow-wrap:anywhere}
blockquote{margin:4mm 0;background:#fdf5e6;padding:3mm 4mm;border-left:2.5pt solid #db8a3b}
blockquote p{margin:0}
code,pre{font:9.1pt/1.5 "DejaVu Sans Mono","Noto Sans CJK SC";color:#005753}
pre{margin:3mm 0 4mm;padding:3.5mm 4mm;white-space:pre-wrap;background:#eaf4f3;border-radius:1.5mm}
a{color:#006c69;text-decoration:underline;text-underline-offset:1.5pt}
table{border-collapse:collapse;width:100%;font-size:9.6pt;line-height:1.55;margin:3mm 0 4.5mm}
th,td{text-align:left;padding:1.85mm 2.4mm;border-bottom:.5pt solid #ccdddf}
section:nth-child(10) td,section:nth-child(10) th{padding:1.15mm 2mm}section:nth-child(7) td{padding:1.55mm 2mm}th{background:#154151;color:#fff;font-weight:600}
td:first-child{white-space:nowrap;font-weight:600}
tbody tr:nth-child(even){background:#f0f6f6}
ol,ul{padding-left:6mm}li{margin:0 0 2.5mm}
.cover{background:#0b3341;color:#d7ebed;border-top:4mm solid #41c5ae}
.cover h3,.cover b,.cover footer,.cover header{color:#80deca}
.cover strong{color:white;font-size:20.5pt}
.cover p:nth-of-type(2){font:11pt "DejaVu Sans";color:#a8cacc}
.cover blockquote{background:none;border-color:#ffb464;color:#ffd496;padding:1mm 3mm;margin:7mm 0 9mm}
.cover td,.cover th{background:#123e4c;border-color:#29606a;padding:1.6mm 2mm}
.cover th{color:#87e5cf}.cover header,.cover footer{border-color:#36636d}
@media screen{section{margin:14px auto;box-shadow:0 2px 16px #14324212} @media(max-width:800px){ section{width:100%;padding:64px 5% 74px;min-height:auto}header,footer{left:5%;right:5%;font-size:7pt}h1{font-size:35pt}table{font-size:9pt}td:first-child{white-space:normal}pre{overflow:auto}}}
@media print{body{background:white}section{height:296.8mm}*{-webkit-print-color-adjust:exact}}
"""
out = (
    '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AER-NC 3.0 · 分层科学数组无损归档二进制规范</title><style>'
    + css
    + "</style><body>"
)
for i, s in enumerate(sections):
    label = (
        "BINARY FORMAT SPECIFICATION"
        if not i
        else "AER-NC    /    FORMAT SPECIFICATION"
    )
    content = markdown.markdown(
        ("## " if i else "") + s, extensions=["tables", "fenced_code"]
    )
    out += f'<section class="{"part" if i else "cover"}"><header><b>{label}</b><span>REVISION 03　 /　 3.0.1</span></header><main>{content}</main><footer><span>AER-NC　/　分层科学数组无损归档</span><b>{i + 1:02}　 /　 {len(sections):02}</b></footer></section>'
out += "</body></html>"
html = Path(str(base) + ".html")
html.write_text(out)

doc = HTML(string=out).render()
for i, page in enumerate(doc.pages):
    lines = [
        b
        for b in page._page_box.descendants()
        if hasattr(b, "text") and b.position_y > 80 and b.position_y < 1040
    ]
    print(
        i + 1,
        round(max((x.position_y + x.height for x in lines), default=0)),
        lines[0].text[:18] if lines else "",
    )
doc.write_pdf(str(base) + ".pdf")
