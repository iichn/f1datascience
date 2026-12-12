"""Build the editable course report and an independently typeset PDF, offline.

Uses frozen project results only; never downloads data or refits a model.
Requires optional requirements-docs.txt and Times New Roman fonts on Windows.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from PIL import Image as PILImage
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.opc.constants import RELATIONSHIP_TYPE
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables/report"
ASSETS = ROOT / "reports/defense"
CONTENT = OUT / "content.json"
NAME = "02_Отчёт_Formula_1_v2"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def diagrams():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    blue, green = "#244966", "#286b65"

    def box(ax, xy, wh, title, body, color=blue):
        x, y = xy; w, h = wh
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.035",fc="#f4f7fa",ec=color,lw=1.3))
        ax.text(x+w/2,y+h-.23,title,ha="center",va="top",weight="bold",fontsize=13,color=color)
        ax.text(x+.10,y+h-.68,body,ha="left",va="top",fontsize=11.4,linespacing=1.22)

    def arrow(ax, start, end, label=None):
        ax.annotate("",end,start,arrowprops={"arrowstyle":"->","color":"#65778b","lw":1.4})
        if label:
            ax.text((start[0]+end[0])/2,(start[1]+end[1])/2+.13,label,ha="center",fontsize=11)

    fig, ax = plt.subplots(figsize=(14,5.2))
    ax.set(xlim=(0,14),ylim=(0,5.2));ax.axis("off")
    cards=[("SESSION","PK: Year, Round, R/Q\nGrandPrix"),
           ("DRIVER_SESSION","PK: Session + Driver\nTeam, Grid, FinalPosition"),
           ("LAP","PK: DriverSession + Lap\nLapTime, TyreLife\nIsAccurate, Deleted"),
           ("TELEMETRY","PK: Lap + SessionTime\nSpeed, RPM, Throttle\nBrake, nGear, Distance")]
    for i,(title,body) in enumerate(cards):
        box(ax,(.15+3.5*i,2.75),(3.1,2.15),title,body)
        if i:arrow(ax,(.15+3.5*(i-1)+3.1,3.9),(.15+3.5*i,3.9),"1:N")
    box(ax,(.15,.15),(3.1,1.75),"WEATHER","PK: Session + Time\nAirTemp, TrackTemp, Rain",green)
    arrow(ax,(1.7,2.75),(1.7,1.9),"1:N")
    ax.text(4,.9,"PK — составной ключ; Session — идентификатор сессии.\nСвязи концептуальные. MongoDB хранит плоские документы.\nПогода сопоставляется по времени, не по номеру круга.",fontsize=10,va="center",linespacing=1.7)
    fig.tight_layout(pad=.2);fig.savefig(ASSETS/"data_model.png",dpi=200,bbox_inches="tight");plt.close(fig)

    fig, ax = plt.subplots(figsize=(14,5.3))
    ax.set(xlim=(0,14),ylim=(0,5.3));ax.axis("off")
    titles=[("FastF1 → CSV","88 сессий\n+ метаданные"),("Parquet","56,32 млн строк\nтипизация"),("Spark local[2]","5 исходных задач\nполный набор"),("Проверка","Spark + pandas\n+ scikit-learn"),("Результаты","JSON, CSV\nграфики"),("Streamlit","просмотр\nбез полной БД")]
    for i,(title,body) in enumerate(titles):
        x=.1+2.35*i
        box(ax,(x,3.15),(2.05,1.7),title,body)
        if i:arrow(ax,(x-.3,4),(x,4))
    ax.axhline(2.7,color="#c1ccd6",ls="--",lw=1)
    ax.text(.15,2.4,"Отдельная интеграционная проверка: 40 000 строк из четырёх сэмплов",color=green,weight="bold",fontsize=11)
    for x,title,body in [(2.5,"Kafka","1 брокер\n3 партиции"),(6,"MongoDB","standalone\nupsert по SHA-256"),(9.5,"Spark Connector","count + avg(Speed)\nсверка с CSV")]:
        box(ax,(x,.3),(3,1.7),title,body,green)
    arrow(ax,(1.1,3.15),(1.1,1.15));arrow(ax,(1.1,1.15),(2.5,1.15))
    arrow(ax,(5.5,1.15),(6,1.15));arrow(ax,(9,1.15),(9.5,1.15))
    fig.tight_layout(pad=.2);fig.savefig(ASSETS/"architecture.png",dpi=200,bbox_inches="tight");plt.close(fig)


def context():
    f=read_json(ASSETS/"facts.json");d=f["dataset"];v=f["validated"];forecast=v["forecast"]
    integer=lambda x:f"{x:,}".replace(","," ")
    return dict(rows=integer(d["telemetry_rows"]),original_rows=integer(d["csv_original_rows"]),
        recovery_rows=integer(d["recovery_rows"]),sessions=d["sessions"],laps=integer(d["exported_laps"]),
        reported_laps=integer(d["source_reported_laps"]),driver_events=v["sensitivity"]["task2"]["driver_events"],
        corners=integer(v["sensitivity"]["task2"]["corners"]),train_rows=forecast["train_rows"],
        test_rows=forecast["test_rows"],common_rows=forecast["common_evaluation_rows"],
        ridge_mae=f'{forecast["metrics"]["RidgePrediction"]["mae"]:.4f}'.replace(".",","),
        grid_mae=f'{forecast["metrics"]["GridBaseline"]["mae"]:.4f}'.replace(".",","),
        current_mae=f'{forecast["metrics"]["CurrentPositionBaseline"]["mae"]:.4f}'.replace(".",","))


def expand_content(raw):
    replacements=context()
    def walk(value):
        if isinstance(value,str):
            for key,text in replacements.items():value=value.replace("{"+key+"}",str(text))
            return value
        if isinstance(value,list):return [walk(x) for x in value]
        if isinstance(value,dict):return {k:walk(v) for k,v in value.items()}
        return value
    return walk(raw)


def hyperlink(paragraph, label, url):
    rel=paragraph.part.relate_to(url,RELATIONSHIP_TYPE.HYPERLINK,is_external=True)
    link=OxmlElement("w:hyperlink");link.set(qn("r:id"),rel)
    run=OxmlElement("w:r");properties=OxmlElement("w:rPr")
    color=OxmlElement("w:color");color.set(qn("w:val"),"244966");properties.append(color)
    run.append(properties);text=OxmlElement("w:t");text.text=label;run.append(text);link.append(run)
    paragraph._p.append(link)


def docx_build(c):
    doc=Document();s=doc.sections[0]
    s.page_width=Cm(21);s.page_height=Cm(29.7)
    s.top_margin=Cm(1.8);s.bottom_margin=Cm(1.8);s.left_margin=Cm(2.1);s.right_margin=Cm(1.9)
    s.header_distance=Cm(.7);s.footer_distance=Cm(.7);s.different_first_page_header_footer=True
    normal=doc.styles["Normal"];normal.font.name="Times New Roman";normal.font.size=Pt(11.5)
    normal.paragraph_format.line_spacing=1.10;normal.paragraph_format.space_after=Pt(6)
    normal.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    for name,size in [("Heading 1",15),("Heading 2",12),("Caption",10)]:
        style=doc.styles[name];style.font.name="Times New Roman";style.font.size=Pt(size)
        style.font.color.rgb=RGBColor.from_string("1D354B")
        style.paragraph_format.space_before=Pt(5);style.paragraph_format.space_after=Pt(7)
    footer=s.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    field=OxmlElement("w:fldSimple");field.set(qn("w:instr"),"PAGE");footer._p.append(field)
    for text,size,bold in [(c["university"],14,True),("09.04.04 «Программная инженерия»",12,False),
        ("\nОТЧЁТ ПО КУРСОВОМУ ПРОЕКТУ",16,True),("по дисциплине «"+c["course"]+"»",13,False),
        ("\n"+c["title"],16,True)]:
        p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
        r=p.add_run(text);r.font.size=Pt(size);r.bold=bold;p.paragraph_format.space_after=Pt(14)
    p=doc.add_paragraph("Выполнили студенты группы "+c["group"]+":");p.alignment=WD_ALIGN_PARAGRAPH.LEFT
    for author in c["authors"]:
        p=doc.add_paragraph(author+"   __________________");p.alignment=WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_after=Pt(4)
    p=doc.add_paragraph("Преподаватель: "+c["instructor"]+"   __________________");p.alignment=WD_ALIGN_PARAGRAPH.LEFT
    p=doc.add_paragraph("\nСанкт-Петербург, 2026");p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    for page in c["pages"]:
        doc.add_page_break();doc.add_heading(page["heading"],level=1)
        for block in page["blocks"]:
            kind=block["kind"]
            if kind in {"p","reference","formula"}:
                p=doc.add_paragraph(block["text"])
                if kind=="reference":
                    p.add_run("\n");hyperlink(p,block["url"],block["url"])
                if kind=="formula":
                    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
                    for r in p.runs:r.italic=True
            elif kind=="h2":doc.add_heading(block["text"],level=2)
            elif kind=="figure":
                p=doc.add_paragraph();p.alignment=WD_ALIGN_PARAGRAPH.CENTER
                p.add_run().add_picture(str(ROOT/block["file"]),width=Cm(block["width"]))
                p.paragraph_format.space_after=Pt(2)
                p=doc.add_paragraph(block["caption"],style="Caption");p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            elif kind=="table":
                doc.add_paragraph(block["caption"],style="Caption")
                table=doc.add_table(rows=1,cols=len(block["headers"]));table.style="Table Grid"
                for cell,text in zip(table.rows[0].cells,block["headers"]):cell.text=text
                for row in block["rows"]:
                    for cell,text in zip(table.add_row().cells,row):cell.text=str(text)
                for ri,row in enumerate(table.rows):
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            p.paragraph_format.space_after=Pt(3);p.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.LEFT
                            for r in p.runs:r.font.size=Pt(9.8);r.bold=(ri==0)
                    props=row._tr.get_or_add_trPr();props.append(OxmlElement("w:cantSplit"))
                table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
                doc.add_paragraph().paragraph_format.space_after=Pt(0)
    doc.core_properties.title=c["title"];doc.core_properties.author="; ".join(c["authors"])
    doc.core_properties.subject=c["course"];doc.core_properties.comments=c["status"]
    doc.save(OUT/(NAME+".docx"))


def pdf_build(c,font_dir):
    for name,file in [("Report","times.ttf"),("Report-Bold","timesbd.ttf"),("Report-Italic","timesi.ttf"),("Report-BoldItalic","timesbi.ttf")]:
        pdfmetrics.registerFont(TTFont(name,str(font_dir/file)))
    pdfmetrics.registerFontFamily("Report",normal="Report",bold="Report-Bold",italic="Report-Italic",boldItalic="Report-BoldItalic")
    body=ParagraphStyle("body",fontName="Report",fontSize=11.5,leading=14.1,spaceAfter=6,alignment=TA_JUSTIFY)
    heading=ParagraphStyle("heading",parent=body,fontName="Report-Bold",fontSize=15,leading=18,spaceAfter=12,alignment=TA_LEFT)
    sub=ParagraphStyle("sub",parent=body,fontName="Report-Bold",fontSize=12,leading=15,spaceBefore=4,spaceAfter=7,alignment=TA_LEFT)
    center=ParagraphStyle("center",parent=body,alignment=TA_CENTER)
    title=ParagraphStyle("title",parent=center,fontName="Report-Bold",fontSize=17,leading=21,spaceAfter=15)
    caption=ParagraphStyle("caption",parent=center,fontSize=9.8,leading=11.8,spaceAfter=9,textColor=colors.HexColor("#244966"))
    cell=ParagraphStyle("cell",parent=body,fontSize=9.5,leading=11.5,spaceAfter=0,alignment=TA_LEFT)
    width=A4[0]-4*cm;height=A4[1]-3.6*cm
    para=lambda text,style=body:Paragraph(escape(text).replace("\n","<br/>"),style)
    story=[Spacer(1,20),para(c["university"],title),para("09.04.04 «Программная инженерия»",center),Spacer(1,22),
        para("ОТЧЁТ ПО КУРСОВОМУ ПРОЕКТУ",title),para("по дисциплине «"+c["course"]+"»",center),Spacer(1,18),
        para(c["title"],title),Spacer(1,23),para("Выполнили студенты группы "+c["group"]+":"),
        *[para(a+"   __________________") for a in c["authors"]],Spacer(1,10),para("Преподаватель: "+c["instructor"]+"   __________________"),
        Spacer(1,18),para("Санкт-Петербург, 2026",center)]
    measured=[]
    for page in c["pages"]:
        flow=[para(page["heading"],heading)]
        for b in page["blocks"]:
            kind=b["kind"]
            if kind=="p":flow.append(para(b["text"]))
            elif kind=="h2":flow.append(para(b["text"],sub))
            elif kind=="formula":flow.append(para(b["text"],center))
            elif kind=="reference":
                flow.append(Paragraph(escape(b["text"])+"<br/><link href='"+escape(b["url"])+"' color='#244966'>"+escape(b["url"])+"</link>",body))
            elif kind=="figure":
                path=ROOT/b["file"]
                with PILImage.open(path) as im:w,h=im.size
                flow.extend([Image(str(path),width=b["width"]*cm,height=b["width"]*cm*h/w),para(b["caption"],caption)])
            elif kind=="table":
                flow.append(para(b["caption"],caption))
                data=[[para(str(v),cell) for v in row] for row in [b["headers"]]+b["rows"]]
                table=Table(data,colWidths=[width/len(b["headers"])]*len(b["headers"]),repeatRows=1,hAlign="LEFT")
                table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#eaf0f5")),("VALIGN",(0,0),(-1,-1),"TOP"),
                    ("GRID",(0,0),(-1,-1),.4,colors.HexColor("#bac6d2")),("LEFTPADDING",(0,0),(-1,-1),6),
                    ("RIGHTPADDING",(0,0),(-1,-1),6),("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
                flow.extend([table,Spacer(1,9)])
        # A strict preflight prevents quietly shrinking text or overflowing a page.
        used=sum(x.wrap(width-12,height)[1]+x.getSpaceBefore()+x.getSpaceAfter() for x in flow)
        measured.append({"heading":page["heading"],"estimated_height_pt":round(used,1),"available_height_pt":round(height-12,1)})
        if used>height-12:raise ValueError(f"Page too tall: {page['heading']}: {used:.1f} > {height-12:.1f}")
        story.extend([PageBreak(),*flow])

    def footer(canvas,doc):
        if doc.page>1:
            canvas.setFont("Report",8);canvas.setFillColor(colors.HexColor("#637487"))
            canvas.drawCentredString(A4[0]/2,24,str(doc.page))
    doc=SimpleDocTemplate(str(OUT/(NAME+".pdf")),pagesize=A4,leftMargin=2*cm,rightMargin=2*cm,
        topMargin=1.8*cm,bottomMargin=1.8*cm,title=c["title"],author="; ".join(c["authors"]))
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    return measured


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--font-dir",type=Path,default=Path("C:/Windows/Fonts"));a=p.parse_args()
    OUT.mkdir(parents=True,exist_ok=True);diagrams()
    c=expand_content(read_json(CONTENT));measurements=pdf_build(c,a.font_dir);docx_build(c)
    import fitz
    pdf=fitz.open(OUT/(NAME+".pdf"))
    assert len(pdf)==len(c["pages"])+1,("Unexpected overflow",len(pdf))
    for page in pdf:
        text=page.get_text()
        assert len(text.strip())>100,"Empty page"
        assert "\ufffd" not in text and "\x00" not in text,"Missing or replacement glyph in PDF"
    report={"status":"passed","pdf_pages":len(pdf),"body_pages":len(c["pages"])-3,"introduction_pages":1,"conclusion_pages":1,
        "figures":sum(b["kind"]=="figure" for pg in c["pages"] for b in pg["blocks"]),
        "references":sum(b["kind"]=="reference" for pg in c["pages"] for b in pg["blocks"]),
        "content_sha256":hashlib.sha256(CONTENT.read_bytes()).hexdigest(),
        "facts_sha256":hashlib.sha256((ASSETS/"facts.json").read_bytes()).hexdigest(),
        "layout":measurements,"note":"PDF is independently typeset from the same content, not exported by Microsoft Word. DOCX pagination may differ."}
    (ASSETS/"report_checks.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="layout"},ensure_ascii=False,indent=2))


if __name__=="__main__":main()
