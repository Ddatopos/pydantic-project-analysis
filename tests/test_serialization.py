import json
from datetime import date

import pytest
from hypothesis import given, strategies as st
from pydantic import BaseModel

from tests.checks import observed, rejected
from tests.models import Document, Fleet
from tests.strategies import documents, fleets

pytestmark = pytest.mark.serialization


@given(documents)
def test_json_roundtrip_preserves_values_and_types(data):
    model = Document.model_validate(data)
    assert model.identifier == data['documentId']
    assert model.title == data['title'] and model.note == data['note']
    assert model.fleet.model_dump() == data['fleet']
    encoded = model.model_dump_json(by_alias=True, round_trip=True)
    assert json.loads(encoded) == data  # 独立标准库 oracle，不只比较同一个库
    restored = Document.model_validate_json(encoded)
    assert restored == model
    assert [type(v) for v in restored.fleet.vehicles] == [type(v) for v in model.fleet.vehicles]
    observed('accepted')


@given(documents)
def test_alias_and_field_name_equivalent(data):
    by_name = dict(data)
    by_name['identifier'] = by_name.pop('documentId')
    model = Document.model_validate(data)
    assert Document.model_validate(by_name) == model
    assert model.model_dump(by_alias=True) == data
    assert model.model_dump()['identifier'] == data['documentId']
    observed('accepted')


@given(fleets)
def test_tag_preserved_by_default_dump(data):
    model = Fleet.model_validate(data)
    assert json.loads(model.model_dump_json()) == data
    assert Fleet.model_validate_json(model.model_dump_json(round_trip=True)) == model
    observed('accepted')


@pytest.mark.historical
@given(fleets)
def test_exclude_defaults_can_remove_discriminator(data):
    # #11802 在采集快照为 not_planned，不能把预期丢字段直接当新 bug。
    model = Fleet.model_validate(data)
    dumped = model.model_dump_json(exclude_defaults=True, round_trip=True)
    assert all('kind' not in v for v in json.loads(dumped)['vehicles'])
    with rejected('union_tag_not_found', ('vehicles', 0)):
        Fleet.model_validate_json(dumped)


@given(st.dates(min_value=date(1900, 1, 1), max_value=date(2100, 12, 31)))
def test_strict_date_entrypoints_have_documented_difference(value):
    class DateModel(BaseModel):
        value: date

    payload = {'value': value.isoformat()}
    assert DateModel.model_validate_json(json.dumps(payload), strict=True).value == value
    observed('documented_difference')
    with rejected('date_type', ('value',)):
        DateModel.model_validate(payload, strict=True)


@pytest.mark.parametrize('text', ['', '{', '{"vehicles":', 'null', '[]'])
def test_malformed_json_or_top_level_type(text):
    expected = 'model_type' if text in ('null', '[]') else 'json_invalid'
    with rejected(expected):
        Fleet.model_validate_json(text)
