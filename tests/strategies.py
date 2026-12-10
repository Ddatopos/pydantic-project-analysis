"""直接构造有效/无效域，避免大量 filter/assume 丢弃输入。"""
from hypothesis import strategies as st

# JSON 往返使用 Unicode 标量值；代理码点不是有效 UTF-8，另作专门测试。
unicode_text = st.text(alphabet=st.characters(blacklist_categories=('Cs',)), max_size=80)
integers = st.integers(min_value=-(2**63), max_value=2**63 - 1)
cars = st.builds(dict, kind=st.just('car'), seats=st.integers(1, 8))
trucks = st.builds(dict, kind=st.just('truck'), capacity=st.integers(1, 100000))
vehicles = st.one_of(cars, trucks)
fleets = st.builds(dict, vehicles=st.lists(vehicles, min_size=1, max_size=8))
documents = st.builds(
    dict, documentId=integers, title=unicode_text, fleet=fleets,
    note=st.one_of(st.none(), unicode_text),
)
