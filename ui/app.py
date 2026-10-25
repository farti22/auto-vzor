# Точка входа UI: переключатель режима (пользак/дев) и общая сессия.

import uuid

import streamlit as st

from services.backend import Backend
from views import developer, user

st.set_page_config(page_title="АвтоВзор")
st.title("АвтоВзор")

mode = st.sidebar.radio("Режим", ("Пользователь", "Разработчик"))
session_id = st.session_state.setdefault("session_id", uuid.uuid4().hex)
backend = Backend()
models = backend.models()

if mode == "Пользователь":
    user.render(backend, session_id, models)
else:
    developer.render(backend, session_id, models)
