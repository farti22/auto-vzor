# Клиенты и ключи: таблица, создание и выпуск в модалках.

import pandas as pd
import streamlit as st

from services.backend import Backend
from utils.clock import format_ts


def _when(ts: float) -> str:
    return format_ts(ts, "%d.%m.%Y %H:%M")


def _duration(seconds: float) -> str:
    total = max(0, int(float(seconds)))
    if total < 60:
        return f"{total} с"
    minutes, _sec = divmod(total, 60)
    if minutes < 60:
        return f"{minutes} мин"
    hours, minutes = divmod(minutes, 60)
    if minutes:
        return f"{hours} ч {minutes} мин"
    return f"{hours} ч"


def _spent(backend: Backend) -> dict[str, float]:
    data = backend.overview()
    if not data:
        return {}
    return {row["client_id"]: float(row["seconds"]) for row in data["clients"]}


def render(backend: Backend) -> None:
    st.caption("Клиенты внешнего API")
    if st.button("Создать клиента", type="primary"):
        st.session_state.pop("new_client_name", None)
        _create_client(backend)

    items = backend.clients()
    items.sort(key=lambda item: item["client_id"] != "demo")
    if not items:
        st.info("Клиентов пока нет")
        return

    spent = _spent(backend)
    frame = pd.DataFrame(
        {
            "Имя": [item["name"] for item in items],
            "Время": [_duration(spent.get(item["client_id"], 0)) for item in items],
            "ID": [item["client_id"][:8] for item in items],
            "Статус": ["отключён" if item.get("disabled_at") else "активен" for item in items],
        }
    )
    picked = st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key="clients_table",
    )
    rows = picked.selection.rows
    if not rows or rows[0] >= len(items):
        st.caption("Выберите строку, чтобы открыть ключи клиента.")
        return
    _keys(backend, items[rows[0]])


@st.dialog("Создать клиента")
def _create_client(backend: Backend) -> None:
    st.text_input("Имя клиента", placeholder="ООО Ромашка", key="new_client_name")
    if not st.button("Создать", type="primary"):
        return
    result = backend.create_client(st.session_state.get("new_client_name", ""))
    if isinstance(result, str):
        st.error(result)
        return
    st.session_state.pop("new_client_name", None)
    st.session_state.pop("clients_table", None)
    st.rerun()


def _keys(backend: Backend, client: dict) -> None:
    if client["client_id"] == "demo":
        st.subheader(client["name"])
        st.caption("Время запусков со страницы «Демо».")
        return
    disabled = bool(client.get("disabled_at"))
    title, action = st.columns([4, 1])
    with title:
        st.subheader(client["name"])
    with action:
        label = "Включить" if disabled else "Отключить"
        if st.button(label, key=f"toggle_{client['client_id']}"):
            error = backend.set_client_enabled(client["client_id"], disabled)
            if error:
                st.error(error)
            else:
                st.rerun()
    st.code(client["client_id"], language=None)
    if disabled:
        st.caption("Ключи этого клиента не принимаются.")
    elif st.button("Выпустить ключ"):
        st.session_state.pop("issued_key", None)
        st.session_state.pop("key_error", None)
        _issue_key(backend, client["client_id"])

    keys = backend.client_keys(client["client_id"])
    if not keys:
        st.caption("Ключей пока нет")
        return

    frame = pd.DataFrame(
        {
            "Префикс": [f"{key['key_prefix']}…" for key in keys],
            "Подпись": [key.get("name") or "" for key in keys],
            "Статус": ["отозван" if key.get("revoked_at", 0) > 0 else "активен" for key in keys],
            "Создан": [_when(key["created_at"]) for key in keys],
        }
    )
    picked = st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=f"keys_{client['client_id']}",
    )
    selected = picked.selection.rows
    if not selected or selected[0] >= len(keys):
        return
    key = keys[selected[0]]
    if key.get("revoked_at", 0) > 0:
        return
    if st.button("Отозвать", key=f"revoke_{key['key_id']}"):
        error = backend.revoke_key(key["key_id"])
        if error:
            st.error(error)
        else:
            st.rerun()


@st.dialog("Выпустить ключ")
def _issue_key(backend: Backend, client_id: str) -> None:
    def _create() -> None:
        result = backend.create_key(client_id, st.session_state.get("key_name", ""))
        if isinstance(result, str):
            st.session_state["key_error"] = result
            return
        st.session_state.pop("key_error", None)
        st.session_state["issued_key"] = result["api_key"]

    issued = st.session_state.get("issued_key")
    if issued:
        st.warning("Скопируйте ключ сейчас: повторно он не показывается.")
        st.code(issued, language=None)
        if st.button("Готово", type="primary"):
            st.session_state.pop("issued_key", None)
            st.rerun()
        return

    if error := st.session_state.get("key_error"):
        st.error(error)
    st.text_input("Подпись ключа", placeholder="mobile-bff", key="key_name")
    st.button("Выпустить", type="primary", on_click=_create)
