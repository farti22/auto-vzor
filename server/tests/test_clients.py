# Удаление клиента и ключа сразу закрывает доступ.
# Запуск: PYTHONPATH=server:. python server/tests/test_clients.py

import os
import unittest

os.environ.setdefault("DETECTOR_URL", "http://detector:8000")
os.environ.setdefault("ANALYZER_URL", "http://analyzer:8000")
os.environ.setdefault("DATA_DIR", "/tmp")
os.environ.setdefault("DEMO_API_KEY", "key_demo")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql://auto_vzor:auto_vzor@localhost:5432/auto_vzor",
)

from services import clients, store


class ClientDeleteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        store.init()

    def test_deleted_key_stops_working(self) -> None:
        client = clients.create_client("park")
        issued = clients.create_key(client.client_id, "main")
        self.assertEqual(clients.resolve(issued.api_key)["client_id"], client.client_id)
        self.assertTrue(clients.delete_key(issued.key_id))
        self.assertIsNone(clients.resolve(issued.api_key))
        self.assertEqual(clients.list_keys(client.client_id), [])
        clients.delete_client(client.client_id)

    def test_deleted_client_drops_keys(self) -> None:
        client = clients.create_client("depot")
        issued = clients.create_key(client.client_id)
        self.assertTrue(clients.delete_client(client.client_id))
        self.assertIsNone(clients.get_client(client.client_id))
        self.assertIsNone(clients.resolve(issued.api_key))

    def test_demo_stays(self) -> None:
        with self.assertRaises(ValueError):
            clients.delete_client(clients.DEMO_ID)
        with self.assertRaises(ValueError):
            clients.delete_key("demo")


if __name__ == "__main__":
    unittest.main()
