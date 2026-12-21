"""单据创建后生命周期控制字段。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DocumentLifecycleIntentMixin(BaseModel):
    """显式保存草稿意图。

    该字段只表达本次请求的创建后生命周期意图，不是业务持久化字段；
    ``exclude=True`` 防止服务层 ``model_dump`` 时误写入 ORM。
    """

    model_config = ConfigDict(populate_by_name=True)

    skip_post_create_lifecycle: bool = Field(
        False,
        alias="skipPostCreateLifecycle",
        exclude=True,
        description="显式保存草稿：跳过创建后自动提交/自动审核/按下推方式确认",
    )
