import os

class Config:
    # ===== DATABASE =====
    MYSQL_HOST     = os.environ.get('MYSQLHOST',     'localhost')
    MYSQL_USER     = os.environ.get('MYSQLUSER',     'root')
    MYSQL_PASSWORD = os.environ.get('MYSQLPASSWORD', '')
    MYSQL_DB       = os.environ.get('MYSQLDATABASE', 'mediqueue')
    MYSQL_PORT     = int(os.environ.get('MYSQLPORT', 3306))

    # ===== APP =====
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-key-change-in-production')

    # ===== EMAIL =====
    MAIL_SERVER         = 'smtp.gmail.com'
    MAIL_PORT           = 587
    MAIL_USE_TLS        = True
    MAIL_USE_SSL        = False
    MAIL_USERNAME       = os.environ.get('MAIL_USERNAME', '')
    MAIL_PASSWORD       = os.environ.get('MAIL_PASSWORD', '')
    MAIL_DEFAULT_SENDER = ('MediQueue – Nairobi Hospital',
                           os.environ.get('MAIL_USERNAME', ''))

    # ===== GOOGLE OAUTH =====
    GOOGLE_CLIENT_ID     = os.environ.get('GOOGLE_CLIENT_ID', '')
    GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
    GOOGLE_DISCOVERY_URL = 'https://accounts.google.com/.well-known/openid-configuration'
