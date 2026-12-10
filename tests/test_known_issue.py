"""已知报告的独立探针；不将历史问题包装为新发现。"""
import pytest
from hypothesis import given, strategies as st

from tests.checks import observed
from tests.models import AliasExtra


@pytest.mark.historical
@pytest.mark.serialization
@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason='已有报告 #12884：extra 与字段名冲突可能覆盖 model_dump 输出；修复后应 XPASS 并复核')
@given(st.integers(-1000, 1000))
def test_alias_extra_does_not_overwrite_validated_value(value):
    model = AliasExtra.model_validate({'X': value, 'x': value + 1})
    if model.x != value or model.model_extra != {'x': value + 1}:
        pytest.fail('校验阶段行为改变，需要重新核查 #12884 探针前提')
    observed('known_issue_probe')
    assert model.model_dump()['x'] == model.x
