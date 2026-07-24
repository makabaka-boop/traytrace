"""Application configuration and shared constants."""
from datetime import timedelta

# --- Server ---
APP_TITLE = "校园食堂餐具卫生追溯服务"
APP_DESCRIPTION = (
    "记录餐盘从清洗、消毒、抽检到放行的完整批次过程。\n\n"
    "提供管理员、后厨人员、抽检员三类账号，使用 JWT 鉴权，数据保存到 SQLite。\n\n"
    "支持批次建档、异常自动识别、多维查询与统计分析。"
)
APP_VERSION = "1.0.0"
HOST = "0.0.0.0"
PORT = 8149

# --- Database ---
DATABASE_URL = "sqlite:///./traytrace.db"

# --- JWT ---
# NOTE: in production this must come from a secure secret store / env var.
SECRET_KEY = "traytrace-canteen-plate-hygiene-secret-key-8149"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE = timedelta(hours=12)

# --- Roles ---
ROLE_ADMIN = "admin"          # 管理员
ROLE_KITCHEN = "kitchen"      # 后厨人员
ROLE_INSPECTOR = "inspector"  # 抽检员
ALL_ROLES = (ROLE_ADMIN, ROLE_KITCHEN, ROLE_INSPECTOR)

ROLE_LABELS = {
    ROLE_ADMIN: "管理员",
    ROLE_KITCHEN: "后厨人员",
    ROLE_INSPECTOR: "抽检员",
}

# --- Batch status ---
STATUS_PENDING_CLEANING = "pending_cleaning"      # 待清洗
STATUS_CLEANING = "cleaning"                       # 清洗中
STATUS_PENDING_INSPECTION = "pending_inspection"   # 待抽检
STATUS_EXCEPTION_HOLD = "exception_hold"           # 异常留置
STATUS_RELEASABLE = "releasable"                   # 可放行
STATUS_SUSPENDED = "suspended"                      # 暂停使用

STATUS_LABELS = {
    STATUS_PENDING_CLEANING: "待清洗",
    STATUS_CLEANING: "清洗中",
    STATUS_PENDING_INSPECTION: "待抽检",
    STATUS_EXCEPTION_HOLD: "异常留置",
    STATUS_RELEASABLE: "可放行",
    STATUS_SUSPENDED: "暂停使用",
}
ALL_STATUSES = tuple(STATUS_LABELS.keys())

# --- Problem / anomaly types ---
PROBLEM_INSUFFICIENT_DISINFECTION = "insufficient_disinfection"  # 消毒时长不足
PROBLEM_HIGH_BREAKAGE = "high_breakage"                          # 破损比例偏高
PROBLEM_MISSING_INSPECTION = "missing_inspection"                # 抽检结论缺失
PROBLEM_CONCENTRATED_ANOMALY = "concentrated_anomaly"            # 同类型餐盘异常集中
PROBLEM_CREW_TIMEOUT = "crew_timeout"                           # 班组处理超时

PROBLEM_LABELS = {
    PROBLEM_INSUFFICIENT_DISINFECTION: "消毒时长不足",
    PROBLEM_HIGH_BREAKAGE: "破损比例偏高",
    PROBLEM_MISSING_INSPECTION: "抽检结论缺失",
    PROBLEM_CONCENTRATED_ANOMALY: "同类型餐盘异常集中",
    PROBLEM_CREW_TIMEOUT: "班组处理超时",
}
ALL_PROBLEM_TYPES = tuple(PROBLEM_LABELS.keys())

# Problems that are considered severe -> block release / force exception hold.
SEVERE_PROBLEMS = (
    PROBLEM_INSUFFICIENT_DISINFECTION,
    PROBLEM_HIGH_BREAKAGE,
)

# --- Cleanliness result ---
CLEANLINESS_PASS = "pass"           # 合格
CLEANLINESS_FAIL = "fail"           # 不合格
CLEANLINESS_LABELS = {
    CLEANLINESS_PASS: "合格",
    CLEANLINESS_FAIL: "不合格",
}

# --- Detection defaults / thresholds fallback ---
# Number of anomalies of the same plate type within the window that counts as
# "concentrated".
CONCENTRATED_ANOMALY_COUNT = 3
CONCENTRATED_ANOMALY_WINDOW_HOURS = 24

# Hours a crew is allowed before handling of an exception_hold batch is
# considered overtime.
DEFAULT_CREW_TIMEOUT_HOURS = 12

# --- Disposition actions 处置动作 ---
DISPOSITION_REWASH = "rewash"                # 复洗
DISPOSITION_REDISINFECT = "redisinfect"      # 重新消毒
DISPOSITION_SCRAP = "scrap"                  # 报废
DISPOSITION_CREW_CONFIRM = "crew_confirm"    # 责任班组确认

DISPOSITION_LABELS = {
    DISPOSITION_REWASH: "复洗",
    DISPOSITION_REDISINFECT: "重新消毒",
    DISPOSITION_SCRAP: "报废",
    DISPOSITION_CREW_CONFIRM: "责任班组确认",
}
ALL_DISPOSITION_ACTIONS = tuple(DISPOSITION_LABELS.keys())

# --- Recheck (复检) result ---
RECHECK_PASS = "pass"   # 复检通过
RECHECK_FAIL = "fail"   # 复检不通过
RECHECK_LABELS = {
    RECHECK_PASS: "复检通过",
    RECHECK_FAIL: "复检不通过",
}
ALL_RECHECK_RESULTS = tuple(RECHECK_LABELS.keys())

# --- Alert 提醒 ---
ALERT_OPEN = "open"           # 待处理
ALERT_RESOLVED = "resolved"   # 已处理
ALERT_LABELS = {
    ALERT_OPEN: "待处理",
    ALERT_RESOLVED: "已处理",
}
ALL_ALERT_STATUSES = tuple(ALERT_LABELS.keys())

# Problem types that trigger a pending alert automatically.
ALERTABLE_PROBLEMS = (
    PROBLEM_INSUFFICIENT_DISINFECTION,
    PROBLEM_HIGH_BREAKAGE,
    PROBLEM_MISSING_INSPECTION,
    PROBLEM_CREW_TIMEOUT,
)
