"""Workstream H: member profile picture lifecycle.

The blob store is stubbed (as in the branding tests); image processing is
exercised for real through Pillow so the approved limits (format, 5 MB,
2048px) and the metadata-stripping re-encode are actually verified.
"""
import base64
import io

import pytest
from PIL import Image

from tests.conftest import auth_headers, grant_permission, make_admin_user, make_member, make_member_user

from app import profile_photo


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _jpeg_bytes(size=(80, 60), color=(120, 40, 200)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format="JPEG")
    return out.getvalue()


def _png_bytes(size=(80, 60)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (10, 200, 30)).save(out, format="PNG")
    return out.getvalue()


def _jpeg_with_exif(size=(100, 50)) -> bytes:
    """A real JPEG carrying camera metadata: Make, Model and an
    orientation flag, all of which the re-encode must strip."""
    image = Image.new("RGB", size, (200, 30, 30))
    exif = image.getexif()
    exif[271] = "SpyCamera"
    exif[272] = "Model X"
    exif[274] = 1
    out = io.BytesIO()
    image.save(out, format="JPEG", exif=exif)
    return out.getvalue()


@pytest.fixture()
def blob_store(monkeypatch):
    """In-memory stand-in for Vercel Blob: uploads are retrievable by the
    URL they were given, deletes are recorded."""
    from app import blob_storage

    objects = {}
    deletes = []
    counter = {"n": 0}

    def fake_upload(pathname, data, content_type):
        counter["n"] += 1
        url = f"https://blob.example.test/{pathname}"
        objects[url] = (data, content_type)
        return {"url": url, "pathname": pathname}

    def fake_delete(url):
        deletes.append(url)
        objects.pop(url, None)

    def fake_fetch(url):
        if url not in objects:
            raise blob_storage.BlobOperationFailed("Blob read failed with status 404")
        return objects[url][0]

    monkeypatch.setattr(blob_storage, "upload_blob", fake_upload)
    monkeypatch.setattr(blob_storage, "delete_blob", fake_delete)
    monkeypatch.setattr(blob_storage, "fetch_blob", fake_fetch)
    return {"objects": objects, "deletes": deletes}


# ---------------------------------------------------------------------------
# Service-level limits
# ---------------------------------------------------------------------------


def test_prepare_photo_strips_metadata_and_respects_format():
    encoded, content_type, extension = profile_photo.prepare_photo(_jpeg_with_exif(), "image/jpeg")
    assert content_type == "image/jpeg" and extension == "jpg"

    image = Image.open(io.BytesIO(encoded))
    exif = image.getexif()
    assert 271 not in exif and 272 not in exif, "camera metadata must not survive re-encoding"


def test_prepare_photo_downscales_over_the_dimension_cap():
    wide = _jpeg_bytes(size=(2600, 900))
    encoded, _, _ = profile_photo.prepare_photo(wide, "image/jpeg")
    image = Image.open(io.BytesIO(encoded))
    assert max(image.size) <= 2048
    assert image.size[0] > image.size[1], "landscape aspect is preserved"


def test_prepare_photo_rejects_oversize_mismatch_and_non_images():
    with pytest.raises(profile_photo.PhotoRejected, match="too large"):
        profile_photo.prepare_photo(_png_bytes() + b"\x00" * 5_000_000, "image/png")
    with pytest.raises(profile_photo.PhotoRejected, match="matches its declared type"):
        profile_photo.prepare_photo(_png_bytes(), "image/jpeg")
    with pytest.raises(profile_photo.PhotoRejected, match="matches its declared type"):
        profile_photo.prepare_photo(b"<svg onload=alert(1)>", "image/png")
    # Magic bytes of a JPEG but not a decodable image (polyglot payload).
    with pytest.raises(profile_photo.PhotoRejected, match="could not be read"):
        profile_photo.prepare_photo(b"\xff\xd8\xff\xe0" + b"\x00" * 64, "image/jpeg")


# ---------------------------------------------------------------------------
# Self-service lifecycle
# ---------------------------------------------------------------------------


def test_self_upload_stores_photo_and_exposes_only_has_photo(client, db_session, blob_store):
    member = make_member(db_session, psn="PSN-P1")
    user = make_member_user(db_session, member)

    res = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/jpeg", "image_base64": _b64(_jpeg_with_exif())},
        headers=auth_headers(user),
    )

    assert res.status_code == 200, res.text
    body = res.json()
    assert body["has_photo"] is True
    assert "photo_url" not in body, "the blob URL must never be serialized to clients"

    me = client.get("/api/members/me", headers=auth_headers(user)).json()
    assert me["has_photo"] is True

    from app import models

    assert db_session.get(models.Member, member.id).photo_url.startswith(
        "https://blob.example.test/members/"
    )
    event = (
        db_session.query(models.AuditEvent)
        .filter(models.AuditEvent.event_type == "member.photo_uploaded")
        .first()
    )
    assert event is not None
    assert event.entity_id == str(member.id)
    assert event.new_values["photo_url"] == db_session.get(models.Member, member.id).photo_url


def test_upload_validations_reject_bad_payloads(client, db_session, blob_store):
    member = make_member(db_session, psn="PSN-P2")
    user = make_member_user(db_session, member)
    headers = auth_headers(user)

    res = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/svg+xml", "image_base64": _b64(b"<svg/>")},
        headers=headers,
    )
    assert res.status_code == 422  # schema allowlist

    res = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/png", "image_base64": "not-base64!!"},
        headers=headers,
    )
    assert res.status_code == 422

    res = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/jpeg", "image_base64": _b64(b"\xff\xd8\xff\xe0" + b"\x00" * 64)},
        headers=headers,
    )
    assert res.status_code == 400
    assert "could not be read" in res.json()["detail"]
    assert not blob_store["objects"]


def test_replace_deletes_previous_blob_and_delete_clears(client, db_session, blob_store):
    member = make_member(db_session, psn="PSN-P3")
    user = make_member_user(db_session, member)
    headers = auth_headers(user)

    first = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/png", "image_base64": _b64(_png_bytes())},
        headers=headers,
    )
    assert first.status_code == 200
    assert len(blob_store["objects"]) == 1
    stored_first = next(iter(blob_store["objects"]))

    second = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/jpeg", "image_base64": _b64(_jpeg_bytes())},
        headers=headers,
    )
    assert second.status_code == 200
    assert blob_store["deletes"] == [stored_first], "the replaced blob is cleaned up"

    res = client.delete("/api/members/me/photo", headers=headers)
    assert res.status_code == 200
    assert res.json()["has_photo"] is False
    assert len(blob_store["deletes"]) == 2

    # Deleting again is a no-op, not an error.
    res = client.delete("/api/members/me/photo", headers=headers)
    assert res.status_code == 200


def test_delete_keeps_record_when_storage_fails(client, db_session, monkeypatch):
    from app import blob_storage, models

    member = make_member(db_session, psn="PSN-P4")
    member.photo_url = "https://blob.example.test/members/x/photo-old.jpg"
    db_session.commit()
    user = make_member_user(db_session, member)

    def boom(url):
        raise blob_storage.BlobOperationFailed("Blob delete failed with status 500")

    monkeypatch.setattr(blob_storage, "delete_blob", boom)

    res = client.delete("/api/members/me/photo", headers=auth_headers(user))
    assert res.status_code == 502
    fresh = db_session.query(models.Member).filter(models.Member.id == member.id).first()
    assert fresh.photo_url == "https://blob.example.test/members/x/photo-old.jpg"


# ---------------------------------------------------------------------------
# Authenticated delivery
# ---------------------------------------------------------------------------


def _upload_photo(client, user, blob_store=None):
    res = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/jpeg", "image_base64": _b64(_jpeg_bytes())},
        headers=auth_headers(user),
    )
    assert res.status_code == 200
    return res.json()


def test_photo_delivery_is_authenticated_only(client, db_session, seed_permissions, blob_store):
    from app import models

    member_a = make_member(db_session, psn="PSN-PA")
    member_b = make_member(db_session, psn="PSN-PB")
    user_a = make_member_user(db_session, member_a)
    user_b = make_member_user(db_session, member_b)

    _upload_photo(client, user_a)

    # The owner can fetch the bytes.
    res = client.get(f"/api/members/{member_a.id}/photo", headers=auth_headers(user_a))
    assert res.status_code == 200
    assert res.headers["content-type"] == "image/jpeg"
    assert res.headers["cache-control"] == "no-store"
    assert Image.open(io.BytesIO(res.content)).size == (80, 60)

    # Another member cannot.
    res = client.get(f"/api/members/{member_a.id}/photo", headers=auth_headers(user_b))
    assert res.status_code == 403

    # An admin without member.view cannot, with it can.
    plain_admin = make_admin_user(db_session, username="photo_plain")
    res = client.get(f"/api/members/{member_a.id}/photo", headers=auth_headers(plain_admin))
    assert res.status_code == 403

    viewer = make_admin_user(db_session, username="photo_viewer")
    grant_permission(db_session, viewer, "member.view")
    res = client.get(f"/api/members/{member_a.id}/photo", headers=auth_headers(viewer))
    assert res.status_code == 200

    # No photo on file -> 404, not a blob fetch.
    res = client.get(f"/api/members/{member_b.id}/photo", headers=auth_headers(viewer))
    assert res.status_code == 404

    # Unauthenticated reads are refused outright.
    res = client.get(f"/api/members/{member_a.id}/photo")
    assert res.status_code == 401


def test_photo_fetch_failure_is_reported(client, db_session, blob_store):
    member = make_member(db_session, psn="PSN-PF")
    user = make_member_user(db_session, member)
    _upload_photo(client, user)

    # Drop the object behind the stored URL, as a dead CDN entry would.
    blob_store["objects"].clear()

    res = client.get(f"/api/members/{member.id}/photo", headers=auth_headers(user))
    assert res.status_code == 502


# ---------------------------------------------------------------------------
# Administrative lifecycle
# ---------------------------------------------------------------------------


def test_admin_replace_requires_permission_and_audits(client, db_session, seed_permissions, blob_store):
    from app import models

    member = make_member(db_session, psn="PSN-PX")
    target_user = make_member_user(db_session, member)

    admin = make_admin_user(db_session, username="photo_admin")
    res = client.put(
        f"/api/members/{member.id}/photo",
        json={"content_type": "image/png", "image_base64": _b64(_png_bytes())},
        headers=auth_headers(admin),
    )
    assert res.status_code == 403  # no member.update

    grant_permission(db_session, admin, "member.update")
    res = client.put(
        f"/api/members/{member.id}/photo",
        json={"content_type": "image/png", "image_base64": _b64(_png_bytes())},
        headers=auth_headers(admin),
    )
    assert res.status_code == 200
    assert res.json()["has_photo"] is True

    event = (
        db_session.query(models.AuditEvent)
        .filter(models.AuditEvent.event_type == "member.photo_uploaded")
        .order_by(models.AuditEvent.timestamp.desc())
        .first()
    )
    assert event is not None

    res = client.delete(f"/api/members/{member.id}/photo", headers=auth_headers(admin))
    assert res.status_code == 200
    assert res.json()["has_photo"] is False

    # The member themselves never loses anything: self-service still works.
    res = client.put(
        "/api/members/me/photo",
        json={"content_type": "image/jpeg", "image_base64": _b64(_jpeg_bytes())},
        headers=auth_headers(target_user),
    )
    assert res.status_code == 200


def test_conflicted_admin_cannot_change_photos(client, db_session, seed_permissions, blob_store):
    member = make_member(db_session, psn="PSN-PC")
    linked_admin = make_admin_user(db_session, username="photo_conflicted", member_id=member.id)
    grant_permission(db_session, linked_admin, "member.update")

    res = client.put(
        f"/api/members/{member.id}/photo",
        json={"content_type": "image/png", "image_base64": _b64(_png_bytes())},
        headers=auth_headers(linked_admin),
    )
    assert res.status_code == 409

    res = client.delete(f"/api/members/{member.id}/photo", headers=auth_headers(linked_admin))
    assert res.status_code == 409

    # A member-role account holds no permissions at all, so the admin
    # surface is closed to it even for its own record.
    other = make_member(db_session, psn="PSN-PD")
    other_user = make_member_user(db_session, other)
    res = client.put(
        f"/api/members/{member.id}/photo",
        json={"content_type": "image/png", "image_base64": _b64(_png_bytes())},
        headers=auth_headers(other_user),
    )
    assert res.status_code == 403


def test_has_photo_flows_into_next_of_kin_summary(client, db_session, seed_permissions, blob_store):
    from app import models

    member = make_member(db_session, psn="PSN-PN", name="Doe, Jane")
    kin = make_member(db_session, psn="PSN-PK", name="Doe, John")
    kin_user = make_member_user(db_session, kin)
    _upload_photo(client, kin_user)

    db_session.add(
        models.MemberRelationship(
            member_id=member.id,
            related_member_id=kin.id,
            relationship_type=models.RelationshipType.NEXT_OF_KIN,
            conflict_of_interest=True,
        )
    )
    db_session.commit()

    viewer = make_admin_user(db_session, username="photo_dir")
    grant_permission(db_session, viewer, "member.view")
    res = client.get(f"/api/members/{member.id}", headers=auth_headers(viewer))
    assert res.status_code == 200
    body = res.json()
    assert body["next_of_kin_is_member"] is True
    assert body["next_of_kin_member"]["has_photo"] is True
    assert "photo_url" not in body["next_of_kin_member"]
