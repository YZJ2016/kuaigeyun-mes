"""
系统参数服务模块

提供系统参数的 CRUD 操作和缓存管理。
"""

from typing import List, Optional, Dict, Any
from uuid import UUID
from tortoise.exceptions import IntegrityError
import json

from core.models.system_parameter import SystemParameter
from core.security.ttl_lru_cache import TtlLruCache
from core.utils.process_cache import register_process_cache
from core.utils.search_utils import apply_keyword_icontains
from core.schemas.system_parameter import SystemParameterCreate, SystemParameterUpdate
from infra.exceptions.exceptions import NotFoundError, ValidationError
from infra.infrastructure.cache.cache import cache, config_l1_ttl
from core.utils.timezone_utils import resolve_business_datetime

# 进程级系统参数值 L1 缓存（含未配置负缓存，受 RIVEREDGE_CACHE_L1_CONFIG_TTL 控制）。
_PARAM_VALUE_L1: TtlLruCache[tuple[bool, Any]] = TtlLruCache(max_size=1024)


def invalidate_system_parameter_value_cache(
    tenant_id: Optional[int] = None,
    key: Optional[str] = None,
) -> int:
    if tenant_id is None or key is None:
        removed = len(_PARAM_VALUE_L1)
        _PARAM_VALUE_L1.clear()
        return removed
    _PARAM_VALUE_L1.delete(f"{tenant_id}:{key}")
    return 1


register_process_cache("system_parameter_value", invalidate_system_parameter_value_cache)


class SystemParameterService:
    """
    系统参数服务类
    
    提供系统参数的 CRUD 操作和缓存管理。
    """
    
    @staticmethod
    def _get_cache_key(tenant_id: int, key: str) -> str:
        """
        获取缓存键
        
        Args:
            tenant_id: 组织ID
            key: 参数键
            
        Returns:
            str: 缓存键
        """
        return f"system_parameter:{tenant_id}:{key}"
    
    @staticmethod
    async def _get_from_cache(tenant_id: int, key: str) -> Optional[Any]:
        """
        从缓存获取参数值
        
        Args:
            tenant_id: 组织ID
            key: 参数键
            
        Returns:
            参数值，如果不存在返回 None
        """
        try:
            cache_key = SystemParameterService._get_cache_key(tenant_id, key)
            value = await cache.get(cache_key)
            if value:
                return json.loads(value)
        except Exception:
            # 缓存失败不影响主流程，静默处理
            pass
        return None
    
    @staticmethod
    async def _set_to_cache(tenant_id: int, key: str, value: Any, expire: int = 3600) -> None:
        """
        设置缓存
        
        Args:
            tenant_id: 组织ID
            key: 参数键
            value: 参数值
            expire: 过期时间（秒），默认 3600 秒（1小时）
        """
        l1_ttl = config_l1_ttl()
        if l1_ttl > 0:
            _PARAM_VALUE_L1.set(f"{tenant_id}:{key}", (True, value), ttl_seconds=min(l1_ttl, expire))
        try:
            cache_key = SystemParameterService._get_cache_key(tenant_id, key)
            await cache.set(cache_key, json.dumps(value, ensure_ascii=False), expire=expire)
        except Exception:
            # 缓存失败不影响主流程，静默处理
            pass
    
    @staticmethod
    async def _delete_from_cache(tenant_id: int, key: str) -> None:
        """
        删除缓存
        
        Args:
            tenant_id: 组织ID
            key: 参数键
        """
        invalidate_system_parameter_value_cache(tenant_id, key)
        try:
            cache_key = SystemParameterService._get_cache_key(tenant_id, key)
            await cache.delete(cache_key)
        except Exception:
            # 缓存失败不影响主流程，静默处理
            pass

    @staticmethod
    async def get_parameter_value(
        tenant_id: int,
        key: str,
        *,
        default: Any = None,
        use_cache: bool = True,
    ) -> Any:
        """获取系统参数解析后的值（优先进程内 L1 缓存，未配置时也做短负缓存避免重复回源）。"""
        l1_ttl = config_l1_ttl() if use_cache else 0
        l1_key = f"{tenant_id}:{key}"
        if l1_ttl > 0:
            hit = _PARAM_VALUE_L1.get(l1_key)
            if hit is not None:
                exists, val = hit
                return val if exists else default

        parameter = await SystemParameter.filter(
            tenant_id=tenant_id,
            key=key,
            deleted_at__isnull=True,
            is_active=True,
        ).only("value", "type").first()
        if parameter is None:
            if l1_ttl > 0:
                _PARAM_VALUE_L1.set(l1_key, (False, None), ttl_seconds=l1_ttl)
            return default

        val = parameter.get_value()
        if l1_ttl > 0:
            _PARAM_VALUE_L1.set(l1_key, (True, val), ttl_seconds=l1_ttl)
        return val
    
    @staticmethod
    async def get_parameter(
        tenant_id: int,
        key: str,
        use_cache: bool = True
    ) -> Optional[SystemParameter]:
        """
        获取参数（返回 ORM 对象）
        
        Args:
            tenant_id: 组织ID
            key: 参数键
            use_cache: 是否同步更新缓存
            
        Returns:
            SystemParameter: 参数对象，如果不存在返回 None
        """
        # 始终需要返回 ORM 模型，直接单次查库，避免先查缓存表再查参数表的双重往返
        parameter = await SystemParameter.filter(
            tenant_id=tenant_id,
            key=key,
            deleted_at__isnull=True,
            is_active=True
        ).first()
        
        # 写入缓存
        if parameter and use_cache:
            await SystemParameterService._set_to_cache(
                tenant_id, key, parameter.get_value()
            )
        
        return parameter
    
    @staticmethod
    async def get_parameter_by_uuid(
        tenant_id: int,
        uuid: str
    ) -> SystemParameter:
        """
        根据UUID获取参数
        
        Args:
            tenant_id: 组织ID
            uuid: 参数UUID
            
        Returns:
            SystemParameter: 参数对象
            
        Raises:
            NotFoundError: 当参数不存在时抛出
        """
        parameter = await SystemParameter.filter(
            tenant_id=tenant_id,
            uuid=uuid,
            deleted_at__isnull=True
        ).first()
        
        if not parameter:
            raise NotFoundError("参数不存在")
        
        return parameter
    
    @staticmethod
    async def list_parameters(
        tenant_id: int,
        skip: int = 0,
        limit: int = 100,
        is_active: Optional[bool] = None,
        keyword: Optional[str] = None,
    ) -> List[SystemParameter]:
        """
        获取参数列表
        
        Args:
            tenant_id: 组织ID
            skip: 跳过数量
            limit: 限制数量
            is_active: 是否启用（可选）
            
        Returns:
            List[SystemParameter]: 参数列表
        """
        query = SystemParameter.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )
        
        if is_active is not None:
            query = query.filter(is_active=is_active)

        query = apply_keyword_icontains(query, keyword, ["key", "description"])
        
        return await query.offset(skip).limit(limit).order_by("-created_at")
    
    @staticmethod
    async def create_parameter(
        tenant_id: int,
        data: SystemParameterCreate
    ) -> SystemParameter:
        """
        创建参数
        
        Args:
            tenant_id: 组织ID
            data: 参数创建数据
            
        Returns:
            SystemParameter: 创建的参数对象
            
        Raises:
            ValidationError: 当参数键已存在时抛出
        """
        try:
            parameter = SystemParameter(
                tenant_id=tenant_id,
                key=data.key,
                type=data.type,
                description=data.description,
                is_system=data.is_system,
                is_active=data.is_active
            )
            parameter.set_value(data.value)
            await parameter.save()
            
            # 写入缓存
            await SystemParameterService._set_to_cache(
                tenant_id, data.key, parameter.get_value()
            )
            
            return parameter
        except IntegrityError:
            raise ValidationError(f"参数键 {data.key} 已存在")
    
    @staticmethod
    async def update_parameter(
        tenant_id: int,
        uuid: str,
        data: SystemParameterUpdate
    ) -> SystemParameter:
        """
        更新参数
        
        Args:
            tenant_id: 组织ID
            uuid: 参数UUID
            data: 参数更新数据
            
        Returns:
            SystemParameter: 更新后的参数对象
            
        Raises:
            NotFoundError: 当参数不存在时抛出
        """
        parameter = await SystemParameterService.get_parameter_by_uuid(tenant_id, uuid)
        
        if data.value is not None:
            parameter.set_value(data.value)
        if data.description is not None:
            parameter.description = data.description
        if data.is_active is not None:
            parameter.is_active = data.is_active
        
        await parameter.save()
        
        # 更新缓存
        await SystemParameterService._set_to_cache(
            tenant_id, parameter.key, parameter.get_value()
        )
        
        return parameter
    
    @staticmethod
    async def delete_parameter(
        tenant_id: int,
        uuid: str
    ) -> None:
        """
        删除参数（软删除）
        
        Args:
            tenant_id: 组织ID
            uuid: 参数UUID
            
        Raises:
            NotFoundError: 当参数不存在时抛出
            ValidationError: 当参数是系统参数时抛出
        """
        parameter = await SystemParameterService.get_parameter_by_uuid(tenant_id, uuid)
        
        if parameter.is_system:
            raise ValidationError("系统参数不可删除")
        
        # 软删除
        from datetime import datetime
        parameter.deleted_at = resolve_business_datetime()
        await parameter.save()
        
        # 删除缓存
        await SystemParameterService._delete_from_cache(tenant_id, parameter.key)
    
    @staticmethod
    async def batch_update_parameters(
        tenant_id: int,
        updates: Dict[str, Any]
    ) -> List[SystemParameter]:
        """
        批量更新参数
        
        Args:
            tenant_id: 组织ID
            updates: 更新字典，key 为参数键，value 为参数值
            
        Returns:
            List[SystemParameter]: 更新后的参数列表
        """
        parameters = []
        for key, value in updates.items():
            parameter = await SystemParameterService.get_parameter(
                tenant_id, key, use_cache=False
            )
            if parameter:
                parameter.set_value(value)
                await parameter.save()
                parameters.append(parameter)
                
                # 更新缓存
                await SystemParameterService._set_to_cache(
                    tenant_id, key, parameter.get_value()
                )
        
        return parameters

