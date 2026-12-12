"""BOM 到生产执行/库存过账数量链扩至 canonical NUMERIC(20,6)。

仅扩大列容量与 scale；不回填空值、不改写既有四位小数的业务值，也不伪造历史已丢失精度。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        DO $$
        DECLARE
            target RECORD;
            col_info RECORD;
        BEGIN
            FOR target IN
                SELECT * FROM (VALUES
                    ('apps_master_data_bom', 'quantity'),
                    ('apps_master_data_bom', 'base_quantity'),

                    ('apps_kuaizhizao_work_orders', 'quantity'),
                    ('apps_kuaizhizao_work_orders', 'completed_quantity'),
                    ('apps_kuaizhizao_work_orders', 'qualified_quantity'),
                    ('apps_kuaizhizao_work_orders', 'unqualified_quantity'),
                    ('apps_kuaizhizao_work_order_operations', 'completed_quantity'),
                    ('apps_kuaizhizao_work_order_operations', 'qualified_quantity'),
                    ('apps_kuaizhizao_work_order_operations', 'unqualified_quantity'),
                    ('apps_kuaizhizao_work_order_bom_lines', 'required_quantity'),

                    ('apps_kuaizhizao_production_picking_items', 'required_quantity'),
                    ('apps_kuaizhizao_production_picking_items', 'picked_quantity'),
                    ('apps_kuaizhizao_production_picking_items', 'remaining_quantity'),
                    ('apps_kuaizhizao_production_return_items', 'return_quantity'),
                    ('apps_kuaizhizao_material_call_requests', 'requested_quantity'),
                    ('apps_kuaizhizao_material_call_requests', 'delivered_quantity'),
                    ('apps_kuaizhizao_material_call_request_items', 'requested_quantity'),
                    ('apps_kuaizhizao_material_call_request_items', 'delivered_quantity'),
                    ('apps_kuaizhizao_batching_order_items', 'required_quantity'),
                    ('apps_kuaizhizao_batching_order_items', 'picked_quantity'),
                    ('apps_kuaizhizao_backflush_records', 'report_quantity'),
                    ('apps_kuaizhizao_backflush_records', 'bom_quantity'),
                    ('apps_kuaizhizao_backflush_records', 'backflush_quantity'),
                    ('apps_kuaizhizao_reporting_records', 'reported_quantity'),
                    ('apps_kuaizhizao_reporting_records', 'qualified_quantity'),
                    ('apps_kuaizhizao_reporting_records', 'unqualified_quantity'),
                    ('apps_kuaizhizao_material_shortage_exceptions', 'shortage_quantity'),
                    ('apps_kuaizhizao_material_shortage_exceptions', 'available_quantity'),
                    ('apps_kuaizhizao_material_shortage_exceptions', 'required_quantity'),

                    ('apps_kuaizhizao_demand_computation_items', 'required_quantity'),
                    ('apps_kuaizhizao_demand_computation_items', 'available_inventory'),
                    ('apps_kuaizhizao_demand_computation_items', 'net_requirement'),
                    ('apps_kuaizhizao_demand_computation_items', 'gross_requirement'),
                    ('apps_kuaizhizao_demand_computation_items', 'safety_stock'),
                    ('apps_kuaizhizao_demand_computation_items', 'reorder_point'),
                    ('apps_kuaizhizao_demand_computation_items', 'planned_receipt'),
                    ('apps_kuaizhizao_demand_computation_items', 'planned_release'),
                    ('apps_kuaizhizao_demand_computation_items', 'planned_production'),
                    ('apps_kuaizhizao_demand_computation_items', 'planned_procurement'),
                    ('apps_kuaizhizao_demand_computation_items', 'suggested_work_order_quantity'),
                    ('apps_kuaizhizao_demand_computation_items', 'suggested_purchase_order_quantity'),

                    ('apps_kuaizhizao_finished_goods_inspections', 'inspection_quantity'),
                    ('apps_kuaizhizao_finished_goods_inspections', 'qualified_quantity'),
                    ('apps_kuaizhizao_finished_goods_inspections', 'unqualified_quantity'),
                    ('apps_kuaizhizao_production_inbound_notices', 'total_quantity'),
                    ('apps_kuaizhizao_production_inbound_notice_items', 'notice_quantity'),
                    ('apps_kuaizhizao_finished_goods_receipts', 'total_quantity'),
                    ('apps_kuaizhizao_finished_goods_receipt_items', 'receipt_quantity'),
                    ('apps_kuaizhizao_finished_goods_receipt_items', 'qualified_quantity'),
                    ('apps_kuaizhizao_finished_goods_receipt_items', 'unqualified_quantity'),
                    ('apps_kuaizhizao_semi_finished_goods_receipts', 'total_quantity'),
                    ('apps_kuaizhizao_semi_finished_goods_receipt_items', 'receipt_quantity'),
                    ('apps_kuaizhizao_semi_finished_goods_receipt_items', 'qualified_quantity'),
                    ('apps_kuaizhizao_semi_finished_goods_receipt_items', 'unqualified_quantity'),

                    ('apps_master_data_material_batches', 'quantity'),
                    ('apps_master_data_material_batches', 'base_quantity'),
                    ('apps_master_data_material_batches', 'aux_quantity'),
                    ('apps_kuaizhizao_line_side_inventory', 'quantity'),
                    ('apps_kuaizhizao_line_side_inventory', 'base_quantity'),
                    ('apps_kuaizhizao_line_side_inventory', 'aux_quantity'),
                    ('apps_kuaizhizao_line_side_inventory', 'reserved_quantity'),
                    ('apps_kuaizhizao_material_stock_movements', 'quantity'),
                    ('apps_kuaizhizao_material_stock_movements', 'base_quantity'),
                    ('apps_kuaizhizao_material_stock_movements', 'aux_quantity'),
                    ('apps_kuaizhizao_material_stock_movements', 'qty_before'),
                    ('apps_kuaizhizao_material_stock_movements', 'qty_after'),
                    ('apps_kuaizhizao_material_stock_movements', 'base_qty_before'),
                    ('apps_kuaizhizao_material_stock_movements', 'base_qty_after'),

                    ('apps_kuaizhizao_outsource_orders', 'outsource_quantity'),
                    ('apps_kuaizhizao_outsource_orders', 'received_quantity'),
                    ('apps_kuaizhizao_outsource_orders', 'qualified_quantity'),
                    ('apps_kuaizhizao_outsource_orders', 'unqualified_quantity'),
                    ('apps_kuaizhizao_outsource_order_receipts', 'received_quantity'),
                    ('apps_kuaizhizao_outsource_order_receipts', 'qualified_quantity'),
                    ('apps_kuaizhizao_outsource_order_receipts', 'unqualified_quantity'),
                    ('apps_kuaizhizao_outsource_work_orders', 'quantity'),
                    ('apps_kuaizhizao_outsource_work_orders', 'received_quantity'),
                    ('apps_kuaizhizao_outsource_work_orders', 'qualified_quantity'),
                    ('apps_kuaizhizao_outsource_work_orders', 'unqualified_quantity'),
                    ('apps_kuaizhizao_outsource_work_orders', 'issued_quantity'),
                    ('apps_kuaizhizao_outsource_material_issues', 'quantity'),
                    ('apps_kuaizhizao_outsource_material_issue_items', 'quantity'),
                    ('apps_kuaizhizao_outsource_material_receipts', 'quantity'),
                    ('apps_kuaizhizao_outsource_material_receipts', 'qualified_quantity'),
                    ('apps_kuaizhizao_outsource_material_receipts', 'unqualified_quantity'),
                    ('apps_kuaizhizao_outsource_material_receipts', 'process_waste_qty'),
                    ('apps_kuaizhizao_outsource_material_receipts', 'material_waste_qty'),
                    ('apps_kuaizhizao_outsource_material_receipts', 'settled_quantity'),
                    ('apps_kuaizhizao_outsource_material_returns', 'quantity'),
                    ('apps_kuaizhizao_outsource_product_returns', 'quantity')
                ) AS t(table_name, column_name)
            LOOP
                SELECT
                    c.numeric_precision,
                    c.numeric_scale
                INTO col_info
                FROM information_schema.columns c
                WHERE c.table_schema = 'public'
                  AND c.table_name = target.table_name
                  AND c.column_name = target.column_name
                  AND c.data_type = 'numeric';

                IF FOUND
                   AND COALESCE(col_info.numeric_precision, 0) <= 20
                   AND (
                       COALESCE(col_info.numeric_precision, 0) < 20
                       OR COALESCE(col_info.numeric_scale, 0) < 6
                   )
                   AND COALESCE(col_info.numeric_scale, 0) <= 6 THEN
                    EXECUTE format(
                        'ALTER TABLE %I ALTER COLUMN %I TYPE NUMERIC(20, 6) USING %I::NUMERIC(20, 6)',
                        target.table_name,
                        target.column_name,
                        target.column_name
                    );
                END IF;
            END LOOP;
        END $$;
        """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        -- 降级不自动缩 precision/scale；如已写入第 5/6 位小数请先手工处理。
        SELECT 1;
        """
