"""
组织可用性校验（状态 + 到期时间）。

到期后须同步 status=expired 并拒绝租户侧业务访问；平台超管 impersonation 亦同。
"""

from __future__ import annotations

import time
from contextvars import ContextVar

from fastapi import HTTPException, status

from core.security.ttl_lru_cache import TtlLruCache
from core.utils.process_cache import register_process_cache
from infra.infrastructure.cache.cache import config_l1_ttl
from infra.models.tenant import Tenant, TenantStatus

TENANT_EXPIRED_DETAIL = "组织已过期，请联系管理员续期"
TENANT_SUSPENDED_DETAIL = "组织已暂停，无法继续使用"
TENANT_INACTIVE_DETAIL = "组织未激活，无法继续使用"
TENANT_NOT_OPERATIONAL_DETAIL = "所属组织不可用，请重新登录"

# 请求内 memo + 跨请求进程内短 TTL L1（默认 30s，与 tenant_config 同源受 config_l1_ttl 控制）：
# - 本进程修改组织状态/到期时 TenantService 均调 invalidate_tenant_row_memo 立即失效；
# - 到达 expires_at 时 sync_tenant_expiry_status 在内存按当前时间实时判定并写库失效；
# - 避免每个鉴权请求都向远程库重复 SELECT 同一条组织行。
_TENANT_ROW_MEMO: ContextVar[dict[int, tuple[float, Tenant | None]] | None] = ContextVar(
    "tenant_row_request_memo",
    default=None,
)
_TENANT_ROW_MEMO_TTL_SECONDS = 5.0
_TENANT_ROW_L1_CAP_SECONDS = 30
_TENANT_ROW_L1: TtlLruCache[Tenant] = TtlLruCache(max_size=512)


def invalidate_tenant_row_memo(tenant_id: int | None = None) -> None:
    """组织行被本进程改写后调用，清理请求内 memo 与进程内 L1。"""
    if tenant_id is None:
        _TENANT_ROW_L1.clear()
    else:
        _TENANT_ROW_L1.delete(str(int(tenant_id)))
    bag = _TENANT_ROW_MEMO.get()
    if not bag:
        return
    if tenant_id is None:
        bag.clear()
    else:
        bag.pop(int(tenant_id), None)


register_process_cache("tenant_row", invalidate_tenant_row_memo)


async def load_tenant_row(tenant_id: int) -> Tenant | None:
    key = int(tenant_id)
    bag = _TENANT_ROW_MEMO.get()
    if bag is None:
        bag = {}
        _TENANT_ROW_MEMO.set(bag)
    hit = bag.get(key)
    if hit is not None and hit[0] > time.monotonic():
        return hit[1]

    l1_ttl = min(config_l1_ttl(), _TENANT_ROW_L1_CAP_SECONDS)
    if l1_ttl > 0:
        shared = _TENANT_ROW_L1.get(str(key))
        if shared is not None:
            bag[key] = (time.monotonic() + _TENANT_ROW_MEMO_TTL_SECONDS, shared)
            return shared

    tenant = await Tenant.get_or_none(id=tenant_id)
    bag[key] = (time.monotonic() + _TENANT_ROW_MEMO_TTL_SECONDS, tenant)
    if tenant is not None and l1_ttl > 0:
        _TENANT_ROW_L1.set(str(key), tenant, ttl_seconds=l1_ttl)
    return tenant


def tenant_access_denied_detail(tenant: Tenant) -> str | None:
    """返回不可用时面向用户的说明；可用则 None。"""
    if tenant.status == TenantStatus.EXPIRED:
        return TENANT_EXPIRED_DETAIL
    if tenant.status == TenantStatus.SUSPENDED:
        return TENANT_SUSPENDED_DETAIL
    if tenant.status == TenantStatus.INACTIVE:
        return TENANT_INACTIVE_DETAIL
    if tenant.status != TenantStatus.ACTIVE:
        return TENANT_NOT_OPERATIONAL_DETAIL
    return None


async def sync_tenant_expiry_status(tenant: Tenant) -> Tenant:
    """expires_at 已过且仍为 active 时，落库 expired。"""
    if tenant.status == TenantStatus.ACTIVE and tenant.expires_at is not None:
        if await tenant.is_expired():
            tenant.status = TenantStatus.EXPIRED
            await tenant.save(update_fields=["status", "updated_at"])
            invalidate_tenant_row_memo(tenant.id)
    return tenant


async def filter_operational_tenant_ids(tenant_ids: set[int]) -> set[int]:
    """批量筛选仍可用的组织 ID（含到期同步）。"""
    if not tenant_ids:
        return set()
    tenants = await Tenant.filter(id__in=tenant_ids).all()
    operational: set[int] = set()
    for tenant in tenants:
        await sync_tenant_expiry_status(tenant)
        if tenant_access_denied_detail(tenant) is None:
            operational.add(tenant.id)
    return operational


async def require_existing_tenant_by_id(tenant_id: int) -> Tenant:
    """仅校验组织行存在（不强制 ACTIVE）。

    供平台超管运维入口：可进入非 active 组织，但拒绝幽灵/已删组织 ID。
    """
    tenant = await load_tenant_row(tenant_id)
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="组织不存在",
        )
    return tenant


async def require_operational_tenant_by_id(tenant_id: int) -> Tenant:
    """加载组织并校验可用；不可用时 403。"""
    tenant = await require_existing_tenant_by_id(tenant_id)
    await sync_tenant_expiry_status(tenant)
    detail = tenant_access_denied_detail(tenant)
    if detail:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
    return tenant


async def require_operational_tenant_for_session(tenant_id: int) -> Tenant:
    """会话续期/鉴权：组织不可用时按 401 处理，促使前端重新登录。"""
    tenant = await load_tenant_row(tenant_id)
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="会话组织已失效，请重新登录",
            headers={"WWW-Authenticate": "Bearer"},
        )
    await sync_tenant_expiry_status(tenant)
    detail = tenant_access_denied_detail(tenant)
    if detail:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return tenant
