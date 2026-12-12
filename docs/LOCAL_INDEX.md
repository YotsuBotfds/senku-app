# Desktop index setup and rollback

The desktop runtime stores raw float32 vectors in `db-sqlite/senku_vectors.sqlite3`.
Search scores local embeddings by exact cosine distance, applies the existing
category and slug filters, then uses the existing lexical index and reranker.
Exact scoring can change close matches compared with the former approximate
search. It scans the selected vectors in blocks of 512. No vector database
server or Chroma package is required.

## First run

1. Keep the previous checkout, environment and `db/` together for rollback.
   The new code leaves them alone. It cannot read the old database. Do not
   copy an old manifest or lexical database into `db-sqlite/`.
2. Create a fresh Python 3.13 environment. On Windows, use a new virtual
   environment with the hashed Windows lock. On macOS or Linux, install
   `requirements.txt` in a new virtual environment.

   ```powershell
   uv venv --python 3.13 .venvs/senku-sqlite
   uv pip install --python .venvs/senku-sqlite/Scripts/python.exe --require-hashes -r requirements.lock.txt
   .venvs/senku-sqlite/Scripts/Activate.ps1
   ```

3. Start your existing local embedding service with the configured model.
   From the repository root, run the commands below. Initial indexing
   re-embeds the guides once. Keep the model and vector dimension consistent
   across ingestion and queries.

   ```sh
   python ingest.py
   python ingest.py --stats
   python -m unittest tests.test_vector_index tests.test_ingest tests.test_mobile_pack
   ```

4. Check the reported file and chunk counts and any parse or embedding
   errors before relying on retrieval. Use the usual local generation service
   for interactive queries. After guide edits use `python ingest.py --files`
   with the changed guide paths. A full `--rebuild` replaces the current
   collection, lexical records and manifest. Stop writers and back up the whole
   `db-sqlite/` first. Avoid querying or exporting during a rebuild.

The export script accepts `--index-dir` and the historical `--chroma-dir`
spelling, both for a Senku SQLite index. The abstain panel similarly accepts
`--index-dir` and `--chroma-db-dir`. Export to a new empty directory. The pack
format and Android reader are unchanged. A fresh virtual environment matters
because installing fewer requirements into an old one can leave old packages
installed.

To roll back, stop the new runtime and preserve its `db-sqlite/` separately.
The pre-change source at `2581cebf` and its matching `db/` are the old format.
Treat the old environment as archival and keep its services offline. Rebuild
from trusted guides in the new environment for ongoing use.
