from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import SessionLocal, init_db
from .routers import admin, auth, batches, inspector, kitchen, stats
from .seed import seed

DESCRIPTION = """
校园食堂餐具卫生追溯服务 RESTful 后端。

## 角色
- **管理员 (admin)**：维护餐盘类型、清洗线、批次编号规则、消毒/抽检标准、责任班组与账号。
- **后厨人员 (kitchen)**：建档并记录清洗开始、消毒完成、批次数量、破损数量、异常说明和提交时间。
- **抽检员 (inspector)**：记录抽检数量、洁净度结果、破损复核、放行决定、处理意见和复核时间。

## 状态流转
待清洗 → 清洗中 → 待抽检 → (可放行 / 异常留置 → 可放行)；任意状态可被管理员 **暂停使用**。

## 自动识别
系统在校验和提交/抽检/查询时自动识别：消毒时长不足、破损比例偏高、抽检结论缺失、同类型餐盘异常集中、班组处理超时。

## 鉴权
登录后获得 JWT，点击右上角 **Authorize** 输入 `Bearer <token>` 即可在线调试。
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=DESCRIPTION,
    openapi_tags=[
        {"name": "认证", "description": "JWT 登录与会话"},
        {"name": "管理员", "description": "基础数据维护、账号管理、批次暂停/恢复"},
        {"name": "后厨人员", "description": "批次建档、清洗、消毒提交"},
        {"name": "抽检员", "description": "待抽检清单、抽检记录与放行"},
        {"name": "批次查询", "description": "多维度筛选与批次详情"},
        {"name": "统计", "description": "异常排行、清洗线合格率、餐盘类型异常分布"},
    ],
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(kitchen.router)
app.include_router(inspector.router)
app.include_router(batches.router)
app.include_router(stats.router)


@app.get("/", tags=["根"], summary="服务信息")
def root():
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "port": settings.PORT,
        "docs": "/docs",
        "openapi": "/openapi.json",
        "default_accounts": {
            "admin": "admin / admin123",
            "kitchen": "kitchen / kitchen123",
            "inspector": "inspector / inspector123",
        },
    }
