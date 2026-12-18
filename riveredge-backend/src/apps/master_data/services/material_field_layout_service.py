"""物料表单字段布局（字段管理）租户级配置。

预置五个固定编码扩展字段 ext_field1..ext_field5；显示名、显隐
（直接显示 / 查看更多）与组内顺序按租户存 infra_tenant_configs，
config_key=master_data.material_field_layout。
"""

from __future__ import annotations

from typing import Any, Dict, List

from infra.exceptions.exceptions import ValidationError
from infra.services.tenant_service import TenantService

MATERIAL_FIELD_LAYOUT_CONFIG_KEY = "master_data.material_field_layout"

# 可在「直接显示 / 查看更多」之间调整并可排序的字段编码（固定直显的分组、
# 主编号、名称、基础单位不参与）。
EXT_FIELD_CODES: tuple[str, ...] = (
    "ext_field1",
    "ext_field2",
    "ext_field3",
    "ext_field4",
    "ext_field5",
)

CONFIGURABLE_FIELD_CODES: tuple[str, ...] = (
    "specification",
    "model",
    "brand",
    "weight",
    "barcode",
    *EXT_FIELD_CODES,
)

DEFAULT_EXT_NAMES: Dict[str, str] = {
    code: f"扩展字段{i + 1}" for i, code in enumerate(EXT_FIELD_CODES)
}

# 默认布局：与历史表单一致——规格/型号/品牌直显，重量/条码在「查看更多」，
# 五个扩展字段默认收进「查看更多」。
DEFAULT_DIRECT: List[str] = ["specification", "model", "brand"]
DEFAULT_MORE: List[str] = ["weight", "barcode", *EXT_FIELD_CODES]

EXT_NAME_MAX_LENGTH = 100


def _clean_code_list(raw: Any) -> List[str]:
    if not isinstance(raw, list):
        return []
    out: List[str] = []
    for item in raw:
        code = str(item or "").strip()
        if code in CONFIGURABLE_FIELD_CODES and code not in out:
            out.append(code)
    return out


def _normalize_ext_names(raw: Any) -> Dict[str, str]:
    names = dict(DEFAULT_EXT_NAMES)
    if not isinstance(raw, dict):
        return names
    for code in EXT_FIELD_CODES:
        val = str(raw.get(code) or "").strip()
        if val:
            names[code] = val[:EXT_NAME_MAX_LENGTH]
    return names


class MaterialFieldLayoutService:
    """读取/保存物料字段布局（租户级）。"""

    @classmethod
    async def get_layout(cls, tenant_id: int) -> Dict[str, Any]:
        svc = TenantService()
        row = await svc.get_tenant_config(tenant_id, MATERIAL_FIELD_LAYOUT_CONFIG_KEY)
        cfg = row.config_value if row and isinstance(row.config_value, dict) else {}
        return cls._normalize(cfg)

    @classmethod
    async def save_layout(
        cls,
        tenant_id: int,
        *,
        ext_names: Dict[str, str] | None,
        direct: List[str],
        more: List[str],
    ) -> Dict[str, Any]:
        direct_codes = _clean_code_list(direct)
        more_codes = _clean_code_list(more)
        union = direct_codes + more_codes
        if set(union) != set(CONFIGURABLE_FIELD_CODES) or len(union) != len(
            CONFIGURABLE_FIELD_CODES
        ):
            raise ValidationError("字段管理必须包含全部可配置字段，且每个字段只能出现一次")
        names = _normalize_ext_names(ext_names)
        cfg = {
            "ext_names": names,
            "direct": direct_codes,
            "more": more_codes,
        }
        svc = TenantService()
        await svc.set_tenant_config(
            tenant_id,
            MATERIAL_FIELD_LAYOUT_CONFIG_KEY,
            cfg,
            description="物料字段管理（扩展字段显示名、显隐与排序，租户级）",
        )
        return cls._normalize(cfg)

    @classmethod
    def _normalize(cls, cfg: Dict[str, Any]) -> Dict[str, Any]:
        direct = _clean_code_list(cfg.get("direct")) if cfg else []
        more = _clean_code_list(cfg.get("more")) if cfg else []
        known = set(direct) | set(more)
        if not direct and not more:
            direct = list(DEFAULT_DIRECT)
            more = list(DEFAULT_MORE)
        else:
            # 配置存在但缺字段：按默认顺序补进「查看更多」尾部
            for code in (*DEFAULT_DIRECT, *DEFAULT_MORE):
                if code not in known:
                    more.append(code)
        return {
            "extNames": _normalize_ext_names(cfg.get("ext_names") if cfg else None),
            "direct": direct,
            "more": more,
        }
