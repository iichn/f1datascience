"""Generate small reviewable validation report and figures, without copying raw data."""
import argparse,json,shutil
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import pandas as pd
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--validated',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
def read(path):return json.loads((a.validated/path).read_text(encoding='utf-8'))
checks=read('acceptance_checks.json');forecast=read('task5/metrics.json');clusters=read('task4/metrics.json');sensitivity=read('sensitivity/metrics.json')
assert checks['status']=='passed' and forecast['status']=='complete'
report=dict(status='methodological validation completed; limitations remain',acceptance=checks,forecast=forecast,clustering=clusters,sensitivity=sensitivity,
    comparison_note='Baseline and validated forecast differ in features, model, cohort and split; not a controlled one-factor comparison.')
(a.output/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
fig,ax=plt.subplots(figsize=(8,4));bars=ax.bar(['Grid position','Position at own lap 15','Ridge: early laps + weather'],[forecast['metrics'][n]['mae'] for n in ['GridBaseline','CurrentPositionBaseline','RidgePrediction']],color=['#777777','#27907c','#477aca'])
ax.bar_label(bars,fmt='%.2f');ax.set_ylabel('MAE, finishing positions');ax.set_title(f"Train 2021 / test 2022: common sample n={forecast['common_evaluation_rows']}");ax.set_ylim(0,4.6)
fig.tight_layout();fig.savefig(a.output/'forecast_baselines.png',dpi=180);plt.close(fig)
fuel=pd.read_csv(a.validated/'sensitivity/task1_fuel_sensitivity.csv');fig,ax=plt.subplots(figsize=(7,4))
for comp,g in fuel.groupby('compound'):
    g=g.sort_values('fuel_correction');ax.plot(g.fuel_correction,g.median_seconds_per_lap,marker='o',label=comp);ax.fill_between(g.fuel_correction,g.ci_low,g.ci_high,alpha=.12)
ax.axhline(0,color='grey',lw=.7);ax.set_xlabel('Assumed fuel correction, s/lap');ax.set_ylabel('Median degradation slope, s/lap');ax.set_title('Tyre sensitivity; intervals resample races');ax.legend();fig.tight_layout();fig.savefig(a.output/'tyre_fuel_sensitivity.png',dpi=180);plt.close(fig)
c=pd.DataFrame(clusters['candidates']);fig,ax=plt.subplots(figsize=(6,4));ax.plot(c.k,c.silhouette,marker='o');ax.set_xlabel('k');ax.set_ylabel('Silhouette (squared Euclidean)');ax.set_title(f"Validated race laps, 26 circuit groups; selected k={clusters['selected_k']}");fig.tight_layout();fig.savefig(a.output/'cluster_selection.png',dpi=180);plt.close(fig)
intervals=pd.read_csv(a.validated/'sensitivity/task2_event_bootstrap.csv');g=intervals[(intervals.metric=='dMinSpeed')&(intervals.events>=15)]
fig,ax=plt.subplots(figsize=(8,6));ax.errorbar(g.equal_event_mean,range(len(g)),xerr=[g.equal_event_mean-g.ci_low,g.ci_high-g.equal_event_mean],fmt='o',capsize=3);ax.set_yticks(range(len(g)),g.Driver1+' - '+g.Driver2);ax.axvline(0,color='grey',lw=.8);ax.set_xlabel('Mean minimum-corner-speed difference, km/h');ax.set_title('Equal event weights; exploratory 95% event-bootstrap intervals');fig.tight_layout();fig.savefig(a.output/'driver_event_intervals.png',dpi=180);plt.close(fig)
for source,name in [('sensitivity/task1_fuel_sensitivity.csv','task1_fuel_sensitivity.csv'),('sensitivity/task2_event_bootstrap.csv','task2_event_bootstrap.csv'),('task4/track_clusters.csv','task4_track_clusters.csv')]:shutil.copy2(a.validated/source,a.output/name)
print('VALIDATION REPORT',a.output)
