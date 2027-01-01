# Perubahan Arsitektur — Live REST Tanpa SQLite Persisten

Tanggal: 2026-12-23
Status: sudah diterapkan di `main`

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

## Perubahan setelah migrasi (30 Desember 2026 - 1 Januari 2027)

- **Lazy-load picker**: semua combo memuat daftar saat dropdown dibuka (dengan
  tombol **Refresh list** di footer popup), bukan tombol Reload di samping input.
- **Sumber Desktop untuk Analisa semantic model**: instance Power BI Desktop
  dibaca lewat `localhost:<port>` tanpa token; path `.pbix` dideteksi dari
  command line PBIDesktop, dengan fallback pemilih berkas tervalidasi. Report
  usage dibaca dari `.pbix` tersimpan; Preview/raw metadata memakai koneksi
  lokal; Model details memakai TOM worker. Lihat `docs/USER_GUIDE.md`.
- **Deteksi backing report Power BI App**: `core/app_reports.py` dipakai bersama
  Lineage dan Analisa; nama duplikat di Fabric downstream dicocokkan dengan
  daftar report workspace (member REST). Backing report Analisa berstatus
  `app`, tampil sebagai tipe **Apps**, dan dihitung `App skipped`.
- **Layout halaman Analisa**: tab Service/Desktop pindah ke `.panel-head` panel
  Source & options; checkbox report dalam satu baris horizontal; field Report
  Desktop hanya muncul sebagai fallback bila path tidak terdeteksi.
- **Lisensi repositori**: kode BI Tools beralih dari proprietary ke **Apache
  License 2.0** (`LICENSE`, `NOTICE` dengan pemegang hak cipta Bayu Okta
  Krisdianto); komponen pihak ketiga tetap memakai lisensinya masing-masing
  (`THIRD_PARTY_NOTICES.md`) dan lisensi/notice disertakan pada paket distribusi.
- **Dokumentasi**: `docs/SECURITY_AND_COMPLIANCE.md` ditulis ulang mengikuti
  arsitektur live REST tanpa SQLite, `AGENTS.md` dibersihkan dari aturan era
  sync/Admin API, dan `web/ARCHITECTURE.md` diselaraskan dengan UI sekarang.

## Backlog (belum dikerjakan pada fase ini)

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

## Halaman Lineage live (2026-12-28)

Halaman Lineage dikembalikan di web tanpa SQLite dan memakai **Fabric REST
beta relations** yang sama dengan discovery Analisa, bukan API internal A:

- `GET /v1/workspaces/{ws}/items/{itemId}/relations/downstream?beta=true`
- `GET /v1/workspaces/{ws}/items/{itemId}/relations/upstream?beta=true`

Kedua endpoint mendukung item **semantic model, report, paginated report,
dashboard, dan dataflow** (meta uji live 2026-12-28; Fabric juga dapat
mengembalikan tipe turunan seperti `DataFlow-Gen2`), jadi API internal A
(`/metadata/relations/...`) dan resolusi host regional tidak dipakai.

- `core\item_lineage.py`: daftar lima tipe item workspace lewat Power BI
  member REST (`groups/{id}/datasets|reports|dashboards|dataflows`), pengambilan
  relasi Fabric, penggabungan item/relasi/workspace, BFS upstream/downstream
  dengan batas depth 1-15 dan 300 node, layout kolom/baris, serta CSV.
- Cache relasi in-memory TTL 300 detik per identitas+workspace+item+arah,
  dibersihkan saat sign-in/sign-out dan `reset_runtime_caches()`.
- `server\presenters\lineage.py` + `server\api\lineage.py`:
  `/api/lineage/state`, `/api/lineage/workspaces/{ws}/items`,
  `/api/lineage/graph`, `/api/lineage/export`, `/api/lineage/image`.
- `web\js\views\lineage.js` + `#view-lineage` + `#lineagePickerDialog`:
  picker bergaya Table sources dengan **satu workspace** dan **satu item root**;
  graph Both/Upstream/Downstream, depth, filter tipe node, zoom/pan, detail node,
  Set as root/double-click, ekspor CSV/SVG/PNG.
- Item yang direferensikan relasi tetapi tidak ada di array `items` Fabric
  ditampilkan sebagai `Unavailable item <8 id>` (tidak mengarang nama/tipe).

### Penanda App dan node Datasource (lanjutan 2026-12-28)

- Fabric relations dapat mengembalikan report backing Power BI App di samping
  report biasa (ID berbeda, nama sama). Report tersebut **tetap ditampilkan**
  dengan `is_app=true`, badge `APP` di kartu, baris **Origin: Power BI App**
  di panel detail, dan kolom CSV `is_app`.
- Deteksi App memakai field app dari respons Fabric bila ada, prefix `[App]`,
  atau pemeriksaan daftar report workspace (member REST) untuk kandidat nama
  duplikat; kandidat duplikat yang tidak ada di daftar report workspace
  dianggap backing App.
- Node **Datasource** ditambahkan upstream untuk SemanticModel/DataFlow lewat
  member REST `datasources`. Payload menyimpan `datasource_type`, `server`,
  `database`, `path_or_url`, `gateway_id`, dan `connection_details`; ID node
  stabil (`datasource:<datasourceId>` atau hash konfigurasi) sehingga datasource
  yang dipakai beberapa item hanya muncul sekali. Kegagalan endpoint datasource
  hanya menambah warning, graph utama tetap tampil.
- Datasource hanya diambil untuk arah `both`/`upstream`; batas depth dan
  `MAX_NODES` tetap berlaku. Cache datasource/daftar report memakai TTL yang
  sama dan dibersihkan oleh `clear_item_lineage_cache()`.
