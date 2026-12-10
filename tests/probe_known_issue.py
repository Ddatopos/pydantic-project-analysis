"""用 Hypothesis.find 缩减 #12884 的输入，并保存三种视角的原始结果。"""
import json
from importlib.metadata import version

from hypothesis import find, settings, strategies as st
from hypothesis.errors import NoSuchExample

from tests.models import AliasExtra


def probe(out):
    def differs(n):
        model = AliasExtra.model_validate({'X': n, 'x': n + 1})
        return model.model_dump()['x'] != model.x

    result = {'issue': 12884, 'pydantic': version('pydantic'),
              'source': 'https://github.com/pydantic/pydantic/issues/12884',
              'classification': 'existing_report_probe', 'new_bug': False}
    try:
        n = find(st.integers(-1000, 1000), differs,
                 settings=settings(max_examples=200, derandomize=True, database=None, deadline=None))
    except NoSuchExample:
        result['reproduced'] = False
    else:
        data = {'X': n, 'x': n + 1}
        model = AliasExtra.model_validate(data)
        encoded = model.model_dump_json()
        result.update(reproduced=True, minimized_input=data, validated_field=model.x,
                      model_extra=model.model_extra, model_dump=model.model_dump(),
                      model_dump_json=encoded,
                      json_key_value_pairs=json.loads(encoded, object_pairs_hook=list),
                      note='Minimized in the chosen n / n+1 strategy, not a globally minimal input.')
    (out / 'known_issue_probe.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
