"""Unified defense dashboard: reads frozen repository artifacts, never starts heavy jobs."""
import json,re
from pathlib import Path
import pandas as pd
import streamlit as st
ROOT=Path(__file__).resolve().parents[1]
REPORTS=ROOT/'reports'
st.set_page_config(page_title='Formula 1 — результаты исследования',page_icon='🏎️',layout='wide')
@st.cache_data
def data(path):
    return pd.read_csv(REPORTS/path)
@st.cache_data
def read(path):
    return json.loads((REPORTS/path).read_text(encoding='utf-8'))


def decimal(value, digits=2):
    return f'{value:.{digits}f}'.replace('.', ',').replace('-', '−')


def show_forecast():
    forecast = read('defense/followup.json')['forecast']
    metrics = forecast['metrics']
    methods = {
        'GridBaseline': 'Стартовая позиция',
        'CurrentPositionBaseline': 'Текущая позиция',
        'RidgePrediction': 'Ridge: относительный темп',
    }
    positions = st.columns(3)
    for column, (key, label) in zip(positions, methods.items()):
        column.metric(f'MAE · {label}', decimal(metrics[key]['mae']))

    st.info('Ridge лучше прогноза по стартовой позиции. По сравнению с текущей позицией у Ridge ниже RMSE, но выше MAE.')
    summary = pd.DataFrame([
        {'Метод': label, 'MAE, позиции': decimal(metrics[key]['mae'], 3),
         'RMSE, позиции': decimal(metrics[key]['rmse'], 3), 'R²': decimal(metrics[key]['r2'], 3)}
        for key, label in methods.items()
    ])
    st.dataframe(summary, hide_index=True, width='stretch')
    st.caption('RMSE сильнее учитывает крупные промахи. '
               f"Все три метода сравнены на одних и тех же {forecast['common_evaluation_rows']} пилото-этапах.")
    st.write('Момент прогноза — конец собственного 15-го круга пилота. Из времени раннего круга вычитается '
             'медиана поля на том же номере круга по данным, доступным к отсечке (не менее пяти пилотов). '
             'Вместо названия команды используется относительный темп её других пилотов.')
    st.caption(f"Обучение: {forecast['train_rows']} пилото-этапов 2021 года. Проверка: {forecast['test_rows']} в 2022-м. "
               f"Без записанного завершения круга 15 — {forecast['excluded_driver_events']} исключений "
               f"({forecast['belgium_2021_exclusions']} в Бельгии-2021, {forecast['other_exclusions']} на других этапах). "
               'Это повторный анализ уже просмотренного сезона, не новый независимый тест.')

    predictions = data('defense/predictions_2022_relative.csv')
    events = sorted(predictions.Event.unique())
    event = st.selectbox(
        'Гран-при 2022 года', ['Все'] + events,
        format_func=lambda x: x if x == 'Все' else re.sub(r'^2022_Round_\d+_', '', x).removesuffix('_R').replace('_', ' '),
    )
    if event != 'Все':
        predictions = predictions[predictions.Event == event]
    columns = {'Driver': 'Пилот', 'FinalPosition': 'Финиш', **methods}
    st.dataframe(predictions[list(columns)].rename(columns=columns), hide_index=True, width='stretch')
    st.caption('Фильтр меняет таблицу прогнозов, но не метрики по общей выборке. '
               'Заполнение пропусков и масштабирование обучены только на 2021 году.')
if not (REPORTS/'defense/facts.json').exists():
    st.error('Нет сводки результатов. Выполните bin/build_defense_assets.py по инструкции.');st.stop()
facts=read('defense/facts.json');v=facts['validated'];b=facts['baseline'];demo=facts['integration']
st.sidebar.title('Formula 1 · 2021–2022')
page=st.sidebar.selectbox('Раздел',['Обзор','1. Износ шин','2. Стиль пилотов','3. Аномалии','4. Трассы','5. Прогноз','Инфраструктура'])
mode=st.sidebar.radio('Вариант результатов',['Проверенный','Исходный'])
validated=mode=='Проверенный'
st.title('Аналитика телеметрии Formula 1')
st.caption('Курсовой проект · 5140904/60201 · СПбПУ · 2026')
if not validated:st.warning('Исходный вариант команды: сохранён для сравнения. Содержит перечисленные методические ограничения.')
def picture(name):st.image(str(REPORTS/'defense'/name),width='stretch')
if page=='Обзор':
    st.subheader('Объект, источник и единицы анализа')
    st.write('Телеметрия, круги, погода и результаты основных гонок и квалификаций Formula 1 за 2021–2022 годы. Источник — FastF1; отдельная сессия может содержать пропуски и интерполированные значения.')
    cols=st.columns(3)
    cols[0].metric('Сессий',88);cols[1].metric('Строк с восстановлением','56 319 332');cols[2].metric('Кругов с телеметрией','61 203 / 61 205')
    st.dataframe(pd.DataFrame([{'Задача':k,'Единица анализа':value} for k,value in facts['task_units'].items()]),hide_index=True,width='stretch')
    st.info('Полнота охвата сессий не означает идеальное качество всех замеров. Два круга без нужных исходных каналов не восстановлены. Оценки задач относятся к разным подвыборкам.')
    st.write('Пять задач: оценка деградации шин; сравнение напарников; поиск аномальных событий; группировка трасс; прогноз финишной позиции.')
elif page=='1. Износ шин':
    st.subheader('Деградация времени круга внутри стинта')
    n=v['sensitivity']['task1']['validated_clean_laps'] if validated else b['tasks']['1']['clean_laps']
    st.metric('Кругов после фильтрации',f'{n:,}'.replace(',',' '))
    st.latex(r't_{corr}=t_{lap}+k_f(N_{lap}-1),\quad t_{corr}\approx a+b\,Age_{tyre}')
    if validated:
        picture('task1_fuel.png');df=data('method-validation/task1_fuel_sensitivity.csv')
        k=st.selectbox('Поправка на топливо, с/круг',sorted(df.fuel_correction.unique()),index=2)
        st.dataframe(df[df.fuel_correction==k].rename(columns={'compound':'Состав','stints':'Стинтов','races':'Гонок','median_seconds_per_lap':'Медиана, с/круг','ci_low':'Нижняя граница 95%','ci_high':'Верхняя граница 95%'}),hide_index=True,width='stretch')
        paired = read('defense/followup.json')['paired_tyres'][f'{k:g}']
        low, high = (decimal(value, 4) for value in paired['ci'])
        st.write(f"Парное сравнение SOFT − HARD по {paired['races']} гонкам: "
                 f"{decimal(paired['mean'], 4)} с/круг, 95% ДИ [{low}; {high}]. "
                 'Интервал включает ноль. Общая поправка на топливо сокращается в разности.')
    else:st.json(b['tasks']['1']['medians'])
    st.caption('Это оценка изменения темпа, а не прямое измерение физического износа. Трафик, температура, стратегия и состояние трассы полностью не устранены.')
elif page=='2. Стиль пилотов':
    st.subheader('Сравнение напарников на квалификационных кругах')
    st.metric('Пилото-этапов',v['sensitivity']['task2']['driver_events'] if validated else b['tasks']['2']['driver_events'])
    if validated:
        st.write('Лучший корректный неаннулированный круг; фильтр 107%. Повороты приведены к сетке 5 м. Сначала усреднение внутри этапа, затем равные веса этапов.')
        picture('task2_intervals.png');df=data('method-validation/task2_event_bootstrap.csv')
        pair=st.selectbox('Пара напарников',sorted((df.Driver1+' − '+df.Driver2).unique()))
        subset=df[(df.Driver1+' − '+df.Driver2)==pair].copy()
        subset['metric']=subset.metric.map({'dMinSpeed':'Скорость в повороте, км/ч','dBrakeBeforeApex':'Точка торможения, м','dThrottleAfterApex':'Точка полного газа, м'})
        st.dataframe(subset.rename(columns={'metric':'Показатель','events':'Этапов','equal_event_mean':'Средняя разность','ci_low':'Нижняя граница 95%','ci_high':'Верхняя граница 95%'}),hide_index=True,width='stretch')
    else:
        st.dataframe(data('reproducibility/task2_pairs_summary.csv'),hide_index=True,width='stretch');st.image(str(REPORTS/'reproducibility/task2_task2_corner_speed.png'),width='stretch')
    st.caption('Разности: первый пилот минус второй. Интервалы разведочные, без поправки на множественные сравнения. Шины и Q1/Q2/Q3 не выровнены; причинного эффекта стиля не установлено.')
elif page=='3. Аномалии':
    st.subheader('Пороговые события для ручного разбора')
    s=v['sensitivity']['task3'];st.metric('Кандидатов',s['review_candidates'] if validated else s['original_events'])
    if validated:
        picture('task3_candidates.png')
    st.latex(r'\Delta Speed<-50\;км/ч\quad\lor\quad\Delta RPM<-4000\;об/мин')
    if validated:
        st.write('Дополнительный отбор: скорость >30 км/ч, дистанция >150 м, корректный неаннулированный круг без въезда/выезда с пит-лейна.')
        hit = read('defense/followup.json')['anomaly']
        with st.expander('Реальное срабатывание: BOT, Абу-Даби 2022'):
            st.write(f"Квалификация, круг {hit['lap']}: Δv {decimal(hit['delta_kmh'])} км/ч за "
                     f"{decimal(hit['dt'], 3)} с, то есть Δv/Δt = {decimal(hit['acceleration_g'])} g.")
            picture('anomaly_window.png')
    st.warning('Не число поломок. Размеченных отказов нет; precision/recall неизвестны. Исходные разности не нормированы на интервал времени между замерами.')
elif page=='4. Трассы':
    st.subheader('Кластеризация профилей трасс')
    folder='method-validation' if validated else 'reproducibility';df=data(folder+'/task4_track_clusters.csv')
    st.metric('Групп трасс / Гран-при',len(df));st.metric('Выбранное k',v['clustering']['selected_k'] if validated else b['tasks']['4']['metrics']['selected_k'])
    if validated:
        picture('task4_selection.png');st.write('Только корректные гоночные круги при зелёном статусе, без пит-кругов. Штирия объединена с Австрией. Равные веса кругов внутри сезона, затем сезонов.')
        counts = df.groupby('Cluster').size()
        st.write('Состав групп: ' + '; '.join(f'кластер {cluster_id} — {count} трасс' for cluster_id, count in counts.items()) + '.')
    else:st.warning('В исходном варианте смешаны R/Q, а k=4 задано вручную. Это не автоматический выбор оптимума.')
    cluster=st.selectbox('Кластер',['Все']+sorted(df.Cluster.unique().tolist()))
    if cluster!='Все':df=df[df.Cluster==cluster]
    st.dataframe(df.rename(columns={'GrandPrix':'Трасса / Гран-при','AvgSpeed':'Средняя скорость, км/ч','BrakeRatio':'Замеры торможения, %','FullThrottleRatio':'Замеры полного газа, %','Cluster':'Кластер'}),hide_index=True,width='stretch')
    st.caption('Доля полного газа не равна геометрической доле прямых. Доля торможения не равна числу резких торможений. Изменения конфигураций трасс по годам не моделируются.')
elif page=='5. Прогноз':
    st.subheader('Прогноз итоговой позиции')
    if validated:
        show_forecast()
    else:
        st.metric('MAE, позиции',f"{b['tasks']['5']['metrics']['mae_raw_prediction']:.2f}")
        st.image(str(REPORTS/'reproducibility/task5_actual_vs_predicted.png'),width='stretch')
        st.warning('Исходная линейная регрессия Spark MLlib: погода за всю сессию и случайное разбиение пилото-этапов. Нельзя выдавать за честный прогноз на новых гонках.')
    st.caption(facts['caveat'])
else:
    st.subheader('Проверенная инфраструктура')
    st.write('Полная аналитика: локальный Spark, вход Parquet. Отдельное интеграционное демо: CSV → Kafka → MongoDB → Spark.')
    st.metric('Строк в демо',demo['spark']['rows']);st.metric('Строк после повторной загрузки',demo['replay']['mongo_after'])
    st.write('Повторно прочитано 80 000 строк из Kafka; в MongoDB осталось 40 000 уникальных документов. Содержимое и агрегаты сверены с CSV.')
    st.warning('Один брокер и standalone MongoDB. Масштабирование и отказоустойчивость не измерялись. Демо не заменяет полный прогон всех задач через MongoDB.')
    st.dataframe(pd.DataFrame(b['timings']).rename(columns={'task':'Задача','seconds':'Время, с','exit_code':'Код завершения'}),hide_index=True,width='stretch')
    st.caption('Время локального Parquet-прогона со стартом Spark; без скачивания, конвертации CSV, Kafka и MongoDB. Не сравнивать напрямую с другим компьютером или источником.')
    st.code('python -X utf8 bin/run_demo.py\nstreamlit run dashboard/app.py',language='powershell')
    with st.expander('Реальная запись и проверенный запрос'):
        example=read('defense/sample_record.json')
        st.caption('Первая запись включённого CSV-сэмпла: '+example['source'])
        st.json(example['record'])
        st.code("raw.groupBy('Year', 'Session', 'GrandPrix', 'Driver').agg(\n    F.count('*').alias('count'), F.avg('Speed').alias('mean')\n)",language='python')
        st.caption('Именно количество и средняя скорость этого запроса сверены с CSV-эталоном на 40 000 строках.')
st.divider();st.caption('Дашборд показывает сохранённые результаты. Для просмотра не нужна полная база телеметрии.')
