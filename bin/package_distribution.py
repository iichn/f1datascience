"""Build a runnable demo ZIP from an explicit allowlist (no full data or caches)."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = tuple(
    f'samples/sample_{year}_Round_01_Bahrain_Grand_Prix_{session}_telemetry.csv'
    for year in (2021, 2022) for session in ('R', 'Q')
)
FILES = (
    'dashboard/app.py',
    'bin/demo_ingest.py', 'bin/demo_spark_check.py', 'bin/run_demo.py',
    'data_processor/runtime.py',
    'compose.demo.yaml', 'requirements-demo.txt', 'requirements-integration.txt',
    'requirements-viewer.txt', 'docs/demo.md',
    'reports/defense/facts.json', 'reports/defense/followup.json',
    'reports/defense/predictions_2022_relative.csv', 'reports/defense/sample_record.json',
    'reports/defense/task1_fuel.png', 'reports/defense/task2_intervals.png',
    'reports/defense/task3_candidates.png', 'reports/defense/anomaly_window.png',
    'reports/defense/task4_selection.png',
    'reports/method-validation/task1_fuel_sensitivity.csv',
    'reports/method-validation/task2_event_bootstrap.csv',
    'reports/method-validation/task4_track_clusters.csv',
    'reports/reproducibility/task2_pairs_summary.csv',
    'reports/reproducibility/task2_task2_corner_speed.png',
    'reports/reproducibility/task4_track_clusters.csv',
    'reports/reproducibility/task5_actual_vs_predicted.png',
    'reports/integration-demo/summary.json',
    *SAMPLES,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path,
                        default=ROOT/'deliverables/distribution/05_Distribution.zip')
    output = parser.parse_args().output.resolve()
    members = {name: ROOT/name for name in FILES}
    members['README.md'] = ROOT/'docs/distribution.md'
    for source in members.values():
        if not source.is_file():
            raise FileNotFoundError(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.zip.tmp')
    with ZipFile(temporary, 'w', compression=ZIP_DEFLATED) as archive:
        for name, source in sorted(members.items()):
            archive.write(source, name)
    with ZipFile(temporary) as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise RuntimeError(f'Corrupt ZIP member: {bad_member}')
    temporary.replace(output)
    print(f'{output} ({len(members)} files, {output.stat().st_size:,} bytes)')


if __name__ == '__main__':
    main()
