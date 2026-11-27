"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import booking, resource

# booking 里是 /api/booking/... 固定前缀，放在通用资源路由之前注册更稳妥。
ROUTERS = [booking, resource]
