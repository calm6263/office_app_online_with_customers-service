import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online import app as module, assistant
from office_app_online.app import app, db, limiter


class FakeModelServer(BaseHTTPRequestHandler):
    """Speaks the model server's protocol; no real model and no network in tests."""
    words, requests, status = ["Подойдёт апостиль. "], [], 200

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeModelServer.requests.append((self.path, body))
        self.send_response(self.status)
        self.end_headers()
        if self.status != 200:
            return
        if self.path == "/api/embed":
            # one axis for «diploma» texts, another one for everything else
            vectors = [[3.0, 0.0] if "диплом" in text.lower() else [0.0, 2.0] for text in body["input"]]
            self.wfile.write(json.dumps({"embeddings": vectors}).encode())
            return
        for word in self.words:
            self.wfile.write(json.dumps({"message": {"content": word}, "done": False}).encode() + b"\n")
        self.wfile.write(b'{"message": {"content": ""}, "done": true}\n')

    def log_message(self, *args):
        pass


class FakeRedis(dict):
    def mget(self, keys):
        return [self.get(key) for key in keys]

    def setex(self, key, ttl, value):
        self[key] = value


class AssistantTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
        self.client = app.test_client()
        FakeModelServer.requests, FakeModelServer.status = [], 200
        FakeModelServer.words = ["Подойдёт перевод диплома. "]
        assistant._breaker["down_until"] = 0.0

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def model_server(self):
        server = HTTPServer(("127.0.0.1", 0), FakeModelServer)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        patch = mock.patch.object(assistant, "MODEL_URL", f"http://127.0.0.1:{server.server_port}")
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, question):
        response = self.client.post("/assistant/ask", data={"q": question})
        self.assertEqual(response.status_code, 200, response.text)
        events = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual(events[-1]["type"], "done")
        return events[0], [event["text"] for event in events if event["type"] == "text"]

    def test_without_model_server_visitor_still_gets_services_from_the_catalogue(self):
        found, text = self.ask("Нужен апостиль на диплом для университета")
        self.assertEqual(text, [])
        self.assertTrue(1 <= len(found["items"]) <= 3)
        self.assertTrue(any("пост" in item["name"] for item in found["items"]), found)
        self.assertIn("₽", found["items"][0]["price"])
        self.assertTrue(all(self.client.get(item["url"]).status_code == 200 for item in found["items"]))

    def test_arabic_and_english_questions_find_services(self):
        for question in ("أريد ترجمة باسبور", "I need a passport translation"):
            found, _ = self.ask(question)
            self.assertIn("/services/passport-translation", [item["url"] for item in found["items"]], question)

    def test_unrelated_question_gets_no_services_and_never_reaches_the_model(self):
        self.model_server()
        found, text = self.ask("xyzzy qwertyuiop")
        self.assertEqual((found["items"], text), ([], []))
        self.assertNotIn("/api/chat", [path for path, _ in FakeModelServer.requests])

    def test_model_explains_the_services_found(self):
        self.model_server()
        found, text = self.ask("Нужен перевод диплома")
        self.assertEqual(text, ["Подойдёт перевод диплома. "])
        prompt = next(body for path, body in FakeModelServer.requests if path == "/api/chat")["messages"]
        self.assertIn("Russian", prompt[0]["content"])
        self.assertIn("диплом", prompt[1]["content"].lower())

    def test_invented_price_link_and_html_are_never_shown(self):
        self.model_server()
        FakeModelServer.words = ["Всего за 77 ", "рублей! ", "Смотрите https://evil.example сейчас. ",
                                 "<script>alert(1)</script>. ", "Only $5 today. ", "Это подходит. ", "Обрезанный хвост"]
        _, text = self.ask("Нужен перевод диплома")
        self.assertEqual(text, ["Это подходит. "])

    def test_catalogue_price_may_be_mentioned(self):
        self.assertEqual(list(assistant.checked_sentences(["Цена от 1 200 ₽. Или 1 300 ₽. "], {1200})), ["Цена от 1 200 ₽."])

    def test_search_by_meaning_uses_prepared_vectors(self):
        self.model_server()
        redis = FakeRedis()
        with mock.patch.object(module, "redis_client", lambda: redis):
            with app.test_request_context():
                ns = {**vars(module), "redis_client": lambda: redis}
                documents = {"a": ("Перевод диплома", "x"), "b": ("Апостиль", "y")}
                self.assertEqual(assistant.build_index(documents, ns["redis_client"]()), 2)
                self.assertEqual(assistant.build_index(documents, redis), 0)      # nothing changed: nothing is sent
                self.assertEqual(assistant.meaning_search("мой диплом", documents, redis), ["a"])

    def test_broken_model_server_is_not_asked_again_for_a_while(self):
        self.model_server()
        FakeModelServer.status = 500
        for _ in range(3):
            found, text = self.ask("Нужен перевод диплома")
            self.assertTrue(found["items"])
            self.assertEqual(text, [])
        self.assertEqual(len(FakeModelServer.requests), 1)

    def test_busy_model_does_not_make_the_visitor_wait(self):
        self.model_server()
        with assistant._slot:
            found, text = self.ask("Нужен перевод диплома")
        self.assertTrue(found["items"])
        self.assertEqual(text, [])
        self.assertEqual(self.ask("Нужен перевод диплома")[1], ["Подойдёт перевод диплома. "])   # the slot was released

    def test_question_length_and_csrf_are_enforced(self):
        for question in ("", "ab", "x" * 301):
            self.assertEqual(self.client.post("/assistant/ask", data={"q": question}).status_code, 400)
        app.config["GLOBAL_CSRF_IN_TESTS"] = True
        self.addCleanup(app.config.pop, "GLOBAL_CSRF_IN_TESTS")
        self.assertEqual(self.client.post("/assistant/ask", data={"q": "Нужен перевод"}).status_code, 400)

    def test_questions_are_rate_limited(self):
        app.config["RATE_LIMIT_IN_TESTS"] = True
        self.addCleanup(app.config.update, RATE_LIMIT_IN_TESTS=False)
        limiter.reset()
        self.addCleanup(limiter.reset)
        codes = [self.client.post("/assistant/ask", data={"q": "Нужен перевод"}).status_code for _ in range(11)]
        self.assertEqual(codes, [200] * 10 + [429])


if __name__ == "__main__":
    unittest.main()
