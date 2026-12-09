"""本地 Web 适配层：把 CLI 能力包成 FastAPI 服务 + 零构建前端。

仅服务本机演示：单用户、单任务串行、只监听 127.0.0.1。
"""

from __future__ import annotations

__all__ = ["app"]
