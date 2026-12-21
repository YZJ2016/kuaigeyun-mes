import type { Material, MaterialGroup } from '../types/material';
import type { ProcessRoute } from '../types/process';

export type ProductProcessRouteByMaterialUuid = Record<string, string | undefined>;
export type ProductProcessRouteByGroupUuid = Record<string, string | undefined>;

export type ProductProcessGroupRouteContext = {
  materialGroups?: MaterialGroup[];
  productProcessGroupRouteByUuid?: ProductProcessRouteByGroupUuid;
};

function resolveGroupAssignedRouteUuid(
  group: MaterialGroup,
  processRoutes: ProcessRoute[],
  productProcessGroupRouteByUuid?: ProductProcessRouteByGroupUuid,
): string | undefined {
  const fromProductProcess = productProcessGroupRouteByUuid?.[group.uuid];
  if (fromProductProcess && processRoutes.some((route) => route.uuid === fromProductProcess)) {
    return fromProductProcess;
  }
  const prId = group.processRouteId ?? group.process_route_id;
  if (prId != null) {
    const route = processRoutes.find((r) => r.id === prId);
    if (route?.uuid) return route.uuid;
  }
  return undefined;
}

function resolveMaterialDirectProcessRouteUuid(
  material: Material,
  processRoutes: ProcessRoute[],
  productProcessRouteByMaterialUuid?: ProductProcessRouteByMaterialUuid,
): string | undefined {
  const productProcessUuid = productProcessRouteByMaterialUuid?.[material.uuid];
  if (
    productProcessUuid &&
    processRoutes.some((route) => route.uuid === productProcessUuid)
  ) {
    return productProcessUuid;
  }

  const prId = material.processRouteId ?? (material as { process_route_id?: number }).process_route_id;
  if (prId != null) {
    const route = processRoutes.find((r) => r.id === prId || (r as { id?: number }).id === prId);
    if (route?.uuid) return route.uuid;
  }

  const defaults = (material.defaults ?? {}) as Record<string, unknown>;
  const rawUuid = defaults.defaultProcessRouteUuid ?? defaults.default_process_route_uuid;
  const uuid = rawUuid ? String(rawUuid).trim() : '';
  if (uuid && processRoutes.some((r) => r.uuid === uuid)) return uuid;

  return undefined;
}

function resolveInheritedGroupProcessRouteUuid(
  material: Material,
  processRoutes: ProcessRoute[],
  groupContext?: ProductProcessGroupRouteContext,
): string | undefined {
  const groupId = material.groupId ?? (material as { group_id?: number }).group_id;
  if (groupId == null || !groupContext?.materialGroups?.length) return undefined;
  const group = groupContext.materialGroups.find((row) => row.id === groupId);
  if (!group) return undefined;
  return resolveGroupAssignedRouteUuid(
    group,
    processRoutes,
    groupContext.productProcessGroupRouteByUuid,
  );
}

/** 物料是否已有效指派工艺路线（含所属分组继承） */
export function materialHasEffectiveProcessRoute(
  material: Material,
  processRoutes: ProcessRoute[],
  productProcessRouteByMaterialUuid?: ProductProcessRouteByMaterialUuid,
  groupContext?: ProductProcessGroupRouteContext,
): boolean {
  return (
    resolveEffectiveProcessRouteUuid(
      material,
      processRoutes,
      productProcessRouteByMaterialUuid,
      groupContext,
    ) != null
  );
}

/** 物料仍存有 process_route 引用，但对应路线已不存在（待保存清空） */
export function materialHasStaleProcessRouteReference(
  material: Material,
  processRoutes: ProcessRoute[],
  productProcessRouteByMaterialUuid?: ProductProcessRouteByMaterialUuid,
): boolean {
  if (!processRoutes.length) return false;
  if (
    resolveMaterialDirectProcessRouteUuid(material, processRoutes, productProcessRouteByMaterialUuid)
  ) {
    return false;
  }

  const ppUuid = productProcessRouteByMaterialUuid?.[material.uuid];
  if (ppUuid) return true;

  const prId = material.processRouteId ?? (material as { process_route_id?: number }).process_route_id;
  if (prId != null) return true;

  const defaults = (material.defaults ?? {}) as Record<string, unknown>;
  const rawUuid = defaults.defaultProcessRouteUuid ?? defaults.default_process_route_uuid;
  return Boolean(rawUuid && String(rawUuid).trim());
}

/**
 * 解析物料当前有效的工艺路线 UUID（产品工艺页左栏用）。
 * 优先物料直接指派；物料未单独指定时取所属分组已指定路线。
 * 已删除或无效的引用视为未指派。不把分组继承写回物料直接指派。
 */
export function resolveEffectiveProcessRouteUuid(
  material: Material,
  processRoutes: ProcessRoute[],
  productProcessRouteByMaterialUuid?: ProductProcessRouteByMaterialUuid,
  groupContext?: ProductProcessGroupRouteContext,
): string | undefined {
  if (!processRoutes.length) return undefined;

  const direct = resolveMaterialDirectProcessRouteUuid(
    material,
    processRoutes,
    productProcessRouteByMaterialUuid,
  );
  if (direct) return direct;

  return resolveInheritedGroupProcessRouteUuid(material, processRoutes, groupContext);
}

export function effectiveProcessRouteLabel(
  material: Material,
  processRoutes: ProcessRoute[],
  notSetText: string,
  productProcessRouteByMaterialUuid?: ProductProcessRouteByMaterialUuid,
  groupContext?: ProductProcessGroupRouteContext,
): string {
  const uuid = resolveEffectiveProcessRouteUuid(
    material,
    processRoutes,
    productProcessRouteByMaterialUuid,
    groupContext,
  );
  if (!uuid) return notSetText;
  const route = processRoutes.find((r) => r.uuid === uuid);
  if (route) return `${route.code} - ${route.name}`;
  return notSetText;
}
