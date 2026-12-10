import json

import pytest
from hypothesis import example, given, strategies as st
from pydantic import BaseModel

from tests.checks import observed, rejected
from tests.models import BoundedInteger, FiniteModel, IntegerModel, UnicodeModel
from tests.strategies import integers, unicode_text

pytestmark = pytest.mark.boundary


@given(integers)
@example(-(2**63))
@example(2**63 - 1)
def test_strict_integer_identity(value):
    for model in (IntegerModel.model_validate({'value': value}, strict=True),
                  IntegerModel.model_validate_json(json.dumps({'value': value}), strict=True)):
        assert type(model.value) is int and model.value == value
    observed('accepted')


@given(integers)
def test_lax_decimal_string_and_strict_rejection(value):
    data = {'value': str(value)}
    assert IntegerModel.model_validate(data).value == value
    assert IntegerModel.model_validate_json(json.dumps(data)).value == value
    observed('accepted')
    with rejected('int_type', ('value',)):
        IntegerModel.model_validate(data, strict=True)
    with rejected('int_type', ('value',)):
        IntegerModel.model_validate_json(json.dumps(data), strict=True)


@given(st.one_of(st.booleans(), st.none(), st.floats(allow_nan=False, allow_infinity=False)))
def test_strict_integer_rejects_other_types(value):
    with rejected('int_type', ('value',)):
        IntegerModel.model_validate({'value': value}, strict=True)


@given(st.integers(-1200, 1200))
@example(-1001)
@example(-1000)
@example(0)
@example(1000)
@example(1001)
def test_integer_constraints_independent_oracle(value):
    if -1000 <= value <= 1000 and value % 5 == 0:
        assert BoundedInteger(value=value).value == value
        observed('accepted')
    else:
        error = 'multiple_of' if value % 5 else ('greater_than_equal' if value < -1000 else 'less_than_equal')
        with rejected(error, ('value',)):
            BoundedInteger(value=value)


@pytest.mark.historical
@given(unicode_text)
@example('а' * 25)
@example('😀' * 32)
@example('界' * 33)
@example('e\u0301' * 16)
@example('')
def test_unicode_length_counts_codepoints(value):
    if len(value) <= 32:
        assert UnicodeModel(value=value).value == value
        assert UnicodeModel.model_validate_json(json.dumps({'value': value})).value == value
        observed('accepted')
    else:
        with rejected('string_too_long', ('value',)):
            UnicodeModel(value=value)


@given(st.floats(allow_nan=False, allow_infinity=False))
def test_finite_float_identity(value):
    assert FiniteModel(value=value).value == value
    observed('accepted')


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -float('inf')], ids=['nan', 'positive_inf', 'negative_inf'])
def test_nonfinite_rejected(value):
    with rejected('finite_number', ('value',)):
        FiniteModel(value=value)


@pytest.mark.historical
@given(unicode_text)
@example('\x81°6ÿ\x19õó:=')
def test_nested_unicode_error_formatting(value):
    # #6448 原始结构及字符串；检查异常格式化不再 panic。
    class IncorrectInner1(BaseModel):
        name: str
        abc: str

    with rejected('int_type', ('value',)):
        IntegerModel(value=IncorrectInner1(name=value, abc=''))
