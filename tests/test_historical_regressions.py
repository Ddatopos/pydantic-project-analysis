"""从采集快照逐条审阅正文后编写；保留触发结构，显式样例保留原值。"""
import json
from collections.abc import Mapping
from datetime import date as Date
from typing import Annotated, Any

import pytest
from hypothesis import example, given, strategies as st
from pydantic import AliasChoices, AliasPath, BaseModel, ConfigDict, Field, Json, computed_field, model_validator

from tests.checks import observed, rejected
from tests.strategies import unicode_text

pytestmark = pytest.mark.historical


class ExtensionSchema(BaseModel):
    properties: dict[str, 'ExtensionSchema'] | None = None
    extensions: dict[str, Any] | None = None
    model_config = ConfigDict(extra='allow')

    @model_validator(mode='before')
    @classmethod
    def collect_extensions(cls, values):
        values = dict(values)  # 对原报告的改动：避免校验器修改调用方输入
        extensions = {k: v for k, v in values.items() if k.startswith('x-')}
        if extensions:
            values = {k: v for k, v in values.items() if not k.startswith('x-')}
            values['extensions'] = extensions
        return values


extension_trees = st.recursive(
    st.builds(dict, **{'x-value': unicode_text}),
    lambda child: st.builds(dict, properties=st.dictionaries(st.sampled_from(['A', 'B']), child, min_size=1, max_size=2),
                           **{'x-value': unicode_text}), max_leaves=8)


@given(extension_trees)
@example({'x-Schema': 'Schema', 'properties': {'A': {'x-A': 'A'}}})
def test_issue_5790_recursive_before_validator(data):
    model = ExtensionSchema.model_validate(data)
    def compare(node, source):
        assert node.model_extra == {}
        assert node.extensions == {k: v for k, v in source.items() if k.startswith('x-')}
        for key, value in source.get('properties', {}).items():
            compare(node.properties[key], value)
    compare(model, data)
    observed('historical_contract')


class ComputedAlias(BaseModel):
    model_config = ConfigDict(alias_generator=lambda s: {'whatever': 'WhatEver', 'fooever': 'FooEver'}[s], populate_by_name=True)
    whatever: int

    @computed_field
    @property
    def fooever(self) -> int:
        return self.whatever + 1


@given(st.integers())
@example(1)
def test_issue_5825_computed_field_alias(value):
    model = ComputedAlias(whatever=value)
    assert model.model_dump() == {'whatever': value, 'fooever': value + 1}
    assert model.model_dump(by_alias=True) == {'WhatEver': value, 'FooEver': value + 1}
    observed('historical_contract')


class JsonComputed(BaseModel):
    model_config = ConfigDict(extra='forbid')
    json_obj: Json[list[int]]

    @computed_field
    @property
    def first(self) -> int:
        return self.json_obj[0]


@given(st.lists(st.integers(-(2**63), 2**63-1), min_size=1, max_size=10))
@example([1, 2])
def test_issue_7158_json_computed_roundtrip(values):
    model = JsonComputed(json_obj=json.dumps(values))
    encoded = model.model_dump_json(round_trip=True)
    assert set(json.loads(encoded)) == {'json_obj'}
    assert json.loads(json.loads(encoded)['json_obj']) == values
    assert JsonComputed.model_validate_json(encoded) == model
    observed('historical_contract')


class AfterDate(BaseModel):
    date: Date | None = Field(default=None, strict=True)

    @model_validator(mode='after')
    def check(self):
        return self


@given(st.dates())
@example(Date(2000, 1, 1))
def test_issue_7468_after_validator_strict_date(value):
    model = AfterDate(date=value)
    assert AfterDate.model_validate_json(model.model_dump_json()) == model
    with rejected('date_type', ('date',)):
        AfterDate.model_validate({'date': value.isoformat()})
    observed('historical_contract')


class ChoiceModel(BaseModel):
    foo: str = Field(serialization_alias='bar', validation_alias=AliasChoices('bar', 'foo'))


@given(unicode_text)
@example('value')
def test_issue_9216_construct_alias_choices(value):
    assert ChoiceModel.model_construct().model_dump() == {}  # 原始触发路径：必填字段缺失但不验证
    for key in ('foo', 'bar'):
        model = ChoiceModel.model_construct(**{key: value})
        assert model.foo == value
        assert model.model_dump(by_alias=True) == {'bar': value}
    observed('historical_contract')


class PathModel(BaseModel):
    value: str = Field(validation_alias=AliasPath('data', 'value'))


@given(unicode_text)
@example('value')
def test_issue_9239_construct_alias_path(value):
    assert PathModel.model_construct(value=value).value == value
    assert PathModel.model_construct(data={'value': value}).value == value
    assert PathModel.model_validate({'data': {'value': value}}).value == value
    observed('historical_contract')


class MetadataModel(BaseModel):
    model_config = ConfigDict(strict=True)
    metadata: Mapping[Annotated[str, Field(max_length=50)], str]


@given(st.text(alphabet=st.characters(blacklist_categories=('Cs',)), min_size=1, max_size=70))
@example('a' * 60)
@example('界' * 50)
@example('界' * 51)
def test_issue_11681_strict_mapping_key_constraint(key):
    data = {'metadata': {key: 'b'}}
    for validate in (lambda: MetadataModel.model_validate(data), lambda: MetadataModel.model_validate_json(json.dumps(data))):
        if len(key) <= 50:
            assert dict(validate().metadata) == data['metadata']
            observed('accepted')
        else:
            with rejected('string_too_long', ('metadata', key, '[key]')):
                validate()
    observed('historical_contract')
