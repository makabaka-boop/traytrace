from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from auth import get_password_hash
from database import Base, SessionLocal, engine
from models import (
    BatchNumberRule,
    CleaningLine,
    PlateType,
    SystemConfig,
    Team,
    User,
    UserRole,
)
from routers.admin_router import router as admin_router
from routers.auth_router import router as auth_router
from routers.inspector_router import router as inspector_router
from routers.kitchen_router import router as kitchen_router
from routers.query_router import router as query_router

app = FastAPI(
    title="校园食堂餐具卫生追溯服务 API",
    description="""
## 校园食堂餐具卫生追溯系统

记录餐盘从清洗、消毒、抽检到放行的完整批次过程。

### 角色说明
- **管理员 (admin)**: 维护餐盘类型、清洗线、批次编号规则、最低消毒时长、洁净度抽检标准、破损比例阈值和责任班组
- **后厨人员 (kitchen)**: 记录清洗开始时间、消毒完成时间、批次数量、破损数量、异常说明和提交时间
- **抽检员 (inspector)**: 记录抽检数量、洁净度结果、破损复核、是否放行、处理意见和复核时间

### 批次状态
| 状态 | 说明 |
|------|------|
| pending_cleaning | 待清洗 |
| cleaning | 清洗中 |
| pending_inspection | 待抽检 |
| anomaly_hold | 异常留置 |
| releasable | 可放行 |
| suspended | 暂停使用 |

### 自动异常检测
- 消毒时长不足
- 破损比例偏高
- 抽检结论缺失
- 同类型餐盘异常集中
- 班组处理超时
    """,
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(kitchen_router)
app.include_router(inspector_router)
app.include_router(query_router)


def init_db():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            admin_user = User(
                username="admin",
                password_hash=get_password_hash("admin123"),
                real_name="系统管理员",
                role=UserRole.admin,
            )
            kitchen_user = User(
                username="kitchen",
                password_hash=get_password_hash("kitchen123"),
                real_name="后厨张师傅",
                role=UserRole.kitchen,
            )
            inspector_user = User(
                username="inspector",
                password_hash=get_password_hash("inspector123"),
                real_name="质检员李工",
                role=UserRole.inspector,
            )
            db.add_all([admin_user, kitchen_user, inspector_user])
            db.flush()

            team_a = Team(name="A班", leader="张班长", contact="13800001111")
            team_b = Team(name="B班", leader="李班长", contact="13800002222")
            db.add_all([team_a, team_b])
            db.flush()

            kitchen_user.team_id = team_a.id

            db.add_all([
                PlateType(name="不锈钢餐盘", description="标准不锈钢餐盘"),
                PlateType(name="陶瓷碗", description="陶瓷汤碗饭碗"),
                PlateType(name="筷子", description="竹木/不锈钢筷子"),
                PlateType(name="汤勺", description="不锈钢汤勺"),
                PlateType(name="塑料托盘", description="食品级塑料托盘"),
            ])

            db.add_all([
                CleaningLine(name="1号线", location="一楼清洗间东侧"),
                CleaningLine(name="2号线", location="一楼清洗间西侧"),
                CleaningLine(name="3号线", location="二楼清洗间"),
            ])

            db.add_all([
                SystemConfig(key="min_disinfection_minutes", value="30", description="最低消毒时长（分钟）"),
                SystemConfig(key="damage_ratio_threshold", value="0.05", description="破损比例阈值（5%）"),
                SystemConfig(key="team_timeout_hours", value="4", description="班组处理超时阈值（小时）"),
                SystemConfig(key="concentrated_anomaly_threshold", value="3", description="同类型餐盘异常集中阈值（次）"),
                SystemConfig(key="concentrated_anomaly_window_hours", value="24", description="异常集中检测时间窗口（小时）"),
                SystemConfig(key="cleanliness_standard", value="ATP荧光检测≤100RLU", description="洁净度抽检标准"),
            ])

            db.add_all([
                BatchNumberRule(prefix="CP", date_format="%Y%m%d", sequence_length=3, description="餐盘批次编号规则：CP+日期+序号"),
            ])

            db.commit()
            print("数据库初始化完成，已创建默认账号：")
            print("  管理员: admin / admin123")
            print("  后厨人员: kitchen / kitchen123")
            print("  抽检员: inspector / inspector123")
    finally:
        db.close()


init_db()


@app.get("/", summary="服务健康检查")
def root():
    return {
        "service": "校园食堂餐具卫生追溯服务",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
    }
