"""python -m tests.run_task4 [--profile course|stress] [--output results/task4]"""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

from tests.evidence import ROOT, export_evidence
from tests.probe_known_issue import probe
from tests.adequacy import export_adequacy
from tests.run_fault_experiment import run_experiment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=['course', 'stress'], default='course')
    parser.add_argument('--output', type=Path, default=ROOT / 'results/task4')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    export_evidence(out)
    probe(out)
    # 清理本次要重建的结果，防止启动失败后读到旧一轮的成功结果。
    for name in ('test_results.json', 'coverage.json', 'junit.xml', 'test_cases.csv', 'adequacy_results.json', 'fault_results.json'):
        (out / name).unlink(missing_ok=True)
    env = dict(os.environ, HYPOTHESIS_PROFILE=args.profile, PYTHONIOENCODING='utf-8',
               COVERAGE_FILE=str(out / '.coverage'))
    env.pop('TASK4_FAULT', None)  # 正式轮始终使用健康控制模型
    command = [sys.executable, '-m', 'coverage', 'run', '--source=pydantic', '-m', 'pytest',
               'tests', '-v', '--hypothesis-show-statistics', '--junitxml=' + str(out / 'junit.xml'),
               '--task4-results=' + str(out / 'test_results.json')]
    print('Running task4:', args.profile, flush=True)
    run = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8')
    (out / 'pytest_output.txt').write_text(run.stdout + run.stderr, encoding='utf-8')
    print('\n'.join(run.stdout.splitlines()[-6:]))
    print(run.stderr, end='', file=sys.stderr)
    coverage_command = [sys.executable, '-m', 'coverage', 'json', '-o', str(out / 'coverage.json')]
    cov = subprocess.run(coverage_command, cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8')
    (out / 'coverage_output.txt').write_text(cov.stdout + cov.stderr, encoding='utf-8')
    (out / 'environment.txt').write_text(subprocess.check_output(
        [sys.executable, '-m', 'pip', 'freeze'], text=True, encoding='utf-8'), encoding='utf-8')
    adequacy_ok = export_adequacy(out) if (out / 'test_results.json').exists() else False
    faults_ok = run_experiment(out)
    metadata = {'recorded_at_utc': datetime.now(timezone.utc).isoformat(), 'command': command,
                'pytest_exit_code': run.returncode, 'coverage_exit_code': cov.returncode,
                'adequacy_satisfied': adequacy_ok, 'fault_experiment_satisfied': faults_ok,
                'scope': 'task4 only', 'profile': args.profile}
    (out / 'run_metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
    if (out / 'test_results.json').exists():
        result = json.loads((out / 'test_results.json').read_text(encoding='utf-8'))
        with (out / 'test_cases.csv').open('w', encoding='utf-8-sig', newline='') as f:
            fields = ['nodeid', 'outcome', 'duration_seconds', 'markers', 'observations']
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for report in result['tests']:
                row = {key: report[key] for key in fields}
                row['markers'] = ','.join(row['markers'])
                row['observations'] = json.dumps(row['observations'], ensure_ascii=False)
                writer.writerow(row)
    return run.returncode or cov.returncode or (0 if adequacy_ok and faults_ok else 1)


if __name__ == '__main__':
    raise SystemExit(main())
