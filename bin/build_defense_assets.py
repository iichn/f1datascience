"""Render Russian scientific figures from frozen verification tables; no model refitting."""
import argparse,json,shutil
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
ROOT=Path(__file__).absolute().parents[1]
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--validated',type=Path,required=True);a=p.parse_args()
out=ROOT/'reports/defense';out.mkdir(parents=True,exist_ok=True)
v=json.loads((ROOT/'reports/method-validation/summary.json').read_text())
b=json.loads((ROOT/'reports/reproducibility/summary.json').read_text())
demo=json.loads((ROOT/'reports/integration-demo/summary.json').read_text())
facts=dict(dataset=b['dataset'],baseline=b,validated=v,integration=demo,
    task_units={'1':'стинт пилота в гонке','2':'пара напарников на одном этапе квалификации','3':'соседние замеры телеметрии внутри круга','4':'группа трассы по усреднённым признакам гонок','5':'пилот-этап после собственного 15-го круга'},
    caveat='Исходный и исправленный прогнозы различаются постановкой, выборкой, признаками и моделью; разность MAE не является эффектом одного исправления.')
(out/'facts.json').write_text(json.dumps(facts,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(a.validated/'task5/predictions_2022.csv',out/'predictions_2022.csv')
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':11})
def finish(fig,name):fig.tight_layout();fig.savefig(out/name,dpi=200);plt.close(fig)
fuel=pd.read_csv(ROOT/'reports/method-validation/task1_fuel_sensitivity.csv')
fig,ax=plt.subplots(figsize=(8,4.5))
for comp,g in fuel.groupby('compound'):
    g=g.sort_values('fuel_correction');ax.plot(g.fuel_correction,g.median_seconds_per_lap,marker='o',label=comp);ax.fill_between(g.fuel_correction,g.ci_low,g.ci_high,alpha=.13)
ax.axhline(0,color='grey',lw=.7);ax.set_xlabel('Предполагаемая поправка на топливо, с/круг');ax.set_ylabel('Медианная оценка деградации, с/круг');ax.set_title('Износ шин: чувствительность к поправке\nИнтервалы 95% — bootstrap по гонкам');ax.legend();finish(fig,'task1_fuel.png')
df=pd.read_csv(ROOT/'reports/method-validation/task2_event_bootstrap.csv');g=df[(df.metric=='dMinSpeed')&(df.events>=15)].copy()
fig,ax=plt.subplots(figsize=(9,6.5));ax.errorbar(g.equal_event_mean,np.arange(len(g)),xerr=[g.equal_event_mean-g.ci_low,g.ci_high-g.equal_event_mean],fmt='o',capsize=3);ax.set_yticks(np.arange(len(g)),g.Driver1+' − '+g.Driver2);ax.axvline(0,color='grey',lw=.8);ax.set_xlabel('Разность минимальных скоростей в поворотах, км/ч');ax.set_title('Сравнение напарников: равные веса этапов\nРазведочные интервалы 95%, bootstrap по этапам');finish(fig,'task2_intervals.png')
s=v['sensitivity']['task3'];fig,ax=plt.subplots(figsize=(7,4.5));bars=ax.bar(['Исходные пороговые\nсобытия','Кандидаты после\nфильтров качества'],[s['original_events'],s['review_candidates']],color=['#8294aa','#278578']);ax.bar_label(bars);ax.set_ylabel('Количество событий');ax.set_ylim(0,8000);ax.set_title('Аномалии: отбор кандидатов для ручного разбора\nНе число подтверждённых технических отказов');finish(fig,'task3_candidates.png')
c=pd.DataFrame(v['clustering']['candidates']);fig,ax=plt.subplots(figsize=(7,4.5));ax.plot(c.k,c.silhouette,marker='o');ax.set_xticks(c.k);ax.set_xlabel('Число кластеров k');ax.set_ylabel('Silhouette, квадрат евклидова расстояния');ax.set_title('26 групп трасс; корректные гоночные круги\nМаксимум выбранного критерия при k=2');finish(fig,'task4_selection.png')
names=['GridBaseline','CurrentPositionBaseline','RidgePrediction'];values=[v['forecast']['metrics'][n]['mae'] for n in names]
fig,ax=plt.subplots(figsize=(9,5));bars=ax.bar(['Стартовая\nпозиция','Текущая позиция\nпосле 15-го круга','Ridge: ранние круги,\nшины и погода'],values,color=['#89919b','#278578','#5079ae']);ax.bar_label(bars,fmt='%.2f');ax.set_ylabel('MAE, позиции на финише');ax.set_ylim(0,4.6);ax.set_title('Обучение: 2021; проверка: 2022\nОбщая выборка сравнения — 418 пилото-этапов');finish(fig,'task5_comparison.png')
print('DEFENSE ASSETS',out)
