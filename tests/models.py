"""固定的小模型：只测试声明的契约，不添加自定义校验器掩盖库行为。"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class IntegerModel(BaseModel):
    value: int


class BoundedInteger(BaseModel):
    value: int = Field(ge=-1000, le=1000, multiple_of=5)


class UnicodeModel(BaseModel):
    value: str = Field(max_length=32)


class FiniteModel(BaseModel):
    value: float = Field(allow_inf_nan=False)


class Car(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['car'] = 'car'
    seats: int = Field(strict=True, ge=1, le=8)


class Truck(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['truck'] = 'truck'
    capacity: int = Field(strict=True, ge=1, le=100000)


Vehicle = Annotated[Car | Truck, Field(discriminator='kind')]


class Fleet(BaseModel):
    model_config = ConfigDict(extra='forbid')
    vehicles: list[Vehicle] = Field(min_length=1, max_length=8)


class Document(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True)
    identifier: int = Field(alias='documentId', strict=True)
    title: str
    fleet: Fleet
    note: str | None = None


class AliasExtra(BaseModel):
    model_config = ConfigDict(extra='allow')
    x: int = Field(alias='X')
