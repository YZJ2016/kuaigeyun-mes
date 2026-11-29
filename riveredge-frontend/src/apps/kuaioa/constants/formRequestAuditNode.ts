/** 自定义申请审核节点按业务类型分流；与后端 form_request_audit_nodes 对齐 */

export function resolveFormRequestAuditNodeKey(businessType?: string | null): string {
  const bt = String(businessType ?? '').trim();
  return bt ? `kuaioa_form_request_${bt}` : 'kuaioa_form_request';
}
