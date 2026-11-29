"""业务路由汇总：渠道案件等专属路由先注册，通用资源路由兜底动态模块路径。"""
from __future__ import annotations

from app.routers import channel_case, resource

ROUTERS = [channel_case, resource]
