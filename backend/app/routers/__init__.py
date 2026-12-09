"""业务路由汇总：通用资源路由 + 条款登记专用路由。"""
from __future__ import annotations

from app.routers import clause_register, resource

# 具体路径的条款登记路由必须先于通用 /api/{module} 注册，
# 否则 registers / 详情会被通用资源路由抢先匹配成未知模块。
ROUTERS = [clause_register, resource]
