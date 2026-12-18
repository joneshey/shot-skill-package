import hashlib

from PIL import Image

from tests.support import make_photo, make_snapshot, policy_payload, upload_preview


def _write_reference(path) -> str:
    Image.new("RGB", (2000, 1000), (120, 130, 140)).save(path, format="PNG")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_fake_plugin_single_photo_proofing_flow(
    client, auth_headers, settings, tmp_path
) -> None:
    # 1. 插件侧：创建会话、导入照片、进入 sampling、提交参考图目标
    session = client.post("/v1/sessions", json={"name": "m1-offline"}, headers=auth_headers)
    assert session.status_code == 201
    session_id = session.json()["session_id"]
    assert client.post(
        f"/v1/sessions/{session_id}/photos",
        json={"photos": [make_photo("p1", 0), make_photo("p2", 1)]},
        headers=auth_headers,
    ).status_code == 200
    assert client.post(
        f"/v1/sessions/{session_id}/sampling", headers=auth_headers
    ).status_code == 200

    reference = tmp_path / "reference.png"
    reference_sha = _write_reference(reference)
    target_response = client.post(
        f"/v1/sessions/{session_id}/target",
        json={
            "theme_description": "warm natural portrait",
            "reference_image_path": str(reference),
            "constraints": ["protect highlights", "low saturation"],
        },
        headers=auth_headers,
    )
    assert target_response.status_code == 201, target_response.text
    target = target_response.json()
    assert target["reference_image_sha256"] == reference_sha
    session_dir = settings.workspace_dir / "sessions" / session_id
    assert (session_dir / target["reference_preview_path"]).is_file()

    policy = policy_payload()
    policy_response = client.put(
        f"/v1/sessions/{session_id}/parameter-policy",
        json=policy,
        headers=auth_headers,
    )
    assert policy_response.status_code == 200, policy_response.text

    # 2. 假 LR 读取修前参数并上传修前预览
    before_fields = {"Exposure2012": 0.5, "Contrast2012": 0, "Saturation": 0}
    before_snapshot = make_snapshot("p1", before_fields)
    assert client.put(
        f"/v1/sessions/{session_id}/photos/p1/develop-state",
        json=before_snapshot,
        headers=auth_headers,
    ).status_code == 200
    before_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        before_snapshot["settings_fingerprint"],
        (210, 210, 210),
    )
    before_preview_id = before_preview["preview"]["preview_id"]

    # 3. 请求 Agent 建议，服务端返回受策略限制的确定性建议
    proposal_response = client.post(
        f"/v1/sessions/{session_id}/proofing/proposals",
        json={"photo_key": "p1", "preview_id": before_preview_id},
        headers=auth_headers,
    )
    assert proposal_response.status_code == 201, proposal_response.text
    proposal = proposal_response.json()
    suggestions = {item["field"]: item["value"] for item in proposal["suggestions"]}
    assert suggestions == {"Exposure2012": 0.25, "Saturation": -10}

    # 4. 假插件“应用”建议：不碰 LR SDK，只更新本地字段并模拟 readback/预览
    after_fields = dict(before_fields)
    after_fields.update(suggestions)
    after_snapshot = make_snapshot("p1", after_fields)
    after_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        after_snapshot["settings_fingerprint"],
        (190, 190, 190),
    )
    after_preview_id = after_preview["preview"]["preview_id"]

    round1_response = client.post(
        f"/v1/sessions/{session_id}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "agent",
            "proposal_id": proposal["proposal_id"],
            "before_develop": before_snapshot,
            "after_develop": after_snapshot,
            "before_preview_id": before_preview_id,
            "after_preview_id": after_preview_id,
            "restore_point": {
                "kind": "lr_snapshot",
                "ref": "snap-round-1",
                "before_values": before_fields,
            },
        },
        headers=auth_headers,
    )
    assert round1_response.status_code == 201, round1_response.text
    round1 = round1_response.json()
    assert all(item["matched"] is True for item in round1["readback_diffs"])

    # 5. 人工第二轮调整对比度
    manual_fields = dict(after_fields)
    manual_fields["Contrast2012"] = 12
    manual_snapshot = make_snapshot("p1", manual_fields)
    manual_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        manual_snapshot["settings_fingerprint"],
        (170, 170, 170),
    )
    round2_response = client.post(
        f"/v1/sessions/{session_id}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "manual",
            "before_develop": after_snapshot,
            "after_develop": manual_snapshot,
            "before_preview_id": after_preview_id,
            "after_preview_id": manual_preview["preview"]["preview_id"],
        },
        headers=auth_headers,
    )
    assert round2_response.status_code == 201, round2_response.text
    round2 = round2_response.json()
    assert round2["round_number"] == 2

    # 6. 假插件模拟回退到第二轮之前，上传回退后的预览
    restore_preview = upload_preview(
        client,
        auth_headers,
        session_id,
        "p1",
        after_snapshot["settings_fingerprint"],
        (190, 190, 190),
    )
    round3_response = client.post(
        f"/v1/sessions/{session_id}/proofing/rounds",
        json={
            "photo_key": "p1",
            "kind": "restore",
            "restored_round_id": round2["round_id"],
            "before_develop": manual_snapshot,
            "after_develop": after_snapshot,
            "before_preview_id": manual_preview["preview"]["preview_id"],
            "after_preview_id": restore_preview["preview"]["preview_id"],
        },
        headers=auth_headers,
    )
    assert round3_response.status_code == 201, round3_response.text
    round3 = round3_response.json()
    assert round3["round_number"] == 3

    # 7. 人工确认 Style Master
    confirm = client.post(
        f"/v1/sessions/{session_id}/proofing/masters/confirm",
        json={
            "photo_key": "p1",
            "confirmed_by": "offline-tester",
            "agent_info": {"note": "offline fake plugin flow"},
        },
        headers=auth_headers,
    )
    assert confirm.status_code == 201, confirm.text
    master = confirm.json()
    assert master["before_preview"]["preview_id"] == before_preview_id
    assert master["after_preview"]["preview_id"] == restore_preview["preview"]["preview_id"]
    assert (
        master["confirmed_develop"]["settings_fingerprint"]
        == after_snapshot["settings_fingerprint"]
    )
    assert master["parameter_policy"]["rules"][0]["field"] == "Exposure2012"
    assert master["parameter_policy"]["rules"][0]["minimum"] == -5.0
    assert master["parameter_policy"]["rules"][3]["classification"] == "forbidden"
    audit = master["agent_info"]["proofing"]
    assert audit["round_ids"] == [
        round1["round_id"],
        round2["round_id"],
        round3["round_id"],
    ]
    assert audit["round_count"] == 3
    assert audit["proposal_ids"] == [proposal["proposal_id"]]
    assert audit["providers"][0]["provider_id"] == "rules"

    final_session = client.get(
        f"/v1/sessions/{session_id}", headers=auth_headers
    ).json()
    assert final_session["state"] == "master_confirmed"
    assert final_session["current_master_ref"]["master_id"] == master["master_id"]

    # 8. 离线产物可核对
    assert (session_dir / "proposals" / f"{proposal['proposal_id']}.json").is_file()
    for round_record in (round1, round2, round3):
        assert (
            session_dir / "proofing" / f"{round_record['round_id']}.json"
        ).is_file()
    assert (
        session_dir / "master" / master["master_id"] / "1.json"
    ).is_file()
    assert len(list((session_dir / "references").glob("*.jpg"))) == 1
    assert not any(
        path.suffix.lower() in {".cr3", ".cr2", ".arw", ".png"}
        for path in session_dir.rglob("*")
        if path.is_file()
    )
