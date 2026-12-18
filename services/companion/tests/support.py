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
