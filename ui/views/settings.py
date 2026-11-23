# Форма настроек: генерируется из реестра, который отдаёт server.
# UI не знает про конкретные параметры. Новый ключ из contracts/settings.py
# появится в форме сам. Дефолты живут в реестре (код), в БД только перекрытия;
# откат = удаление строки, дальше читатели сами берут дефолт.

import streamlit as st

from services.backend import Backend


def _field(item: dict) -> None:
    key = item["key"]
    widget_key = f"sett_{key}"
    default = item["default"]
    if widget_key not in st.session_state:
        st.session_state[widget_key] = item["current"]
    overridden = st.session_state[widget_key] != default
    label = f"{item['ru_name']} · `{key}`" + (" ●" if overridden else "")
    field, reset = st.columns([5, 1])
    with field:
        if item["type"] == "bool":
            st.checkbox(label, key=widget_key)
        elif item["type"] == "int":
            st.number_input(
                label,
                min_value=item["min"],
                max_value=item["max"],
                step=1,
                key=widget_key,
            )
        elif item["type"] == "float":
            st.number_input(
                label,
                min_value=item["min"],
                max_value=item["max"],
                step=0.01,
                format="%.2f",
                key=widget_key,
            )
        else:
            st.text_input(label, key=widget_key)
    with reset:
        if overridden:
            st.button("↺", key=f"rollback_{key}", help=f"Вернуть дефолт: {default}")
    st.caption(f"{item['description']} Дефолт: {default}.")


def render(backend: Backend) -> None:
    items = backend.settings()
    if not items:
        st.warning("Server не отдал реестр настроек")
        return

    # Кнопка ↺ роняет скрипт; на этой перезагрузке подставляем в виджет
    # дефолт до его создания. Сохранение отдельной кнопкой ниже.
    for item in items:
        if st.session_state.pop(f"rollback_{item['key']}", None):
            st.session_state[f"sett_{item['key']}"] = item["default"]
    for key, value in st.session_state.pop("settings_pending", {}).items():
        st.session_state[key] = value

    groups: list[tuple[str, list[dict]]] = []
    for item in items:
        group = item.get("group") or item["key"].split(".")[0]
        if not groups or groups[-1][0] != group:
            groups.append((group, []))
        groups[-1][1].append(item)
    for group, group_items in groups:
        st.markdown(f"**{group}**")
        for index in range(0, len(group_items), 2):
            row = group_items[index : index + 2]
            for col, item in zip(st.columns(2), row):
                with col:
                    _field(item)

    if st.button("Сохранить", type="primary"):
        payload = {item["key"]: st.session_state[f"sett_{item['key']}"] for item in items}
        result = backend.save_settings(payload)
        if isinstance(result, str):
            st.error(result)
        else:
            st.success("Сохранено. Применится в течение ~1 с (кеш читателей).")
    if st.button("Сбросить всё к дефолту"):
        result = backend.reset_settings()
        if isinstance(result, str):
            st.error(result)
        else:
            st.session_state["settings_pending"] = {
                f"sett_{item['key']}": item["current"] for item in result
            }
            st.rerun()
