"""模型包 —— 导入即完成模型注册。

**为什么要在这里显式导入各子模块**

SQLAlchemy 的外键是靠「表名」字符串解析的（`ForeignKey("standard_ability_tags.id")`），
解析时要求目标表**已经注册到同一个 MetaData**。谁负责注册？
就是这些子模块 —— 只有 `import app.models.tag` 才会建出 `standard_ability_tags` 这张表。

不显式导入的话，注册顺序就取决于「谁先被 import」，很脆：
比如只 import `app.models.analysis` 就去建表，会报
`NoReferencedTableError: Foreign key associated with column
'requirements.capability_tag_id' could not find table 'standard_ability_tags'`。

这里统一导入一遍，顺序无所谓 —— 每个子模块都只依赖 SQLAlchemy 本身。
"""

from app.models import analysis as analysis  # noqa: F401
from app.models import cache as cache  # noqa: F401
from app.models import job as job  # noqa: F401
from app.models import resume as resume  # noqa: F401
from app.models import snapshot as snapshot  # noqa: F401
from app.models import tag as tag  # noqa: F401
from app.models import user as user  # noqa: F401

__all__ = [
    "analysis",
    "cache",
    "job",
    "resume",
    "snapshot",
    "tag",
    "user",
]
