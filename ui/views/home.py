# Главная: сводка по системе. Пока заглушка под дашборды и KPI.

import streamlit as st

from services.backend import Backend


def render(backend: Backend) -> None:
    st.subheader("Главная")
    st.caption("Сводка по работе системы: активные сессии, события, нагрузка клиентов.")

    sessions = backend.sessions()
    active = len(sessions)
    clients = backend.clients()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Активные сессии", active)
    c2.metric("Клиенты", len(clients))
    c3.metric("События / мин", "—")
    c4.metric("p95 пайплайна, мс", "—")

    st.info(
        "Дашборды в разработке: здесь появятся KPI по сессиям, событиям ADAS, "
        "расходу клиентов (test/prod) и здоровью сервисов."
    )

    st.markdown("**Планируемые блоки**")
    st.markdown(
        """
- статус сервисов (detector / analyzer / server / MediaMTX)
- лента последних предупреждений
- нагрузка по клиентам и окружениям
- краткий FPS / задержка выхода
"""
    )

    if active:
        st.markdown("**Сейчас в работе**")
        for session in sessions[:8]:
            label = session.get("car_id") or session["session_id"][:8]
            st.caption(f"· {label} · {session.get('source', '?')} · {session.get('model', '')}")
