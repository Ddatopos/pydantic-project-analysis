"""同一组契约用于健康控制和所有变体；没有按故障名称调整断言。"""
import pytest
from hypothesis import given, strategies as st

from tests.checks import observed, rejected
from tests.fault_lab import CountModel, DefaultsModel, TextModel, dump_fleet

pytestmark = pytest.mark.mutation


@given(st.integers(9, 1000))
def test_upper_bound_contract(value):
    with rejected('less_than_equal', ('value',)):
        CountModel(value=value)
    observed('fault_control_contract')


@given(st.integers(9, 32))
def test_codepoint_length_contract(size):
    text = '😀' * size
    assert TextModel(value=text).value == text
    observed('fault_control_contract')


@given(st.integers(1, 8))
def test_discriminator_retention_contract(seats):
    data = {'vehicles': [{'kind': 'car', 'seats': seats}]}
    assert dump_fleet(data) == data
    observed('fault_control_contract')


@given(st.integers(1, 100000))
def test_union_branch_contract(capacity):
    data = {'vehicles': [{'kind': 'truck', 'capacity': capacity}]}
    assert dump_fleet(data) == data
    observed('fault_control_contract')


@given(st.integers())
def test_default_isolation_contract(value):
    first, second = DefaultsModel(), DefaultsModel()
    before = list(second.values)
    first.values.append(value)
    assert second.values == before
    observed('fault_control_contract')


@given(st.integers(9, 1000))
def test_assignment_validation_contract(value):
    model = CountModel(value=0)
    with rejected('less_than_equal', ('value',)):
        model.value = value
    assert model.value == 0
    observed('fault_control_contract')
