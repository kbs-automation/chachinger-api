"""Restore fields: active_play_id on session, click_cap on play state."""

from tests.helpers import API, begin_suggested_play, new_session, register


async def test_session_and_play_restore_fields(client) -> None:
    headers = await register(client)
    session = await new_session(client, headers)
    play = await begin_suggested_play(client, headers, session)
    session_id = session["session_id"]
    play_id = play["play_id"]

    sess = await client.get(f"{API}/sessions/{session_id}", headers=headers)
    assert sess.status_code == 200, sess.text
    body = sess.json()
    assert body["active_play_id"] == play_id
    assert body["status"] == "active"

    listed = await client.get(f"{API}/sessions?status=active", headers=headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    assert any(i["id"] == session_id and i["active_play_id"] == play_id for i in items)

    play_state = await client.get(f"{API}/plays/{play_id}", headers=headers)
    assert play_state.status_code == 200, play_state.text
    ps = play_state.json()
    assert "click_cap" in ps
    assert ps["click_cap"] == play["click_cap"]
    assert "click_number" not in ps
    assert "total_clicks" not in ps
    assert ps.get("pending_checkpoint") is None
