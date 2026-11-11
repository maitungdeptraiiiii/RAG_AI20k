"""Verify the contact form submits separately and discards its one-time token."""

from streamlit.testing.v1 import AppTest


def test_contact_form_saves_contact_and_removes_token_after_submit():
    app = AppTest.from_string("""
import streamlit as st
from ui.tab_chat import _render_assistant

class Client:
    def set_contact(self, review_id, token, contact):
        st.session_state["submitted"] = (review_id, token, contact)

msg = st.session_state.setdefault("message", {
    "answer": "Đã tạo bản nháp", "behavior": "clarify", "citations": [], "context": [],
    "actions": [{"kind": "contact_form", "review_id": "rv-fixture", "token": "once"}],
})
_render_assistant(msg, False, Client())
""")
    app.run()
    assert not app.exception
    app.text_input[0].set_value("Fixture")
    app.text_input[1].set_value("0912345678")
    app.button[0].click().run()
    assert not app.exception
    assert app.session_state["submitted"] == (
        "rv-fixture",
        "once",
        {"name": "Fixture", "phone": "0912345678"},
    )
    action = app.session_state["message"]["actions"][0]
    assert action["contact_received"] and "token" not in action
