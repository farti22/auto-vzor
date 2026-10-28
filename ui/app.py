# Референсный клиент. Водитель: ?session= или SESSION_ID. Иначе админ.

import streamlit as st

from core.config import SESSION_ID
from services.backend import Backend
from views import admin, output

st.set_page_config(page_title="АвтоВзор")
st.title("АвтоВзор")

backend = Backend()
session_id = st.query_params.get("session") or SESSION_ID

if session_id:
    output.render(backend, session_id)
else:
    admin.render(backend)
