# traytrace

校园食堂餐具卫生追溯服务：记录餐盘从**清洗、消毒、抽检到放行**的完整批次过程。基于 FastAPI + SQLAlchemy(SQLite) + JWT 实现，提供在线接口文档、结构化参数校验、异常自动识别、多维查询与统计分析。

## 技术栈
- FastAPI 0.115 + Pydantic v2（自动参数校验与接口文档）
- SQLAlchemy 2.0 + SQLite（`traytrace.db`）
- python-jose (JWT) + passlib/bcrypt（三类角色鉴权）
- 服务端口：**8149**

## 启动
```bash
pip3 install -r requirements.txt
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8149
```

## 在线接口文档
- Swagger UI: http://localhost:8149/docs
- ReDoc:      http://localhost:8149/redoc

## 默认账号（首次启动自动播种）
| 角色 | 用户名 | 密码 | 说明 |
|------|--------|------|------|
| 管理员 admin | `admin` | `admin123` | 维护基础配置 |
| 后厨人员 kitchen | `kitchen` | `kitchen123` | 归属"甲班组"，记录清洗/消毒 |
| 抽检员 inspector | `inspector` | `inspector123` | 记录抽检结果与放行 |

登录：`POST /api/auth/login`（表单 `username`/`password`），返回 JWT，后续请求携带 `Authorization: Bearer <token>`。

## 角色与职责
- **管理员**：维护餐盘类型、清洗线、批次编号规则、最低消毒时长、洁净度抽检标准、破损比例阈值、责任班组；暂停/恢复批次；全量重算。
- **后厨人员**：建档并记录清洗开始时间、消毒完成时间、批次数量、破损数量、异常说明、提交时间。仅能操作**本班组**批次。
- **抽检员**：记录抽检数量、洁净度结果、破损复核、是否放行、处理意见、复核时间。

## 批次状态机
`待清洗 pending_cleaning → 清洗中 cleaning → 待抽检 pending_inspection → 可放行 releasable`；
异常时进入 `异常留置 exception_hold`；管理员可 `暂停使用 suspended`（保存 `previous_status`，恢复时还原）。

## 自动异常识别
1. 消毒时长不足（严重，阻止放行）
2. 破损比例偏高（严重，阻止放行）
3. 抽检结论缺失 / 洁净度不合格（严重）
4. 同类型餐盘异常集中（窗口内累计达阈值）
5. 班组处理超时（提交后超班组允许时长未复核；调用 `POST /api/admin/batches/recompute` 刷新）

## 关键校验
- 同一清洗线 + 同一批次编号**不可重复建档**（唯一约束 + 409）。
- 批次编号需匹配管理员配置的正则规则。
- 放行门禁：洁净度合格且无严重异常方可放行，否则 409。
- 抽检数量需满足最低抽检比例。

## 查询与统计
- `GET /api/batches`：按清洗线、餐盘类型、班组、状态、问题类型、日期范围筛选。
- `GET /api/stats/anomaly-ranking`：异常批次排行。
- `GET /api/stats/pending-inspection`：待抽检清单。
- `GET /api/stats/wash-line-pass-rate`：清洗线合格率。
- `GET /api/stats/plate-type-anomaly`：餐盘类型异常分布。
- `GET /api/stats/summary`：状态与问题总览。

## 测试
```bash
python3 e2e_test.py   # 端到端覆盖全流程与边界（需服务已启动）
```
