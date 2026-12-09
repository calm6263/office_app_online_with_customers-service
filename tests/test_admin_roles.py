import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import User, app, db


class AdminRolesTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            password = generate_password_hash("pw")
            db.session.add_all([
                User(username="chief", role="admin", password=password),
                User(username="clerk", role="user", password=password),
            ])
            db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def login(self, username):
        self.client.post("/login", data={"identifier": username, "password": "pw"})

    def user(self, username):
        with app.app_context():
            return User.query.filter_by(username=username).one()

    def test_admin_rights_follow_role_not_a_fixed_username(self):
        self.login("chief")
        self.assertEqual(self.client.get("/manage_users").status_code, 200)

    def test_staff_without_admin_role_is_refused(self):
        self.login("clerk")
        self.assertEqual(self.client.get("/manage_users").status_code, 302)
        clerk = self.user("clerk")
        response = self.client.post(f"/update_user/{clerk.id}", data={"password": "", "role": "admin"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.user("clerk").role, "user")

    def test_role_change_is_saved_without_password(self):
        self.login("chief")
        clerk = self.user("clerk")
        response = self.client.post(f"/update_user/{clerk.id}", data={"password": "", "role": "manager"})
        self.assertTrue(response.json["success"])
        self.assertEqual(self.user("clerk").role, "manager")

    def test_invalid_role_is_rejected(self):
        self.login("chief")
        clerk = self.user("clerk")
        response = self.client.post(f"/update_user/{clerk.id}", data={"password": "", "role": "root"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.user("clerk").role, "user")

    def test_last_admin_cannot_be_demoted_or_deleted(self):
        self.login("chief")
        chief = self.user("chief")
        demote = self.client.post(f"/update_user/{chief.id}", data={"password": "", "role": "user"})
        self.assertEqual(demote.status_code, 400)
        delete = self.client.post(f"/delete_user/{chief.id}")
        self.assertEqual(delete.status_code, 400)
        self.assertEqual(self.user("chief").role, "admin")


class SessionInvalidationTest(AdminRolesTest):
    def clerk_client(self):
        clerk = app.test_client()
        clerk.post("/login", data={"identifier": "clerk", "password": "pw"})
        self.assertEqual(clerk.get("/staff/board").status_code, 200)
        return clerk

    def test_password_change_ends_other_sessions(self):
        clerk = self.clerk_client()
        self.login("chief")
        self.client.post(f"/update_user/{self.user('clerk').id}", data={"password": "new-secret", "role": "user"})
        self.assertEqual(clerk.get("/staff/board").status_code, 302)

    def test_deleted_account_session_ends(self):
        clerk = self.clerk_client()
        self.login("chief")
        self.client.post(f"/delete_user/{self.user('clerk').id}")
        self.assertEqual(clerk.get("/staff/board").status_code, 302)
        self.assertEqual(clerk.get("/staff/board.json").status_code, 302)

    def test_disabled_account_is_logged_out_and_cannot_log_in(self):
        clerk = self.clerk_client()
        self.login("chief")
        response = self.client.post(f"/update_user/{self.user('clerk').id}", data={"role": "user", "is_active": "0"})
        self.assertTrue(response.json["success"])
        self.assertEqual(clerk.get("/staff/board").status_code, 302)
        again = app.test_client()
        again.post("/login", data={"identifier": "clerk", "password": "pw"})
        self.assertEqual(again.get("/staff/board").status_code, 302)

    def test_admin_cannot_disable_self(self):
        self.login("chief")
        response = self.client.post(f"/update_user/{self.user('chief').id}", data={"role": "admin", "is_active": "0"})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
