"""Local Senku chunk storage and exact cosine search over supplied embeddings.

Only ingestion writes. Search, benchmarks and mobile export read the same SQLite
snapshot per call. Vectors are stored as raw float32, never pickled or executed.
"""

import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

import numpy as np


def _vectors(values):
    matrix = np.asarray(values, dtype="<f4")
    if matrix.ndim != 2 or not matrix.size or not np.isfinite(matrix).all():
        raise ValueError("Expected a nonempty matrix of finite embeddings")
    norms = np.linalg.norm(matrix.astype(np.float64), axis=1)
    if np.any(norms == 0):
        raise ValueError("Cosine similarity requires nonzero embeddings")
    return matrix, norms


def _filter(where, params):
    """Support only Senku's equality predicates and nested conjunctions."""
    if where is None:
        return "1"
    if not isinstance(where, dict) or len(where) != 1:
        raise ValueError("Expected one metadata predicate")
    key, value = next(iter(where.items()))
    if key in ("$or", "$and"):
        if (
            not isinstance(value, list)
            or not value
            or not all(isinstance(v, dict) for v in value)
        ):
            raise ValueError("Expected a nonempty list of filters")
        op = " OR " if key == "$or" else " AND "
        return "(" + op.join(_filter(v, params) for v in value) + ")"
    if key not in ("guide_id", "category", "slug") or not isinstance(value, str):
        raise ValueError(f"Unsupported vector filter for {key!r}")
    params.extend(["$." + key, value])
    return "json_extract(metadata, ?) = ?"


class VectorIndex:
    def __init__(self, path):
        self.file = Path(path) / "senku_vectors.sqlite3"

    @contextmanager
    def connect(self, *, write=False):
        if write:
            self.file.parent.mkdir(parents=True, exist_ok=True)
        elif not self.file.is_file():
            raise LookupError(
                "Missing Senku index. Run ingest.py in a fresh environment."
            )
        mode = "rwc" if write else "ro"
        with closing(
            sqlite3.connect(self.file.resolve().as_uri() + "?mode=" + mode, uri=True)
        ) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db

    def has_collection(self, name):
        if not self.file.is_file():
            return False
        with self.connect() as db:
            return (
                db.execute("SELECT 1 FROM collections WHERE name=?", (name,)).fetchone()
                is not None
            )

    def get_collection(self, name):
        if not self.has_collection(name):
            raise LookupError(f"No index for {name!r}. Run ingest.py first.")
        return Collection(self, name)

    def create_collection(self, name, *, replace=False):
        with self.connect(write=True) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS collections (name TEXT PRIMARY KEY, width INTEGER)"
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS chunks (
                      collection TEXT NOT NULL REFERENCES collections(name) ON DELETE CASCADE,
                      id TEXT NOT NULL, document TEXT NOT NULL, metadata TEXT NOT NULL,
                      vector BLOB NOT NULL, norm REAL NOT NULL, PRIMARY KEY(collection, id))"""
            )
            if replace:
                db.execute("DELETE FROM collections WHERE name=?", (name,))
            db.execute("INSERT INTO collections (name) VALUES (?)", (name,))
        return Collection(self, name)


class Collection:
    def __init__(self, index, name):
        self.index = index
        self.name = name

    def count(self):
        with self.index.connect() as db:
            return db.execute(
                "SELECT count(*) FROM chunks WHERE collection=?", (self.name,)
            ).fetchone()[0]

    def add(self, *, ids, documents, embeddings, metadatas):
        matrix, norms = _vectors(embeddings)
        rows, width = matrix.shape
        if not (len(ids) == len(documents) == len(metadatas) == rows):
            raise ValueError(
                "Chunk IDs, documents, metadata and embeddings must have equal counts"
            )
        with self.index.connect(write=True) as db:
            updated = db.execute(
                "UPDATE collections SET width=? WHERE name=? AND (width IS NULL OR width=?)",
                (width, self.name, width),
            )
            if not updated.rowcount:
                raise ValueError(
                    "Collection missing or embedding width changed. Check the model."
                )
            db.executemany(
                "INSERT INTO chunks (collection,id,document,metadata,vector,norm) VALUES (?,?,?,?,?,?)",
                (
                    (
                        self.name,
                        key,
                        doc,
                        json.dumps(meta, allow_nan=False),
                        vec.tobytes(),
                        float(norm),
                    )
                    for key, doc, meta, vec, norm in zip(
                        ids, documents, metadatas, matrix, norms
                    )
                ),
            )

    def delete(self, *, ids):
        with self.index.connect(write=True) as db:
            db.executemany(
                "DELETE FROM chunks WHERE collection=? AND id=?",
                ((self.name, i) for i in ids),
            )

    def get(
        self,
        *,
        ids=None,
        where=None,
        limit=None,
        offset=0,
        include=("documents", "metadatas"),
    ):
        with self.index.connect() as db:
            return self._read(db, ids, where, limit, offset, include)

    def _read(self, db, ids, where, limit, offset, include):
        fields = {
            "documents": "document",
            "metadatas": "metadata",
            "embeddings": "vector",
        }
        columns = ["id", *(fields[key] for key in include)]
        args = [self.name]
        clause = _filter(where, args)
        if ids is not None:
            clause += " AND id IN (SELECT value FROM json_each(?))"
            args.append(json.dumps(ids))
        args.extend([-1 if limit is None else limit, offset])
        rows = db.execute(
            f"SELECT {','.join(columns)} FROM chunks WHERE collection=? AND {clause} "
            "ORDER BY id LIMIT ? OFFSET ?",
            args,
        ).fetchall()
        result = {"ids": [row[0] for row in rows]}
        for i, key in enumerate(include, 1):
            values = [row[i] for row in rows]
            if key == "metadatas":
                values = [json.loads(item) for item in values]
            elif key == "embeddings":
                values = [np.frombuffer(item, dtype="<f4").tolist() for item in values]
            result[key] = values
        return result

    def query(
        self,
        *,
        query_embeddings,
        n_results,
        where=None,
        include=("documents", "metadatas", "distances"),
    ):
        if n_results <= 0:
            raise ValueError("Expected positive n_results")
        queries, norms = _vectors(query_embeddings)
        unit = queries / norms[:, None]
        best = [[] for _ in queries]
        args = [self.name]
        clause = _filter(where, args)
        with self.index.connect() as db:
            record = db.execute(
                "SELECT width FROM collections WHERE name=?", (self.name,)
            ).fetchone()
            if record is None:
                raise LookupError(f"Missing collection {self.name!r}")
            width = record[0]
            if width is not None and width != queries.shape[1]:
                raise ValueError(
                    "Query and index embedding widths differ. Check the model."
                )
            cursor = db.execute(
                f"SELECT id, vector, norm FROM chunks WHERE collection=? AND {clause}",
                args,
            )
            # Bound memory to one block plus top-k per query, including on larger corpora.
            while block := cursor.fetchmany(512):
                keys, blobs, lengths = zip(*block)
                vectors = np.frombuffer(b"".join(blobs), dtype="<f4").reshape(
                    len(keys), width
                )
                scores = np.einsum("ij,kj->ik", unit, vectors) / np.asarray(lengths)
                for hits, row in zip(best, np.clip(scores, -1, 1)):
                    hits.extend(zip((1.0 - row).tolist(), keys))
                    hits.sort()  # Distance, then chunk ID for deterministic ties.
                    del hits[n_results:]
            fields = [key for key in include if key != "distances"]
            result = {key: [] for key in ("ids", *include)}
            for hits in best:
                ids = [key for _, key in hits]
                found = self._read(db, ids, None, None, 0, fields)
                positions = {key: i for i, key in enumerate(found["ids"])}
                result["ids"].append(ids)
                if "distances" in include:
                    result["distances"].append([distance for distance, _ in hits])
                for key in fields:
                    result[key].append([found[key][positions[i]] for i in ids])
            return result
