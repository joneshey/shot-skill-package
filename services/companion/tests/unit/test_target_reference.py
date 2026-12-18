import hashlib
from pathlib import Path

from PIL import Image

from tests.support import make_photo


def _write_reference(path: Path, size: tuple[int, int] = (1600, 800)) -> str:
    Image.new("RGB", size, (120, 130, 140)).save(path, format="PNG")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _create_session(client, headers) -> str:
    response = client.post("/v1/sessions", json={"name": "target-test"}, headers=headers)
    assert response.status_code == 201
    session_id = response.json()["session_id"]
    response = client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0)]},
        headers=headers,
    )
    assert response.status_code == 200
    return session_id


def test_target_reference_image_is_hashed_and_previewed(
    client, auth_headers, settings, tmp_path
) -> None:
    session_id = _create_session(client, auth_headers)
    reference = tmp_path / "reference.png"
    expected_sha = _write_reference(reference)

    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "reference_image_path": str(reference),
            "constraints": ["natural skin"],
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    target = response.json()
    assert target["reference_image_sha256"] == expected_sha
    assert target["reference_image_path"] == str(reference)
    assert target["reference_preview_path"] == f"references/{target['target_id']}.jpg"

    preview_path = (
        settings.workspace_dir / "sessions" / session_id / target["reference_preview_path"]
    )
    assert preview_path.is_file()
    with Image.open(preview_path) as image:
        assert image.format == "JPEG"
        assert max(image.size) <= 1024
        assert image.size == (1024, 512)


def test_target_reference_rejects_bad_inputs_without_creating_target(
    client, auth_headers, settings, tmp_path
) -> None:
    session_id = _create_session(client, auth_headers)
    session_dir = settings.workspace_dir / "sessions" / session_id

    def post_target(payload: dict):
        return client.post(
            f"/v1/sessions/{session_id}/target", json=payload, headers=auth_headers
        )

    missing = post_target({"reference_image_path": str(tmp_path / "missing.png")})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "validation_failed"

    corrupt_path = tmp_path / "corrupt.jpg"
    corrupt_path.write_text("not an image", encoding="utf-8")
    corrupt = post_target({"reference_image_path": str(corrupt_path)})
    assert corrupt.status_code == 422
    assert corrupt.json()["error"]["code"] == "validation_failed"

    reference = tmp_path / "reference.png"
    expected_sha = _write_reference(reference)
    mismatch = post_target(
        {
            "reference_image_path": str(reference),
            "reference_image_sha256": "0" * 64,
        }
    )
    assert mismatch.status_code == 422
    assert "sha256" in mismatch.json()["error"]["message"].lower()

    sha_only = post_target({"reference_image_sha256": expected_sha})
    assert sha_only.status_code == 422

    empty = post_target({"reference_image_sha256": None, "constraints": []})
    assert empty.status_code == 422
    assert not (session_dir / "target.json").exists()
    assert not (session_dir / "references").exists()


def test_target_accepts_matching_sha_and_allows_sampling_state(
    client, auth_headers, tmp_path
) -> None:
    session_id = _create_session(client, auth_headers)
    assert (
        client.post(f"/v1/sessions/{session_id}/sampling", headers=auth_headers).status_code
        == 200
    )

    reference = tmp_path / "ref.png"
    expected_sha = _write_reference(reference, (320, 240))
    response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "reference_image_path": str(reference),
            "reference_image_sha256": expected_sha,
            "theme_description": "muted portrait",
        },
        headers=auth_headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["reference_image_sha256"] == expected_sha
