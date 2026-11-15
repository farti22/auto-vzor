# Статус полосы из последнего DetectionResult.

import streamlit as st


def corridor_banner(data: dict | None) -> None:
    if not data:
        st.info("Ожидание первого кадра от детектора…")
        return
    if not data.get("corridor_ready", False):
        st.warning("Ищем свою полосу. Предупреждения появятся, когда линии найдутся.")
        return
    st.caption("Полоса между линиями разметки.")
