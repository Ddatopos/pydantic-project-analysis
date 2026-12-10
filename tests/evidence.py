"""只读取本仓库采集快照，导出可追溯的定向证据，不修改任务二/三。"""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISSUE_IDS = {'5790', '5825', '6448', '6542', '7158', '7468', '9216', '9239', '9498', '11681', '11802', '12884'}
COMMIT_IDS = {
    'a64b9db66e6ec7ad8bef823d2415a91469aa3728',
    '6f6872e95c433026e6d375888a8375f082ce6fcb',
    '555ab01db736c3794b58cacc0cac0f3d39828789',
    'dd26bbc0c9b710e8d8230ed07968324d2612ed44',
}


def export_evidence(out):
    def read(name):
        with (ROOT / 'data' / name).open(encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))

    issues = [i for i in read('issue.csv') if i['issue_number'] in ISSUE_IDS]
    commits = [c for c in read('commit.csv') if c['commit_hash'] in COMMIT_IDS]
    assert len(issues) == len(ISSUE_IDS) and len(commits) == len(COMMIT_IDS)
    for issue in issues:
        issue['source_url'] = 'https://github.com/pydantic/pydantic/issues/' + issue['issue_number']
    for commit in commits:
        commit['source_url'] = 'https://github.com/pydantic/pydantic/commit/' + commit['commit_hash']
    data = {'selection_method': 'Purposeful selection after task2/task3; titles and bodies reviewed; not a defect frequency estimate. States are the collected snapshot, not live GitHub.',
            'issues': issues, 'commits': commits}
    (out / 'historical_evidence.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    paths = [ROOT / 'data/commit.csv', ROOT / 'data/issue.csv', ROOT / 'pytest.ini', ROOT / 'requirements-task4.txt',
             ROOT / 'results/task2/message_categories.csv', ROOT / 'results/task3/task3_summary.md']
    paths += sorted((ROOT / 'tests').glob('*.py'))
    paths += [ROOT / 'tests/cases.json', ROOT / 'tests/historical_catalog.json']
    manifest = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    (out / 'input_manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
