"""期初数据列表接口：分页参数必须声明上限（规范 L3 登记点）。"""

import inspect

import apps.kuaizhizao.api.initial_data.initial_data as initial_data


def _meta_value(param, kind):
    for meta in getattr(param.default, "metadata", []):
        value = getattr(meta, kind, None)
        if value is not None:
            return value
    return None


def test_list_initial_documents_limit_has_upper_bound():
    params = inspect.signature(initial_data.list_initial_documents).parameters
    le = _meta_value(params["limit"], "le")
    assert le is not None and le <= 200
    assert _meta_value(params["skip"], "ge") == 0
