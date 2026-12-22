"""HTTP API: auth, routing, error mapping and a full rental flow over JSON."""
import json
import threading
import urllib.request
from datetime import timedelta

from hamvasileh.api import ApiApp
from hamvasileh.api.server import create_server

from .helpers import WorldTestCase


class ApiTestCase(WorldTestCase):
    def setUp(self):
        super().setUp()
        self.api = ApiApp(self.p)
        self.renter_token = self.login(self.w.renter.mobile)
        self.owner_token = self.login(self.w.owner.mobile)

    def call(self, method, path, token=None, body=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        raw = json.dumps(body).encode() if body is not None else b""
        return self.api.handle(method, path, headers, raw)

    def login(self, mobile):
        res = self.call("POST", "/api/auth/login", body={"mobile": mobile})
        self.assertEqual(res.status, 200)
        return res.json()["data"]["token"]


class AuthAndRoutingTests(ApiTestCase):
    def test_health_and_routes_are_public(self):
        self.assertEqual(self.call("GET", "/api/health").status, 200)
        routes = self.call("GET", "/api/routes").json()["data"]
        self.assertTrue(any(r["path"] == "/api/items" for r in routes))

    def test_auth_required_and_logout(self):
        self.assertEqual(self.call("GET", "/api/me").status, 401)
        self.assertEqual(self.call("GET", "/api/me", "bad-token").status, 401)
        self.assertEqual(self.call("GET", "/api/me", self.renter_token).status, 200)
        self.call("POST", "/api/auth/logout", self.renter_token)
        self.assertEqual(self.call("GET", "/api/me", self.renter_token).status, 401)

    def test_token_expiry(self):
        self.w.clock.advance(days=8)
        self.assertEqual(self.call("GET", "/api/me", self.owner_token).status, 401)

    def test_unknown_path_and_wrong_method(self):
        self.assertEqual(self.call("GET", "/api/nope").status, 404)
        self.assertEqual(self.call("DELETE", "/api/health").status, 405)

    def test_bad_json_and_validation(self):
        res = self.api.handle("POST", "/api/rentals",
                              {"Authorization": f"Bearer {self.renter_token}"}, b"{oops")
        self.assertEqual(res.status, 422)
        res = self.call("POST", "/api/rentals", self.renter_token, {"item_id": "abc"})
        self.assertEqual(res.status, 422)
        self.assertFalse(res.json()["ok"])

    def test_error_mapping(self):
        self.assertEqual(self.call("GET", "/api/items/9999", self.renter_token).status, 404)
        self.assertEqual(self.call("GET", "/api/admin/dashboard", self.renter_token).status, 403)
        res = self.call("POST", "/api/auth/login", body={"mobile": "09999999999"})
        self.assertEqual(res.status, 404)


class FlowTests(ApiTestCase):
    def test_full_rental_flow_over_api(self):
        w, sp = self.w, self.w.sp.id
        start, end = w.start.isoformat(), (w.start + timedelta(days=2)).isoformat()
        r = self.call("POST", "/api/rentals", self.renter_token,
                      {"item_id": w.suitcase.id, "start": start, "end": end})
        self.assertEqual(r.status, 201)
        rid = r.json()["data"]["id"]
        steps = [
            (self.owner_token, "decide", {"approve": True, "safe_point_id": sp}),
            (self.renter_token, "pay", {}),
            (self.owner_token, "handover", {"safe_point_id": sp, "photos": ["a.jpg"]}),
            (self.renter_token, "return", {"safe_point_id": sp, "photos": ["b.jpg"]}),
            (self.owner_token, "inspect", {"intact": True, "care_score": 5}),
            (self.renter_token, "rate", {"rating": 5}),
            (self.owner_token, "rate", {"rating": 4}),
        ]
        for token, action, body in steps:
            res = self.call("POST", f"/api/rentals/{rid}/{action}", token, body)
            self.assertEqual(res.status, 200, (action, res.json()))
        self.assertEqual(res.json()["data"]["status"], "completed")
        ics = self.call("GET", f"/api/rentals/{rid}/calendar.ics", self.renter_token)
        self.assertIn(b"BEGIN:VCALENDAR", ics.payload())
        badges = self.call("GET", "/api/me/badges", self.renter_token).json()["data"]
        self.assertTrue(any(b["code"] == "first_rent" and b["earned"] for b in badges))

    def test_search_item_page_and_questions(self):
        w = self.w
        res = self.call("GET", "/api/items?q=چمدان", self.renter_token).json()["data"]
        self.assertEqual(res["total"], 1)
        q = self.call("POST", f"/api/items/{w.suitcase.id}/questions", self.renter_token,
                      {"body": "چرخ دارد؟"}).json()["data"]
        self.call("POST", f"/api/questions/{q['id']}/answer", self.owner_token,
                  {"answer": "بله"})
        page = self.call("GET", f"/api/items/{w.suitcase.id}", self.renter_token).json()["data"]
        self.assertEqual(page["questions"][0]["answer"], "بله")

    def test_add_item_with_condition_and_price_check(self):
        res = self.call("POST", "/api/items", self.owner_token,
                        {"title": "میکروفون", "daily_price": 50_000, "value": 2_000_000,
                         "condition": "like_new"})
        self.assertEqual(res.status, 201)
        iid = res.json()["data"]["id"]
        self.assertEqual(res.json()["data"]["condition"], "like_new")
        check = self.call("GET", f"/api/items/{iid}/price-check", self.owner_token)
        self.assertIn(check.json()["data"]["verdict"], ("cheap", "fair", "expensive"))
        bad = self.call("POST", "/api/items", self.owner_token,
                        {"title": "x", "daily_price": 1, "value": 10, "condition": "broken"})
        self.assertEqual(bad.status, 422)

    def test_public_price_suggestion(self):
        res = self.call("GET", "/api/price-suggestion?value=3000000&condition=new")
        self.assertEqual(res.json()["data"]["basis"], "rule")

    def test_wanted_saved_search_and_tickets(self):
        res = self.call("POST", "/api/wanted", self.renter_token, {"title": "اتو"})
        self.assertEqual(res.status, 201)
        board = self.call("GET", "/api/wanted", self.owner_token).json()["data"]
        self.assertEqual(len(board), 1)
        self.call("POST", "/api/saved-searches", self.renter_token,
                  {"name": "اتو", "query": "اتو"})
        self.call("POST", "/api/items", self.owner_token,
                  {"title": "اتو بخار", "daily_price": 30_000, "value": 1_000_000})
        notes = self.call("GET", "/api/notifications", self.renter_token).json()["data"]
        kinds = {n["kind"] for n in notes}
        self.assertTrue({"wanted_match", "saved_search_match"} <= kinds)
        t = self.call("POST", "/api/tickets", self.renter_token,
                      {"subject": "سؤال", "body": "سلام", "category": "account"})
        self.assertEqual(t.status, 201)
        self.assertEqual(len(self.call("GET", "/api/tickets", self.renter_token)
                             .json()["data"]), 1)

    def test_mute_and_unmute(self):
        res = self.call("POST", "/api/me/muted", self.renter_token, {"kind": "reminder"})
        self.assertEqual(res.json()["data"], ["reminder"])
        self.assertEqual(self.call("POST", "/api/me/muted", self.renter_token,
                                   {"kind": "payment_failed"}).status, 422)
        res = self.call("DELETE", "/api/me/muted/reminder", self.renter_token)
        self.assertEqual(res.json()["data"], [])

    def test_admin_suspend_revokes_sessions(self):
        admin_token = self.login(self.w.admin.mobile)
        res = self.call("POST", f"/api/admin/users/{self.w.renter.id}/suspend", admin_token,
                        {"reason": "تست"})
        self.assertEqual(res.status, 200)
        self.assertEqual(self.call("GET", "/api/me", self.renter_token).status, 401)
        csv = self.call("GET", "/api/admin/export/rentals", admin_token)
        self.assertTrue(csv.payload().startswith(b"id,"))


class RealHttpTests(ApiTestCase):
    def test_server_over_socket(self):
        server = create_server(self.api, "127.0.0.1", 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health") as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers["Access-Control-Allow-Origin"], "*")
                self.assertTrue(json.loads(resp.read())["ok"])
        finally:
            server.shutdown()
            server.server_close()
