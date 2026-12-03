# Клиенты-интеграторы и выпуск API-ключей (test/prod).

import streamlit as st

from services.backend import Backend


def render(backend: Backend) -> None:
    st.subheader("Клиенты")
    st.caption(
        "Внешний интегратор получает ключ test и/или prod. "
        "Ключ передаётся в `X-Api-Key` при `POST /streams` и `GET /events`."
    )

    with st.form("new_client"):
        name = st.text_input("Имя клиента", placeholder="ООО Ромашка")
        if st.form_submit_button("Создать клиента", type="primary"):
            result = backend.create_client(name)
            if isinstance(result, str):
                st.error(result)
            else:
                st.success(f"Клиент {result['name']} · `{result['client_id'][:8]}`")
                st.rerun()

    items = backend.clients()
    if not items:
        st.info("Клиентов пока нет")
        return

    labels = {item["client_id"]: f"{item['name']} · {item['client_id'][:8]}" for item in items}
    client_id = st.selectbox("Клиент", list(labels), format_func=lambda key: labels[key])
    chosen = next(item for item in items if item["client_id"] == client_id)
    st.code(chosen["client_id"], language=None)

    st.subheader("Ключи")
    with st.form("new_key"):
        environment = st.radio("Окружение", ("test", "prod"), horizontal=True)
        key_name = st.text_input("Подпись ключа", placeholder="mobile-bff")
        if st.form_submit_button("Выпустить ключ"):
            result = backend.create_key(client_id, environment, key_name)
            if isinstance(result, str):
                st.error(result)
            else:
                st.warning("Скопируйте ключ сейчас: повторно он не показывается.")
                st.code(result["api_key"], language=None)

    keys = backend.client_keys(client_id)
    if not keys:
        st.caption("Ключей пока нет")
        return

    for key in keys:
        revoked = key.get("revoked_at", 0) > 0
        status = "отозван" if revoked else "активен"
        cols = st.columns([4, 1])
        with cols[0]:
            st.markdown(
                f"`{key['key_prefix']}…` · **{key['environment']}** · {status}"
                + (f" · {key['name']}" if key.get("name") else "")
            )
        with cols[1]:
            if not revoked and st.button("Отозвать", key=f"revoke_{key['key_id']}"):
                error = backend.revoke_key(key["key_id"])
                if error:
                    st.error(error)
                else:
                    st.rerun()
