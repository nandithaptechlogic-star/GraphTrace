"""Comprehensive RBAC, session revocation, password hashing, and least-privilege Neo4j tests."""

from __future__ import annotations

from fastapi.testclient import TestClient
import neo4j
from neo4j.exceptions import Neo4jError
import pytest

from app.auth.service import hash_password, verify_password
from app.config import get_settings
from app.db.neo4j_client import DatabaseUnavailableError
from app.main import app, db_manager
from tests.auth_helper import authenticated_client, login_token


def test_password_hashing_uses_pbkdf2_salt():
    h1 = hash_password("StrongPass!123")
    h2 = hash_password("StrongPass!123")
    assert h1.startswith("pbkdf2_sha256$240000$")
    assert h1 != h2
    assert verify_password("StrongPass!123", h1) is True
    assert verify_password("WrongPass!123", h1) is False


def test_unauthenticated_requests_rejected_while_health_is_public():
    anon = TestClient(app)
    assert anon.get("/api/health").status_code == 200

    protected_gets = [
        "/api/auth/me",
        "/api/graph/stats",
        "/api/graph/overview?level=system",
        "/api/graph/connection",
        "/api/impact/prog:DEFAULT:RATECALC",
        "/api/admin/users",
        "/api/admin/connection",
    ]
    for path in protected_gets:
        r = anon.get(path)
        assert r.status_code == 401, f"Expected 401 for GET {path}, got {r.status_code}"

    assert anon.post("/api/ai/query", json={"question": "Overview?"}).status_code == 401
    assert anon.post("/api/ingest/samples").status_code == 401
    assert anon.delete("/api/ingest/project/DEFAULT").status_code == 401


def test_role_based_access_control_enforced_per_endpoint():
    viewer = authenticated_client(app, role="viewer")
    assert viewer.get("/api/auth/me").json()["user"]["role"] == "viewer"
    assert viewer.get("/api/graph/stats").status_code == 200
    assert viewer.post("/api/ai/query", json={"question": "What does the graph contain?"}).status_code in (200, 503)
    # Viewer must not ingest, delete, or call admin routes
    assert viewer.post("/api/ingest/samples").status_code == 403
    assert viewer.delete("/api/ingest/project/NONEXISTENT_TEST").status_code == 403
    assert viewer.get("/api/admin/users").status_code == 403
    assert viewer.get("/api/graph/connection").status_code == 403

    operator = authenticated_client(app, role="operator")
    assert operator.get("/api/auth/me").json()["user"]["role"] == "operator"
    # Operator still blocked from admin endpoints
    assert operator.get("/api/admin/users").status_code == 403
    assert operator.get("/api/admin/connection").status_code == 403
    assert operator.get("/api/graph/connection").status_code == 403
    # Operator allowed to delete nonexistent empty project scope without 403
    del_resp = operator.delete("/api/ingest/project/NONEXISTENT_EMPTY_CHK")
    assert del_resp.status_code == 200


def test_admin_user_lifecycle_project_scoping_revocation_and_self_guard():
    admin = authenticated_client(app, role="admin")
    roles_resp = admin.get("/api/admin/roles")
    assert roles_resp.status_code == 200
    assert [r["role"] for r in roles_resp.json()["roles"]] == ["viewer", "operator", "admin"]

    # Create a project-scoped operator
    uname = "scoped_op_test"
    admin.delete(f"/api/admin/users/{uname}")  # Ensure clean prior run state
    create_resp = admin.post(
        "/api/admin/users",
        json={
            "username": uname,
            "display_name": "Scoped Operator",
            "role": "operator",
            "password": "ScopedOp#Pass26",
            "allowed_projects": ["SCOPED_ALPHA"],
        },
    )
    assert create_resp.status_code == 200
    assert create_resp.json()["user"]["allowedProjects"] == ["SCOPED_ALPHA"]

    try:
        raw_client = TestClient(app)
        tok = login_token(raw_client, uname, "ScopedOp#Pass26")
        scoped_headers = {"Authorization": f"Bearer {tok}"}

        # Blocked from managing another project namespace
        r_denied = raw_client.delete("/api/ingest/project/OTHER_BETA", headers=scoped_headers)
        assert r_denied.status_code == 403

        # Allowed on its scoped namespace
        r_allowed = raw_client.delete("/api/ingest/project/SCOPED_ALPHA", headers=scoped_headers)
        assert r_allowed.status_code == 200

        # Tampered JWT rejected cleanly
        bad_headers = {"Authorization": f"Bearer {tok[:-4]}XXXX"}
        assert raw_client.get("/api/auth/me", headers=bad_headers).status_code == 401

        # Logout revokes JWT immediately
        assert raw_client.post("/api/auth/logout", headers=scoped_headers).status_code == 200
        assert raw_client.get("/api/auth/me", headers=scoped_headers).status_code == 401

        # Disabled account cannot sign in and fresh token invalidates if disabled mid-session
        tok2 = login_token(raw_client, uname, "ScopedOp#Pass26")
        assert admin.patch(f"/api/admin/users/{uname}", json={"disabled": True}).status_code == 200
        assert raw_client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok2}"}).status_code == 401
        assert raw_client.post(
            "/api/auth/login",
            json={"username": uname, "password": "ScopedOp#Pass26"},
        ).status_code == 401

        # Self-protection: admin cannot delete or disable own active account
        assert admin.delete("/api/admin/users/admin").status_code == 400
        assert admin.patch("/api/admin/users/admin", json={"disabled": True}).status_code == 400
    finally:
        admin.delete(f"/api/admin/users/{uname}")


def test_dedicated_neo4j_reader_rejects_database_writes():
    settings = get_settings()
    admin = authenticated_client(app, role="admin")
    conn = admin.get("/api/admin/connection")
    assert conn.status_code == 200
    cinfo = conn.json()
    assert cinfo["connected"] is True
    assert cinfo["readAccessMode"] == "READ_ACCESS"
    assert cinfo["readUser"] == settings.neo4j_read_user
    assert cinfo["separateReadUser"] is (settings.neo4j_read_user != settings.neo4j_write_user)

    # 1. Backend read guard rejects mutating Cypher
    with pytest.raises(DatabaseUnavailableError):
        db_manager.run_read("CREATE (n:BlockedReadWrite {id: 'blocked'}) RETURN n")

    # 2. Direct Bolt driver read_session with READ_ACCESS rejects writes even bypassing run_read()
    with db_manager._read_driver.session(
        database=settings.neo4j_database,
        default_access_mode=neo4j.READ_ACCESS,
    ) as read_sess:
        with pytest.raises(Neo4jError):
            read_sess.run("CREATE (n:BlockedDirectBolt {id: 'blocked'}) RETURN n").consume()


def test_demo_operator_endpoint_issues_operator_token():
    anon = TestClient(app)
    r = anon.post("/api/auth/demo")
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["role"] == "operator"
    hdr = {"Authorization": f"Bearer {body['accessToken']}"}
    assert anon.get("/api/graph/stats", headers=hdr).status_code == 200
    assert anon.delete("/api/ingest/project/NONEXISTENT_EMPTY_DEMO_CHK", headers=hdr).status_code == 200
    assert anon.get("/api/admin/users", headers=hdr).status_code == 403


def test_self_registration_captcha_verification_role_guard_and_login_by_gmail(monkeypatch):
    import app.api.auth as auth_api
    import app.auth.notifications as auth_notif
    from app.config import get_settings

    settings = get_settings()
    for field in ("brevo_api_key", "brevo_sender_email", "smtp_host", "smtp_user", "smtp_password", "smtp_from"):
        monkeypatch.setattr(settings, field, "")

    anon = TestClient(app)
    admin = authenticated_client(app, role="admin")
    test_uname = "Nanditha Custom"
    test_email = "nanditha.custom@gmail.com"
    admin.delete(f"/api/admin/users/{test_uname.lower()}")

    # Capture CAPTCHA code strictly in-process for verification test
    issued_captchas = []
    orig_gen = auth_notif.generate_captcha_text

    def capture_captcha(length: int = 6) -> str:
        val = orig_gen(length)
        issued_captchas.append(val)
        return val

    monkeypatch.setattr(auth_api, "generate_captcha_text", capture_captcha)

    try:
        cap1 = anon.get("/api/auth/captcha")
        assert cap1.status_code == 200
        assert "<svg" in cap1.json()["svg"]
        cid1 = cap1.json()["captchaId"]
        code1 = issued_captchas[-1]

        # 1. Missing Terms rejected
        r_terms = anon.post(
            "/api/auth/send-verification",
            json={
                "username": test_uname,
                "email": test_email,
                "phone": "+919876543210",
                "role": "operator",
                "password": "StrongPass#26",
                "confirm_password": "StrongPass#26",
                "captcha_id": cid1,
                "captcha_answer": code1,
                "accepted_terms": False,
            },
        )
        assert r_terms.status_code == 400

        # 2. Password mismatch rejected
        r_mismatch = anon.post(
            "/api/auth/send-verification",
            json={
                "username": test_uname,
                "email": test_email,
                "phone": "+919876543210",
                "role": "operator",
                "password": "StrongPass#26",
                "confirm_password": "Different#26",
                "captcha_id": cid1,
                "captcha_answer": code1,
                "accepted_terms": True,
            },
        )
        assert r_mismatch.status_code == 400

        # 3. Admin role without AUTH_ADMIN_SIGNUP_CODE rejected with 403
        r_admin_denied = anon.post(
            "/api/auth/send-verification",
            json={
                "username": test_uname,
                "email": test_email,
                "phone": "+919876543210",
                "role": "admin",
                "password": "StrongPass#26",
                "confirm_password": "StrongPass#26",
                "captcha_id": cid1,
                "captcha_answer": code1,
                "accepted_terms": True,
            },
        )
        assert r_admin_denied.status_code == 403

        # 4. Wrong CAPTCHA answer rejected and consumes challenge
        r_bad_cap = anon.post(
            "/api/auth/send-verification",
            json={
                "username": test_uname,
                "email": test_email,
                "phone": "+919876543210",
                "role": "operator",
                "password": "StrongPass#26",
                "confirm_password": "StrongPass#26",
                "captcha_id": cid1,
                "captcha_answer": "WRONG0",
                "accepted_terms": True,
            },
        )
        assert r_bad_cap.status_code == 400

        # Consumed CAPTCHA cannot be reused even with right answer
        r_reused_cap = anon.post(
            "/api/auth/send-verification",
            json={
                "username": test_uname,
                "email": test_email,
                "phone": "+919876543210",
                "role": "operator",
                "password": "StrongPass#26",
                "confirm_password": "StrongPass#26",
                "captcha_id": cid1,
                "captcha_answer": code1,
                "accepted_terms": True,
            },
        )
        assert r_reused_cap.status_code == 400

        # 5. Fresh CAPTCHA succeeds -> honest delivery status reported + OTP issued
        cap2 = anon.get("/api/auth/captcha")
        cid2 = cap2.json()["captchaId"]
        code2 = issued_captchas[-1]
        r_send = anon.post(
            "/api/auth/send-verification",
            json={
                "username": test_uname,
                "email": test_email,
                "phone": "+91 98765 43210",
                "role": "operator",
                "password": "StrongPass#26",
                "confirm_password": "StrongPass#26",
                "captcha_id": cid2,
                "captcha_answer": code2,
                "accepted_terms": True,
            },
        )
        assert r_send.status_code == 200
        send_body = r_send.json()
        assert send_body["emailDelivery"]["status"] in ("not_configured", "sent")
        assert send_body["smsDelivery"]["status"] in ("not_configured", "sent")
        vid = send_body["verificationId"]
        otp = send_body["localSandboxCode"]
        assert otp and len(otp) == 6

        # 6. Wrong OTP fails cleanly
        r_wrong_otp = anon.post(
            "/api/auth/register",
            json={
                "verification_id": vid,
                "verification_code": "000000" if otp != "000000" else "999999",
                "username": test_uname,
                "email": test_email,
                "phone": "+91 98765 43210",
                "role": "operator",
                "password": "StrongPass#26",
                "confirm_password": "StrongPass#26",
                "accepted_terms": True,
            },
        )
        assert r_wrong_otp.status_code == 400

        # 7. Valid OTP creates user, issues JWT, reports welcome email status cleanly
        r_reg = anon.post(
            "/api/auth/register",
            json={
                "verification_id": vid,
                "verification_code": otp,
                "username": test_uname,
                "email": test_email,
                "phone": "+91 98765 43210",
                "role": "operator",
                "password": "StrongPass#26",
                "confirm_password": "StrongPass#26",
                "accepted_terms": True,
            },
        )
        assert r_reg.status_code == 200
        reg_body = r_reg.json()
        assert reg_body["user"]["role"] == "operator"
        assert reg_body["user"]["email"] == test_email
        assert reg_body["welcomeEmail"]["status"] in ("not_configured", "sent", "failed")

        # 8. User can sign in with custom username, Gmail address, OR phone number
        r_login_email = anon.post(
            "/api/auth/login",
            json={"username": test_email, "password": "StrongPass#26"},
        )
        assert r_login_email.status_code == 200
        assert r_login_email.json()["user"]["username"] == test_uname.lower()

        r_login_phone = anon.post(
            "/api/auth/login",
            json={"username": "919876543210", "password": "StrongPass#26"},
        )
        assert r_login_phone.status_code == 200
        assert r_login_phone.json()["user"]["username"] == test_uname.lower()

        # 9. Empty email AND phone rejected, while phone-only signup (no email) works cleanly
        phone_only_user = "PhoneOnlyUser"
        admin.delete(f"/api/admin/users/{phone_only_user.lower()}")
        try:
            cap_empty = anon.get("/api/auth/captcha")
            r_neither = anon.post(
                "/api/auth/send-verification",
                json={
                    "username": phone_only_user,
                    "email": "",
                    "phone": "",
                    "role": "viewer",
                    "password": "PhoneOnly#26",
                    "confirm_password": "PhoneOnly#26",
                    "captcha_id": cap_empty.json()["captchaId"],
                    "captcha_answer": issued_captchas[-1],
                    "accepted_terms": True,
                },
            )
            assert r_neither.status_code == 400

            cap_phone = anon.get("/api/auth/captcha")
            r_phone_send = anon.post(
                "/api/auth/send-verification",
                json={
                    "username": phone_only_user,
                    "email": "",
                    "phone": "+91 90000 11223",
                    "role": "viewer",
                    "password": "PhoneOnly#26",
                    "confirm_password": "PhoneOnly#26",
                    "captcha_id": cap_phone.json()["captchaId"],
                    "captcha_answer": issued_captchas[-1],
                    "accepted_terms": True,
                },
            )
            assert r_phone_send.status_code == 200
            p_body = r_phone_send.json()
            assert p_body["emailDelivery"]["status"] == "skipped"
            r_phone_reg = anon.post(
                "/api/auth/register",
                json={
                    "verification_id": p_body["verificationId"],
                    "verification_code": p_body["localSandboxCode"],
                    "username": phone_only_user,
                    "email": "",
                    "phone": "+91 90000 11223",
                    "role": "viewer",
                    "password": "PhoneOnly#26",
                    "confirm_password": "PhoneOnly#26",
                    "accepted_terms": True,
                },
            )
            assert r_phone_reg.status_code == 200
            assert r_phone_reg.json()["welcomeEmail"]["status"] == "skipped"

            r_phone_login = anon.post(
                "/api/auth/login",
                json={"username": "+91 90000 11223", "password": "PhoneOnly#26"},
            )
            assert r_phone_login.status_code == 200
            assert r_phone_login.json()["user"]["username"] == phone_only_user.lower()
        finally:
            admin.delete(f"/api/admin/users/{phone_only_user.lower()}")
    finally:
        admin.delete(f"/api/admin/users/{test_uname.lower()}")


def test_otp_security_controls_brevo_delivery_and_storage(monkeypatch):
    import json as pyjson
    import re as pyre
    import time as pytime
    import app.api.auth as auth_api
    import app.auth.notifications as auth_notif
    from app.auth.service import AuthStore, get_auth_store
    from app.config import get_settings
    from app.main import db_manager

    settings = get_settings()
    for field in ("brevo_api_key", "brevo_sender_email", "smtp_host", "smtp_user", "smtp_password", "smtp_from"):
        monkeypatch.setattr(settings, field, "")
    store: AuthStore = get_auth_store(settings)
    anon = TestClient(app)
    admin = authenticated_client(app, role="admin")

    issued_captchas = []
    orig_cap = auth_notif.generate_captcha_text

    def capture_captcha(length: int = 6) -> str:
        val = orig_cap(length)
        issued_captchas.append(val)
        return val

    monkeypatch.setattr(auth_api, "generate_captcha_text", capture_captcha)

    uname_a = "OtpLockoutUser"
    email_a = "otp.lockout.test@example.com"
    uname_b = "BrevoLiveUser"
    email_b = "brevo.live.test@example.com"
    uname_c = "OtpExpireUser"
    email_c = "otp.expire.test@example.com"

    for u in (uname_a, uname_b, uname_c):
        admin.delete(f"/api/admin/users/{u.lower()}")
    with store._lock, store._connect() as conn:
        conn.execute(
            "DELETE FROM otp_resend_cooldowns WHERE contact_key IN (?, ?, ?, ?, ?, ?)",
            (
                f"email:{email_a}",
                f"email:{email_b}",
                f"email:{email_c}",
                f"user:{uname_a.lower()}",
                f"user:{uname_b.lower()}",
                f"user:{uname_c.lower()}",
            ),
        )
        conn.commit()

    try:
        # 1. Verify hashed storage (never plaintext OTP in SQLite) & no OTP nodes in Neo4j
        cap_a = anon.get("/api/auth/captcha").json()
        r_send_a = anon.post(
            "/api/auth/send-verification",
            json={
                "username": uname_a,
                "email": email_a,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "captcha_id": cap_a["captchaId"],
                "captcha_answer": issued_captchas[-1],
                "accepted_terms": True,
            },
        )
        assert r_send_a.status_code == 200
        body_a = r_send_a.json()
        assert body_a["expiresIn"] == 300
        assert body_a["resendCooldownSec"] == 60
        assert body_a["maxAttempts"] == 5
        vid_a = body_a["verificationId"]
        otp_a = body_a["localSandboxCode"]
        assert pyre.fullmatch(r"\d{6}", otp_a)

        with store._lock, store._connect() as conn:
            row = conn.execute("SELECT * FROM verification_codes WHERE id = ?", (vid_a,)).fetchone()
            assert row is not None
            assert row["code_hash"] != otp_a
            assert len(row["salt"]) == 32
            assert int(row["exp"]) - int(row["created_at"]) == 300

        neo_otp = db_manager.run_read(
            "MATCH (n) WHERE any(l IN labels(n) WHERE toLower(l) CONTAINS 'otp' OR toLower(l) CONTAINS 'verif') RETURN count(n) AS cnt"
        )
        assert neo_otp[0]["cnt"] == 0

        # 2. Resend cooldown of 60 seconds blocks immediate resend with HTTP 429 + Retry-After
        r_cd = anon.post(
            "/api/auth/resend-verification",
            json={
                "verification_id": vid_a,
                "username": uname_a,
                "email": email_a,
                "phone": "",
                "role": "viewer",
            },
        )
        assert r_cd.status_code == 429
        assert int(r_cd.headers["Retry-After"]) >= 1
        assert "wait" in r_cd.json()["detail"].lower()

        # Rewind cooldown timestamp past 60s -> resend succeeds, issues NEW OTP, invalidates OLD OTP
        with store._lock, store._connect() as conn:
            conn.execute(
                "UPDATE otp_resend_cooldowns SET last_sent_at = ? WHERE contact_key = ?",
                (int(pytime.time()) - 65, f"email:{email_a}"),
            )
            conn.commit()
        r_resend = anon.post(
            "/api/auth/resend-verification",
            json={
                "verification_id": vid_a,
                "username": uname_a,
                "email": email_a,
                "phone": "",
                "role": "viewer",
            },
        )
        assert r_resend.status_code == 200
        vid_a2 = r_resend.json()["verificationId"]
        otp_a2 = r_resend.json()["localSandboxCode"]
        assert vid_a2 != vid_a
        assert pyre.fullmatch(r"\d{6}", otp_a2)

        # Superseded OTP must fail
        r_old_sup = anon.post(
            "/api/auth/register",
            json={
                "verification_id": vid_a,
                "verification_code": otp_a,
                "username": uname_a,
                "email": email_a,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "accepted_terms": True,
            },
        )
        assert r_old_sup.status_code == 400

        # 3. Max 5 incorrect attempts locks OTP; 6th attempt fails even with correct OTP
        wrong_otp = "000000" if otp_a2 != "000000" else "999999"
        for idx in range(1, 6):
            r_bad = anon.post(
                "/api/auth/register",
                json={
                    "verification_id": vid_a2,
                    "verification_code": wrong_otp,
                    "username": uname_a,
                    "email": email_a,
                    "phone": "",
                    "role": "viewer",
                    "password": "OtpStrong#26",
                    "confirm_password": "OtpStrong#26",
                    "accepted_terms": True,
                },
            )
            assert r_bad.status_code == 400
            if idx < 5:
                assert f"{5 - idx} attempt(s) remaining" in r_bad.json()["detail"]
            else:
                assert "maximum incorrect attempts (5)" in r_bad.json()["detail"].lower()

        r_locked = anon.post(
            "/api/auth/register",
            json={
                "verification_id": vid_a2,
                "verification_code": otp_a2,
                "username": uname_a,
                "email": email_a,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "accepted_terms": True,
            },
        )
        assert r_locked.status_code == 400
        assert "maximum incorrect attempts (5)" in r_locked.json()["detail"].lower()

        # 4. Expired OTP after 5 minutes fails cleanly
        cap_c = anon.get("/api/auth/captcha").json()
        r_send_c = anon.post(
            "/api/auth/send-verification",
            json={
                "username": uname_c,
                "email": email_c,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "captcha_id": cap_c["captchaId"],
                "captcha_answer": issued_captchas[-1],
                "accepted_terms": True,
            },
        )
        assert r_send_c.status_code == 200
        vid_c = r_send_c.json()["verificationId"]
        otp_c = r_send_c.json()["localSandboxCode"]
        with store._lock, store._connect() as conn:
            conn.execute("UPDATE verification_codes SET exp = ? WHERE id = ?", (int(pytime.time()) - 5, vid_c))
            conn.commit()
        r_exp = anon.post(
            "/api/auth/register",
            json={
                "verification_id": vid_c,
                "verification_code": otp_c,
                "username": uname_c,
                "email": email_c,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "accepted_terms": True,
            },
        )
        assert r_exp.status_code == 400
        assert "expired after 5 minutes" in r_exp.json()["detail"].lower()

        # 5. Real Brevo delivery path + error surfacing + no leaked secret/sandbox code + one-time OTP reuse check
        brevo_calls = []
        brevo_fail_mode = {"fail": True}

        class FakeResp:
            def __init__(self, status_code: int, payload: dict):
                self.status_code = status_code
                self._payload = payload

            def json(self):
                return self._payload

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def post(self, url, headers=None, json=None, **kwargs):
                brevo_calls.append({"url": url, "headers": headers or {}, "json": json or {}})
                if brevo_fail_mode["fail"]:
                    return FakeResp(401, {"code": "unauthorized", "message": "Invalid API key"})
                return FakeResp(201, {"messageId": "<brevo-msg-123>"})

        monkeypatch.setattr(auth_notif.httpx, "Client", FakeClient)
        monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-secret-test-key-never-leak")
        monkeypatch.setattr(settings, "brevo_sender_email", "noreply@cognivex.test")
        monkeypatch.setattr(settings, "brevo_sender_name", "CogniVex Security")

        cap_b1 = anon.get("/api/auth/captcha").json()
        r_fail_brevo = anon.post(
            "/api/auth/send-verification",
            json={
                "username": uname_b,
                "email": email_b,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "captcha_id": cap_b1["captchaId"],
                "captcha_answer": issued_captchas[-1],
                "accepted_terms": True,
            },
        )
        assert r_fail_brevo.status_code == 502
        assert "brevo" in r_fail_brevo.json()["detail"].lower()
        assert "xkeysib-secret-test-key-never-leak" not in r_fail_brevo.json()["detail"]

        # Delivery failure rolled back cooldown so immediate retry succeeds once Brevo key works
        brevo_fail_mode["fail"] = False
        cap_b2 = anon.get("/api/auth/captcha").json()
        r_ok_brevo = anon.post(
            "/api/auth/send-verification",
            json={
                "username": uname_b,
                "email": email_b,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "captcha_id": cap_b2["captchaId"],
                "captcha_answer": issued_captchas[-1],
                "accepted_terms": True,
            },
        )
        assert r_ok_brevo.status_code == 200
        ok_body = r_ok_brevo.json()
        assert ok_body["emailDelivery"]["status"] == "sent"
        assert "Brevo" in ok_body["emailDelivery"]["detail"]
        # Live Brevo active -> OTP NEVER leaked in response
        assert ok_body["localSandboxCode"] is None
        cfg_body = anon.get("/api/auth/registration-config").json()
        assert cfg_body["brevoConfigured"] is True
        assert cfg_body["emailConfigured"] is True
        assert "xkeysib" not in pyjson.dumps(cfg_body)

        sent_call = brevo_calls[-1]
        assert sent_call["url"] == "https://api.brevo.com/v3/smtp/email"
        assert sent_call["headers"]["api-key"] == "xkeysib-secret-test-key-never-leak"
        assert sent_call["json"]["sender"]["email"] == "noreply@cognivex.test"
        otp_match = pyre.search(r"\b(\d{6})\b", sent_call["json"]["textContent"])
        assert otp_match is not None
        brevo_otp = otp_match.group(1)

        # Complete registration using Brevo-delivered OTP
        vid_b = ok_body["verificationId"]
        r_reg_b = anon.post(
            "/api/auth/register",
            json={
                "verification_id": vid_b,
                "verification_code": brevo_otp,
                "username": uname_b,
                "email": email_b,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "accepted_terms": True,
            },
        )
        assert r_reg_b.status_code == 200
        assert r_reg_b.json()["welcomeEmail"]["status"] == "sent"
        assert "Brevo" in r_reg_b.json()["welcomeEmail"]["detail"]

        # Already-verified OTP cannot be reused even after user removal
        admin.delete(f"/api/admin/users/{uname_b.lower()}")
        r_reuse = anon.post(
            "/api/auth/register",
            json={
                "verification_id": vid_b,
                "verification_code": brevo_otp,
                "username": uname_b,
                "email": email_b,
                "phone": "",
                "role": "viewer",
                "password": "OtpStrong#26",
                "confirm_password": "OtpStrong#26",
                "accepted_terms": True,
            },
        )
        assert r_reuse.status_code == 400
        assert "already been used" in r_reuse.json()["detail"].lower()
    finally:
        for u in (uname_a, uname_b, uname_c):
            admin.delete(f"/api/admin/users/{u.lower()}")
        with store._lock, store._connect() as conn:
            conn.execute(
                "DELETE FROM otp_resend_cooldowns WHERE contact_key IN (?, ?, ?, ?, ?, ?)",
                (
                    f"email:{email_a}",
                    f"email:{email_b}",
                    f"email:{email_c}",
                    f"user:{uname_a.lower()}",
                    f"user:{uname_b.lower()}",
                    f"user:{uname_c.lower()}",
                ),
            )
            conn.commit()
