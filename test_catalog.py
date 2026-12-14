import io
import os
import tempfile
import unittest

storage = tempfile.TemporaryDirectory()
os.environ["CATALOG_DATA"] = storage.name
from app import app, root


class CatalogTest(unittest.TestCase):
    def test_public(self):
        c = app.test_client()
        self.assertEqual(len(c.get("/api").json["bodies"]), 26)
        with c.get("/issue/1/cover") as cover:
            self.assertEqual(cover.status_code, 200)
        for i in range(1, 13):
            self.assertTrue(c.get(f"/issue/1/{i}").data.startswith(b"\xff\xd8"))
        self.assertEqual(c.get("/issue/1/13").status_code, 404)

    def test_access(self):
        c = app.test_client()
        admin = dict(email="admin@example.org", password="test-password")
        publisher = dict(email="club@example.org", password="test-password", body="1")
        result = app.test_cli_runner().invoke(
            args=["create-admin", admin["email"]],
            input="test-password\ntest-password\n",
        )
        self.assertEqual(result.exit_code, 0, result.output)

        def post(route, status=200, **data):
            r = c.post("/" + route, data=data, headers={"X-Catalog": "1"})
            self.assertEqual(r.status_code, status, r.data)

        post("manage/create", 403, **publisher)
        post("login", **admin)
        post("manage/create", **publisher)
        post("manage/upload", 403)
        post("manage/logout")
        post("login", **publisher)
        post("manage/create", 403, **publisher)
        post("manage/toggle", 403, id=1)
        pdf = (root / "halcyon.pdf").read_bytes()
        post(
            "manage/upload",
            title="Test",
            body="0",
            pdf=(io.BytesIO(pdf), "test.pdf"),
            cover=(io.BytesIO((root / "static/cover.jpg").read_bytes()), "test.jpg"),
        )
        issue = c.get("/api").json["issues"][0]
        self.assertEqual(issue["body"], 1)
        public = app.test_client()
        self.assertEqual(public.get("/issue/2/download").status_code, 403)
        self.assertEqual(public.get("/issue/2/2").status_code, 200)
        post("manage/toggle", id=2)
        self.assertEqual(public.get("/issue/2/download").data, pdf)
        post(
            "manage/password",
            current=publisher["password"],
            password="another-password",
        )
        post("manage/logout")
        post("login", 403, **publisher)
        post("login", email=publisher["email"], password="another-password")
        publisher_client = c
        c = app.test_client()
        post("login", **admin)
        post("manage/remove", email=publisher["email"])
        self.assertIsNone(publisher_client.get("/api").json["user"])
