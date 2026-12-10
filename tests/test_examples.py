"""可交付固定用例表，直接作为 pytest 参数执行，避免文档与代码脱节。"""
import json
from pathlib import Path

import pytest

from tests import models
from tests.checks import observed, rejected

CASES = json.loads(Path(__file__).with_name('cases.json').read_text(encoding='utf-8'))


@pytest.mark.parametrize('case', [pytest.param(c, id=c['id'], marks=getattr(pytest.mark, c['domain'])) for c in CASES])
def test_fixed_case(case):
    model = getattr(models, case['model'])
    def validate():
        return model.model_validate(case['input'], strict=case.get('strict'))
    if 'error' in case:
        with rejected(case['error'], tuple(case['loc'])):
            validate()
    else:
        assert validate().model_dump() == case['expected']
        observed('accepted')
