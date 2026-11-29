"""继电器行业自动报工绑定补 auto_clear_* 列。

自动清零：报工成功且工单完工时，经 publish 方向 MQTT 连接向设备下发产线清零指令。
- auto_clear_enabled：该绑定是否启用自动清零
- auto_clear_command_code：清零指令码（t0|c0|z0），空则由设备最近清零指令或默认 z0 决定
- auto_clear_topic：覆写下发 Topic，空则用 publish 连接的 publish_topic
- auto_clear_connection_id：指定 publish 方向 MQTT 连接，空则按设备匹配
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_ind_relay_auto_report_bindings"
            ADD COLUMN IF NOT EXISTS "auto_clear_enabled" BOOLEAN NOT NULL DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS "auto_clear_command_code" VARCHAR(10) NULL,
            ADD COLUMN IF NOT EXISTS "auto_clear_topic" VARCHAR(200) NULL,
            ADD COLUMN IF NOT EXISTS "auto_clear_connection_id" INT NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_ind_relay_auto_report_bindings"
            DROP COLUMN IF EXISTS "auto_clear_enabled",
            DROP COLUMN IF EXISTS "auto_clear_command_code",
            DROP COLUMN IF EXISTS "auto_clear_topic",
            DROP COLUMN IF EXISTS "auto_clear_connection_id";
    """
