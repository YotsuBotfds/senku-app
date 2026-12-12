"""Exercise storage, filtering and the desktop-to-mobile path with synthetic data."""

import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import numpy as np

import bench
import config
import ingest
import mobile_pack
import query
from vector_index import VectorIndex


class TestVectorIndex(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.path = self.root / "db-sqlite"
        self.db = VectorIndex(self.path)
        self.c = self.db.create_collection("guides")
        self.c.add(
            ids=["b", "a", "c"],
            documents=["blue", "amber", "copper"],
            metadatas=[
                {"category": "art", "slug": "blue", "guide_id": "1"},
                {"category": "art", "slug": "amber", "guide_id": "2"},
                {"category": "books", "slug": "copper", "guide_id": "3"},
            ],
            embeddings=[[5, 0], [0, 2], [-1, 0]],
        )

    def test_read_only_reopen_filters_and_distances(self):
        c = VectorIndex(self.path).get_collection("guides")
        result = c.query(query_embeddings=[[2, 0], [-1, 0]], n_results=20)
        self.assertEqual(result["ids"], [["b", "a", "c"], ["c", "a", "b"]])
        self.assertEqual(result["documents"][0], ["blue", "amber", "copper"])
        self.assertEqual(result["distances"][0], [0.0, 1.0, 2.0])
        where = {
            "$and": [
                {"category": "art"},
                {"$or": [{"slug": "copper"}, {"slug": "amber"}]},
            ]
        }
        restricted = c.query(query_embeddings=[[1, 0]], n_results=2, where=where)
        self.assertEqual(restricted["ids"], [["a"]])
        self.assertEqual(restricted["metadatas"][0][0]["guide_id"], "2")
        self.assertEqual(c.get(include=[], limit=1, offset=1), {"ids": ["b"]})
        self.assertEqual(
            c.get(ids=["b"], include=["embeddings"])["embeddings"], [[5, 0]]
        )
        self.assertEqual(c.get(ids=[])["ids"], [])
        self.assertEqual(c.get(where={"slug": "' OR 1=1 --"})["ids"], [])
        self.assertEqual(
            c.query(query_embeddings=[[1, 0]], n_results=1, where={"slug": "missing"})[
                "ids"
            ],
            [[]],
        )
        self.assertEqual(
            c.query(query_embeddings=[[1, 1]], n_results=2)["ids"], [["a", "b"]]
        )
        c.delete(ids=c.get(where={"guide_id": "2"}, include=[])["ids"])
        self.assertEqual(
            bench.get_collection_count_with_timeout(self.path, "guides"), 2
        )
        self.assertEqual(c.get(include=[])["ids"], ["b", "c"])

    def test_bad_batches_roll_back_and_unsupported_filters_fail_closed(self):
        for vectors in ([[0, 0]], [[1]], [[float("nan"), 4]], [[1, 2], [3, 4]]):
            with self.assertRaises(ValueError):
                self.c.add(
                    ids=["x"], documents=["x"], metadatas=[{}], embeddings=vectors
                )
        with self.assertRaises(sqlite3.IntegrityError):
            self.c.add(
                ids=["x", "b"],
                documents=["x", "b"],
                metadatas=[{}, {}],
                embeddings=[[1, 0], [0, 1]],
            )
        self.assertEqual(self.c.count(), 3)
        for where in (
            {"$or": []},
            {"$and": [None]},
            {"slug": {"$not": "x"}},
            {"unexpected": "y"},
        ):
            with self.assertRaises(ValueError):
                self.c.query(query_embeddings=[[1, 1]], n_results=1, where=where)
        with self.assertRaises(ValueError):
            self.c.query(query_embeddings=[[1, 2, 3]], n_results=1)

    def test_multiple_blocks_match_independent_cosine_reference(self):
        rng = np.random.default_rng(42)
        docs = rng.normal(size=(1047, 32)).astype("float32")
        ids = [f"doc-{i:04}" for i in range(len(docs))]
        questions = rng.normal(size=(4, 32)).astype("float32")
        c = self.db.create_collection("many")
        c.add(ids=ids, documents=ids, embeddings=docs, metadatas=[{}] * len(ids))
        result = c.query(query_embeddings=questions, n_results=15)
        for i, q in enumerate(questions):
            cosine = docs @ q / (np.linalg.norm(q) * np.linalg.norm(docs, axis=1))
            idx = np.argsort(-cosine)[:15]
            self.assertEqual(result["ids"][i], [ids[j] for j in idx])
            np.testing.assert_allclose(
                result["distances"][i], 1 - cosine[idx], atol=1e-6
            )

    def test_ingest_query_reindex_and_mobile_export_leave_legacy_files_intact(self):
        guides = self.root / "guides"
        guides.mkdir()
        old = self.root / "db" / "chroma.sqlite3"
        old.parent.mkdir()
        old.write_bytes(b"old index")
        marker = self.path / "unrelated"
        marker.write_bytes(b"leave alone")
        guide = guides / "library.md"
        guide.write_text(
            "---\nid: GD-901\nslug: library\ntitle: Library\ncategory: utility\n"
            "description: Library inventory\ntags: [books]\n---\n\n"
            "## Books\n\nThe library inventory lists the blue books in row three.\n",
            encoding="utf-8",
        )

        def embed(texts, *args, **kwargs):
            return [[1.0, 2.0] for _ in texts]

        with (
            patch.object(config, "COMPENDIUM_DIR", str(guides)),
            patch.object(config, "INDEX_DIR", str(self.path)),
            patch.object(config, "LEXICAL_DB_PATH", str(self.path / "lexical.sqlite3")),
            patch.object(
                ingest, "MANIFEST_PATH", str(self.path / "ingest_manifest.json")
            ),
            patch.object(
                ingest,
                "METADATA_VALIDATION_REPORT_PATH",
                str(self.path / "report.json"),
            ),
            patch.object(ingest.requests, "get", return_value=object()),
            patch.object(ingest, "embed_batch_with_retry", side_effect=embed),
            patch.object(query, "embed_batch", side_effect=embed),
        ):
            with patch.object(sys, "argv", ["ingest.py", "--rebuild"]):
                ingest.main()
            c = self.db.get_collection(ingest.COLLECTION_NAME)
            results, _, _ = query.retrieve_results("library inventory", c, 3)
            self.assertIn("blue books", results["documents"][0][0])
            guide.write_text(
                guide.read_text().replace("blue books", "green books"), encoding="utf-8"
            )
            with patch.object(sys, "argv", ["ingest.py", "--files", str(guide)]):
                ingest.main()
            self.assertEqual(c.count(), 1)
            self.assertIn("green books", c.get()["documents"][0])
            result = mobile_pack.export_mobile_pack_from_index(
                self.root / "mobile", batch_size=1
            )
            with closing(sqlite3.connect(result.sqlite_path)) as db:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM chunks").fetchone()[0], 1
                )
                self.assertEqual(
                    db.execute("PRAGMA integrity_check").fetchone()[0], "ok"
                )
            self.assertTrue(Path(result.vector_path).stat().st_size)
            self.assertEqual(
                json.loads(Path(result.manifest_path).read_text())["counts"]["chunks"],
                1,
            )

        self.assertEqual(old.read_bytes(), b"old index")
        self.assertEqual(marker.read_bytes(), b"leave alone")
        self.assertEqual(self.c.count(), 3)
