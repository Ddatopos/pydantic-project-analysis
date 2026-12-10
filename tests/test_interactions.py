"""参数矩阵穷举配置组合；每个组合内部生成输入，预期用独立规则计算。"""
import json
from typing import Annotated, Any

import pytest
from hypothesis import given, strategies as st
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationInfo, create_model, field_validator, model_validator

from tests.checks import observed, rejected
from tests.models import Car, Truck
from tests.strategies import unicode_text, vehicles

pytestmark = pytest.mark.interaction

STRICT_MODELS = {(c, f): create_model(f'Strict_{c}_{f}', __config__=ConfigDict(strict=c),
                                    value=(int, Field(strict=f))) for c in (False, True) for f in (None, False, True)}


@pytest.mark.parametrize('config,field', STRICT_MODELS)
@pytest.mark.parametrize('runtime', [None, False, True])
@given(st.integers(-10000, 10000), st.sampled_from(['int', 'str', 'bool']))
def test_strict_precedence(config, field, runtime, value, kind):
    raw = value if kind == 'int' else (str(value) if kind == 'str' else bool(value))
    effective = runtime if runtime is not None else (field if field is not None else config)
    model = STRICT_MODELS[config, field]
    for validate in (lambda: model.model_validate({'value': raw}, strict=runtime),
                     lambda: model.model_validate_json(json.dumps({'value': raw}), strict=runtime)):
        if effective and kind != 'int':
            with rejected('int_type', ('value',)):
                validate()
        else:
            result = validate()
            assert type(result.value) is int and result.value == int(raw)
            observed('accepted')
    observed('interaction_strict_precedence')


ALIAS_MODELS = {mode: create_model('Alias_' + mode, __config__=ConfigDict(extra=mode),
                                x=(int, Field(alias='X'))) for mode in ('allow', 'ignore', 'forbid')}


@pytest.mark.parametrize('mode', ALIAS_MODELS)
@given(st.integers(-1000, 1000))
def test_alias_collision_extra_policy(mode, n):
    if mode == 'forbid':
        with rejected('extra_forbidden', ('x',)):
            ALIAS_MODELS[mode].model_validate({'X': n, 'x': n + 1})
    else:
        model = ALIAS_MODELS[mode].model_validate({'X': n, 'x': n + 1})
        expected = {'X': n, **({'x': n + 1} if mode == 'allow' else {})}
        assert model.x == n
        assert model.model_dump(by_alias=True) == expected
        assert json.loads(model.model_dump_json(by_alias=True)) == expected
        observed('accepted')
    observed('interaction_alias_extra')


class DirectionalAlias(BaseModel):
    value: str = Field(validation_alias=AliasChoices('input', 'output'), serialization_alias='output')


@given(unicode_text)
def test_directional_alias_roundtrip(value):
    model = DirectionalAlias.model_validate({'input': value})
    assert model.model_dump(by_alias=True) == {'output': value}
    assert DirectionalAlias.model_validate_json(model.model_dump_json(by_alias=True)) == model
    observed('interaction_directional_alias')


class OptionalFields(BaseModel):
    note: str | None = None
    count: int = 0


@pytest.mark.parametrize('exclude_unset', [False, True])
@pytest.mark.parametrize('exclude_defaults', [False, True])
@pytest.mark.parametrize('exclude_none', [False, True])
@given(st.dictionaries(st.sampled_from(['note', 'count']), st.none(), max_size=2), unicode_text, st.integers(-1, 1))
def test_explicit_none_unset_and_exclusion(exclude_unset, exclude_defaults, exclude_none, chosen, text, n):
    data = {key: (text if key == 'note' and n else None) if key == 'note' else n for key in chosen}
    model = OptionalFields.model_validate(data)
    assert model.model_fields_set == set(data)
    values = {'note': data.get('note'), 'count': data.get('count', 0)}
    defaults = {'note': None, 'count': 0}
    expected = {k: v for k, v in values.items()
                if not (exclude_unset and k not in data)
                and not (exclude_defaults and v == defaults[k])
                and not (exclude_none and v is None)}
    flags = dict(exclude_unset=exclude_unset, exclude_defaults=exclude_defaults, exclude_none=exclude_none)
    assert model.model_dump(**flags) == expected
    assert json.loads(model.model_dump_json(**flags)) == expected
    observed('interaction_exclusion')


ForwardFleet = create_model('ForwardFleet', vehicles=(list[Annotated[Car | Truck, Field(discriminator='kind')]], ...))
ReverseFleet = create_model('ReverseFleet', vehicles=(list[Annotated[Truck | Car, Field(discriminator='kind')]], ...))


@given(st.lists(vehicles, min_size=1, max_size=6))
def test_tagged_union_order_does_not_change_branch(values):
    first = ForwardFleet(vehicles=values)
    second = ReverseFleet(vehicles=values)
    assert first.model_dump() == second.model_dump() == {'vehicles': values}
    assert [type(v) for v in first.vehicles] == [type(v) for v in second.vehicles]
    observed('interaction_union_order')


class TracedChild(BaseModel):
    value: int = Field(strict=True, ge=0)

    @field_validator('value', mode='before')
    @classmethod
    def before(cls, value, info: ValidationInfo):
        info.context.append('field_before')
        return value

    @field_validator('value', mode='after')
    @classmethod
    def after(cls, value, info: ValidationInfo):
        info.context.append('field_after')
        return value

    @model_validator(mode='wrap')
    @classmethod
    def wrap(cls, value: Any, handler, info: ValidationInfo):
        info.context.append('wrap_enter')
        result = handler(value)
        info.context.append('wrap_exit')
        return result


class TracedParent(BaseModel):
    child: TracedChild


@pytest.mark.parametrize('entry', ['python', 'json'])
@given(st.integers(-100, 100))
def test_nested_validator_order_and_short_circuit(entry, value):
    trace = []
    data = {'child': {'value': value}}
    def validate():
        return (TracedParent.model_validate(data, context=trace) if entry == 'python' else
                TracedParent.model_validate_json(json.dumps(data), context=trace))
    if value < 0:
        with rejected('greater_than_equal', ('child', 'value')):
            validate()
        assert trace == ['wrap_enter', 'field_before']
    else:
        assert validate().child.value == value
        assert trace == ['wrap_enter', 'field_before', 'field_after', 'wrap_exit']
    observed('interaction_validator_order')


@pytest.mark.parametrize('validate_default', [False, True])
@given(st.integers(-100, 100))
def test_default_factory_validation_policy(validate_default, n):
    model = create_model('FactoryDefault', __config__=ConfigDict(validate_default=validate_default),
                         value=(int, Field(default_factory=lambda: str(n))))
    result = model()
    assert type(result.value) is (int if validate_default else str)
    assert result.value == (n if validate_default else str(n))
    observed('interaction_default_factory')
