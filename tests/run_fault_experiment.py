"""每个变体在隔离子进程执行相同六条属性契约，JUnit 区分检出与运行错误。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

VARIANTS = ['healthy', 'equivalent_key_order', 'missing_upper_bound', 'byte_length',
            'missing_discriminator', 'wrong_union_branch', 'shared_default', 'assignment_disabled']
TARGETS = {
    'missing_upper_bound': 'test_upper_bound_contract', 'byte_length': 'test_codepoint_length_contract',
    'missing_discriminator': 'test_discriminator_retention_contract', 'wrong_union_branch': 'test_union_branch_contract',
    'shared_default': 'test_default_isolation_contract', 'assignment_disabled': 'test_assignment_validation_contract',
}


def run_experiment(out):
    from tests.evidence import ROOT
    directory = out / 'fault_experiment'
    directory.mkdir(parents=True, exist_ok=True)
    rows = []
    for variant in VARIANTS:
        xml_path = directory / (variant + '.xml')
        xml_path.unlink(missing_ok=True)
        env = dict(os.environ, TASK4_FAULT=variant, HYPOTHESIS_PROFILE='course', PYTHONIOENCODING='utf-8')
        command = [sys.executable, '-m', 'pytest', 'tests/test_mutation_contracts.py', '-v', '--tb=short',
                   '--junitxml=' + str(xml_path)]
        run = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8')
        (directory / (variant + '.txt')).write_text(run.stdout + run.stderr, encoding='utf-8')
        failed, errors, collected = [], [], 0
        if xml_path.exists():
            tree = ET.parse(xml_path)
            for case in tree.findall('.//testcase'):
                collected += 1
                if case.find('failure') is not None:
                    failed.append(case.attrib['name'])
                if case.find('error') is not None:
                    errors.append(case.attrib['name'])
        control = variant not in TARGETS
        valid = collected == 6 and not errors and run.returncode in (0, 1)
        killed = valid and run.returncode == 1 and TARGETS.get(variant) in failed
        acceptable = (valid and run.returncode == 0) if control else killed
        rows.append(dict(variant=variant, control=control, exit_code=run.returncode, collected=collected,
                         failed_contracts=failed, errors=errors, detected=killed, acceptable=acceptable,
                         expected_detector=TARGETS.get(variant), command=command))
        print('Fault experiment:', variant, 'OK' if acceptable else 'REVIEW', flush=True)
    result = {'method': 'Manually injected faults in surrogate models; not mutation of Pydantic source.',
              'profile': 'course for all variants in both runs', 'faults': len(TARGETS),
              'detected': sum(r['detected'] for r in rows),
              'all_checks_satisfied': all(r['acceptable'] for r in rows), 'variants': rows}
    (out / 'fault_results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    return result['all_checks_satisfied']


if __name__ == '__main__':
    raise SystemExit(0 if run_experiment(Path('results/task4')) else 1)
