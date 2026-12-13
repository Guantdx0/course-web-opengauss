# 高校教务选课管理系统（course-web）

基于 **openGauss 5.0.0** 的高校教务选课 Web 应用，后端使用 **FastAPI + psycopg2**，
前端使用 **Jinja2 服务端渲染**，通过 **Docker Compose** 一条命令完成部署。

> 数据库系统原理课程实验项目 · 小组成员：tbw，fmx，qfj
>
> **源码仓库（GitHub）**：<https://github.com/Guantdx0/course-web-opengauss>
>
> **发布包（Release）**：<https://github.com/Guantdx0/course-web-opengauss/releases/tag/v1.0.0>

## 1. 功能概览

| 角色 | 功能 |
| --- | --- |
| 学生 | 查询本学期可选课程、选课、退课、查看课表、成绩与加权绩点 |
| 教师 | 查看本人授课班级、录入/修改成绩、查看平均绩点与成绩分布 |
| 管理员 | 数据看板、开课管理、账号管理、审计日志检索 |

核心约束由数据库保证：

- `trg_takes_before_insert` 触发器在选课前校验**课程容量**、**上课时间冲突**与**成绩状态**；
- 复合主键与唯一约束防止重复选课、重复账号；
- `v_student_gpa`、`v_section_stat`、`v_dept_stat` 三个视图统一统计口径；
- `fn_grade_point` 函数把成绩等级换算为 4.0 制绩点。

### 界面预览

| 学生工作台 | 教师成绩管理 |
| --- | --- |
| ![学生工作台](docs/screenshots/student.png) | ![教师成绩管理](docs/screenshots/teacher_section.png) |

![教务数据看板](docs/screenshots/admin.png)

## 2. 目录结构

```text
course-web-opengauss/
├── app/                        # 应用代码
│   ├── main.py                 # 应用入口、登录/登出、健康检查
│   ├── db.py                   # 连接池、参数化查询、事务、初始化
│   ├── auth.py                 # PBKDF2 口令哈希
│   ├── context.py              # 模板、会话校验、审计日志
│   ├── student.py              # 学生端路由
│   ├── teacher.py              # 教师端路由
│   ├── admin.py                # 管理端路由
│   ├── sql/schema.sql          # 建表、索引、视图、函数、触发器（幂等）
│   ├── sql/seed.sql            # 演示数据
│   ├── templates/              # Jinja2 页面模板
│   └── static/style.css        # 页面样式
├── db/init/01_app_user.sh      # openGauss 首次初始化：UTF8 建库、建账号、建模式
├── docs/screenshots/           # 页面截图
├── tests/smoke_test.py         # 20 项端到端冒烟测试
├── tests/db_report.py          # 导出数据库对象清单（供报告引用）
├── Dockerfile                  # 应用镜像
├── docker-compose.yml          # 数据库 + 应用编排
├── requirements.txt
├── .env.example
└── .gitignore
```

## 3. 快速启动

前置条件：已安装 Docker（含 Compose 插件），建议为 Docker 分配 6 GB 以上内存。

```bash
git clone https://github.com/Guantdx0/course-web-opengauss.git
cd course-web-opengauss
cp .env.example .env          # Windows PowerShell: Copy-Item .env.example .env
docker compose up -d --build  # 首次会拉取 openGauss 镜像并初始化数据库
docker compose ps             # 两个服务都应为 Up (healthy)
curl http://127.0.0.1:8080/healthz
```

浏览器访问 <http://localhost:8080>。

首次启动时数据库需要初始化实例、创建 UTF8 业务库与账号，约 40–90 秒；
应用容器会在数据库健康检查通过后启动，并自动重试连接。

### 演示账号

| 角色 | 用户名 | 密码 |
| --- | --- | --- |
| 管理员 | `admin` | `Admin@2026` |
| 教师 | `T1001` ~ `T1006` | `Teacher@2026` |
| 学生 | `u202341001` ~ `u202341012` | `Student@2026` |

## 4. 配置项

全部配置通过环境变量注入，模板见 `.env.example`：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `GS_PASSWORD` | `Gauss@2026` | openGauss 超级用户口令（初始化时使用） |
| `DB_NAME` | `course_db` | 业务库名，由初始化脚本以 UTF8 创建 |
| `DB_PASSWORD` | `AppUser@2026` | 应用账号 `app_user` 的口令 |
| `WEB_PORT_HOST` | `8080` | 应用映射到主机的端口 |
| `DB_PORT_HOST` | `15432` | 数据库映射到主机的端口 |
| `SESSION_SECRET` | `please-change-this-session-secret` | 会话签名密钥，部署时务必修改 |
| `TERM_SEMESTER` / `TERM_YEAR` | `Fall` / `2026` | 当前教学学期 |

> openGauss 默认使用 sha256 认证，而 libpq/psycopg2 只支持 md5，因此 compose 中通过
> `GS_HOST_AUTH_METHOD=md5` 与 `password_encryption_type=0` 让 Python 客户端可以连接。
> 数据库容器还需要 `cap_add: SYS_NICE`，否则 MOT 引擎初始化时会因 mbind 失败而退出。

## 5. 数据库对象

- 业务库：`course_db`（UTF8），业务模式：`jxgl`，应用账号：`app_user`
- 表（11 张）：`department`、`student`、`instructor`、`course`、`classroom`、`time_slot`、
  `section`、`teaches`、`takes`、`app_user`、`audit_log`
- 视图（3 个）：`v_student_gpa`、`v_section_stat`、`v_dept_stat`
- 函数（2 个）：`fn_grade_point`、`fn_takes_before_insert`
- 触发器（1 个）：`trg_takes_before_insert`
- 索引（5 个）：`idx_takes_student`、`idx_takes_section`、`idx_teaches_teacher`、
  `idx_section_term`、`idx_audit_time`

## 6. 测试

```bash
# 20 项端到端冒烟测试（会向数据库写入一个容量为 1 的教学班与若干成绩）
python tests/smoke_test.py

# 导出数据库对象与样例统计
docker cp tests/db_report.py course-web:/tmp/db_report.py
docker exec -e DB_HOST=db course-web python /tmp/db_report.py
```

测试覆盖登录认证、开课与建号、选退课、触发器边界（容量/时间冲突）、教师批量录分、
权限隔离与审计日志，执行结果 20/20 通过。

## 7. 常用运维命令

```bash
docker compose logs -f web          # 应用日志
docker compose logs --tail=100 db   # 数据库日志
docker compose restart              # 重启服务（数据保留）
docker compose down                 # 停止并删除容器（数据卷保留）
docker compose down -v              # 停止并删除数据卷（数据清空，谨慎使用）
```

数据保存在命名卷 `course-web-ogdata` 中，`docker compose down` 不会删除数据。

## 8. 常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| db 容器反复重启 | 缺少 SYS_NICE 能力，MOT 内存绑定失败 | 确认 compose 中 `cap_add: SYS_NICE` 已生效 |
| 应用提示数据库暂不可用 | 数据库仍在初始化 | 等待 1–2 分钟，应用会自动重试 |
| 端口被占用 | 本机已有服务占用 8080/15432 | 修改 `.env` 中的端口后重新 `up` |
| 中文乱码 | 数据库被初始化为 SQL_ASCII | 删除数据卷后由初始化脚本重建 UTF8 库 |
| 修改代码不生效 | 代码打包在镜像内 | `docker compose up -d --build` 重新构建 |
