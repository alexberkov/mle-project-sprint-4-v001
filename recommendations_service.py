import logging
from contextlib import asynccontextmanager

import pandas as pd
from fastapi import FastAPI

NUM_RELEVANT_EVENTS = 3


class Recommendations:

    def __init__(self):
        self._recs = {"personal": None, "default": None}

    def load(self, rec_type, path, **kwargs):
        logging.info(f"Loading recommendations, type: {rec_type}")
        self._recs[rec_type] = pd.read_parquet(path, **kwargs)
        if rec_type == "personal":
            self._recs[rec_type] = self._recs[rec_type].set_index("user_id")
        logging.info(f"Loaded")

    def get(self, user_id: int, k: int = 100):
        personal = False
        try:
            logging.info(f"Getting recommendations for {user_id}")
            recs = self._recs["personal"].loc[user_id]
            recs = recs["item_id"].to_list()[:k]
            personal = True
        except KeyError:
            logging.error("No recommendations found, returning default")
            recs = self._recs["default"]
            recs = recs["item_id"].to_list()[:k]
        except Exception:
            logging.error("No recommendations found")
            recs = []

        return personal, recs


class SimilarItems:

    def __init__(self):
        self._similar_items = None

    def load(self, path, **kwargs):
        logger.info(f"Loading data")
        self._similar_items = pd.read_parquet(path, **kwargs)
        self._similar_items = self._similar_items.set_index("item_id_1")
        logger.info(f"Loaded")

    def get(self, item_id: int, k: int = 10):
        try:
            i2i = self._similar_items.loc[item_id].head(k)
            i2i = i2i[["item_id_2", "score"]].to_dict(orient="list")
        except KeyError:
            logger.error("No recommendations found")
            i2i = {"item_id_2": [], "score": {}}

        return i2i


class EventStore:

    def __init__(self, max_events_per_user=10):
        self.events = {}
        self.max_events_per_user = max_events_per_user

    def put(self, user_id, item_id):
        user_events = self.events.get(user_id, [])
        self.events[user_id] = [item_id] + user_events[:self.max_events_per_user]

    def get(self, user_id, k):
        user_events = self.events.get(user_id, [])[:k]
        return user_events


logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting")

    app.rec_store = Recommendations()
    app.rec_store.load(
        "personal",
        "personal_als.parquet",
        columns=["user_id", "item_id", "score"],
    )
    app.rec_store.load(
        "default",
        "top_popular.parquet",
        columns=["item_id", "score"],
    )

    app.sim_items_store = SimilarItems()
    app.sim_items_store.load(
        "similar.parquet",
        columns=["item_id_1", "item_id_2", "score"],
    )

    app.event_store = EventStore()

    yield

    logger.info("Stopping")


app = FastAPI(title="recommendations", lifespan=lifespan)


@app.post("/put_test_event")
async def put_test_events(user_id: int, item_id: int):
    app.event_store.put(user_id, item_id)
    return {"result": "ok"}


def dedup_ids(ids):
    seen = set()
    ids = [id for id in ids if not (id in seen or seen.add(id))]
    return ids


def get_online_recs(user_id: int, k: int = 100):
    events = app.event_store.get(user_id, NUM_RELEVANT_EVENTS)

    items = []
    scores = []

    for item_id in events:
        item_similar_items = app.sim_items_store.get(item_id, k)

        items += item_similar_items["item_id_2"]
        scores += item_similar_items["score"]

    combined = list(zip(items, scores))
    combined = sorted(combined, key=lambda x: x[1], reverse=True)
    combined = [item for item, _ in combined]

    recs = dedup_ids(combined)

    return recs


@app.post("/recommendations")
async def recommendations(user_id: int, k: int = 100):
    personal, recs_offline = app.rec_store.get(user_id, k)
    recs_online = get_online_recs(user_id, k)

    if len(recs_online) == 0:
        return {"recs": recs_offline}

    if not personal:
        return {"recs": recs_online[:k]}

    recs_blended = []
    min_length = min(len(recs_offline), len(recs_online))

    for i in range(min_length):
        recs_blended.append(recs_online[i])
        recs_blended.append(recs_offline[i])

    for i in range(min_length, len(recs_online)):
        recs_blended.append(recs_online[i])

    for i in range(min_length, len(recs_offline)):
        recs_blended.append(recs_offline[i])

    recs_blended = dedup_ids(recs_blended)
    recs_blended = recs_blended[:k]

    return {"recs": recs_blended}
