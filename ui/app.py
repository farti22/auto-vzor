import os
import uuid
from pathlib import Path

import requests
import streamlit as st

DETECTOR_URL = os.environ["DETECTOR_URL"]
ANALYZER_URL = os.environ["ANALYZER_URL"]
DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
VIDEO_SUFFIXES = {".mp4", ".avi", ".mkv", ".webm", ".mov"}

st.title("АвтоВзор")

session_id = st.session_state.setdefault("session_id", uuid.uuid4().hex)
model_options = requests.get(f"{DETECTOR_URL}/models", timeout=5).json()
model = st.selectbox("Модель", model_options)
uploaded = st.file_uploader("Видео", type=[s.lstrip(".") for s in VIDEO_SUFFIXES])

video = None
if uploaded:
    path = DATA_DIR / Path(uploaded.name).name
    path.write_bytes(uploaded.getbuffer())
    video = path.name
    st.video(str(path))

if not model_options:
    st.warning("Модели ещё не подключены")
elif not video:
    st.info("Загрузите видео — оно сохранится и начнётся разбор")
elif st.button("Разобрать"):
    requests.post(
        f"{DETECTOR_URL}/sessions",
        json={"session_id": session_id, "source": "file", "video": video, "model": model},
        timeout=30,
    ).raise_for_status()

result = requests.get(f"{DETECTOR_URL}/sessions/{session_id}", timeout=5)
events = requests.get(
    f"{ANALYZER_URL}/events",
    params={"session_id": session_id},
    timeout=5,
).json()

if result.ok:
    st.subheader("Детекции")
    st.json(result.json())

st.subheader("События")
st.json(events)
