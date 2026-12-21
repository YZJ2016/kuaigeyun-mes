"""列表查询逗号分隔多值，与现有 status_in 约定一致。"""

from __future__ import annotations

from typing import List, Optional, Sequence, Union


def parse_csv_query(raw: Optional[str]) -> List[str]:
    if raw is None:
        return []
    out: List[str] = []
    for part in str(raw).split(","):
        text = part.strip()
        if text and text not in out:
            out.append(text)
    return out


def resolve_single_or_in(
    single: Optional[str],
    multi_in: Optional[Union[str, Sequence[str]]],
) -> List[str]:
    if isinstance(multi_in, (list, tuple)):
        parsed = [str(item).strip() for item in multi_in if str(item).strip()]
        deduped: List[str] = []
        for item in parsed:
            if item not in deduped:
                deduped.append(item)
        if deduped:
            return deduped
    else:
        parsed_csv = parse_csv_query(multi_in if isinstance(multi_in, str) else None)
        if parsed_csv:
            return parsed_csv
    text = (single or "").strip()
    return [text] if text else []
