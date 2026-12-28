import sqlite3
import sys
import unittest
import uuid
from pathlib import Path
from shutil import rmtree
from unittest.mock import patch


PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))

from app import create_app  # noqa: E402
import run  # noqa: E402


class TreeHoleApiTestCase(unittest.TestCase):
    """接口与旧数据库迁移测试；定位服务用本地函数替代，不依赖外网。"""

    def setUp(self):
        # 不使用 tempfile.TemporaryDirectory：部分 Windows 环境下它创建的受限 ACL
        # 目录会让 SQLite 的 C 扩展无法打开其中的数据库文件。
        self.temp_dir = PROJECT_DIR / "tests" / f"_tmp_{uuid.uuid4().hex}"
        self.temp_dir.mkdir()
        self.db_path = self.temp_dir / "test-treehole.db"
        locations = {"8.8.8.8": "广东省", "1.1.1.1": "浙江省"}
        self.app = create_app(
            {
                "DATABASE": str(self.db_path),
                "STUDENT_ID": "2023888",
                "GEOLOCATE": lambda ip: locations.get(ip, "江苏省"),
                "TESTING": True,
            }
        )
        self.client = self.app.test_client()
        self.prefix = "/2023888"

    def tearDown(self):
        rmtree(self.temp_dir, ignore_errors=True)

    def create_message(self, nickname="小满", content="今天也有好好生活。", headers=None):
        return self.client.post(
            f"{self.prefix}/api/messages",
            json={"nickname": nickname, "content": content},
            headers=headers or {"X-Forwarded-For": "8.8.8.8"},
        )

    def test_health_and_index_are_mounted_under_student_id(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.location.endswith("/2023888/"))

        page = self.client.get("/2023888/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("把没说出口的话", page.get_data(as_text=True))
        page.close()

        # 不带末尾斜杠也可直接访问，不会停在 308 重定向。
        page_without_slash = self.client.get("/2023888")
        self.assertEqual(page_without_slash.status_code, 200)
        page_without_slash.close()

        self.assertEqual(self.client.get("/2023888/api/health").json, {"status": "ok"})
        css = self.client.get("/2023888/static/style.css")
        self.assertEqual(css.status_code, 200)
        css.close()
        script = self.client.get("/2023888/static/script.js")
        self.assertEqual(script.status_code, 200)
        script.close()
        # 根路径下不再额外暴露静态文件。
        self.assertEqual(self.client.get("/style.css").status_code, 404)

    def test_invalid_student_id_is_rejected(self):
        with self.assertRaises(ValueError):
            create_app({"DATABASE": str(self.db_path), "STUDENT_ID": "not-a-number"})

    def test_empty_messages(self):
        response = self.client.get(f"{self.prefix}/api/messages")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, [])

    def test_message_validation(self):
        invalid_payloads = [
            {"nickname": " ", "content": "你好"},
            {"nickname": "小满", "content": "   "},
            {"nickname": 123, "content": "你好"},
            {"nickname": "小满", "content": ["你好"]},
            {"nickname": "名" * 21, "content": "你好"},
            {"nickname": "小满", "content": "字" * 201},
        ]
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(f"{self.prefix}/api/messages", json=payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn("error", response.get_json())

        not_json = self.client.post(
            f"{self.prefix}/api/messages",
            data="not-json",
            content_type="text/plain",
        )
        self.assertEqual(not_json.status_code, 400)
        self.assertEqual(self.client.get(f"{self.prefix}/api/messages").json, [])

    def test_oversized_request_gets_json_413(self):
        response = self.client.post(
            f"{self.prefix}/api/messages",
            json={"nickname": "小满", "content": "字" * 70000},
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.get_json(), {"error": "请求内容过大"})

    def test_create_like_persistence_and_delete(self):
        created = self.create_message()
        self.assertEqual(created.status_code, 201)
        message = created.get_json()
        self.assertEqual(message["nickname"], "小满")
        self.assertEqual(message["likes"], 0)
        self.assertEqual(message["province"], "广东省")
        self.assertNotIn("ip", message)
        message_id = message["id"]

        for expected_likes in (1, 2, 3):
            liked = self.client.post(f"{self.prefix}/api/messages/{message_id}/like")
            self.assertEqual(liked.status_code, 200)
            self.assertEqual(liked.json, {"id": message_id, "likes": expected_likes})

        listed = self.client.get(f"{self.prefix}/api/messages").json
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["likes"], 3)
        self.assertNotIn("ip", listed[0])

        self.assertEqual(
            self.client.post(f"{self.prefix}/api/messages/99999/like").status_code, 404
        )

        deleted = self.client.delete(f"{self.prefix}/api/messages/{message_id}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json, {"success": True})
        self.assertEqual(self.client.get(f"{self.prefix}/api/messages").json, [])
        self.assertEqual(
            self.client.delete(f"{self.prefix}/api/messages/{message_id}").status_code, 404
        )

    def test_messages_are_newest_first_and_keep_separate_likes(self):
        first_id = self.create_message(content="第一条").json["id"]
        second_id = self.create_message(
            nickname="阿青",
            content="第二条",
            headers={"X-Forwarded-For": "1.1.1.1"},
        ).json["id"]
        self.client.post(f"{self.prefix}/api/messages/{first_id}/like")

        listed = self.client.get(f"{self.prefix}/api/messages").json
        self.assertEqual([row["id"] for row in listed], [second_id, first_id])
        self.assertEqual([row["likes"] for row in listed], [0, 1])
        self.assertEqual([row["province"] for row in listed], ["浙江省", "广东省"])

    def test_proxy_ip_selection_and_private_ip(self):
        created = self.create_message(
            headers={"X-Forwarded-For": "10.0.0.9, 8.8.8.8"}
        )
        self.assertEqual(created.json["province"], "广东省")

        local = self.create_message(headers={"X-Forwarded-For": "127.0.0.1"})
        self.assertEqual(local.json["province"], "本地/内网")

        forwarded = self.client.post(
            f"{self.prefix}/api/messages",
            json={"nickname": "同学", "content": "通过 Cloudflare 访问"},
            headers={
                "CF-Connecting-IP": "1.1.1.1",
                "X-Forwarded-For": "8.8.8.8",
            },
        )
        self.assertEqual(forwarded.status_code, 201)
        self.assertEqual(forwarded.json["province"], "浙江省")

    def test_old_database_is_migrated_without_losing_messages(self):
        legacy_path = self.temp_dir / "legacy.db"
        with sqlite3.connect(legacy_path) as db:
            db.execute(
                "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "content TEXT, time TEXT)"
            )
            db.execute(
                "INSERT INTO messages (content, time) VALUES (?, ?)",
                ("旧版本留下的留言", "2026-01-01 08:00:00"),
            )
            db.commit()

        legacy_app = create_app({"DATABASE": str(legacy_path), "STUDENT_ID": "2023888"})
        with sqlite3.connect(legacy_path) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(messages)")}
        self.assertTrue({"nickname", "content", "time", "likes", "ip", "province"} <= columns)

        message = legacy_app.test_client().get("/2023888/api/messages").json[0]
        self.assertEqual(message["content"], "旧版本留下的留言")
        self.assertEqual(message["nickname"], "匿名同学")
        self.assertEqual(message["likes"], 0)
        self.assertEqual(message["province"], "未知")


class ProductionServerTestCase(unittest.TestCase):
    def test_waitress_keeps_forwarded_for_for_ngrok(self):
        """ngrok 的回连来自本机，必须保留它附带的访客公网 IP。"""
        with patch("run.serve") as serve:
            run.main()
        serve.assert_called_once()
        self.assertIs(
            serve.call_args.kwargs["clear_untrusted_proxy_headers"], False
        )


if __name__ == "__main__":
    unittest.main()
