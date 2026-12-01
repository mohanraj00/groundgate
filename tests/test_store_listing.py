"""The calls of a review path beside the five of the store protocol (docs/design/store.md §6.1).

A store with the five calls only gets ``StoreError`` from each review path that lists, never
``AttributeError`` (#837). A store with the three calls of ``Listing`` gives the same views as a
``FolderStore``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from test_review_closed_set_blind import CANDIDATES, SCHEMA, TEXT
from test_review_http import EVERY
from test_store_contract import MemoryStore

from groundgate.review.blind import write_blind_tasks
from groundgate.review.labels import labels_view
from groundgate.review.measures import measures
from groundgate.review.model_text import all_model_texts
from groundgate.review.serve import Review
from groundgate.review.tasks import write_tasks
from groundgate.review.views import latest_view, measures_view, policies, queue_view
from groundgate.store import FolderStore, NotFound, StoreError
from groundgate.store.packets import admit_packet

PACKET = "sha256:" + "0" * 64
ALL = ("object_keys", "object_bytes", "log_names")
OBJECTS = ("object_keys", "object_bytes")

PATHS: list[tuple[str, Callable[[Any], object], tuple[str, ...]]] = [
    ("write_tasks", lambda s: write_tasks(s, PACKET), OBJECTS),
    ("write_blind_tasks", lambda s: write_blind_tasks(s, PACKET), OBJECTS),
    ("labels_view", labels_view, ALL),
    ("Review", lambda s: Review(s, "ann"), ALL),
    ("policies", policies, OBJECTS),
    ("queue_view", queue_view, ALL),
    ("latest_view", latest_view, ALL),
    ("measures_view", measures_view, ALL),
    ("measures", measures, ("log_names",)),
]


class ListingStore(MemoryStore):
    """The five calls and the three calls of ``Listing``, in memory."""

    def object_keys(self) -> tuple[list[str], list[str]]:
        return sorted(self.objects), []

    def object_bytes(self, key: str) -> bytes:
        if key not in self.objects:
            raise NotFound(f"object {key} is not in the store")
        return self.objects[key]

    def log_names(self) -> tuple[list[tuple[str, ...]], list[str]]:
        return sorted(self.logs), []


class KeysOnly(MemoryStore):
    def object_keys(self) -> tuple[list[str], list[str]]:
        return sorted(self.objects), []


@pytest.mark.parametrize(("name", "call", "calls"), PATHS, ids=[p[0] for p in PATHS])
def test_a_store_with_the_five_calls_gets_a_store_error_that_names_each_call(
    name: str, call: Callable[[Any], object], calls: tuple[str, ...]
) -> None:
    with pytest.raises(StoreError) as caught:
        call(MemoryStore())
    message = str(caught.value)
    assert message.startswith(f"{name} needs a store with {', '.join(calls)}; ")
    assert message.endswith(f"this store has no {', '.join(calls)}")


def test_the_message_names_only_the_missing_call() -> None:
    with pytest.raises(StoreError, match=r"; this store has no object_bytes$"):
        write_tasks(KeysOnly(), PACKET)
    with pytest.raises(StoreError, match=r"; this store has no object_bytes, log_names$"):
        Review(KeysOnly(), "ann")


def test_a_store_that_lists_no_object_has_no_model_text() -> None:
    assert all_model_texts(MemoryStore()) == {}
    assert all_model_texts(KeysOnly()) == {}


def fill(store: Any) -> tuple[str, str, str, str]:
    """Two packets: the first with its review tasks, the second with its label tasks."""
    k, _ = admit_packet(store, TEXT, SCHEMA, CANDIDATES, None, "doc-1", None)
    ((review_key, _),) = write_tasks(store, k, EVERY).tasks
    blind, _ = admit_packet(store, TEXT, SCHEMA, CANDIDATES, None, "doc-2", None)
    ((label_key, _),) = write_blind_tasks(store, blind)
    return k, review_key, blind, label_key


def test_a_store_with_the_listing_calls_gives_the_views_of_a_folder_store(tmp_path: Path) -> None:
    memory = ListingStore()
    with FolderStore(tmp_path / "store") as folder:
        assert fill(memory) == fill(folder)
        k, review_key, blind, label_key = fill(memory)
        review = Review(memory, "ann")
        assert review.skipped == []
        assert list(review.docs[k].tasks) == [review_key]
        assert list(review.docs[blind].tasks) == [label_key]
        for view in (labels_view, queue_view, latest_view, measures_view):
            assert view(memory) == view(folder)
        assert policies(memory) == policies(folder)
        assert measures(memory) == measures(folder)
