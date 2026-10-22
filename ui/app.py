import os
import uuid

import requests
import streamlit as st

DETECTOR_URL = os.environ["DETECTOR_URL"]
ANALYZER_URL = os.environ["ANALYZER_URL"]

st.title("АвтоВзор")

session_id = st.session_state.setdefault("session_id", uuid.uuid4().hex)
model = st.selectbox("Модель", requests.get(f"{DETECTOR_URL}/models", timeout=5).json())
frame = st.file_uploader("Кадр", type=["jpg", "jpeg", "png"])

if not model:
    st.warning("Модели ещё не подключены")
elif frame:
    st.image(frame)
    result = requests.post(
        f"{DETECTOR_URL}/detect",
        files={"frame": frame.getvalue()},
        data={"session_id": session_id, "frame_id": 0, "model": model},
        timeout=30,
    ).json()
    events = requests.post(f"{ANALYZER_URL}/frames", json=result, timeout=5).json()
    st.subheader("Детекции")
    st.json(result)
    st.subheader("События")
    st.json(events)
