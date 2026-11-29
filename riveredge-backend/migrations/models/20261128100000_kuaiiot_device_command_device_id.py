"""星数采设备补 command_device_id（指令下发目标设备标识）。

生产线清零等下行指令发往 MQTT 时，设备侧需要识别指令目标标识。
该标识可能与采集上报用的 external_device_id 不同（例如网关/产线控制器），
因此单独落列；为空时由 DeviceService.resolve_command_device_id 回落 external_device_id。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaiiot_devices"
            ADD COLUMN IF NOT EXISTS "command_device_id" VARCHAR(100) NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaiiot_devices"
            DROP COLUMN IF EXISTS "command_device_id";
    """
