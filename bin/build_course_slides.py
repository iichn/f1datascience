"""Editable PPTX and matching independently rendered PDF from frozen F1 results.

All presentation objects (except scientific plots and real UI screenshots) are editable.
No model training, external services, Office automation or data downloads.
"""
import csv
import hashlib
import json
import textwrap
from pathlib import Path
from xml.sax.saxutils import escape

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
OUT=ROOT/'deliverables/slides';ASSETS=OUT/'assets'
FACTS=ROOT/'reports/defense/facts.json'
F=json.loads(FACTS.read_text(encoding='utf-8'))
META=json.loads((ROOT/'deliverables/report/content.json').read_text(encoding='utf-8'))
NAVY='10263B';TEAL='177F79';INK='17354D';MUTED='506477';BG='F2F5F8';WHITE='FFFFFF';ORANGE='D77833'
W,H=13.333333,7.5
OUT.mkdir(parents=True,exist_ok=True);ASSETS.mkdir(exist_ok=True)
for name,file in [('Arial','arial.ttf'),('Arial-Bold','arialbd.ttf')]:
    pdfmetrics.registerFont(TTFont(name,str(Path('C:/Windows/Fonts')/file)))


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
    rows=list(csv.DictReader((ROOT/'reports/method-validation/task2_event_bootstrap.csv').open(encoding='utf-8')))
    g=[r for r in rows if r['metric']=='dMinSpeed' and (r['Driver1'],r['Driver2']) in [('BOT','ZHO'),('GAS','TSU'),('LEC','SAI'),('PER','VER')]]
    fig,ax=plt.subplots(figsize=(9,5.1));m=np.array([float(r['equal_event_mean']) for r in g]);lo=np.array([float(r['ci_low']) for r in g]);hi=np.array([float(r['ci_high']) for r in g])
    ax.errorbar(m,range(len(g)),xerr=[m-lo,hi-m],fmt='o',capsize=7,color='#177F79',markersize=9,lw=2)
    ax.set_yticks(range(len(g)),[r['Driver1']+' − '+r['Driver2']+'  (n='+r['events']+')' for r in g]);ax.axvline(0,color='#8996a3',lw=1);ax.set_xlabel('Разность минимальных скоростей, км/ч');ax.set_ylim(-.7,len(g)-.3);save(fig,'teammates.png')
    fig,ax=plt.subplots(figsize=(9,5.1));v=F['validated']['sensitivity']['task3'];bars=ax.bar(['Исходные\nсобытия','После фильтров\nкачества'],[v['original_events'],v['review_candidates']],color=['#7690A7','#177F79'],width=.55);ax.bar_label(bars,fontsize=19,padding=7);ax.set_ylim(0,8000);ax.set_ylabel('Количество событий');save(fig,'anomalies.png')
    fig,ax=plt.subplots(figsize=(9,5.1));c=F['validated']['clustering']['candidates'];ax.plot([x['k'] for x in c],[x['silhouette'] for x in c],'-o',color='#177F79',lw=3,markersize=9);ax.set_xticks(range(2,7));ax.set_xlabel('Число кластеров k');ax.set_ylabel('Silhouette');ax.annotate('0,7424',xy=(2,c[0]['silhouette']),xytext=(2.25,.735),fontsize=18,color='#177F79');save(fig,'clusters.png')
    fig,ax=plt.subplots(figsize=(9,5.1));m=F['validated']['forecast']['metrics'];bars=ax.bar(['Стартовая\nпозиция','Текущая\nпозиция','Ridge'],[m[n]['mae'] for n in ['GridBaseline','CurrentPositionBaseline','RidgePrediction']],color=['#7690A7','#177F79','#D77833'],width=.6);ax.bar_label(bars,fmt='%.2f',fontsize=20,padding=7);ax.set_ylim(0,4.5);ax.set_ylabel('MAE, позиции');save(fig,'forecast.png')


class Deck:
    def __init__(self):
        self.prs=Presentation();self.prs.slide_width=Inches(W);self.prs.slide_height=Inches(H)
        self.pdf=Canvas(str(OUT/'03_Презентация_Formula_1.pdf'),pagesize=(W*72,H*72))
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

    def chart(self,name,title,body):
        self.rect(.55,1.55,8.1,4.7,WHITE,True);self.image(ASSETS/name,.65,1.65,7.9,4.5)
        self.card(8.9,1.55,3.85,4.7,title,body,18)

    def done(self):
        self.pdf.save();self.prs.save(OUT/'03_Презентация_Formula_1.pptx')
        for n,x,y,w,h,kind in self.checks:assert x>=0 and y>=0 and x+w<=W+.01 and y+h<=H+.01,(n,kind,'outside slide')
        (OUT/'speaker_notes.json').write_text(json.dumps(self.notes,ensure_ascii=False,indent=2),encoding='utf-8')
        text='ПОДГОТОВКА К ВЫСТУПЛЕНИЮ — FORMULA 1\n\nОриентир: 12–15 минут, уточнить лимит у преподавателя. Заметки — для репетиции, не для чтения с телефона.\n\n'
        text+='\n\n'.join(str(n['slide'])+'. '+n['title']+'\n'+n['notes'] for n in self.notes)
        (OUT/'Заметки_для_выступления.txt').write_text(text,encoding='utf-8-sig')
        import fitz
        doc=fitz.open(OUT/'03_Презентация_Formula_1.pdf');assert len(doc)==self.n
        for p in doc:assert '\x00' not in p.get_text() and '\ufffd' not in p.get_text()
        check={'status':'passed','slides':self.n,'notes':len(self.notes),'bounds_checks':len(self.checks),'minimum_font_pt':min(self.font_sizes),
            'facts_sha256':hashlib.sha256(FACTS.read_bytes()).hexdigest(),'pdf':'Same layout operations as PPTX; independent PDF renderer, not Office conversion.'}
        (ROOT/'reports/defense/slides_checks.json').write_text(json.dumps(check,indent=2),encoding='utf-8')
        print(json.dumps(check,ensure_ascii=False))


def main():
    plots();d=Deck()
    d.new('Анализ телеметрии Formula 1','Курсовой проект • СПбПУ Петра Великого',
        'Представить команду и полное название темы. Работа связывает пять аналитических задач, но имеет общую проверку данных. Назвать период 2021–2022. Длинное название сохранено на титуле, краткое используется дальше. Полные ФИО перед сдачей сверить с командой.')
    d.rect(0,0,W,H,NAVY);d.rect(.55,.5,1.0,.08,TEAL)
    d.txt('Санкт-Петербургский политехнический университет Петра Великого',.55,.75,12.2,.4,19,WHITE)
    d.txt('Курсовой проект',.55,1.35,12,.5,24,'72CCC2',True)
    d.txt(META['title'],.55,2.0,12.1,1.65,29,WHITE,True)
    d.txt('Наука о данных и аналитика больших объёмов информации',.55,3.9,12,.5,20,WHITE)
    d.txt('Группа 5140904/60201\n'+ ' • '.join(META['authors'][:3])+'\n'+' • '.join(META['authors'][3:]),.55,4.65,12.1,1.0,18,WHITE)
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
    d.txt('0 дубликатов ключа замера\n\n14 299 603 строки без LapTime\n\n5 704 125 значений газа вне 0–100\n5 235 значений передачи вне 0–8\n\nОбъединённые каналы содержат интерполяцию; сэмплы — первые строки, не случайная выборка.',6.65,2.3,5.9,3.9,19)

    d.new('Два проверенных пути обработки','Реализованная архитектура','Разделить полный аналитический прогон через Parquet и ограниченную интеграцию Kafka/MongoDB. Полные исходные задачи считались Spark, исправленные 2 и 4 — тоже Spark, прогноз отдельно pandas/sklearn. Не говорить, что все пять задач на полном наборе прошли через Kafka/MongoDB. Исторические данные проигрываются пакетно, не live timing.', 'Полный расчёт и интеграционное демо имеют разный объём и разные цели')
    d.txt('ПОЛНЫЙ ЛОКАЛЬНЫЙ РАСЧЁТ',.55,1.55,12,.4,16,TEAL,True)
    for x,t,b in [(.55,'FastF1 → CSV','Телеметрия + метаданные'),(3.75,'Parquet → Spark','Пять исходных задач'),(6.95,'Проверка методов','Spark / pandas / sklearn'),(10.15,'Результаты','Таблицы → Streamlit')]:d.card(x,2.1,2.6,1.9,t,b,16)
    for x in [3.2,6.4,9.6]:d.txt('→',x,2.85,.55,.5,24,TEAL,True)
    d.txt('ОТДЕЛЬНО: 40 000 СТРОК ИЗ ЧЕТЫРЁХ СЭМПЛОВ',.55,4.35,12,.4,16,TEAL,True)
    d.txt('CSV  →  Kafka  →  MongoDB  →  Spark Connector  →  сверка с CSV',.55,5.0,12.2,.8,25,INK,True)

    d.new('1. Темп на шинах зависит от поправки','Результат • Даниил Калачин','Стинт — непрерывная серия на комплекте шин. Оставлены 34911 чистых кругов; линейный тренд оценивается минимум на шести кругах. Скорректированное время равно времени круга плюс k, умноженное на номер круга минус один. k не измерен, а задан сценарием. Интервалы получены по гонкам, тысяча повторов. Перекрытие интервалов не является формальным тестом равенства; причинный эффект состава не установлен.', 'Это тренд скорректированного времени, не прямое измерение физического износа')
    d.chart('tyres.png','34 911 кругов','t* = t + k × (L − 1)\n\nПри k = 0,055 с/круг:\nHARD: 0,0421\nMEDIUM: 0,0494\nSOFT: 0,0639 с/круг\n\n95%-интервалы по гонкам перекрываются.')

    d.new('2. Различия напарников: сравнение по этапам','Результат • Владимир Андреев','Проверены лучшие корректные неаннулированные квалификационные круги: 851 пилото-этап, 3239 поворотов, 14 пар. Сетка 5 метров и локальные минимумы скорости. Для иллюстрации показаны четыре явно названные пары из четырнадцати; полная таблица в результатах. Средние сначала внутри этапа, затем равный вес этапов. Две тысячи bootstrap-повторов пересэмплируют целые этапы. Шины и Q1/Q2/Q3 не выровнены, множественные сравнения не скорректированы.', 'Описательные различия не доказывают причинный эффект стиля или общий рейтинг пилотов')
    d.chart('teammates.png','851 пилото-этап','3239 поворотов\n14 пар напарников\n\nНа графике 4 примера из 14; n — число этапов.\n\nИнтервалы 95%: bootstrap по этапам, 2000 повторов.\n\nШины и Q1/Q2/Q3 не выровнены.')

    d.new('3. Аномалии — очередь ручного разбора','Результат • Доонэ Алемайеху Айеле','Изначально 6950 пороговых событий. После скорости больше 30, дистанции больше 150 метров, флагов точности и исключения пит-кругов осталось 3594. Из них 292 — падение скорости без тормоза, 3302 — другие пороговые события. Разность скорости между замерами не нормирована по времени, это не ускорение. Нет разметки реальных отказов и нельзя вычислить precision/recall. Меньше кандидатов не значит доказанно выше точность.', '3594 кандидата — не 3594 технических отказа')
    d.chart('anomalies.png','После фильтров','292 — падение скорости без тормоза\n3302 — другие события\n\nΔv < −50 км/ч между замерами, Brake=False — один из порогов.\n\nНет независимой разметки поломок.')

    d.new('4. Профили трасс: выбор числа кластеров','Результат • Олеся Коробицына','Берём только корректные зелёные гоночные круги без пит-въездов и выездов. Равные веса кругов, затем сезонов. Австрия и Штирия объединены в Red Bull Ring, получилось 26 групп. Признаки — средняя скорость, доля активного тормоза и доля газа не ниже 98. Это не геометрическая доля прямых и не число резких торможений из исходной формулировки. StandardScaler и KMeans Spark, seed 42. Выбран максимум silhouette с квадратом евклидова расстояния. Устойчивость по нескольким seed ещё не проверена.', 'k=2 — оптимум выбранного критерия, не объективное число типов автодромов')
    d.chart('clusters.png','26 групп трасс','StandardScaler + K-Means\nseed = 42; k = 2…6\n\nМаксимум: 0,7424 при k=2.\n\nДоли педалей — прокси, не геометрия трассы.\n\nСужение исходной постановки.')

    d.new('5. Прогноз: сначала фиксируем момент','Метод • Александр Илюшкин','Момент прогноза — каждый пилот завершил собственный 15-й круг, а не 15-й круг лидера. Поэтому часы прогноза разных пилотов различаются. Берём только уже завершённые корректные круги и наблюдённую погоду. Команда и состав шин начала, возраст шин на круге 15, старт, ранние времена кругов и погода. Медиана, масштабирование и one-hot обучены только на 2021. Ridge alpha 10 зафиксирован, не подобран по 2022. Предсказания ограничены от 1 до 20. Цель — итоговая классификация, включая сошедших участников, а не только финишировавших.', 'Будущая погода и будущие круги не входят в признаки')
    d.card(.55,1.65,5.85,2.0,'2021 → обучение','398 пилото-этапов • 21 гонка',22)
    d.card(6.65,1.65,6.1,2.0,'2022 → проверка','419 пилото-этапов • 22 гонки',22)
    d.txt('Свой круг 15 → отсечение времени → признаки → Ridge (α=10)',.55,4.05,12.2,.8,25,INK,True)
    d.txt('Старт • команда • шины • ранние времена кругов • ранняя погода\n\n58 исключений по условиям пригодности; общая выборка трёх методов — 418 строк.\nЗаполнение пропусков и масштабирование — только по train.',.55,5.0,12.2,1.3,19)

    d.new('5. Сильный ориентир оказался лучше модели','Результат • тестовый сезон 2022','На одинаковых 418 строках MAE Ridge 3.2071, стартовой позиции 3.7225, текущей позиции 3.0383. MAE измеряет среднюю абсолютную ошибку в позициях. Парный bootstrap по гонкам даёт интервал разности Ridge минус старт от минус .790 до минус .225, 2000 повторов. Превосходство над текущей позицией не установлено, её MAE ниже. Не сравнивать новую 3.21 со старой 3.86 как эффект одного исправления: изменились данные, модель, признаки и split. Регрессия не формирует уникальный порядок участников.', 'Ridge лучше старта, но по MAE уступает текущей позиции после собственного круга 15')
    d.chart('forecast.png','Общая выборка: 418','MAE = mean |y − прогноз|\n\nRidge: 3,2071\nСтарт: 3,7225\nТекущая: 3,0383\n\n95%-интервал разности Ridge − старт:\n[−0,790; −0,225]\nBootstrap по гонкам.')

    d.new('Что подтверждает статистическая проверка','Неопределённость и ограничения','Смысл этой таблицы — не свести все задачи к одной вероятности достоверности. Полнота оценена относительно заявленного источника, а не абсолютного мира. Bootstrap сохраняет зависимость внутри этапа, но не устраняет смешение факторов. Тест 2022 проверяет перенос с 2021, но уже просмотренный сезон нельзя считать новым тестом после дальнейшей настройки. Формальная однородность всех данных не доказана.', 'Количество строк, статистическая независимость и физическая точность — разные свойства')
    d.table(['Проверка','Подтверждено','Не подтверждено'],[
        ['Полнота и ключи','88 сессий; 0 дублей ключа','Идеальная полнота источника'],['Интервалы по гонкам','Учёт групповой зависимости','Причинные эффекты шин/стиля'],['Тест на следующем сезоне','Перенос 2021 → 2022','Превосходство над текущей позицией'],['Кластеризация','Выбор k по явному критерию','Устойчивая типология автодромов'],['Аномалии','Перечень кандидатов','Число реальных поломок']],rowh=.72,widths=[3.5,4.1,4.6],size=17)

    d.new('Интеграция: реальные данные и реальный запрос','Kafka → MongoDB → Spark','Пример запроса буквально соответствует операции bin/demo_spark_check.py: группировка Year, Session, GrandPrix, Driver, count и средняя Speed. В первый раз MongoDB получила 40 тысяч документов. После повторной отправки и чтения 80 тысяч Kafka-сообщений осталось 40 тысяч уникальных документов с точным совпадением содержимого. Идентификатор SHA256 и upsert, commit offset после записи. Это проверка ограниченного повтора, не гарантия exactly-once при всех авариях.', 'Проверка интеграции на 40 000 строках не заменяет полный аналитический пересчёт')
    d.rect(.55,1.6,7.3,3.9,NAVY,True)
    d.txt('keys = ["Year", "Session",\n        "GrandPrix", "Driver"]\n\nraw.groupBy(*keys).agg(\n    F.count("*").alias("count"),\n    F.avg("Speed").alias("mean")\n)',.8,1.9,6.8,3.4,21,WHITE)
    d.card(8.1,1.6,4.65,3.9,'Результат сверки','40 000 документов\n4 группы\n\ncount и avg(Speed) совпали с CSV, допуск 1e-8.\n\nПосле повтора дублей нет.',19)
    d.txt('Источник запроса: bin/demo_spark_check.py • один брокер • standalone MongoDB',.55,5.8,12.2,.5,17,MUTED)

    d.new('Время работы: границы измерения важны','Инфраструктура разработки','Полный исходный прогон через Parquet local2, driver2g, 16 shuffle partitions. Каждая задача измерена один раз вместе со стартом Spark, сумма 227.66 секунды. Нет скачивания, конвертации и MongoDB. Ryzen 7730U, 8 физических ядер, 16 логических, доступно ОС 15.38 ГиБ памяти; железо опрошено после опытов, пиковые ресурсы не измерены. Проверенные версии могут отличаться от исходного requirements, чистую установку ещё предстоит выполнить.', 'Это пять исходных задач на Parquet, а не время полного Kafka/MongoDB-конвейера')
    d.table(['Задача','Время, с'],[[str(i+1),f'{r["seconds"]:.2f}'.replace('.',',')] for i,r in enumerate(F['baseline']['timings'])]+[['Сумма','227,66']],width=4.1,widths=[2.05,2.05],rowh=.58,size=17)
    d.card(5.0,1.55,7.75,4.6,'Проверенное окружение','Windows 10 • Python 3.11.4 • Java 21\nSpark 4.2.0 • local[2] • driver 2 ГиБ\n16 shuffle partitions\n\nRyzen 7 7730U • 8 ядер / 16 потоков\nДоступная ОС RAM: 15,38 ГиБ\n\nОдин запуск; разброс и пиковые ресурсы не измерены.',18)

    d.new('Масштабирование: возможности и факты','Границы архитектурных утверждений','Распределяемые сущности уже видны — сессии, Parquet, партиции Kafka. Но возможность технологии не доказывает ускорение конкретного кода. В нашем прогоне был один компьютер, один брокер, standalone MongoDB и local2 Spark. Для 4 ГиБ типизированной копии локальный повтор оказался выполнимым, отдельный кластер не требовался. Сравнения 1/2/4 узлов и эксперимента отказоустойчивости не было.', 'Использование распределённых технологий ≠ измеренное горизонтальное ускорение')
    d.card(.55,1.6,5.85,4.5,'Что можно разделять','Независимые сессии при сборе\n\nСекции Parquet при чтении\n\nПартиции Kafka при доставке\n\nРаспределённые операции Spark',20)
    d.card(6.65,1.6,6.1,4.5,'Что реально проверено','Один ноутбук • Spark local[2]\n\nОдин брокер Kafka, 3 партиции\n\nStandalone MongoDB\n\nНет HDFS, шардирования или теста отказов',20)

    d.new('Интерфейс: от вопроса к проверяемому выводу','Возможности программного средства','Показан реальный снимок единого Streamlit-интерфейса. Выбрать проверенный режим, затем прогноз и фильтр, сравнить методы. Показать рядом число строк и ограничения. Интерфейс использует сохранённые результаты и не пересчитывает 56 млн строк при каждом клике. Проверены 14 комбинаций страниц/режимов и четыре фильтра, в том числе переносимая копия без полной базы. Это не равно чистой установке зависимостей с нуля.', 'Для просмотра не нужны полный датасет, Kafka, MongoDB и новое обучение')
    d.rect(.55,1.55,7.75,4.7,WHITE,True);d.image(ROOT/'reports/defense/screenshots/forecast.png',.6,1.6,7.65,4.6)
    d.card(8.6,1.55,4.15,4.7,'Сценарий просмотра','1. Проверенный режим\n\n2. Выбор задачи\n\n3. Фильтр и график\n\n4. Объём выборки\n\n5. Ограничения и исходный результат',19)

    d.new('Что получилось — и что не получилось','Итоги исследования','Обобщить без чтения всех цифр. Износ — чувствительный прокси, стиль — описательные различия, аномалии — ручной разбор, трассы — выбранное представление, прогноз — честное сравнение с сильным ориентиром. Практический результат — единый переносимый просмотр и воспроизводимые команды. Дальше нужны командная вычитка, чистая установка и репетиция; научное развитие потребует новых данных или нового тестового сезона.', 'Главный результат — воспроизводимые выводы с явно указанными границами')
    d.table(['Задача','Вывод'],[
        ['Шины','Тренд зависит от сценария топлива; причинный износ не измерен'],['Напарники','Есть различия выбранных кругов; условия не полностью выровнены'],['Аномалии','3594 кандидата для разбора; число отказов неизвестно'],['Трассы','k=2 для 26 профилей; не универсальная типология'],['Прогноз','MAE 3,21; лучше старта, хуже текущей позиции']],rowh=.74,widths=[2.4,9.8],size=18)

    d.new('Источники и исходный код','Материалы для проверки','В научных источниках различаются данные и целевая переменная, мы не воспроизводим их результаты. Указать препринтный статус Cappello/Hoegh и Rane. Ссылки кликабельны. Репозиторий команды общий, но текущие локальные изменения ещё не опубликованы. Полная библиография есть в отчёте. Не показывать приватный чат и чужие работы как часть нашего дистрибутива.')
    refs=[('Cappello, Hoegh • модель деградации (2025, препринт)','https://arxiv.org/abs/2512.00640v1'),('Todd и др. • прогноз энергии шин (SAC 2025)','https://arxiv.org/abs/2501.04067v1'),('Rane • пилот и конструктор (2025, препринт)','https://arxiv.org/abs/2508.00200v1'),('FastF1 3.8.3 • каналы и интерполяция','https://github.com/theOehrly/Fast-F1/blob/v3.8.3/fastf1/core.py'),('scikit-learn • независимая проверка','https://scikit-learn.org/stable/modules/cross_validation.html'),('Apache Spark • K-Means и silhouette','https://spark.apache.org/docs/latest/ml-clustering.html')]
    for i,(label,url) in enumerate(refs):d.txt(label,.55,1.55+i*.52,12.2,.4,18,INK,url=url)
    d.rect(.55,5.0,12.2,1.13,NAVY,True);d.txt('github.com/iichn/f1datascience',.8,5.14,11.7,.45,26,WHITE,True,url='https://github.com/iichn/f1datascience');d.txt('Текущие материалы подготовлены локально; публикация пользователем — отдельно.',.8,5.7,11.7,.3,14,'AFBFCD')

    d.new('Демонстрация и комплект сдачи','Финальный сценарий','Сначала открыть интерфейс и показать прогноз, затем по необходимости ограниченное демо. Команды выполняются из корня проекта после установки зависимостей. Для интеграции нужны Docker Desktop Linux и Java; первая загрузка образов/коннектора требует сети. Windows-пути с кириллицей требуют инструкции docs/demo.md. Показать уже сохранённую сводку проверки как резерв, не выдавая её за текущий live запуск. Комплект ещё не финализирован: чистая установка, подписи/ФИО, вычитка и архив остаются. Выступление готовить без чтения с телефона.', 'Следующий этап подготовки: командная вычитка → чистая установка → репетиция → архив')
    d.rect(.55,1.55,7.3,2.8,NAVY,True)
    d.txt('Просмотр результатов',.8,1.8,6.8,.45,20,'72CCC2',True)
    d.txt('streamlit run dashboard/app.py',.8,2.4,6.8,.5,23,WHITE)
    d.txt('Отдельное интеграционное демо',.8,3.12,6.8,.4,18,'72CCC2',True)
    d.txt('python -X utf8 bin/run_demo.py',.8,3.65,6.8,.45,22,WHITE)
    d.card(8.1,1.55,4.65,4.6,'Комплект','01 — авторы\n02 — отчёт DOCX/PDF\n03 — слайды PPTX/PDF\n04 — ссылка GitHub\n05 — ZIP дистрибутива\n\nФинальный ZIP ещё не собран.',19)
    d.txt('Просмотр: без полной базы.\nИнтеграция: Docker Desktop + Java + зависимости.\nОграничения Windows-путей: docs/demo.md.',.55,4.65,7.3,1.35,19)
    d.done()


if __name__=='__main__':main()
