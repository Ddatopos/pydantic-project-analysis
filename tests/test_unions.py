import json

import pytest
from hypothesis import given, strategies as st

from tests.checks import observed, rejected
from tests.models import Car, Fleet, Truck
from tests.strategies import fleets, vehicles

pytestmark = pytest.mark.union


@given(fleets)
def test_discriminator_selects_exact_branch(data):
    fleet = Fleet.model_validate(data)
    assert fleet.model_dump() == data
    assert [type(v) for v in fleet.vehicles] == [Car if v['kind'] == 'car' else Truck for v in data['vehicles']]
    assert Fleet.model_validate_json(json.dumps(data)) == fleet
    observed('accepted')


@given(st.lists(vehicles, min_size=0, max_size=7), st.integers(min_value=0, max_value=7))
def test_error_points_to_only_selected_branch(prefix, index):
    # 删除 car 的必填字段，前缀长度决定真实错误位置。
    index = min(index, len(prefix))
    data = {'vehicles': prefix[:index] + [{'kind': 'car'}] + prefix[index:]}
    with rejected('missing', ('vehicles', index, 'car', 'seats')):
        Fleet.model_validate(data)
    from pydantic import ValidationError
    try:
        Fleet.model_validate(data)
    except ValidationError as error:
        assert len(error.errors()) == 1  # 不允许无关的 truck 分支错误


@given(st.text(alphabet='abcdefghijklmnopqrstuvwxyz', max_size=12).map(lambda x: 'unknown_' + x))
def test_unknown_discriminator(value):
    data = {'vehicles': [{'kind': value, 'seats': 2}]}
    with rejected('union_tag_invalid', ('vehicles', 0)):
        Fleet.model_validate(data)


@given(st.integers(1, 8))
def test_missing_discriminator(value):
    with rejected('union_tag_not_found', ('vehicles', 0)):
        Fleet.model_validate({'vehicles': [{'seats': value}]})


@given(st.one_of(st.integers(max_value=0), st.integers(min_value=9)))
def test_selected_branch_constraints(value):
    with rejected('greater_than_equal' if value < 1 else 'less_than_equal', ('vehicles', 0, 'car', 'seats')):
        Fleet.model_validate({'vehicles': [{'kind': 'car', 'seats': value}]})


@given(fleets)
def test_nested_extra_forbidden(data):
    data['vehicles'][0]['unexpected'] = 1
    kind = data['vehicles'][0]['kind']
    with rejected('extra_forbidden', ('vehicles', 0, kind, 'unexpected')):
        Fleet.model_validate(data)


@pytest.mark.parametrize('size', [0, 9])
def test_fleet_length_boundaries(size):
    with rejected('too_short' if size == 0 else 'too_long', ('vehicles',)):
        Fleet.model_validate({'vehicles': [{'kind': 'car', 'seats': 1}] * size})
