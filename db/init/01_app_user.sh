#!/bin/bash
# ---------------------------------------------------------------------
# openGauss 首次初始化脚本（由官方镜像 entrypoint 在数据目录为空时执行）
#
# 1. 以 UTF8 编码创建业务库（镜像默认按 locale C 建成 SQL_ASCII，
#    无法正确保存中文，故用 template0 新建 UTF8 库）；
# 2. 创建最小权限的应用账号 app_user，并授予业务库的建表权限。
#
# 说明：openGauss 默认 password_encryption_type=2（sha256），
#       而 libpq/psycopg2 只支持 md5，因此 compose 中通过
#       OTHER_PG_CONF 将加密方式设为 md5，这里创建的密码即按 md5 存储。
# ---------------------------------------------------------------------
set -eu

DB_NAME="${DB_NAME:-course_db}"
APP_PASSWORD="${APP_DB_PASSWORD:-AppUser@2026}"

echo "[init] 目标业务库：${DB_NAME}（UTF8）"

if [ -z "$(gsql -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'")" ]; then
    echo "[init] 创建 UTF8 业务库 ${DB_NAME} ..."
    gsql -d postgres -v ON_ERROR_STOP=1 -c \
        "CREATE DATABASE \"${DB_NAME}\" WITH ENCODING 'UTF8' TEMPLATE template0;"
else
    echo "[init] 业务库 ${DB_NAME} 已存在，跳过创建"
fi

echo "[init] 创建应用账号 app_user 与业务模式 jxgl ..."
gsql -d "$DB_NAME" -v ON_ERROR_STOP=1 \
     -v app_user="app_user" \
     -v app_pw="$APP_PASSWORD" \
     -v dbname="$DB_NAME" <<'EOSQL'
CREATE USER :"app_user" IDENTIFIED BY :'app_pw';
GRANT ALL PRIVILEGES ON DATABASE :"dbname" TO :"app_user";
GRANT CREATE ON DATABASE :"dbname" TO :"app_user";

-- openGauss 限制了 public 模式下创建函数/存储过程的权限（需 sysadmin），
-- 因此为应用单独创建业务模式 jxgl 并交给 app_user 管理。
CREATE SCHEMA jxgl AUTHORIZATION :"app_user";
GRANT ALL ON SCHEMA jxgl TO :"app_user";
ALTER USER :"app_user" SET search_path TO jxgl, public;
EOSQL

echo "[init] 初始化完成：${DB_NAME} / app_user"
