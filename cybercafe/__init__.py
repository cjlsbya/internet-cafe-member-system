# 使用 PyMySQL 作为 MySQL 驱动（未安装 mysqlclient 时）
# 仅在 MySQL 模式下生效；SQLite 模式下无副作用
import pymysql

pymysql.install_as_MySQLdb()
