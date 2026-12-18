from typing import Any

from lr_style_companion.domain.policies import compute_settings_fingerprint


def make_photo(photo_key: str, group_order: int) -> dict[str, Any]:
    return {
        "photo_key": photo_key,
        "lr_uuid": f"uuid-{photo_key}",
        "copy_name": None,
        "file_name": f"{photo_key}.CR3",
        "capture_time": "2026-12-18T10:00:00+00:00",
        "group_order": group_order,
        "original_path": f"/photos/{photo_key}.CR3",
    }


def make_snapshot(photo_key: str, fields: dict[str, Any]) -> dict[str, Any]:
    return {
        "photo_key": photo_key,
        "lr_version": "14.3",
        "captured_at": "2026-12-18T10:05:00+00:00",
        "raw_settings": fields,
        "normalized_fields": fields,
        "unknown_fields": [],
        "settings_fingerprint": compute_settings_fingerprint(fields),
    }


import io
from PIL import Image


def make_jpeg(color: tuple[int, int, int], size: tuple[int, int] = (16, 16)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def policy_payload() -> dict[str, Any]:
    return {
        "rules": [
            {"field": "Exposure2012", "classification": "adaptive", "value_type": "number", "minimum": -5.0, "maximum": 5.0},
            {"field": "Contrast2012", "classification": "shared", "value_type": "int", "minimum": -100, "maximum": 100},
            {"field": "Saturation", "classification": "shared", "value_type": "int", "minimum": -100, "maximum": 100},
            {"field": "MaskGroupBasedCorrections", "classification": "forbidden", "value_type": "string"},
        ]
    }


def upload_preview(client, headers, session_id, photo_key, fingerprint, color) -> dict[str, Any]:
    response = client.post(
        f"/v1/sessions/{session_id}/previews",
        headers=headers,
        data={"photo_key": photo_key, "settings_fingerprint": fingerprint},
        files={"file": ("preview.jpg", make_jpeg(color), "image/jpeg")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def setup_confirmed_session(client, headers, *, extra_photos: int = 0) -> dict[str, Any]:
    response = client.post("/v1/sessions", json={"name": "test"}, headers=headers)
    assert response.status_code == 201, response.text
    session_id = response.json()["session_id"]
    photos = [make_photo("p1", 0), make_photo("p2", 1)]
    photos.extend(make_photo(f"p{i}", i) for i in range(3, 3 + extra_photos))
    response = client.post(f"/v1/sessions/{session_id}/photos", json={"photos": photos}, headers=headers)
    assert response.status_code == 200, response.text
    assert client.post(f"/v1/sessions/{session_id}/sampling", headers=headers).status_code == 200
    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={"theme_description": "warm natural portrait", "constraints": ["natural skin"]},
        headers=headers,
    )
    assert response.status_code == 201, response.text

    before_fields = {"Exposure2012": 0.2, "Contrast2012": 0}
    after_fields = {"Exposure2012": 0.6, "Contrast2012": 12}
    before_snapshot = make_snapshot("p1", before_fields)
    after_snapshot = make_snapshot("p1", after_fields)
    response = client.put(f"/v1/sessions/{session_id}/photos/p1/develop-state", json=before_snapshot, headers=headers)
    assert response.status_code == 200, response.text
    before = upload_preview(client, headers, session_id, "p1", before_snapshot["settings_fingerprint"], (40, 40, 40))
    response = client.put(f"/v1/sessions/{session_id}/photos/p1/develop-state", json=after_snapshot, headers=headers)
    assert response.status_code == 200, response.text
    after = upload_preview(client, headers, session_id, "p1", after_snapshot["settings_fingerprint"], (180, 180, 180))

    others: dict[str, dict[str, str]] = {}
    for index, key in enumerate(["p2"] + [f"p{i}" for i in range(3, 3 + extra_photos)]):
        fields = {"Exposure2012": 0.2 + 0.1 * index, "Contrast2012": 0}
        snapshot = make_snapshot(key, fields)
        response = client.put(f"/v1/sessions/{session_id}/photos/{key}/develop-state", json=snapshot, headers=headers)
        assert response.status_code == 200, response.text
        preview = upload_preview(client, headers, session_id, key, snapshot["settings_fingerprint"], (160, 160, 160))
        others[key] = {"fingerprint": snapshot["settings_fingerprint"], "preview_id": preview["preview"]["preview_id"]}

    response = client.post(
        f"/v1/sessions/{session_id}/masters/confirm",
        headers=headers,
        json={
            "photo_key": "p1",
            "before_preview_id": before["preview"]["preview_id"],
            "after_preview_id": after["preview"]["preview_id"],
            "parameter_policy": policy_payload(),
            "confirmed_by": "tester",
            "agent_info": {"provider": "manual", "version": "test"},
        },
    )
    assert response.status_code == 201, response.text
    return {
        "session_id": session_id,
        "master": response.json(),
        "before_preview_id": before["preview"]["preview_id"],
        "after_preview_id": after["preview"]["preview_id"],
        "before_fingerprint": before_snapshot["settings_fingerprint"],
        "after_fingerprint": after_snapshot["settings_fingerprint"],
        "after_histogram": after["histogram"],
        "others": others,
    }


def plan_draft(ctx, items=None) -> dict[str, Any]:
    if items is None:
        items = [
            {
                "photo_key": key,
                "baseline_fingerprint": info["fingerprint"],
                "actions": [
                    {"field": "Exposure2012", "value": 0.5, "source": "adaptive", "reason": "match master exposure"},
                    {"field": "Contrast2012", "value": 12, "source": "shared", "reason": "master style"},
                ],
            }
            for key, info in ctx["others"].items()
        ]
    return {
        "master_id": ctx["master"]["master_id"],
        "master_revision": ctx["master"]["revision"],
        "excluded_fields": ["MaskGroupBasedCorrections"],
        "items": items,
    }


def create_confirmed_plan(client, headers, ctx, items=None) -> dict[str, Any]:
    draft = plan_draft(ctx, items)
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/validate",
        json=draft,
        headers=headers,
    )
    assert response.status_code == 201, response.text
    plan = response.json()
    response = client.post(
        f"/v1/sessions/{ctx['session_id']}/plans/{plan['plan_id']}/confirm",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def receipt_payload(
    photo_key: str,
    requested_actions: list[dict[str, Any]],
    readback_actions: list[dict[str, Any]],
    *,
    status: str = "applied",
    restore_point: bool = True,
    error_code: str | None = None,
) -> dict[str, Any]:
    return {
        "photo_key": photo_key,
        "restore_point": (
            {"kind": "lr_snapshot", "ref": f"snap-{photo_key}", "before_values": {"Exposure2012": 0.2}}
            if restore_point
            else None
        ),
        "requested_actions": requested_actions,
        "readback_actions": readback_actions,
        "status": status,
        "error_code": error_code,
        "error_message": None,
        "adapter_path": "applyDevelopSettings",
        "started_at": "2026-12-18T10:10:00+00:00",
        "finished_at": "2026-12-18T10:10:01+00:00",
    }


def apply_plan_and_upload_after_preview(
    client,
    headers,
    ctx,
    plan,
    *,
    color: tuple[int, int, int] = (180, 180, 180),
) -> dict[str, Any]:
    session_id = ctx["session_id"]
    requested = [
        {"field": "Exposure2012", "value": 0.5},
        {"field": "Contrast2012", "value": 12},
    ]
    response = client.post(
        f"/v1/sessions/{session_id}/plans/{plan['plan_id']}/receipts",
        json=receipt_payload("p2", requested, requested),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    receipt_response = response
    snapshot = make_snapshot("p2", {"Exposure2012": 0.5, "Contrast2012": 12})
    response = client.put(
        f"/v1/sessions/{session_id}/photos/p2/develop-state",
        json=snapshot,
        headers=headers,
    )
    assert response.status_code == 200, response.text
    preview = upload_preview(client, headers, session_id, "p2", snapshot["settings_fingerprint"], color)
    return {
        "receipt": receipt_response.json(),
        "preview": preview,
        "snapshot": snapshot,
    }
