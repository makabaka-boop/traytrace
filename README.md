# traytrace

校园食堂餐具卫生追溯服务：记录餐盘从**清洗、消毒、抽检到放行**的完整批次过程，并支持**异常留置批次的处置留痕、待处理提醒、复检与重新放行**。基于 FastAPI + SQLAlchemy(SQLite) + JWT 实现，提供在线接口文档、结构化参数校验、异常自动识别、多维查询与统计分析。

## 技术栈
- FastAPI 0.115 + Pydantic v2（自动参数校验与接口文档）
- SQLAlchemy 2.0 + SQLite（`traytrace.db`）
- python-jose (JWT) + passlib/bcrypt（三类角色鉴权）
- 服务端口：**8149**

## 一键启动
```bash
pip3 install -r requirements.txt && python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8149
```
首次启动自动建表并播种默认账号与基础规则。

## 在线接口文档
- Swagger UI: http://localhost:8149/docs
- ReDoc:      http://localhost:8149/redoc

## 默认账号（首次启动自动播种）
| 角色 | 用户名 | 密码 | 说明 |
|------|--------|------|------|
| 管理员 admin | `admin` | `admin123` | 维护基础配置、查看/筛选全部提醒 |
| 后厨人员 kitchen | `kitchen` | `kitchen123` | 归属"甲班组"，记录清洗/消毒、处置本班组批次 |
| 抽检员 inspector | `inspector` | `inspector123` | 记录抽检、发起复检、重新放行 |

登录：`POST /api/auth/login`（表单 `username`/`password`），返回 JWT，后续请求携带 `Authorization: Bearer <token>`。

## 角色与职责
- **管理员**：维护餐盘类型、清洗线、批次编号规则、最低消毒时长、洁净度抽检标准、破损比例阈值、责任班组；暂停/恢复批次；全量重算；查看并按班组/问题类型/状态/日期筛选全部提醒；可处置任意批次。
- **后厨人员**：建档并记录清洗开始时间、消毒完成时间、批次数量、破损数量、异常说明、提交时间；对**本班组**异常留置批次记录处置动作；仅查看和处理**本班组**提醒与统计。
- **抽检员**：记录抽检数量、洁净度结果、破损复核、是否放行、处理意见、复核时间；对已处置批次发起复检；复检通过后重新放行。

## 批次状态机
`待清洗 pending_cleaning → 清洗中 cleaning → 待抽检 pending_inspection → 可放行 releasable`；
异常时进入 `异常留置 exception_hold`；管理员暂停或报废处置后 `暂停使用 suspended`（保存 `previous_status`，管理员恢复时还原）。

## 自动异常识别
1. 消毒时长不足（严重，阻止放行）
2. 破损比例偏高（严重，阻止放行）
3. 抽检结论缺失 / 洁净度不合格（严重）
4. 同类型餐盘异常集中（窗口内累计达阈值）
5. 班组处理超时（提交后超班组允许时长未复核；调用 `POST /api/admin/batches/recompute` 刷新）

## 处置留痕、提醒与复检
- **处置留痕**：`POST /api/dispositions/batches/{id}`，动作含复洗 `rewash`、重新消毒 `redisinfect`、报废 `scrap`、责任班组确认 `crew_confirm`，记录处置说明、处置人、处置时间；仅异常留置批次可处置；报废后转 `暂停使用`。处置记录纳入批次详情与统计。
- **待处理提醒**：出现消毒时长不足、破损比例超标、抽检不合格（抽检结论缺失）或班组处理超时时自动生成 `open` 提醒；处置解除或放行后自动 `resolved`。`GET /api/alerts` 后厨仅见本班组，管理员可按 `crew_id`/`problem_type`/`status`/日期筛选。
- **复检与重新放行**：`POST /api/inspector/batches/{id}/recheck` 仅对已处置批次可发起并记录复检结果；`POST /api/inspector/batches/{id}/re-release` 仅在最近一次复检通过后允许重新放行。待复检清单见 `GET /api/inspector/rechecks/pending`。

## 关键校验
- 同一清洗线 + 同一批次编号**不可重复建档**（唯一约束 + 409）。
- 批次编号需匹配管理员配置的正则规则。
- 放行门禁：洁净度合格且无严重异常方可放行，否则 409；已放行批次不可再改判。
- 抽检数量需满足最低抽检比例；批次修改校验清洗/消毒时间顺序。
- 未处置不可复检；复检未通过不可重新放行；报废批次不可复检/放行。

## 查询与统计
- `GET /api/batches`：按清洗线、餐盘类型、班组、状态、问题类型、日期范围筛选（后厨仅本班组）。
- `GET /api/stats/anomaly-ranking`：异常批次排行。
- `GET /api/stats/pending-inspection`：待抽检清单。
- `GET /api/stats/wash-line-pass-rate`：清洗线合格率。
- `GET /api/stats/plate-type-anomaly`：餐盘类型异常分布。
- `GET /api/stats/summary`：状态、问题、**处置动作、复检结果、提醒状态**总览（后厨仅本班组）。

## 验收脚本
覆盖建档 → 异常识别 → 提醒 → 处置留痕 → 复检 → 重新放行 → 统计查询全链路：
```bash
python3 acceptance.py   # 需服务已在 8149 启动
```
补充端到端回归（含历史缺陷回归用例）：
```bash
python3 e2e_test.py
```
