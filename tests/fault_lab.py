"""受控故障实验模型，绝不修改第三方库。契约测试不读取故障名。"""
import os

from pydantic import BaseModel, ConfigDict, Field, field_validator
from tests.models import Fleet

VARIANT = os.environ.get('TASK4_FAULT', 'healthy')


class CountModel(BaseModel):
    model_config = ConfigDict(validate_assignment=VARIANT != 'assignment_disabled')
    value: int = Field(ge=0, le=None if VARIANT == 'missing_upper_bound' else 8)


class TextModel(BaseModel):
    value: str = Field(max_length=32)

    @field_validator('value')
    @classmethod
    def artificial_byte_length(cls, value):
        if VARIANT == 'byte_length' and len(value.encode('utf-8')) > 32:
            raise ValueError('artificial fault: byte length instead of codepoints')
        return value


def dump_fleet(data):
    dumped = Fleet.model_validate(data).model_dump()
    for vehicle in dumped['vehicles']:
        if VARIANT == 'missing_discriminator':
            vehicle.pop('kind')
        if VARIANT == 'wrong_union_branch' and vehicle.get('kind') == 'truck':
            vehicle.clear()
            vehicle.update(kind='car', seats=1)
    # 等价控制：只改变 dict 插入顺序，不应被值语义契约误杀。
    if VARIANT == 'equivalent_key_order':
        dumped['vehicles'] = [dict(reversed(list(v.items()))) for v in dumped['vehicles']]
    return dumped


shared_list = []


class DefaultsModel(BaseModel):
    values: list[int] = Field(default_factory=(lambda: shared_list) if VARIANT == 'shared_default' else list)
