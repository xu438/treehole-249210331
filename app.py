import ipaddress
import json
import logging
import os
import re
import sqlite3
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, Flask, g, jsonify, redirect, request, send_from_directory


PROJECT_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = PROJECT_DIR / "public"
DATABASE_PATH = PROJECT_DIR / "treehole.db"

# 默认学号；也可以通过环境变量 STUDENT_ID 覆盖，网址前缀会随之变成 /学号/。
DEFAULT_STUDENT_ID = "249210331"

MESSAGE_MAX_LENGTH = 200
NICKNAME_MAX_LENGTH = 20
CHINA_TZ = timezone(timedelta(hours=8))


def format_time(moment):
    """把 datetime 转成页面和数据库都容易阅读的北京时间。"""
    return moment.astimezone(CHINA_TZ).strftime("%Y-%m-%d %H:%M:%S")


def _valid_ip(value):
    """把请求头中的文本解析成 IP；不合法时返回 None。"""
    try:
        ip = ipaddress.ip_address(str(value).strip())
    except ValueError:
        return None
    # ::ffff:203.0.113.8 这类 IPv4 映射地址统一按 IPv4 处理。
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip


def _is_public_ip(ip):
    """判断 IP 是否可能是来自外网的真实访客。"""
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _format_province(country, region):
    """统一不同定位服务返回的字段，中文 IP 优先显示省份。"""
    country = str(country or "").strip()
    region = str(region or "").strip()
    if country in {"中国", "China"}:
        return region or country
    if country and region and country != region:
        return f"{country}·{region}"
    return region or country or "未知"


def _fetch_json(url, timeout):
    request_obj = urllib.request.Request(
        url,
        headers={
            "User-Agent": "TreeHoleClassProject/1.0 (+https://render.com)",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request_obj, timeout=timeout) as response:
        raw = response.read(256 * 1024)
    return json.loads(raw.decode("utf-8"))


@lru_cache(maxsize=2048)
def lookup_province(ip):
    """根据公网 IP 查询省级地区，失败时返回“未知”。

    使用两个无需密钥的公开服务：优先 ip-api.com（支持中文），失败后回退到
    ipwho.is。缓存同一个 IP 的结果，避免同一访客重复留言时反复调用第三方。
    """
    parsed = _valid_ip(ip)
    if parsed is None:
        return "未知"
    if not _is_public_ip(parsed):
        return "本地/内网"

    ip_text = str(parsed)
    try:
        data = _fetch_json(
            f"http://ip-api.com/json/{ip_text}?lang=zh-CN&fields=status,message,country,regionName",
            timeout=1.8,
        )
        if data.get("status") == "success":
            return _format_province(data.get("country"), data.get("regionName"))
    except Exception:
        logging.getLogger(__name__).warning("ip-api 查询失败：%s", ip_text, exc_info=True)

    try:
        data = _fetch_json(f"https://ipwho.is/{ip_text}?lang=zh-CN", timeout=2.2)
        if data.get("success"):
            return _format_province(data.get("country"), data.get("region"))
    except Exception:
        logging.getLogger(__name__).warning("ipwho.is 查询失败：%s", ip_text, exc_info=True)

    return "未知"


def create_app(test_config=None):
    # 静态资源只通过 /学号/static/ 暴露，不额外占用根路径。
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=str(DATABASE_PATH),
        STUDENT_ID=os.environ.get("STUDENT_ID", DEFAULT_STUDENT_ID),
        MAX_CONTENT_LENGTH=64 * 1024,
        TRUST_PROXY_HEADERS=True,
        GEOLOCATE=None,
    )
    if test_config:
        app.config.update(test_config)

    student_id = str(app.config["STUDENT_ID"]).strip()
    if not re.fullmatch(r"\d{4,20}", student_id):
        raise ValueError("STUDENT_ID 必须是 4-20 位数字，例如 249210331")
    app.config["STUDENT_ID"] = student_id
    app.json.ensure_ascii = False

    page = Blueprint(
        "treehole",
        __name__,
        static_folder=str(PUBLIC_DIR),
        static_url_path="/static",
    )

    def get_db():
        if "db" not in g:
            db = sqlite3.connect(app.config["DATABASE"], timeout=10)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA busy_timeout = 5000")
            g.db = db
        return g.db

    @app.teardown_appcontext
    def close_db(exception=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def initialize_database():
        Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(app.config["DATABASE"], timeout=10)) as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nickname TEXT NOT NULL,
                    content TEXT NOT NULL,
                    time TEXT NOT NULL,
                    likes INTEGER NOT NULL DEFAULT 0,
                    ip TEXT,
                    province TEXT
                )
                """
            )
            # 兼容课程提供的旧版 treehole.db：不删旧留言，自动补齐新增字段。
            columns = {
                row[1] for row in db.execute("PRAGMA table_info(messages)").fetchall()
            }
            additions = {
                "nickname": "TEXT NOT NULL DEFAULT '匿名同学'",
                "content": "TEXT NOT NULL DEFAULT ''",
                "time": "TEXT NOT NULL DEFAULT ''",
                "likes": "INTEGER NOT NULL DEFAULT 0",
                "ip": "TEXT",
                "province": "TEXT",
            }
            for name, definition in additions.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE messages ADD COLUMN {name} {definition}")
            db.commit()

    initialize_database()

    def get_client_ip():
        """兼容 ngrok / Cloudflare Tunnel 等反向代理传来的访客 IP。"""
        header_candidates = []
        forwarded_for = request.headers.get("X-Forwarded-For", "")
        if app.config["TRUST_PROXY_HEADERS"]:
            cf_ip = request.headers.get("CF-Connecting-IP", "").strip()
            if cf_ip:
                header_candidates.append(cf_ip)
            # 反向代理通常在末尾追加真实访客；从右往左取第一个公网 IP。
            header_candidates.extend(
                part.strip() for part in reversed(forwarded_for.split(",")) if part.strip()
            )
            real_ip = request.headers.get("X-Real-IP", "").strip()
            if real_ip:
                header_candidates.append(real_ip)

        valid_headers = []
        for candidate in header_candidates:
            parsed = _valid_ip(candidate)
            if parsed is None:
                continue
            valid_headers.append(parsed)
            if _is_public_ip(parsed):
                return str(parsed)

        remote = _valid_ip(request.remote_addr or "")
        if remote is not None and (_is_public_ip(remote) or not valid_headers):
            return str(remote)
        return str(valid_headers[0]) if valid_headers else ""

    def resolve_province(ip):
        parsed = _valid_ip(ip)
        if parsed is None:
            return "未知"
        if not _is_public_ip(parsed):
            return "本地/内网"
        geolocate = app.config.get("GEOLOCATE") or lookup_province
        try:
            return geolocate(str(parsed))
        except Exception:
            app.logger.exception("Province lookup failed for %s", parsed)
            return "未知"

    def serialize_message(row):
        # 完整 IP 只保存在数据库里，公开接口只返回省份，减少隐私暴露。
        return {
            "id": row["id"],
            "nickname": row["nickname"] or "匿名同学",
            "content": row["content"],
            "time": row["time"],
            "likes": row["likes"] or 0,
            "province": row["province"] or "未知",
        }

    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    @app.get("/")
    def root():
        return redirect(f"/{student_id}/", code=302)

    @page.get("/", strict_slashes=False)
    def index():
        return send_from_directory(PUBLIC_DIR, "index.html")

    @page.get("/api/health")
    def health():
        return jsonify(status="ok")

    @page.get("/api/messages")
    def get_messages():
        rows = get_db().execute(
            "SELECT id, nickname, content, time, likes, province "
            "FROM messages ORDER BY id DESC"
        ).fetchall()
        return jsonify([serialize_message(row) for row in rows])

    @page.post("/api/messages")
    def create_message():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="请求格式不正确，请提交 JSON"), 400

        nickname = payload.get("nickname")
        content = payload.get("content")

        if not isinstance(nickname, str) or not nickname.strip():
            return jsonify(error="请填写昵称"), 400
        if not isinstance(content, str) or not content.strip():
            return jsonify(error="请填写留言内容"), 400

        nickname = nickname.strip()
        content = content.strip()
        if len(nickname) > NICKNAME_MAX_LENGTH:
            return jsonify(error=f"昵称不能超过 {NICKNAME_MAX_LENGTH} 个字符"), 400
        if len(content) > MESSAGE_MAX_LENGTH:
            return jsonify(error=f"留言内容不能超过 {MESSAGE_MAX_LENGTH} 个字符"), 400

        ip = get_client_ip()
        province = resolve_province(ip)
        time_text = format_time(datetime.now(timezone.utc))
        try:
            with get_db() as db:
                cursor = db.execute(
                    "INSERT INTO messages (nickname, content, time, likes, ip, province) "
                    "VALUES (?, ?, ?, 0, ?, ?)",
                    (nickname, content, time_text, ip or None, province),
                )
                message_id = cursor.lastrowid
        except sqlite3.Error:
            app.logger.exception("Failed to create message")
            return jsonify(error="留言发送失败，请稍后重试"), 500

        return (
            jsonify(
                id=message_id,
                nickname=nickname,
                content=content,
                time=time_text,
                likes=0,
                province=province,
            ),
            201,
        )

    @page.post("/api/messages/<int:message_id>/like")
    def like_message(message_id):
        try:
            with get_db() as db:
                cursor = db.execute(
                    "UPDATE messages SET likes = likes + 1 WHERE id = ?",
                    (message_id,),
                )
                if cursor.rowcount == 0:
                    return jsonify(error="留言不存在"), 404
                row = db.execute(
                    "SELECT likes FROM messages WHERE id = ?", (message_id,)
                ).fetchone()
        except sqlite3.Error:
            app.logger.exception("Failed to like message %s", message_id)
            return jsonify(error="点赞失败，请稍后重试"), 500
        return jsonify(id=message_id, likes=row["likes"])

    @page.delete("/api/messages/<message_id>")
    def delete_message(message_id):
        try:
            message_id = int(message_id)
        except (TypeError, ValueError):
            return jsonify(error="留言不存在"), 404

        try:
            with get_db() as db:
                cursor = db.execute("DELETE FROM messages WHERE id = ?", (message_id,))
        except sqlite3.Error:
            app.logger.exception("Failed to delete message %s", message_id)
            return jsonify(error="删除留言失败，请稍后重试"), 500

        if cursor.rowcount == 0:
            return jsonify(error="留言不存在"), 404
        return jsonify(success=True)

    @app.errorhandler(413)
    def request_too_large(error):
        return jsonify(error="请求内容过大"), 413

    app.register_blueprint(page, url_prefix=f"/{student_id}")
    return app


app = create_app()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "3000"))
    app.run(host=host, port=port, debug=False)
