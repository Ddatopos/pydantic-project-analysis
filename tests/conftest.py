import json
import os
import platform
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import pytest
from hypothesis import settings

from tests import checks

settings.register_profile('course', max_examples=200, deadline=None, derandomize=True, database=None, print_blob=True)
settings.register_profile('stress', max_examples=2000, deadline=None, derandomize=True, database=None, print_blob=True)
settings.load_profile(os.environ.get('HYPOTHESIS_PROFILE', 'course'))
reports = []


def pytest_addoption(parser):
    parser.addoption('--task4-results', default=None, help='任务四机器可读结果输出路径')


@pytest.fixture(autouse=True)
def identify_case(request):
    checks.active_node = request.node.nodeid


def pytest_runtest_logreport(report):
    if report.when == 'call' or (report.when in ('setup', 'teardown') and report.failed):
        outcome = ('xfailed' if report.skipped else 'xpassed') if hasattr(report, 'wasxfail') else report.outcome
        reports.append({'nodeid': report.nodeid, 'phase': report.when, 'outcome': outcome,
                        'duration_seconds': report.duration, 'details': str(report.longrepr) if report.failed else ''})


def pytest_sessionfinish(session, exitstatus):
    destination = session.config.getoption('--task4-results')
    if not destination:
        return
    items = {item.nodeid: item for item in session.items}
    for report in reports:
        item = items.get(report['nodeid'])
        report['markers'] = sorted({m.name for m in item.iter_markers()}) if item else []
        report['observations'] = dict(checks.counts[report['nodeid']])
    result = {
        'exit_code': int(exitstatus), 'collected': session.testscollected,
        'profile': os.environ.get('HYPOTHESIS_PROFILE', 'course'),
        'max_examples_per_property': settings.default.max_examples,
        'stateful_settings': {'max_sequences_per_machine': 200 if settings.default.max_examples == 2000 else 40,
                              'max_steps_per_sequence': 50 if settings.default.max_examples == 2000 else 25},
        'python': platform.python_version(), 'platform': platform.platform(),
        'packages': {p: version(p) for p in ('pydantic', 'pydantic-core', 'hypothesis', 'pytest', 'coverage')},
        'outcomes': {s: sum(r['outcome'] == s for r in reports) for s in ('passed', 'failed', 'skipped', 'xfailed', 'xpassed')},
        'observations': dict(sum((checks.counts[n] for n in checks.counts), Counter())),
        'counting_note': 'Observations count completed checks, not unique inputs; multiple checks may share one input. Failures/shrinking can execute additional inputs.',
        'tests': reports,
    }
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
