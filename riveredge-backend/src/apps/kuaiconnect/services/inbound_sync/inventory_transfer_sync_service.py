"""库存调拨单出站绑定服务（本阶段仅 push-binding，无入站同步）。"""

from __future__ import annotations

from typing import Optional

from apps.kuaizhizao.models.inventory_transfer_sync_binding import (
    InventoryTransferSyncBinding,
)
from apps.kuaizhizao.schemas.inventory_transfer_sync import (
    InventoryTransferPushBindingOut,
    InventoryTransferPushBindingUpsert,
)


class InventoryTransferSyncService:
    def serialize_push_binding(
        self, row: Optional[InventoryTransferSyncBinding]
    ) -> InventoryTransferPushBindingOut:
        from core.schemas.sync_binding_contract import DocumentPushTargetItem
        from apps.kuaiconnect.services.inbound_sync.sync_binding_sources import (
            push_targets_from_row,
            trigger_actions_from_row,
        )

        if not row or not isinstance(getattr(row, "push_targets", None), list):
            return InventoryTransferPushBindingOut()
        stored = [DocumentPushTargetItem.model_validate(item) for item in push_targets_from_row(row)]
        targets = [item for item in stored if item.user_saved]
        first = targets[0] if targets else None
        return InventoryTransferPushBindingOut(
            targets=targets,
            trigger_actions=trigger_actions_from_row(row) if targets else [],
            connection_code=first.connection_code if first else None,
            save_api_uuid=first.save_api_uuid if first else None,
            sync_mode=str(getattr(row, "sync_mode", None) or "manual_full"),
            schedule_interval_minutes=int(getattr(row, "schedule_interval_minutes", None) or 15),
            targets_configured=True,
        )

    async def get_push_binding(self, tenant_id: int) -> InventoryTransferPushBindingOut:
        row = await InventoryTransferSyncBinding.filter(tenant_id=tenant_id).first()
        out = self.serialize_push_binding(row)
        if (
            row
            and isinstance(getattr(row, "push_targets", None), list)
            and out.targets_configured
            and not out.targets
            and getattr(row, "push_targets", None)
        ):
            await InventoryTransferSyncBinding.filter(id=row.id).update(
                push_targets=[], trigger_actions=[]
            )
        return out

    async def upsert_push_binding(
        self,
        tenant_id: int,
        body: InventoryTransferPushBindingUpsert,
    ) -> InventoryTransferPushBindingOut:
        from apps.kuaiconnect.services.inbound_sync.sync_binding_sources import (
            normalize_push_targets_json,
        )

        row = await InventoryTransferSyncBinding.filter(tenant_id=tenant_id).first()
        if not row:
            row = await InventoryTransferSyncBinding.create(tenant_id=tenant_id)
        targets = normalize_push_targets_json(
            [item.model_dump(mode="json") for item in body.targets]
        )
        triggers = [
            str(action).strip().lower() for action in body.trigger_actions if str(action).strip()
        ]
        await InventoryTransferSyncBinding.filter(id=row.id).update(
            push_targets=targets,
            trigger_actions=triggers,
        )
        fresh = await InventoryTransferSyncBinding.get(id=row.id)
        return self.serialize_push_binding(fresh)


inventory_transfer_sync_service = InventoryTransferSyncService()
