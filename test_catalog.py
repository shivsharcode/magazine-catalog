import io
import os
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

storage = tempfile.TemporaryDirectory()
os.environ["CATALOG_DATA"] = storage.name
from app import app, root


class CatalogTest(unittest.TestCase):
    def test_publication_ownership(self):
        from pathlib import Path
        from app import (
            account,
            initialize_catalog,
            pdfium,
            NEWSLETTER,
            NEWSLETTER_EMAIL,
            RESEARCH,
        )

        def post(client, path, status=200, **fields):
            with client.post(
                "/" + path, data=fields, headers={"X-Catalog": "1"}
            ) as response:
                response.request.input_stream.close()
                self.assertEqual(response.status_code, status, response.data)

        def login(email):
            client = app.test_client()
            post(client, "login", email=email, password=password)
            return client

        def publish(client, body):
            post(
                client,
                "manage/upload",
                title="Issue",
                body=body,
                pdf=(io.BytesIO(pdf.getvalue()), "issue.pdf"),
            )
            issue = public.get("/api").json["issues"][0]
            self.assertNotIn("owner", issue)
            return issue

        pdf = io.BytesIO()
        with pdfium.PdfDocument.new() as doc:
            doc.new_page(200, 300).close()
            doc.save(pdf)
        password = "test-password"
        with tempfile.TemporaryDirectory() as folder, patch("app.store", Path(folder)):
            with app.app_context():
                initialize_catalog()
            with app.test_request_context(
                method="POST", data=dict(email="admin@example.org", password=password)
            ):
                account(None)
            admin = login("admin@example.org")
            public = app.test_client()
            for body, email, status in [
                (RESEARCH, "paper@example.org", 403),
                (NEWSLETTER, "other@example.org", 400),
                (0, NEWSLETTER_EMAIL, 400),
                (NEWSLETTER, NEWSLETTER_EMAIL, 200),
                (0, "first@example.org", 200),
                (0, "second@example.org", 200),
            ]:
                post(
                    admin,
                    "manage/create",
                    status,
                    body=body,
                    email=email,
                    password=password,
                )
            first = login("first@example.org")
            second = login("second@example.org")
            newsletter = login(NEWSLETTER_EMAIL)
            for body in [RESEARCH, NEWSLETTER, 22]:
                issue = publish(admin, body)
                self.assertEqual(issue["body"], body)
                self.assertFalse(first.get("/api").json["issues"][0]["can_edit"])
                post(first, "manage/rename", 403, id=issue["id"], title="Changed")
                post(first, "manage/delete-publication", 403, id=issue["id"])
            admin_issue = publish(admin, 0)
            post(first, "manage/rename", id=admin_issue["id"], title="Admin issue")
            post(first, "manage/toggle", 403, id=admin_issue["id"])
            post(first, "manage/rename", id=1, title="Legacy")
            post(first, "manage/toggle", id=1)
            post(first, "manage/delete-publication", id=1)

            issue = publish(first, RESEARCH)
            self.assertEqual(issue["body"], 0)
            issue_id = issue["id"]
            self.assertTrue(first.get("/api").json["issues"][0]["can_edit"])
            self.assertTrue(second.get("/api").json["issues"][0]["can_edit"])
            post(second, "manage/toggle", 403, id=issue_id)
            for other in (public, newsletter):
                post(other, "manage/rename", 403, id=issue_id, title="Changed")
                post(other, "manage/delete-publication", 403, id=issue_id)
                post(other, "manage/toggle", 403, id=issue_id)
            post(first, "manage/rename", 400, id=issue_id, title="   ")
            post(second, "manage/rename", id=issue_id, title="New title")
            self.assertEqual(public.get("/api").json["issues"][0]["title"], "New title")
            post(second, "manage/delete-publication", id=issue_id)
            self.assertEqual(
                public.get("/api").json["issues"][0]["title"], "Admin issue"
            )
            post(first, "manage/delete-publication", id=admin_issue["id"])

            old_id = publish(first, 0)["id"]
            post(admin, "manage/remove", email="first@example.org")
            post(
                admin,
                "manage/create",
                body=0,
                email="first@example.org",
                password=password,
            )
            replacement = login("first@example.org")
            post(first, "manage/delete-publication", 403, id=old_id)
            post(replacement, "manage/toggle", 403, id=old_id)
            post(replacement, "manage/delete-publication", id=old_id)

    def test_admin_deletion(self):
        from pathlib import Path
        from app import account, db, initialize_catalog

        with tempfile.TemporaryDirectory() as folder, patch("app.store", Path(folder)):
            with app.app_context():
                initialize_catalog()
            h = {"X-Catalog": "1"}

            def login(email, body):
                credentials = dict(email=email, password="testing-1234")
                with app.test_request_context(method="POST", data=credentials):
                    account(body)
                c = app.test_client()
                self.assertEqual(
                    c.post("/login", data=credentials, headers=h).status_code, 200
                )
                return c

            admin = login("admin@example.org", None)
            publisher = login("club@example.org", 2)
            public = app.test_client()

            def delete(client, i):
                return client.post(
                    "/manage/delete-publication", data={"id": i}, headers=h
                ).status_code

            def publish():
                with publisher.post(
                    "/manage/upload",
                    data={
                        "title": "Test issue",
                        "pdf": (
                            io.BytesIO((root / "halcyon.pdf").read_bytes()),
                            "file.pdf",
                        ),
                        "cover": (
                            io.BytesIO((root / "halcyon-cover.jpg").read_bytes()),
                            "cover.jpg",
                        ),
                        "download": "on",
                    },
                    headers=h,
                ) as r:
                    r.request.input_stream.close()
                    self.assertEqual(r.status_code, 200)
                return public.get("/api").json["issues"][0]["id"]

            i = publish()
            with patch(
                "app.legacy_cover", side_effect=AssertionError("re-encoded cover")
            ):
                for suffix in ("", "?size=thumb", "?size=small"):
                    self.assertEqual(
                        public.get(f"/issue/{i}/cover{suffix}").mimetype, "image/webp"
                    )
            self.assertEqual(delete(public, i), 403)
            self.assertEqual(delete(publisher, 1), 403)
            self.assertEqual(delete(admin, "abc"), 400)
            self.assertEqual(
                admin.post("/manage/feature", data={"issue": i}, headers=h).status_code,
                200,
            )
            self.assertEqual(public.get(f"/issue/{i}/1").status_code, 200)
            self.assertEqual(delete(admin, i), 200)
            self.assertEqual(delete(admin, i), 409)
            self.assertEqual(public.get("/api").json["featured_id"], 1)
            self.assertFalse(admin.get("/api").json["pinned"])
            with app.app_context():
                self.assertIsNone(
                    db()
                    .execute("SELECT issue FROM thumbnails WHERE issue=?", (i,))
                    .fetchone()
                )
                self.assertIsNone(
                    db()
                    .execute("SELECT issue FROM small_covers WHERE issue=?", (i,))
                    .fetchone()
                )
            self.assertEqual(delete(admin, 1), 200)
            with app.app_context():
                initialize_catalog()
            catalog = public.get("/api").json
            self.assertIsNone(catalog["featured_id"])
            self.assertEqual(catalog["issues"], [])
            self.assertGreater(publish(), i)
            for removed in (1, i):
                for route in (
                    "1",
                    "cover",
                    "cover?size=thumb",
                    "cover?size=small",
                    "download",
                ):
                    self.assertEqual(
                        public.get(f"/issue/{removed}/{route}").status_code, 404
                    )

    def test_legacy_cover(self):
        from pathlib import Path
        from app import db, initialize_catalog, legacy_cover

        with tempfile.TemporaryDirectory() as folder, patch("app.store", Path(folder)):
            original = (root / "halcyon-cover.jpg").read_bytes()
            with app.app_context(), db():
                initialize_catalog()
                db().execute("INSERT INTO issues(id,cover) VALUES(55,?)", (original,))
            client = app.test_client()
            self.addCleanup(legacy_cover.cache_clear)
            for size in ("small", "thumb", "full"):
                url = f"/issue/55/cover?size={size}"
                response = client.get(url)
                self.assertEqual(response.mimetype, "image/webp")
                with Image.open(io.BytesIO(response.data)) as cover:
                    self.assertEqual(cover.format, "WEBP")
                with patch("app.webp", side_effect=AssertionError("cache miss")):
                    self.assertEqual(client.get(url).data, response.data)
            with app.app_context():
                self.assertEqual(
                    db().execute("SELECT cover FROM issues WHERE id=55").fetchone()[0],
                    original,
                )
            self.assertEqual(
                client.get("/issue/55/cover?size=unknown").status_code, 404
            )

    def test_public(self):
        c = app.test_client()
        self.assertEqual(len(c.get("/api").json["bodies"]), 28)
        with c.get("/issue/1/cover") as cover:
            self.assertEqual(cover.status_code, 200)
        for i in range(1, 13):
            self.assertTrue(c.get(f"/issue/1/{i}").data.startswith(b"\xff\xd8"))
        self.assertEqual(c.get("/issue/1/13").status_code, 404)

    def test_feature_selection(self):
        from app import account

        headers = {"X-Catalog": "1"}

        def login(email, body):
            credentials = dict(email=email, password="test-password")
            with app.test_request_context(method="POST", data=credentials):
                account(body)
            client = app.test_client()
            self.assertEqual(
                client.post("/login", data=credentials, headers=headers).status_code,
                200,
            )
            return client

        def choose(client, selection):
            return client.post(
                "/manage/feature", data={"issue": selection}, headers=headers
            ).status_code

        def publish():
            with (root / "halcyon.pdf").open("rb") as source:
                result = publisher.post(
                    "/manage/upload",
                    data={"title": "New issue", "pdf": source},
                    headers=headers,
                )
            result.request.input_stream.close()
            self.assertEqual(result.status_code, 200)
            return catalog()["issues"][0]["id"]

        visitor = app.test_client()

        def catalog():
            return visitor.get("/api").json

        admin = login("editor@example.org", None)
        publisher = login("society@example.org", 2)
        latest = publish()
        self.assertEqual(catalog()["featured_id"], latest)
        self.assertEqual(choose(visitor, 1), 403)
        self.assertEqual(choose(publisher, 1), 403)
        self.assertEqual(choose(admin, 1), 200)
        self.assertTrue(admin.get("/api").json["pinned"])
        newer = publish()
        self.assertNotEqual(latest, newer)
        self.assertEqual(catalog()["featured_id"], 1)
        self.assertEqual(choose(admin, latest), 200)
        self.assertEqual(choose(admin, 999999), 400)
        self.assertEqual(choose(admin, "invalid"), 400)
        self.assertEqual(choose(publisher, "latest"), 403)
        self.assertEqual(catalog()["featured_id"], latest)
        self.assertEqual(choose(admin, "latest"), 200)
        self.assertFalse(admin.get("/api").json["pinned"])
        self.assertEqual(catalog()["featured_id"], newer)

    def test_reader_images(self):
        client = app.test_client()
        for size, edge in (("thumb", 300), ("screen", 1350), ("full", 2200)):
            url = f"/issue/1/2?size={size}"
            response = client.get(url)
            self.assertEqual(
                response.headers["Cache-Control"], "private, max-age=86400"
            )
            with Image.open(io.BytesIO(response.data)) as image:
                self.assertEqual(max(image.size), edge)
            with patch(
                "app.pdfium.PdfDocument", side_effect=AssertionError("re-render")
            ):
                self.assertEqual(client.get(url).data, response.data)
        self.assertEqual(client.get("/issue/1/2?size=other").status_code, 404)
        self.assertEqual(client.get("/api").headers["Cache-Control"], "no-store")
        self.assertEqual(client.get("/issue/1/download?size=screen").status_code, 403)

    def test_upload_options(self):
        c = app.test_client()
        headers = {"X-Catalog": "1"}
        from app import account

        credentials = dict(email="png@example.org", password="test-password")
        with app.test_request_context(method="POST", data=credentials):
            account(1)
        self.assertEqual(
            c.post("/login", data=credentials, headers=headers).status_code, 200
        )

        pdf = (root / "halcyon.pdf").read_bytes()

        def upload(data=pdf, cover=None):
            fields = dict(
                title="Publication", pdf=(io.BytesIO(data), "test.pdf"), download="on"
            )
            if cover is not None:
                fields["cover"] = (io.BytesIO(cover), "cover.png")
            with c.post("/manage/upload", data=fields, headers=headers) as response:
                response.request.input_stream.close()
                response.get_data()
                return response

        for result, message in [
            (upload(cover=b"wrong"), "cover"),
            (upload(b"%PDF-invalid"), "PDF"),
            (upload(b"wrong"), "PDF"),
        ]:
            self.assertEqual(result.status_code, 400)
            self.assertIn(message, result.json["error"])
        with patch("app.UPLOAD_LIMIT", len(pdf)):
            self.assertEqual(upload(cover=b"x").status_code, 413)
        self.assertTrue(upload().json["ok"])
        self.assertFalse(c.get("/api").json["issues"][0]["has_cover"])
        issue = c.get("/api").json["issues"][0]["id"]
        with c.get(f"/issue/{issue}/cover?size=thumb") as fallback:
            self.assertEqual(fallback.mimetype, "image/svg+xml")
            self.assertIn(b"Folio", fallback.data)
        self.assertEqual(c.get(f"/issue/{issue}/1").status_code, 200)
        png = io.BytesIO()
        Image.new("RGBA", (900, 1200), (255, 0, 0, 0)).save(png, "PNG")
        marked = b"\xef\xbb\xbf\n" + pdf
        self.assertEqual(upload(marked, png.getvalue()).status_code, 200)
        self.assertTrue(c.get("/api").json["issues"][0]["has_cover"])
        issue = c.get("/api").json["issues"][0]["id"]
        self.assertEqual(c.get(f"/issue/{issue}/download").data, marked)
        for i in [issue, 1]:
            for size, width, height in [
                ("small", 240, 340),
                ("thumb", 440, 610),
                ("full", 850, 1200),
            ]:
                response = c.get(f"/issue/{i}/cover?size={size}")
                self.assertEqual(response.mimetype, "image/webp")
                self.assertEqual(response.cache_control.max_age, 604800)
                with Image.open(io.BytesIO(response.data)) as image:
                    self.assertEqual(image.format, "WEBP")
                    self.assertLessEqual(image.width, width)
                    self.assertLessEqual(image.height, height)
                    if i == issue:
                        self.assertGreater(min(image.getpixel((0, 0))), 245)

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
            with r:
                r.request.input_stream.close()
                self.assertEqual(r.status_code, status, r.data)

        post("manage/create", 403, **publisher)
        post("login", **admin)
        post("manage/create", **publisher)
        post("manage/upload", 400)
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
            cover=(io.BytesIO((root / "halcyon-cover.jpg").read_bytes()), "test.jpg"),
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
