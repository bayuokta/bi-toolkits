# Perubahan Arsitektur — Live REST Tanpa SQLite Persisten

Tanggal: 2026-12-23
Status: diterapkan pada branch `chore/remove-sqlite-live-rest`

## Ringkasan keputusan

1. **Tidak ada database persisten.** Semua file SQLite lokal (`data\bi_tools.db`,
   `data\shared\bi_tools.db`, snapshot `.db`) tidak lagi dibuat, dibaca, atau
   ditulis. Satu-satunya SQLite adalah koneksi `:memory:` untuk sesi halaman
   Analisa (LRU maksimal 3 dataset di memori proses). File non-DB tetap:
   `data\settings.json`, `data\server.json`, dan hasil di `outputs\`.
2. **Semua data workspace/dataset/report diambil live** lewat Power BI REST
   endpoint member memakai akun 365 (web) atau service principal (CLI):
   - `core\powerbi_rest.py` — `PowerBIClient` (workspace list berpaginasi
     `@odata.nextLink`, dataset per workspace, report per workspace).
   - `core\workspace_directory.py` — cache in-memory TTL pendek untuk daftar
     workspace/dataset dan resolusi nama; dibersihkan saat sign-in/sign-out dan
     saat runtime shutdown. Tidak pernah ditulis ke disk.
3. **Report usage halaman Analisa memakai Fabric REST beta (`B` saja):**
   `GET /v1/workspaces/{workspaceId}/items/{datasetId}/relations/downstream?beta=true`
   lewat `FabricReportClient.get_downstream_relations`.
   - Tidak ada fallback Admin API, REST publik (C), atau API internal (A).
   - Item `Report`/`PaginatedReport` yang berelasi langsung diproses;
     `PaginatedReport` dipetakan ke RDL/`unsupported`.
   - Jika panggilan gagal, analisa model tetap berjalan dengan
     `coverage_complete=False`; kolom/measure tanpa referensi menjadi
     `Needs review`, bukan `Unused`.
   - Nama workspace report diambil dari array `workspaces` respons Fabric.
   - B tidak memberi `modifiedDateTime`: cache report dalam sesi berdasarkan
     `report_id`; status `ok` dipakai ulang dalam sesi yang sama kecuali
     `refresh=True`. Hasil hilang saat server restart.
   - Opsi `include_personal` dihapus karena B tidak membawa tipe workspace dan
     web memakai token akun user; semua item downstream B diproses dan kegagalan
     akses dicatat `inaccessible`.
4. **Bukti pemilihan B (perbandingan 2026-12-23):** untuk dua dataset uji,
   B cocok dengan seluruh report non-personal di snapshot `report_catalog`
   kecuali satu report yang sudah dihapus (404), menemukan report baru yang
   belum ada di snapshot, dan merupakan superset C; A menambahkan report
   transitive/model/dashboard yang tidak relevan untuk definisi usage langsung.
   C memindai 694 workspace (~8–11 detik/dataset) dan melewatkan report
   App/paginated/personal; A memerlukan host regional karena host utama 403.
5. **Program yang dihapus:** `sync\`, `sync_main.py`, `pyproject.toml` (wheel
   `bitools_sync`), `notebooks\`, upload SharePoint Graph, CLI `lineage`,
   `extract_lineage.py`, Admin API/Scanner API, halaman Lineage SQLite beserta
   endpoint `/api/lineage` dan `/api/catalog`, snapshot bersama
   (`server\shared_db.py`), dan modul core/server DB terkait
   (`core\lineage_*` lama, `core\snapshot.py`, `core\report_catalog.py`).
   Paket sekarang dua executable: `BI Tools.exe` dan `bi-tools-cli.exe`.
6. **Pengaturan:** tab Catalog database/snapshot/path dihapus. Yang tersisa:
   akun Microsoft 365, RLS default, cakupan ekstraksi, tampilan, dan server.
7. **CLI:** `analyze`, `table-sources`, dan `partition` tidak lagi menerima
   `--db`; nama workspace/dataset di-resolve live (dengan override
   `--workspace-name`/`--dataset-name`). `analyze --list-reports` memakai
   Fabric downstream B.
8. **Analisa:** `analyze_dataset` tidak menerima parameter `database`; jika
   pemanggil tidak memberi sesi, fungsi membuat koneksi `:memory:` sementara.
   Cache/riwayat analisa hanya hidup di sesi proses.

## Backlog (belum dikerjakan pada fase ini)

- **Halaman Lineage live** dapat dibangun ulang memakai API internal A
  (`/metadata/relations/downstream/dataset/{id}` dan endpoint upstream
  `/metadata/relations/upstream?apiVersion=3`) dengan fallback host regional.
  API ini undocumented/rapuh sehingga sengaja ditunda dan tidak dijadikan
  dependency saat ini.
- **Fallback DAX INFO** lewat REST `executeQueries` (`EVALUATE INFO.*()`) untuk
  workspace Pro/non-XMLA atau saat XMLA gagal — ditunda ke fase berikutnya.
- Filter personal/My Workspace bila suatu saat diperlukan dapat memakai detail
  workspace dari API tambahan; saat ini semua item downstream B diproses.

## Dampak perilaku yang diketahui

- Halaman yang membutuhkan workspace (Generate TSD, Analisa, Table sources,
  Compare, Partisi, Backup/Restore) memerlukan sign-in 365 yang dapat membaca
  workspace; belum login menampilkan petunjuk jelas, bukan daftar kosong dari
  katalog.
- Analisa tidak lagi memiliki cache lintas restart; definisi report diunduh
  ulang setelah server restart atau sesi baru.
- Fabric endpoint bersifat beta; bila API berubah/tidak diizinkan, analisa
  model tetap tersedia dengan cakupan report tidak lengkap.
