"""Editable PPTX and matching independently rendered PDF from frozen F1 results.

All presentation objects (except scientific plots and real UI screenshots) are editable.
No model training, external services, Office automation or data downloads.
"""
import csv
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'deliverables/slides';ASSETS=OUT/'assets/v2'
SLIDE_NAME='03_Презентация_Formula_1_v2'
FACTS=ROOT/'reports/defense/facts.json'
FOLLOWUP=ROOT/'reports/defense/followup.json'
F=json.loads(FACTS.read_text(encoding='utf-8'))
UPDATED=json.loads(FOLLOWUP.read_text(encoding='utf-8'))
META=json.loads((ROOT/'deliverables/report/content.json').read_text(encoding='utf-8'))
NAVY='10263B';TEAL='177F79';INK='17354D';MUTED='506477';BG='F2F5F8';WHITE='FFFFFF';ORANGE='D77833'
W,H=13.333333,7.5
ASSETS.mkdir(parents=True,exist_ok=True)
for name,file in [('Arial','arial.ttf'),('Arial-Bold','arialbd.ttf')]:
    pdfmetrics.registerFont(TTFont(name,str(Path('C:/Windows/Fonts')/file)))


def decimal(value, digits=2):
    return f'{value:.{digits}f}'.replace('.', ',').replace('-', '−')


def read_rows(path):
    with (ROOT/path).open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def plots():
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':15,'axes.spines.top':False,'axes.spines.right':False,'axes.labelsize':16,'xtick.labelsize':14,'ytick.labelsize':14})
    def save(fig,name):
        fig.tight_layout(pad=1.1);fig.savefig(ASSETS/name,dpi=180,facecolor='white');plt.close(fig)
    fuel=F['validated']['sensitivity']['task1']['fuel_sensitivity']
    fig,ax=plt.subplots(figsize=(9,5.1))
    for comp,color in [('HARD','#4E6C88'),('MEDIUM','#177F79'),('SOFT','#D77833')]:
        g=[x for x in fuel if x['compound']==comp]
        ax.plot([x['fuel_correction'] for x in g],[x['median_seconds_per_lap'] for x in g],'-o',label=comp,color=color,lw=2.5)
        ax.fill_between([x['fuel_correction'] for x in g],[x['ci_low'] for x in g],[x['ci_high'] for x in g],color=color,alpha=.12)
    ax.axhline(0,color='#8996a3',lw=1);ax.set_xlabel('Поправка на топливо, с/круг');ax.set_ylabel('Тренд времени, с/круг');ax.legend(ncol=3,fontsize=13,loc='upper left');save(fig,'tyres.png')
    rows=read_rows('reports/method-validation/task2_event_bootstrap.csv')
    g=[r for r in rows if r['metric']=='dMinSpeed' and (r['Driver1'],r['Driver2']) in [('BOT','ZHO'),('GAS','TSU'),('LEC','SAI'),('PER','VER')]]
    fig,ax=plt.subplots(figsize=(9,5.1));m=np.array([float(r['equal_event_mean']) for r in g]);lo=np.array([float(r['ci_low']) for r in g]);hi=np.array([float(r['ci_high']) for r in g])
    ax.errorbar(m,range(len(g)),xerr=[m-lo,hi-m],fmt='o',capsize=7,color='#177F79',markersize=9,lw=2)
    ax.set_yticks(range(len(g)),[r['Driver1']+' − '+r['Driver2']+'  (n='+r['events']+')' for r in g]);ax.axvline(0,color='#8996a3',lw=1);ax.set_xlabel('Минимальная скорость: первый − второй, км/ч');ax.set_ylim(-.7,len(g)-.3);save(fig,'teammates.png')
    fig,ax=plt.subplots(figsize=(9,5.1));c=F['validated']['clustering']['candidates'];ax.plot([x['k'] for x in c],[x['silhouette'] for x in c],'-o',color='#177F79',lw=3,markersize=9);ax.set_xticks(range(2,7));ax.set_xlabel('Число кластеров k');ax.set_ylabel('Silhouette');ax.annotate('0,7424',xy=(2,c[0]['silhouette']),xytext=(2.25,.735),fontsize=18,color='#177F79');save(fig,'clusters.png')
    fig,ax=plt.subplots(figsize=(9,5.1))
    metrics=UPDATED['forecast']['metrics']
    methods=['GridBaseline','CurrentPositionBaseline','RidgePrediction']
    positions=np.arange(len(methods))
    for metric,offset,color in [('mae',-.18,'#177F79'),('rmse',.18,'#637F9A')]:
        values=[metrics[method][metric] for method in methods]
        bars=ax.bar(positions+offset,values,width=.34,label=metric.upper(),color=color)
        ax.bar_label(bars,labels=[decimal(v) for v in values],fontsize=16,padding=5)
    ax.set_xticks(positions,['Стартовая\nпозиция','Текущая\nпозиция','Ridge: относительный\nтемп'])
    ax.set_ylim(0,6.4)
    ax.set_ylabel('Ошибка, позиции')
    ax.legend(ncol=2,loc='upper right',frameon=False)
    save(fig,'forecast.png')


class Deck:
    def __init__(self):
        self.prs=Presentation();self.prs.slide_width=Inches(W);self.prs.slide_height=Inches(H)
        self.pdf=Canvas(str(OUT/(SLIDE_NAME+'.pdf')),pagesize=(W*72,H*72))
        self.pdf.setTitle(META['title']);self.pdf.setAuthor('; '.join(META['authors']))
        self.n=0;self.notes=[];self.checks=[];self.font_sizes=[]

    def rect(self,x,y,w,h,color,radius=False):
        shape=self.s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,Inches(x),Inches(y),Inches(w),Inches(h))
        shape.fill.solid();shape.fill.fore_color.rgb=RGBColor.from_string(color);shape.line.fill.background()
        if radius:shape.adjustments[0]=.07
        self.pdf.setFillColor('#'+color)
        if radius:self.pdf.roundRect(x*72,(H-y-h)*72,w*72,h*72,8,fill=1,stroke=0)
        else:self.pdf.rect(x*72,(H-y-h)*72,w*72,h*72,fill=1,stroke=0)

    def txt(self,text,x,y,w,h,size=20,color=INK,bold=False,url=None):
        font='Arial-Bold' if bold else 'Arial'
        lines=[]
        for paragraph in str(text).split('\n'):
            if not paragraph:lines.append('');continue
            current=''
            for word in paragraph.split():
                candidate=(current+' '+word).strip()
                if pdfmetrics.stringWidth(candidate,font,size)>w*72-2 and current:
                    lines.append(current);current=word
                else:current=candidate
            lines.append(current)
        leading=size*1.20
        assert len(lines)*leading<=h*72+1,(self.n,text,len(lines)*leading,h*72)
        for line in lines:assert pdfmetrics.stringWidth(line,font,size)<=w*72+1,(self.n,'wide line',line)
        tb=self.s.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h));tf=tb.text_frame
        tf.clear();tf.margin_left=tf.margin_right=tf.margin_top=tf.margin_bottom=0;tf.word_wrap=False;tf.vertical_anchor=MSO_ANCHOR.TOP;tf.auto_size=MSO_AUTO_SIZE.NONE
        for i,line in enumerate(lines):
            p=tf.paragraphs[0] if i==0 else tf.add_paragraph();p.space_before=p.space_after=Pt(0);p.line_spacing=Pt(leading)
            r=p.add_run();r.text=line;r.font.name='Arial';r.font.size=Pt(size);r.font.bold=bold;r.font.color.rgb=RGBColor.from_string(color)
            if url:r.hyperlink.address=url
        self.pdf.setFillColor('#'+color);self.pdf.setFont(font,size)
        for i,line in enumerate(lines):self.pdf.drawString(x*72,(H-y)*72-size-i*leading,line)
        if url:self.pdf.linkURL(url,(x*72,(H-y-h)*72,(x+w)*72,(H-y)*72),relative=0)
        self.font_sizes.append(size)
        self.checks.append((self.n,x,y,w,h,'text'))

    def image(self,path,x,y,w,h):
        path=Path(path)
        with Image.open(path) as im:iw,ih=im.size
        scale=min(w/iw,h/ih);dw=iw*scale;dh=ih*scale;x+=(w-dw)/2;y+=(h-dh)/2
        self.s.shapes.add_picture(str(path),Inches(x),Inches(y),width=Inches(dw),height=Inches(dh))
        self.pdf.drawImage(str(path),x*72,(H-y-dh)*72,dw*72,dh*72,mask='auto')
        self.checks.append((self.n,x,y,dw,dh,'image'))

    def new(self,title,kicker,notes,takeaway=None):
        if self.n:self.pdf.showPage()
        self.n+=1;self.s=self.prs.slides.add_slide(self.prs.slide_layouts[6]);self.rect(0,0,W,H,BG)
        self.rect(0,0,.15,H,TEAL);self.txt(kicker.upper(),.55,.25,12,.25,11,TEAL,True)
        self.txt(title,.55,.65,12.2,.65,29,NAVY,True)
        self.txt('FORMULA 1  /  2021–2022  /  ПРЕДЗАЩИТА',.55,7.16,11,.2,10,MUTED)
        self.txt(str(self.n),12.25,7.13,.55,.25,12,MUTED)
        if takeaway:
            self.rect(.55,6.52,12.2,.46,TEAL,True);self.txt(takeaway,.72,6.6,11.85,.3,15,WHITE,True)
        self.s.notes_slide.notes_text_frame.text=notes
        self.notes.append({'slide':self.n,'title':title,'notes':notes})

    def card(self,x,y,w,h,title,body,size=19):
        self.rect(x,y,w,h,WHITE,True);self.rect(x,y,.045,h,TEAL)
        self.txt(title,x+.2,y+.15,w-.4,.8,22,TEAL,True)
        self.txt(body,x+.2,y+1.0,w-.4,h-1.1,size)

    def table(self,headers,rows,x=.55,y=1.55,width=12.2,rowh=.65,widths=None,size=17):
        widths=widths or [width/len(headers)]*len(headers)
        for i,row in enumerate([headers]+rows):
            xx=x
            for w,value in zip(widths,row):
                self.rect(xx,y+i*rowh,w-.025,rowh-.025,NAVY if i==0 else WHITE)
                self.txt(str(value),xx+.12,y+i*rowh+.12,w-.25,rowh-.18,size,WHITE if i==0 else INK,i==0)
                xx+=w

    def chart(self,path,title,body):
        self.rect(.55,1.55,8.1,4.7,WHITE,True);self.image(path,.65,1.65,7.9,4.5)
        self.card(8.9,1.55,3.85,4.7,title,body,18)

    def done(self):
        self.pdf.save();self.prs.save(OUT/(SLIDE_NAME+'.pptx'))
        for n,x,y,w,h,kind in self.checks:assert x>=0 and y>=0 and x+w<=W+.01 and y+h<=H+.01,(n,kind,'outside slide')
        (OUT/'speaker_notes_v2.json').write_text(json.dumps(self.notes,ensure_ascii=False,indent=2),encoding='utf-8')
        text='ПОДГОТОВКА К ВЫСТУПЛЕНИЮ — FORMULA 1\n\nОриентир: 12–15 минут, уточнить лимит у преподавателя. Заметки — для репетиции, не для чтения с телефона.\n\n'
        text+='\n\n'.join(str(n['slide'])+'. '+n['title']+'\n'+n['notes'] for n in self.notes)
        (OUT/'Заметки_для_выступления_v2.txt').write_text(text,encoding='utf-8-sig')
        import fitz
        doc=fitz.open(OUT/(SLIDE_NAME+'.pdf'));assert len(doc)==self.n
        for p in doc:assert '\x00' not in p.get_text() and '\ufffd' not in p.get_text()
        check={'status':'passed','slides':self.n,'notes':len(self.notes),'bounds_checks':len(self.checks),'minimum_font_pt':min(self.font_sizes),
            'facts_sha256':hashlib.sha256(FACTS.read_bytes()).hexdigest(),
            'followup_sha256':hashlib.sha256(FOLLOWUP.read_bytes()).hexdigest(),
            'pdf':'Same layout operations as PPTX; independent PDF renderer, not Office conversion.'}
        (ROOT/'reports/defense/slides_checks_v2.json').write_text(json.dumps(check,indent=2),encoding='utf-8')
        print(json.dumps(check,ensure_ascii=False))


def main():
    plots();d=Deck()
    tyres=UPDATED['paired_tyres']['0.055']
    tyre_lo,tyre_hi=(decimal(x,4) for x in tyres['ci'])
    anomaly=UPDATED['anomaly']
    forecast=UPDATED['forecast']
    forecast_lo,forecast_hi=(decimal(x,3) for x in forecast['model_minus_grid_mae_95pct_race_bootstrap'])
    old_mae=decimal(F['validated']['forecast']['metrics']['RidgePrediction']['mae'])
    new_mae=decimal(forecast['metrics']['RidgePrediction']['mae'])
    cluster_rows=read_rows('reports/method-validation/task4_track_clusters.csv')
    large_cluster=[x['GrandPrix'] for x in cluster_rows if x['Cluster']=='0']
    small_cluster=[x['GrandPrix'] for x in cluster_rows if x['Cluster']=='1']
    d.new('Анализ телеметрии Formula 1','Курсовой проект • СПбПУ Петра Великого',
        'Представить команду и полное название темы. Работа связывает пять аналитических задач, но имеет общую проверку данных. Назвать период 2021–2022. Длинное название сохранено на титуле, краткое используется дальше.')
    d.rect(0,0,W,H,NAVY);d.rect(.55,.5,1.0,.08,TEAL)
    d.txt('Санкт-Петербургский политехнический университет Петра Великого',.55,.75,12.2,.4,19,WHITE)
    d.txt('Курсовой проект',.55,1.35,12,.5,24,'72CCC2',True)
    d.txt(META['title'],.55,2.0,12.1,1.65,29,WHITE,True)
    d.txt('Наука о данных и аналитика больших объёмов информации',.55,3.9,12,.5,20,WHITE)
    d.txt(f"Группа {META['group']}",.55,4.55,12.1,.35,18,'AFBFCD')
    d.txt('\n'.join(META['authors'][:3]),.55,4.98,5.95,.95,18,WHITE)
    d.txt('\n'.join(META['authors'][3:]),6.75,4.98,6.0,.95,18,WHITE)
    d.txt('Преподаватель: И. В. Никифоров\nСанкт-Петербург • 2026',.55,6.1,12,.8,18,'AFBFCD')

    d.new('Что именно мы исследуем','Объект и постановка','Объяснить, что замер — строка телеметрии, но статистическая единица меняется от задачи к задаче. Источник FastF1 не равен закрытой телеметрии команды. Рассматриваем только основные R и Q; спринты и тренировки отсутствуют. Система нужна для ретроспективного разбора, не для управления гонкой.', '56 млн строк — не 56 млн независимых наблюдений')
    d.card(.55,1.6,5.85,4.5,'Объект','Гоночные автомобили и пилоты Formula 1\n\nХронометраж, телеметрия, погода и результаты\n\n2021–2022: гонки R и квалификации Q')
    d.card(6.65,1.6,6.1,4.5,'Цель и пользователь','Воспроизводимый разбор этапов и проверка прогноза позиции\n\nАналитик: выбрать задачу → изучить результат → проверить ограничения\n\nИсточник: FastF1 3.8.3')

    d.new('Пять задач — пять единиц анализа','План исследования','Кратко назвать пять задач. Здесь же показано исходное распределение ответственности. Это не атрибуция каждого последующего изменения одному человеку. Задача трасс в фактической реализации опирается на доли педалей; это сужение исходной постановки, которое будет отдельно объяснено.')
    d.table(['Задача','Единица анализа','Исходный исполнитель'],[
        ['1. Динамика шин','Стинт пилота в гонке','Даниил Калачин'],['2. Стиль напарников','Пара пилотов на этапе Q','Владимир Андреев'],['3. Аномальные события','Соседние замеры внутри круга','Доонэ Алемайеху Айеле'],['4. Профили трасс','Группа трассы по гонкам','Олеся Коробицына'],['5. Прогноз позиции','Пилот–этап после своего круга 15','Александр Илюшкин']],rowh=.75,widths=[3.5,4.8,3.9],size=18)

    d.new('На что опираются выбранные методы','Аналогичные исследования','Cappello и Hoegh используют модель пространства состояний для деградации, а не наш простой линейный тренд. Todd и соавторы прогнозируют энергию шин по закрытым данным команды, поэтому их метрики несопоставимы с нашими. Rane исследует вклад пилота и конструктора регуляризованной моделью. Версии первой и третьей работы рассматриваем как препринты, не утверждаем факт рецензирования. Полные ссылки в конце.', 'Сопоставляем постановки и ограничения, а не метрики разных целевых переменных')
    d.table(['Работа','Метод и данные','Связь с нашим проектом'],[
        ['Cappello, Hoegh (2025)\narXiv:2512.00640','Скрытый темп, топливо,\nмодель состояний','Наш тренд проще;\nнужна чувствительность'],['Todd и др. (2025)\narXiv:2501.04067','Энергия шин; закрытая\nтелеметрия Mercedes','Другие каналы и цель;\nметрики несопоставимы'],['Rane (2025)\narXiv:2508.00200','Регуляризованная модель\nпилота и конструктора','Контекст команды;\nпроверка во времени']],rowh=1.03,widths=[3.8,4.2,4.2],size=17)

    d.new('Состав локального набора','Данные и охват','В каждом сезоне 22 гонки и 22 квалификации, всего 88 сессий. Оригиналы не перезаписаны: восстановленные записи добавлены отдельно. Источник сообщил 61205 кругов, в экспорте 61203. Отсутствуют два круга STR с недостаточными каналами в кэше; лучшие корректные квалификационные круги для задачи 2 присутствуют. Цифры относятся к нашей локальной выгрузке, не доказывают побайтовое совпадение с данными капитана.', 'Охват всех выбранных сессий не означает идеальное качество каждого замера')
    d.card(.55,1.6,3.9,2,'88','сессий R/Q\n2021–2022',20);d.card(4.7,1.6,3.9,2,'56 319 332','строки телеметрии\nс восстановлением',20);d.card(8.85,1.6,3.9,2,'61 203 / 61 205','круга: экспорт /\nсообщено источником',19)
    d.table(['Исходные CSV','Восстановление','Копия для расчёта'],[['56 302 816 строк','+16 516 строк','Parquet ≈ 4,04 ГиБ'],['≈ 19,94 ГиБ','20 из 22 пропущенных кругов','Счётчики и пропуски сверены']],y=4.0,rowh=.65,size=17)

    d.new('Как связаны данные','Концептуальная модель','Это концептуальная модель, а не утверждение о реляционной БД. MongoDB хранит плоские документы; круги, результаты и погода сохранены отдельными таблицами. Ключ сессии — год, номер этапа, тип. Проверка дубликатов использует сессию, пилота, номер круга и SessionTime. Погода привязывается по времени.', 'Для прогноза погода присоединяется только до момента прогнозирования')
    nodes=[(.55,'Сессия','Год • этап • R/Q'),(3.75,'Пилот–сессия','Команда • старт • итог'),(6.95,'Круг','Номер • время • шины'),(10.15,'Замер','Время • скорость • RPM')]
    for x,t,b in nodes:d.card(x,1.75,2.6,2.1,t,b,17)
    for x in [3.2,6.4,9.6]:d.txt('1:N',x,2.5,.55,.35,14,TEAL,True)
    for x in [3.2,6.4,9.6]:d.txt('→',x,2.95,.55,.5,24,TEAL,True)
    d.card(.55,4.2,4.0,1.8,'Погода сессии','Время • температуры • дождь',17)
    d.txt('Связь с сессией: 1:N\nКлюч замера: сессия + пилот + круг + SessionTime\nКлючи не доказывают физическую точность каналов.',4.9,4.25,7.7,1.7,20)

    d.new('Качество: необычная запись ≠ поломка','Ограничения источника','Показать реальную запись из начала первого круга VER, Бахрейн 2022. Нулевая скорость при высоких оборотах сама по себе не является отказом: это стартовая часть записи, а каналы могли быть интерполированы. Эта конкретная строка не объявляется срабатыванием детектора. FastF1 описывает значение газа 104 как возможную ошибку или недоступность. Ограничение газа до 100 не восстанавливает измерение.', 'Исходные данные сохранены; очистка и фильтры задаются отдельно для каждой задачи')
    d.rect(.55,1.55,5.7,4.65,NAVY,True)
    sample=json.loads((ROOT/'reports/defense/sample_record.json').read_text(encoding='utf-8'))['record'];sub={k:sample[k] for k in ['Year','Session','Driver','LapNumber','Speed','RPM','Throttle','Brake','Distance']}
    d.txt(json.dumps(sub,ensure_ascii=False,indent=2),.8,1.8,5.2,4.1,18,WHITE)
    d.txt('Аудит полного набора',6.65,1.6,5.9,.5,23,TEAL,True)
    d.txt('0 дубликатов ключа замера\n\n14 299 603 строк без времени круга (25,39%)\n\n5 704 125 значений газа вне 0–100\n5 235 значений передачи вне 0–8\n\nЧасть каналов интерполирована. Сэмплы — первые строки, не случайная выборка.',6.65,2.3,5.9,3.9,19)

    d.new('Два проверенных пути обработки','Реализованная архитектура','Разделить полный аналитический прогон через Parquet и ограниченную интеграцию Kafka/MongoDB. Полные исходные задачи считались Spark, исправленные 2 и 4 — тоже Spark, прогноз отдельно pandas/sklearn. Не говорить, что все пять задач на полном наборе прошли через Kafka/MongoDB. Исторические данные проигрываются пакетно, не live timing.', 'Полный расчёт и интеграционное демо имеют разный объём и разные цели')
    d.txt('ПОЛНЫЙ ЛОКАЛЬНЫЙ РАСЧЁТ',.55,1.55,12,.4,16,TEAL,True)
    for x,t,b in [(.55,'FastF1 → CSV','Телеметрия + метаданные'),(3.75,'Parquet → Spark','Пять исходных задач'),(6.95,'Проверка методов','Spark / pandas / sklearn'),(10.15,'Результаты','Таблицы → Streamlit')]:d.card(x,2.1,2.6,1.9,t,b,16)
    for x in [3.2,6.4,9.6]:d.txt('→',x,2.85,.55,.5,24,TEAL,True)
    d.txt('ОТДЕЛЬНО: 40 000 СТРОК ИЗ ЧЕТЫРЁХ СЭМПЛОВ',.55,4.35,12,.4,16,TEAL,True)
    d.txt('CSV  →  Kafka  →  MongoDB  →  Spark Connector  →  сверка с CSV',.55,5.0,12.2,.8,25,INK,True)

    d.new('1. Сравнение шин внутри одной гонки','Результат • Даниил Калачин',
        'На графике слева показана чувствительность отдельных медиан (1000 повторов по гонкам). Справа другая оценка: из 34 911 чистых кругов взяты сравнимые гонки с обоими составами. В каждой гонке вычитаем медианный тренд HARD из медианного тренда SOFT, затем усредняем разности с равными весами. Интервал — bootstrap по 27 гонкам, 10 000 повторов. Общий сценарий поправки сокращается в парном контрасте. Порядок k иллюстрирует 1,7 кг/круг × 0,03 с/кг ≈ 0,051 с/круг; это допущение, не измерение. С 2022 изменились конструкция и размер шин (18 дюймов). Стратегии остаются различными; падение скорости с дистанцией не оценивали.',
        'Парный интервал включает ноль; тренд времени круга не равен физическому износу')
    d.chart(ASSETS/'tyres.png',f"Парный тест: {tyres['races']} гонок",
        f"SOFT − HARD: {decimal(tyres['mean'],4)} с/круг\n95% ДИ: [{tyre_lo}; {tyre_hi}]\n\n"
        'Слева — чувствительность отдельных медиан к топливу; k=0,055 — сценарий.\n\n2022: переход на 18″.')

    d.new('2. Различия напарников: сравнение по этапам','Результат • Владимир Андреев','Проверены лучшие корректные неаннулированные квалификационные круги: 851 пилото-этап, 3239 поворотов, 14 пар. Сетка 5 метров и локальные минимумы скорости. Для иллюстрации показаны четыре явно названные пары из четырнадцати; полная таблица в результатах. Средние сначала внутри этапа, затем равный вес этапов. Две тысячи bootstrap-повторов пересэмплируют целые этапы. Шины и Q1/Q2/Q3 не выровнены, множественные сравнения не скорректированы.', 'Описательные различия не доказывают причинный эффект стиля или общий рейтинг пилотов')
    d.chart(ASSETS/'teammates.png','851 пилото-этап',
        '3239 поворотов; 14 пар.\nУ каждой пары ≥15 этапов.\n\nНа графике 4 из 14 пар; n — число этапов. Знак: первый код по алфавиту минус второй.\n\n95% ДИ: bootstrap по этапам, 2000 повторов.')

    d.new('3. Аномалии: разбираем реальное срабатывание','Результат • Доонэ Алемайеху Айеле',
        'Первичный порог проверяет разность скоростей, не ускорение. Показан настоящий триггер из 6950 исходных событий: BOT, Абу-Даби 2022, Q, круг 5; −66,45 км/ч за 0,680 с, то есть −2,77 g. Порог −50 км/ч на шаге 0,2 с означал бы −7,1 g. Шаг неодинаков, интерполяция возможна; причина именно этого скачка не установлена. После фильтров качества остаётся 3594 кандидата: 292 событий падения без сигнала тормоза, 3302 прочих. Независимой разметки отказов нет.',
        'Δv без учёта интервала не измеряет ускорение. Срабатывание не подтверждает отказ')
    d.chart(ROOT/'reports/defense/anomaly_window.png',f"{anomaly['driver']} · Абу-Даби {anomaly['year']}",
        f"Квалификация, круг {anomaly['lap']}\n\nΔv = {decimal(anomaly['delta_kmh'])} км/ч\n"
        f"Δt = {decimal(anomaly['dt'],3)} с\nΔv/Δt = {decimal(anomaly['acceleration_g'])} g\n\n"
        '6950 исходных срабатываний → 3594 кандидата после фильтров.')

    d.new('4. Профили трасс: две группы, 21 и 5','Результат • Олеся Коробицына',
        'Только корректные зелёные гоночные круги без пит-въезда/выезда; равные веса кругов, затем сезонов. Австрия и Штирия объединены. Средняя скорость, доля активного тормоза и доля газа ≥98 — признаки профиля пилотирования, не измерения геометрии и числа резких торможений. StandardScaler + K-Means в Spark, seed 42, silhouette по квадрату евклидова расстояния. Новые сезоны и другие seed не проверялись.\n'
        + f"Кластер 0 ({len(large_cluster)}): {', '.join(large_cluster)}.\n"
        + f"Кластер 1 ({len(small_cluster)}): {', '.join(small_cluster)}.",
        'k=2 выделяет пять профилей, не одиночный выброс; устойчивость разбиения не проверена')
    d.chart(ASSETS/'clusters.png',f"Кластеры: {len(large_cluster)} и {len(small_cluster)}",
        'Малая группа: Япония, Венгрия, Сингапур, Мехико и Монако.\n\n'
        'Остальные 21 — в первой группе. Полный список на слайде 23.\n\nПедали — признаки режима движения, не геометрии.')

    d.new('5. Прогноз: относительный темп вместо секунд','Метод • Александр Илюшкин',
        'Момент прогноза — завершение собственного 15-го круга пилота, не круг лидера. По каждому номеру вычитаем медиану поля из уже завершённых корректных непитовых кругов (минимум пять наблюдений). Используем среднее, минимум и стандартное отклонение разностей. Вместо one-hot команды берём медиану относительного темпа напарников, не включая самого пилота. Другие признаки: старт, шины и ранняя погода; заполнение и масштабирование только по 2021. Ridge α=10. 58 пилото-этапов без зарегистрированного окончания круга 15 исключены: 20 в Бельгии-2021 и 38 в остальных гонках. Журнал не подтверждает, что остальные 38 — сходы. Один случай без ориентира текущей позиции убран из общего сравнения.',
        'Результат относится к пилотам, для которых в этот момент возможен прогноз')
    d.card(.55,1.65,5.85,2.0,'2021 → обучение',f"{forecast['train_rows']} пилото-этапов • {forecast['train_events']} гонка",22)
    d.card(6.65,1.65,6.1,2.0,'2022 → проверка',f"{forecast['test_rows']} пилото-этапов • {forecast['test_events']} гонки",22)
    d.txt('Отсечка: собственный круг 15 → относительные признаки → Ridge',.55,3.96,12.2,.55,23,INK,True)
    d.txt('Темп = время круга − медиана поля на том же круге к отсечке.\nВместо идентификатора команды — относительный темп напарников.\n58 исключений: 20 — Бельгия-2021; 38 — остальные этапы.',.55,4.8,12.2,1.4,19)

    d.new('5. Текущая позиция лучше по MAE','Результат • сезон 2022',
        f"Три метода показаны на одинаковых {forecast['common_evaluation_rows']} строках. Ridge на относительных признаках: MAE {new_mae}, RMSE {decimal(forecast['metrics']['RidgePrediction']['rmse'])}, R² 0,436. Текущая позиция: MAE 3,04, RMSE 4,62, R² 0,301. RMSE сильнее реагирует на крупные ошибки, поэтому результаты по MAE и RMSE могут расходиться. Старый Ridge с секундами и one-hot на тех же строках имел MAE {old_mae}, RMSE {decimal(forecast['previous_ridge_rmse'])}. Парный интервал MAE нового Ridge минус старт: [{forecast_lo}; {forecast_hi}]. Сезон 2022 уже просмотрен: это повторный анализ, а не новая независимая проверка.",
        'Ridge лучше старта; против текущей позиции ниже RMSE, но выше MAE')
    d.chart(ASSETS/'forecast.png',f"Общая выборка: {forecast['common_evaluation_rows']}",
        f"MAE Ridge: {old_mae} → {new_mae} после замены признаков.\n\n"
        'R²: Ridge 0,436; текущая позиция 0,301.\n\n'
        f"95% ДИ разности MAE\nRidge − старт:\n[{forecast_lo}; {forecast_hi}].")

    d.new('Что изменилось после проверки','Исходная реализация → уточнение → результат',
        'Сопоставить пять задач. Износ по дистанции сознательно остался вне анализа: исследован тренд времени. В задаче 2 число выбранных пилото-этапов и сопоставленных поворотов изменилось после пересмотра отбора. Число аномалий не является мерой точности детектора. Кластеризация описывает гоночные профили. Исходный прогноз Spark с MAE 3,86 использовал другую модель, выборку, признаки и разбиение; его нельзя напрямую сопоставлять с 3,09 как эффект нормировки.',
        'Для прогноза сравнение 3,21 → 3,09 выполнено на одинаковых тестовых строках')
    d.table(['Исходно','Что изменили','Результат / граница'],[
        ['1. Стинты и вопрос о скорости по дистанции','Фильтры качества; парный тест по гонкам','ДИ включает 0; скорость по дистанции не оценивали'],
        ['2. Лучший круг без строгого отбора','Круги с флагами качества; bootstrap по этапам','834 → 851 пилото-этап; 3180 → 3239 поворотов'],
        ['3. Пороговые метки отказов','Фильтры и разбор Δv/Δt на одном событии','6950 → 3594 кандидата'],
        ['4. Фиксированное k=4','Только гонки, поиск k по silhouette','21 + 5 профилей при k=2'],
        ['5. Случайный сплит и погода всей гонки','Временной тест; относительный темп',f'MAE {new_mae}; исходные 3,86 — другой протокол']
    ],rowh=.79,widths=[3.85,4.0,4.35],size=15)

    d.new('Интеграция: реальные данные и реальный запрос','Kafka → MongoDB → Spark','Пример запроса буквально соответствует операции bin/demo_spark_check.py: группировка Year, Session, GrandPrix, Driver, count и средняя Speed. В первый раз MongoDB получила 40 тысяч документов. После повторной отправки и чтения 80 тысяч Kafka-сообщений осталось 40 тысяч уникальных документов с точным совпадением содержимого. Идентификатор SHA256 и upsert, commit offset после записи. Это проверка ограниченного повтора, не гарантия exactly-once при всех авариях.', 'Проверка интеграции на 40 000 строках не заменяет полный аналитический пересчёт')
    d.rect(.55,1.6,7.3,3.9,NAVY,True)
    d.txt('keys = ["Year", "Session",\n        "GrandPrix", "Driver"]\n\nraw.groupBy(*keys).agg(\n    F.count("*").alias("count"),\n    F.avg("Speed").alias("mean")\n)',.8,1.9,6.8,3.4,21,WHITE)
    d.card(8.1,1.6,4.65,3.9,'Результат сверки','40 000 документов\n4 группы\n\ncount и avg(Speed) совпали с CSV, допуск 1e-8.\n\nПосле повтора дублей нет.',19)
    d.txt('Источник запроса: bin/demo_spark_check.py • один брокер • standalone MongoDB',.55,5.8,12.2,.5,17,MUTED)

    d.new('Время обработки на одном ноутбуке','Инфраструктура разработки',
        'Windows 10, AMD Ryzen 7 7730U, 8 ядер / 16 потоков, 15,38 ГиБ доступной ОС RAM. Python 3.11.4, Java 21, Spark 4.2.0 local[2], драйвер 2 ГиБ, 16 shuffle partitions. Версии окружения сверены через pip freeze. Выгрузка с экспортом CSV заняла около 8 часов по журналу запуска; это не чистое сетевое время. Для Parquet 4 мин 6 с — промежуток между записями первого и последнего файлов, нижняя оценка. Сумма 227,66 с относится к пяти исходным Spark-задачам, с запуском Spark, без загрузки, конвертации и MongoDB. Разброс и пиковые ресурсы не измерены.',
        '227,66 с — сумма пяти исходных задач, без выгрузки и конвертации')
    d.table(['Задача','Время, с'],[[str(i+1),f'{r["seconds"]:.2f}'.replace('.',',')] for i,r in enumerate(F['baseline']['timings'])]+[['Сумма','227,66']],width=4.1,widths=[2.05,2.05],rowh=.58,size=17)
    d.card(5.0,1.55,7.75,4.6,'Подготовка данных и окружение',
        'FastF1 → CSV: около 8 ч с экспортом.\nCSV → Parquet: ≥4 мин 6 с по меткам файлов.\n\n'
        'Windows 10 • Ryzen 7 7730U • 15,38 ГиБ RAM\n'
        'Python 3.11.4 • Java 21 • Spark 4.2.0\n'
        'local[2] • driver 2 ГиБ • 16 shuffle partitions',18)

    d.new('Почему этот стек и где его границы','Выбор технологий и масштабирование',
        'Для истории подходит пакетный Parquet; Kafka нужен в отдельной цепочке, где проверяется буферизация и повтор. MongoDB выбрана для плоских документов с upsert по идентификатору. Spark — для типизированных агрегаций, pandas — для небольших таблиц, Streamlit — просмотр с фильтрами. Параллелить можно сессии, секции Parquet и партиции Kafka. Фактически был один ноутбук, один брокер, standalone MongoDB и Spark local[2]. Сравнения нескольких узлов и теста отказоустойчивости не было.',
        'Локальный прогон подтверждает работоспособность, не горизонтальное ускорение')
    d.card(.55,1.6,5.85,4.5,'Выбор технологий',
        'Parquet — повтор расчёта истории\n\nKafka — буфер и повтор доставки\n\nMongoDB — документы и upsert\n\nSpark — агрегации; Streamlit — фильтры',19)
    d.card(6.65,1.6,6.1,4.5,'Что проверено',
        'Один ноутбук • Spark local[2]\n\nОдин брокер Kafka, 3 партиции\n\nMongoDB без кластера\n\nБез шардирования и теста отказов',19)

    d.new('Интерфейс: от вопроса к проверяемому выводу','Возможности программного средства',
        'Снимок из обзорного режима Streamlit. Для живой демонстрации показать данные и фильтр прогноза. Проверенный режим показывает тот же Ridge с относительным темпом, что и слайд 14. Интерфейс читает сохранённые результаты, не пересчитывает 56 млн строк по клику. В чистом Python-окружении из распакованного архива проверены 14 сочетаний страниц и режимов и фильтры.',
        'Для просмотра не нужны полный датасет, Kafka, MongoDB и новое обучение')
    d.rect(.55,1.55,7.75,4.7,WHITE,True);d.image(ROOT/'reports/defense/screenshots/overview.png',.6,1.6,7.65,4.6)
    d.card(8.6,1.55,4.15,4.7,'Сценарий просмотра','1. Проверенный режим\n\n2. Выбор задачи\n\n3. Фильтр и график\n\n4. Объём выборки\n\n5. Ограничения и исходный результат',19)

    d.new('Итоги исследования','56,32 млн строк • 88 сессий',
        'Назвать один итог по каждой задаче и коротко отметить пределы вывода. Прогноз с нормировкой уменьшил ошибку Ridge, но простая текущая позиция лучше по MAE. Дальнейшая проверка — новый тестовый сезон, сопоставимые сегменты квалификации и шины, экспертная разметка аномалий и устойчивость кластеров.',
        'Относительный темп улучшил Ridge, но не заменил простой ориентир текущей позиции')
    d.table(['Задача','Вывод'],[
        ['Шины','Парный 95% ДИ по 27 гонкам включает ноль'],['Напарники','14 пар; интервалы по этапам, условия не выровнены'],['Аномалии','3594 кандидата; одна запись проверена по времени'],['Трассы','Два кластера: 21 и 5 гоночных профилей'],['Прогноз',f'MAE Ridge {new_mae} против 3,04 по текущей позиции']],rowh=.74,widths=[2.4,9.8],size=18)

    d.new('Источники и исходный код','Материалы для проверки','В научных источниках различаются данные и целевая переменная, мы не воспроизводим их результаты. Указать препринтный статус Cappello/Hoegh и Rane. Ссылки кликабельны. Репозиторий команды общий, но текущие локальные изменения ещё не опубликованы. Полная библиография есть в отчёте. Не показывать приватный чат и чужие работы как часть нашего дистрибутива.')
    refs=[('Cappello, Hoegh • модель деградации (2025, препринт)','https://arxiv.org/abs/2512.00640v1'),('Todd и др. • прогноз энергии шин (SAC 2025)','https://arxiv.org/abs/2501.04067v1'),('Rane • пилот и конструктор (2025, препринт)','https://arxiv.org/abs/2508.00200v1'),('FastF1 3.8.3 • каналы и интерполяция','https://github.com/theOehrly/Fast-F1/blob/v3.8.3/fastf1/core.py'),('scikit-learn • независимая проверка','https://scikit-learn.org/stable/modules/cross_validation.html'),('Apache Spark • K-Means и silhouette','https://spark.apache.org/docs/latest/ml-clustering.html'),('Pirelli • переход на 18-дюймовые шины в 2022','https://press.pirelli.com/a-look-into-the-future-of-formula-1-with-new-18-inch-tyres-for-2022-cars/')]
    for i,(label,url) in enumerate(refs):d.txt(label,.55,1.55+i*.45,12.2,.4,18,INK,url=url)
    d.rect(.55,5.0,12.2,.78,NAVY,True);d.txt('github.com/iichn/f1datascience',.8,5.16,11.7,.45,26,WHITE,True,url='https://github.com/iichn/f1datascience')

    d.new('Демонстрация и состав дистрибутива','Воспроизведение',
        'Сначала открыть обзор и показать фильтр прогноза. При необходимости показать ограниченное демо. Команды выполняются из распакованного архива после установки зависимостей. Для интеграции нужны Docker Desktop с Linux-контейнерами и Java; в Windows также нужен Hadoop Native для Spark. Первая загрузка образов и коннектора требует сети. Дистрибутив проверен в новой папке со свежим Python-окружением.',
        'Для демонстрации достаточно кода, готовых сводок и четырёх CSV-сэмплов')
    d.rect(.55,1.55,7.3,2.8,NAVY,True)
    d.txt('Просмотр результатов',.8,1.8,6.8,.45,20,'72CCC2',True)
    d.txt('streamlit run dashboard/app.py',.8,2.4,6.8,.5,23,WHITE)
    d.txt('Отдельное интеграционное демо',.8,3.12,6.8,.4,18,'72CCC2',True)
    d.txt('python -X utf8 bin/run_demo.py',.8,3.65,6.8,.45,22,WHITE)
    d.card(8.1,1.55,4.65,4.6,'Структура проекта',
        'tools/dataset — выгрузка и аудит\ndata_processor — анализ\nbin — воспроизведение\ndashboard — интерфейс\n\nДля демо: данные, сводки, зависимости, Compose и инструкция.',18)
    d.txt('Просмотр: без полной базы.\nИнтеграция: Docker Desktop + Java + зависимости.\nПолная телеметрия и кэш не входят в комплект.',.55,4.65,7.3,1.35,19)

    d.new('Состав кластеров трасс','Приложение • к слайду 12',
        'Показать при вопросе о составе групп. Названия обозначают группы этапов, а не классификацию геометрии. Австрия включает Штирию: оба этапа проходили на Red Bull Ring. Номера кластеров — технические метки, не рейтинг.',
        'Группы получены по скорости и долям замеров педалей')
    d.card(.55,1.55,8.25,4.6,f"Кластер 0 · {len(large_cluster)} трасса",
        'Бахрейн, Азербайджан, Майами, Испания, Турция, Саудовская Аравия, США, Великобритания, Австралия, '
        'Португалия, Канада, Италия, Абу-Даби, Россия, Австрия (вкл. Штирию), Катар, Бельгия, Нидерланды, '
        'Франция, Эмилия-Романья, Сан-Паулу.',20)
    d.card(9.05,1.55,3.7,4.6,f"Кластер 1 · {len(small_cluster)} трасс",
        'Япония\nВенгрия\nСингапур\nМехико\nМонако',20)
    d.done()


if __name__=='__main__':main()
