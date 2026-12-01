import random
import requests

import pandas as pd

service_url = "http://127.0.0.1:8000"
headers = {'Content-type': 'application/json', 'Accept': 'text/plain'}

NUM_RECS = 5
HISTORY_LENGTH = 3


def create_test_history(user_id: int, item_ids: list[int]):
    for item_id in item_ids:
        params = {"user_id": user_id, "item_id": item_id}
        resp = requests.post(service_url + "/put_test_event", headers=headers, params=params)
        assert resp.status_code == 200


def write_items(recs: list[int], item_data: pd.DataFrame, file):
    recs_info = item_data[item_data["item_id"].isin(recs)]
    file.write(recs_info.to_string(index=False))


def test_user(user_id: int):
    resp = requests.post(
        service_url + "/recommendations",
        headers=headers,
        params={"user_id": user_id, "k": NUM_RECS}
    )
    recs = resp.json()["recs"]
    return recs


if __name__ == "__main__":
    user_data = pd.read_parquet('user_ids.parquet')
    item_data = pd.read_parquet('items_info.parquet')

    cold_user_id = user_data["user_id"].max() + 1
    user_id = random.choice(user_data["user_id"].tolist())
    history_item_ids = random.sample(item_data["item_id"].tolist(), HISTORY_LENGTH)

    with open("test_service.log", "w") as file:
        file.write(f"ID пользователя без персональных рекомендаций: {cold_user_id}\n")
        file.write(f"ID пользователя с персональными рекоммендациями: {user_id}\n")

        file.write("Треки для истории:\n")
        write_items(history_item_ids, item_data, file)

        file.write("\nРекомедации для пользователя без истории и персональных рекомендаций:\n")
        cold_recs = test_user(cold_user_id)
        write_items(cold_recs, item_data, file)

        file.write("\nРекомедации для пользователя без истории, но с персональными рекомендациями:\n")
        personal_recs = test_user(user_id)
        write_items(personal_recs, item_data, file)

        file.write("\nРекомедации для пользователя без персональных рекомендаций, но с историей:\n")
        create_test_history(cold_user_id, history_item_ids)
        online_recs = test_user(cold_user_id)
        write_items(online_recs, item_data, file)

        file.write("\nРекомедации для пользователя с персональными рекомендациями и историей:\n")
        create_test_history(user_id, history_item_ids)
        blended_recs = test_user(user_id)
        write_items(blended_recs, item_data, file)
