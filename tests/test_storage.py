"""Chat persistence: text + image attachments survive a reload."""

from llm_edge_runtime.storage import ChatStore


def test_message_images_roundtrip(tmp_path):
    store = ChatStore(str(tmp_path / "edge.db"))
    chat_id = store.create_chat("Images")
    data_url = "data:image/png;base64,iVBORw0KGgo="
    store.add_message(chat_id, "user", "look at this", images=[data_url])
    store.add_message(chat_id, "assistant", "seen")

    messages = store.get_messages(chat_id)
    assert messages[0]["images"] == [data_url]
    assert messages[0]["content"] == "look at this"
    assert "images" not in messages[1]
    store.close()


def test_messages_without_images_stay_lean(tmp_path):
    store = ChatStore(str(tmp_path / "edge.db"))
    chat_id = store.create_chat("Text")
    store.add_message(chat_id, "user", "hello")
    assert store.get_messages(chat_id)[0].get("images") is None
    store.close()

def test_prune_empty_placeholder_chats(tmp_path):
    store = ChatStore(str(tmp_path / "prune.db"))
    keep = store.create_chat("Kept")
    store.add_message(keep, "user", "hello")
    empty1 = store.create_chat("New Chat")
    empty2 = store.create_chat("")
    real_empty_named = store.create_chat("Berlin Launch")
    assert store.prune_empty_chats() == 2
    ids = [c["id"] for c in store.list_chats()]
    assert keep in ids and real_empty_named in ids
    assert empty1 not in ids and empty2 not in ids
    # keep_id is never pruned
    keep2 = store.create_chat("New Chat")
    assert store.prune_empty_chats(keep_id=keep2) == 0
