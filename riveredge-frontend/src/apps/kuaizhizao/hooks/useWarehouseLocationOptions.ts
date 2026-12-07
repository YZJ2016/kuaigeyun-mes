import { useCallback, useEffect, useMemo, useState } from 'react';
import { storageAreaApi, storageLocationApi } from '../../master-data/services/warehouse';

type LocationOption = {
  label: string;
  value: string;
  /** 库位 ID（行上同时落 location_id / location_code 时用） */
  id: number;
};

const MASTER_DATA_LIST_LIMIT = 1000;

function toWarehouseId(value: unknown): number | null {
  if (value == null || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** 按仓库挑出可选库位（value = 库位编码）；warehouseId 为空时不按仓过滤。 */
export function filterWarehouseLocationOptions(
  storageAreaList: any[],
  storageLocationList: any[],
  warehouseId: number | null,
): LocationOption[] {
  const visibleStorageAreaIds = new Set(
    storageAreaList
      .filter((a: any) => {
        const whId = Number(a.warehouseId ?? a.warehouse_id ?? 0);
        return warehouseId ? whId === warehouseId : true;
      })
      .map((a: any) => Number(a.id)),
  );
  return storageLocationList
    .filter((loc: any) => {
      const areaId = Number(loc.storageAreaId ?? loc.storage_area_id ?? 0);
      const locWh = Number(loc.warehouseId ?? loc.warehouse_id ?? 0);
      if (!warehouseId) return true;
      if (areaId) return visibleStorageAreaIds.has(areaId);
      // 直挂本仓；未挂库区/仓库的独立仓位仍可联用任意仓库
      if (locWh) return locWh === warehouseId;
      return true;
    })
    .map((loc: any) => {
      const code = String(loc.code ?? '').trim();
      const name = String(loc.name ?? '').trim();
      const label = code && name ? `${code} - ${name}` : code || name || `库位${loc.id}`;
      return { label, value: code || name, id: Number(loc.id) };
    })
    .filter((x) => !!x.value);
}

export function useWarehouseLocationOptions() {
  const [selectedWarehouseId, setSelectedWarehouseId] = useState<number | null>(null);
  const [storageAreaList, setStorageAreaList] = useState<any[]>([]);
  const [storageLocationList, setStorageLocationList] = useState<any[]>([]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [areas, locations] = await Promise.all([
          storageAreaApi.list({ limit: MASTER_DATA_LIST_LIMIT, is_active: true }),
          storageLocationApi.list({ limit: MASTER_DATA_LIST_LIMIT, is_active: true }),
        ]);
        if (cancelled) return;
        setStorageAreaList(areas?.items || []);
        setStorageLocationList(locations?.items || []);
      } catch {
        if (cancelled) return;
        setStorageAreaList([]);
        setStorageLocationList([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const updateSelectedWarehouseId = useCallback((value: unknown) => {
    setSelectedWarehouseId(toWarehouseId(value));
  }, []);

  const resetSelectedWarehouseId = useCallback(() => {
    setSelectedWarehouseId(null);
  }, []);

  /** 明细行各有仓库的单据（如还料行取借料行仓库）：按行仓库取库位选项。 */
  const locationOptionsFor = useCallback(
    (warehouseId: unknown): LocationOption[] =>
      filterWarehouseLocationOptions(storageAreaList, storageLocationList, toWarehouseId(warehouseId)),
    [storageAreaList, storageLocationList],
  );

  const locationOptions = useMemo<LocationOption[]>(
    () => locationOptionsFor(selectedWarehouseId),
    [locationOptionsFor, selectedWarehouseId],
  );

  return {
    selectedWarehouseId,
    locationOptions,
    locationOptionsFor,
    updateSelectedWarehouseId,
    resetSelectedWarehouseId,
  };
}

