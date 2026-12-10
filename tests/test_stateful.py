"""两个参考状态机：赋值生命周期，以及嵌套集合/复制/重验证边界。"""
from copy import deepcopy
import os
from typing import Annotated

import pytest
from hypothesis import settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule
from pydantic import BaseModel, ConfigDict, Field

from tests.checks import observed, rejected

pytestmark = pytest.mark.stateful


class Account(BaseModel):
    model_config = ConfigDict(validate_assignment=True, extra='forbid')
    balance: int = Field(strict=True, ge=0, le=10000)
    tags: list[str] = []


class AssignmentMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.model = Account(balance=0)
        self.reference = {'balance': 0, 'tags': []}
        self.sibling = Account(balance=0)
        observed('assignment_sequences')

    @rule(value=st.integers(0, 10000))
    def assign_valid(self, value):
        self.model.balance = value
        self.reference['balance'] = value
        observed('state_assign_valid')

    @rule(value=st.one_of(st.integers(-10000, -1), st.integers(10001, 20000), st.text(max_size=10)))
    def reject_invalid_assignment(self, value):
        before = self.model.model_dump()
        error = 'int_type' if isinstance(value, str) else ('greater_than_equal' if value < 0 else 'less_than_equal')
        with rejected(error, ('balance',)):
            self.model.balance = value
        assert self.model.model_dump() == before  # 仅声明字段校验，未推断 after validator 的回滚语义
        observed('state_reject_assignment')

    @rule(value=st.text(alphabet='abc中文', max_size=8))
    def append_tag(self, value):
        self.model.tags.append(value)
        self.reference['tags'].append(value)
        observed('state_append_tag')

    @rule()
    def json_roundtrip(self):
        self.model = Account.model_validate_json(self.model.model_dump_json())
        observed('state_json_roundtrip')

    @rule()
    def deep_copy_isolation(self):
        clone = self.model.model_copy(deep=True)
        clone.tags.append('clone_only')
        assert clone.tags == self.reference['tags'] + ['clone_only']
        assert self.model.tags == self.reference['tags']
        observed('state_deep_copy')

    @invariant()
    def matches_reference(self):
        assert self.model.model_dump() == self.reference
        assert self.sibling.tags == []
        observed('state_assignment_invariant')


class Basket(BaseModel):
    model_config = ConfigDict(validate_assignment=True, revalidate_instances='always')
    values: list[Annotated[int, Field(strict=True, ge=0, le=10)]] = []


class NestedLifecycleMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.model = Basket()
        self.reference = []
        observed('nested_sequences')

    @rule(value=st.integers(0, 10))
    def append_valid(self, value):
        self.model.values.append(value)
        self.reference.append(value)
        observed('state_nested_append')

    @rule()
    def mutate_container_without_assignment(self):
        # validate_assignment 不拦截列表自身的 append；不将这种行为误判为校验器失效。
        self.model.values.append(-1)
        self.reference.append(-1)
        observed('state_inplace_bypass')

    @rule(values=st.lists(st.integers(0, 10), max_size=6))
    def replace_with_valid_list(self, values):
        self.model.values = values
        self.reference = list(values)
        observed('state_replace_list')

    @rule()
    def explicitly_revalidate(self):
        if -1 in self.reference:
            index = self.reference.index(-1)
            with rejected('greater_than_equal', ('values', index)):
                Basket.model_validate(self.model)
            with rejected('greater_than_equal', ('values', index)):
                Basket.model_validate({'values': list(self.reference)})
        else:
            assert Basket.model_validate(self.model).values == self.reference
        observed('state_revalidate')

    @rule()
    def shallow_and_deep_copy(self):
        shallow = self.model.model_copy()
        deep = self.model.model_copy(deep=True)
        assert shallow.values is self.model.values
        assert deep.values is not self.model.values
        deep.values.append(5)
        assert deep.values == self.reference + [5]
        observed('state_copy_semantics')

    @invariant()
    def matches_reference(self):
        assert self.model.values == self.reference
        observed('state_nested_invariant')


# 状态机的 max_examples 表示序列数，不能按普通单输入属性解释。
stress = os.environ.get('HYPOTHESIS_PROFILE') == 'stress'
machine_settings = settings(max_examples=200 if stress else 40, stateful_step_count=50 if stress else 25,
                            deadline=None, derandomize=True, database=None, print_blob=True)
TestAssignmentMachine = AssignmentMachine.TestCase
TestAssignmentMachine.settings = machine_settings
TestNestedLifecycleMachine = NestedLifecycleMachine.TestCase
TestNestedLifecycleMachine.settings = machine_settings
