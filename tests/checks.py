"""明确校验拒绝的错误码/路径，同时记录实际执行的输入次数。"""
from collections import Counter, defaultdict
from contextlib import contextmanager

import pytest
from pydantic import ValidationError

counts = defaultdict(Counter)
active_node = ''


def observed(outcome):
    counts[active_node][outcome] += 1


@contextmanager
def rejected(error_type, loc=None):
    with pytest.raises(ValidationError) as caught:
        yield
    errors = caught.value.errors(include_url=False)
    assert any(e['type'] == error_type and (loc is None or e['loc'] == loc) for e in errors), errors
    # 历史 Unicode panic 发生在格式化阶段，不能只捕获异常而不查看。
    assert str(caught.value)
    assert caught.value.json()
    observed('expected_rejection')
