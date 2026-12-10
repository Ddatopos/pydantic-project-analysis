"""交付完整性检查：目录中的历史案例确有执行，矩阵格和状态机规则确有触达。"""
import json

from tests.evidence import ROOT

MATRIX = {'test_strict_precedence': 18, 'test_alias_collision_extra_policy': 3,
          'test_directional_alias_roundtrip': 1, 'test_explicit_none_unset_and_exclusion': 8,
          'test_tagged_union_order_does_not_change_branch': 1,
          'test_nested_validator_order_and_short_circuit': 2,
          'test_default_factory_validation_policy': 2}
RULES = ['state_assign_valid', 'state_reject_assignment', 'state_append_tag', 'state_json_roundtrip',
         'state_deep_copy', 'state_nested_append', 'state_inplace_bypass', 'state_replace_list',
         'state_revalidate', 'state_copy_semantics']


def export_adequacy(out):
    result = json.loads((out / 'test_results.json').read_text(encoding='utf-8'))
    catalog = json.loads((ROOT / 'tests/historical_catalog.json').read_text(encoding='utf-8'))
    tests = {t['nodeid']: t for t in result['tests'] if t['phase'] == 'call'}
    historical = []
    for case in catalog:
        nodeid = 'tests/' + case['file'] + '::' + case['test']
        outcome = tests.get(nodeid, {}).get('outcome', 'not_executed')
        expected = 'xfailed' if case['classification'] == 'existing_report_probe' else 'passed'
        historical.append(dict(case, nodeid=nodeid, outcome=outcome, satisfied=outcome == expected))
    matrix = []
    for function, expected in MATRIX.items():
        matching = [t for n, t in tests.items() if n.split('::')[-1].split('[')[0] == function]
        matrix.append({'function': function, 'expected_cells': expected, 'executed_cells': len(matching),
                       'passed_cells': sum(t['outcome'] == 'passed' for t in matching),
                       'satisfied': len(matching) == expected and all(t['outcome'] == 'passed' for t in matching)})
    rule_counts = {name: result['observations'].get(name, 0) for name in RULES}
    data = {'historical_cases': historical, 'interaction_matrix': matrix, 'stateful_rule_counts': rule_counts,
            'note': 'Rule counts include repeated sequences, not unique states. Matrix counts refer to parameter cells, not all possible feature combinations.'}
    data['all_checks_satisfied'] = (all(r['satisfied'] for r in historical + matrix)
                                    and all(count > 0 for count in rule_counts.values()))
    (out / 'adequacy_results.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return data['all_checks_satisfied']
