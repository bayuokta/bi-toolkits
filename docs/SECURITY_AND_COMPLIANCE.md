# Keamanan dan Kepatuhan - BI Tools

| | |
|---|---|
| Versi aplikasi yang diperiksa | 0.16.0 (`core/version.py`) |
| Tanggal pemeriksaan | 1 Januari 2027 |
| Metode | Pemeriksaan statis kode repositori dan dokumentasi publik Microsoft |
| Pengujian ke tenant | **BELUM DIVERIFIKASI** (lihat Bagian 5) |
| Sifat dokumen | Deskriptif. Bukan pendapat hukum dan bukan pernyataan kepatuhan |
| Kebijakan pelaporan kerentanan | [`SECURITY.md`](../SECURITY.md) |

Dokumen ini menjelaskan apa yang dibaca, ditulis, dan disimpan oleh BI Tools, siapa
yang dapat melihat hasilnya, serta syarat yang harus dipenuhi agar pemakaiannya
sesuai ketentuan Microsoft. Setiap klaim menyebut berkas dan fungsi tempat klaim
itu dapat diperiksa ulang. Klaim yang belum terbukti ditandai
**BELUM DIVERIFIKASI**.

Arsitektur saat ini **tidak memiliki database persisten**. Semua daftar workspace,
dataset, report, dan relasi item diambil live lewat Power BI member REST dan
Fabric REST beta; satu-satunya SQLite adalah koneksi `:memory:` untuk sesi halaman
Analisa. Keputusan migrasi dan backlog ada di
[`docs/ARCHITECTURE_CHANGES.md`](ARCHITECTURE_CHANGES.md).

## Cara membaca dokumen ini

- **Metadata** berarti keterangan *tentang* objek: nama tabel, nama kolom, tipe
  data, ekspresi DAX, query M, relasi, role, dan ukuran penyimpanan.
- **Definisi** berarti berkas sumber objek: `definition/**` report (PBIR) atau
  `model.bim`/TMDL semantic model.
- **Data** berarti isi baris: nilai kolom dan nilai measure hasil evaluasi.
- Metadata dapat memuat informasi sensitif. Nama server, nama database, dan
  query M yang ditulis manual sering memuat nama sistem internal, dan query M
  dapat memuat nilai literal yang diketik langsung (`Table.FromRows`,
  `Text.FromBinary`, parameter yang di-*hardcode*).

---

## Ringkasan satu halaman

### Apa yang dibaca

1. **Definisi report** dari berkas `.pbix` lokal (`Report/definition/**` untuk
   PBIR, atau `Report/Layout` untuk PBIR-Legacy) - `core/pbix.py::extract_pbix_definition`,
   `core/legacy_report.py::decode_legacy_report`.
2. **Metadata model** lewat XMLA/ADOMD: DMV `TMSCHEMA_*` dan `DISCOVER_*`,
   termasuk ekspresi DAX measure, query M partisi, relasi, role, dan RLS - dari
   instance Power BI Desktop lokal atau endpoint XMLA Service -
   `core/model.py`, `core/column_stats.py`, `core/xmla_client.py`.
3. **Definisi report dan model dari Power BI Service** lewat Fabric REST
   `getDefinition` (termasuk `?format=TMSL` untuk Model details) -
   `core/fabric_api.py`.
4. **Relasi item workspace** lewat Fabric REST beta `relations/upstream` dan
   `relations/downstream` - `core/fabric_api.py`, `core/item_lineage.py`,
   `core/analysis_scan.py`.
5. **Metadata workspace, dataset, report, dashboard, dataflow, dan datasource**
   lewat Power BI member REST (`core/powerbi_rest.py`,
   `core/workspace_directory.py`, `core/item_lineage.py`). Tidak ada Admin API
   atau Scanner API.
6. **Nilai data** pada dua fitur: *Preview values* (DAX `TOPN`, maksimum 500
   baris) dan *screenshot TSD* (report dirender di Chromium lalu diambil
   gambarnya) - `core/analysis_query.py`, `core/pbi_capture/`.
7. **Kredensial** dari `.env` (CLI) dan dari login akun 365 (web). Program web
   tidak menyimpan secret service principal.

### Apa yang ditulis

| Tujuan | Isi | Lokasi |
|---|---|---|
| Folder output | Workbook XLSX, HTML TSD, JSON, CSV, PNG screenshot, ZIP/PBIP backup | `outputs/` |
| Preferensi | Tenant ID, folder backup, RLS username/roles, opsi tampilan | `data/settings.json` |
| Penanda server | Port dan token bootstrap sesi lokal | `data/server.json` |
| Cache token | Refresh token akun 365 (dihapus saat **Sign out**) | `%LOCALAPPDATA%\.IdentityService\bi-tools.nocae` |
| Power BI Service | Definisi model/report (Restore) dan perintah refresh partisi | Melalui REST/XMLA |
| SQLite | Hanya sesi Analisa di memori proses | `:memory:` (tidak pernah ke disk) |

### Apa yang disimpan

- Workbook menyimpan **ekspresi DAX dan query M utuh**, termasuk nama server,
  nama database, dan nilai literal yang ada di dalam query.
- Screenshot menyimpan **angka yang tampil di visual** report; HTML TSD
  menyematkannya sebagai data URI.
- Ekspor lineage dan analisa menyimpan metadata model/report yang dibaca saat
  itu juga.
- **Tidak ada snapshot bersama** maupun database katalog/lineage lintas
  pengguna. Cache daftar workspace, relasi, dan dataset hanya di memori proses
  dengan TTL pendek.
- Berkas di `outputs/` dan `data/` **tidak dienkripsi**. Perlindungannya
  bergantung pada izin folder Windows.

### Siapa yang bisa melihat

| Pihak | Dapat melihat |
|---|---|
| Akun Windows yang menjalankan aplikasi | Seluruh `outputs/`, `data/`, dan cache token |
| Akun lain di komputer yang sama dengan akses ke folder aplikasi | Seluruh `outputs/` dan `data/` |
| Penerima berkas hasil ekspor (XLSX/HTML/PNG/CSV/ZIP) | Definisi, metadata, dan nilai yang ada di dalam berkas itu |

Aplikasi web hanya mendengarkan di `127.0.0.1` dan memakai token sesi lokal
(`server/security.py`), sehingga tidak dapat diakses dari komputer lain.

---

## 1. Akses per fitur

Kolom **Izin minimum** mengikuti dokumentasi Microsoft (Bagian 2), bukan hasil
pengujian. Kolom **Identitas** menunjukkan akun yang dipakai aplikasi saat
memanggil API.

| # | Fitur | API/protokol | Endpoint/query | Jenis | Izin minimum | Identitas | Berkas dihasilkan |
|---|---|---|---|---|---|---|---|
| 1 | Ekstraksi report `.pbix` lokal | Berkas lokal (ZIP) | `Report/definition/**` atau `Report/Layout` | Definisi | Akses baca ke berkas | Proses lokal, tanpa login | `outputs/Report_Metadata.xlsx` |
| 2 | Ekstraksi model Power BI Desktop | ADOMD ke instance lokal | DMV `TMSCHEMA_*`, `DISCOVER_*` | Metadata + definisi (DAX/M) | Akses ke instance Desktop | Akun Windows | `outputs/Semantic_Model_Metadata.xlsx` |
| 3 | Ekstraksi model dari Service | XMLA (ADOMD) | DMV `TMSCHEMA_*`, `DISCOVER_*` | Metadata + definisi (DAX/M) | Build | Akun 365 (web) / service principal (CLI) | Workbook model |
| 4 | Ekstraksi report dari Service | Fabric REST | `POST /v1/workspaces/{ws}/reports/{id}/getDefinition` | Definisi | Read + Write | Akun 365 (web) / service principal (CLI) | Workbook report |
| 5 | Analisa semantic model - Service | XMLA + Fabric REST + member REST | DMV + `relations/downstream?beta=true` + `getDefinition` (+ `?format=TMSL`) | Metadata, definisi, relasi, ukuran | Build; Read + Write untuk definisi report | Akun 365 | XLSX/JSON/CSV di `outputs/` |
| 6 | Analisa semantic model - Desktop | XMLA lokal + berkas `.pbix` | DMV `localhost:<port>` + ekstraksi `.pbix` | Metadata, definisi, ukuran | Akses ke instance Desktop dan berkas | Akun Windows, tanpa token | XLSX/JSON/CSV di `outputs/` |
| 7 | **Preview values** | XMLA (DAX) | `EVALUATE TOPN(n, ...)`, `EVALUATE ROW(...)`, `n` 1-500 | **Data** | Build | Akun 365 (Service) / akun Windows (Desktop) | Tidak ditulis ke disk |
| 8 | Table sources | Member REST + XMLA | `groups/{ws}/datasets`, DMV | Metadata + definisi M | Build untuk model | Akun 365 (web) / service principal (CLI) | XLSX/JSON di `outputs/` |
| 9 | **Screenshot TSD** | Power BI REST + Chromium | `GET groups/{ws}/reports/{id}`, `GET groups/{ws}/datasets/{id}`, `POST GenerateToken`, `app.powerbi.com/reportEmbed`, `powerbi-client` CDN | **Data** (nilai pada visual) | Read pada report dan Build pada dataset - **BELUM DIVERIFIKASI** untuk kombinasi minimumnya | Akun 365 (web) / service principal (CLI) | PNG di `outputs/TSD_assets/` |
| 10 | Render dokumen TSD | Lokal | - | Turunan definisi + metadata | - | - | HTML di `outputs/` |
| 11 | Lineage live | Member REST + Fabric REST beta | `groups`, `groups/{ws}/datasets\|reports\|dashboards\|dataflows`, `.../datasources`, `items/{id}/relations/upstream\|downstream?beta=true` | Metadata + datasource | Anggota workspace | Akun 365 | CSV/SVG/PNG di `outputs/` |
| 12 | Compare model | XMLA (TOM, read-only) lewat proses CLI anak/worker | Serialisasi TMDL/TMSL | Definisi | Build | Akun 365 (web) / service principal (CLI) | CSV + manifest di `outputs/` |
| 13 | Backup | Fabric REST | `getDefinition` model dan report | Definisi | Read + Write | Akun 365 | ZIP/PBIP di folder backup (`outputs/backups/`) |
| 14 | **Restore** | Fabric REST | `POST .../updateDefinition`, create model/report | **Tulis** | Read + Write | Akun 365 | - |
| 15 | **Refresh partisi** | XMLA (TOM, TMSL) | `{"refresh": {...}}` | **Tulis** | Write (Contributor ke atas) | Akun 365 / service principal | - |
| 16 | Cek pembaruan | HTTPS | `GET api.github.com/repos/bayuokta/bi-tools/releases/latest` | Versi publik | - | Tanpa identitas | Cache di memori 15 menit |
| 17 | Katalog custom visual dan konektor | Berkas lokal | `rules/custom_visuals.json`, `rules/m_connectors.json`, `rules/*rules.json` | Katalog publik | - | - | - |
| 18 | Aset capture dari CDN | HTTPS | `cdnjs.cloudflare.com/ajax/libs/powerbi-client/2.19.1/powerbi.min.js` | Kode pihak ketiga | - | Tanpa identitas | Tidak disimpan |

### Catatan per fitur

**Baris 2 dan 3 - DMV.** DMV tertentu hanya tersedia bagi identitas yang punya
izin database admin. Bila izin itu tidak ada, query gagal dan aplikasi mencatat
kegagalan; aplikasi tidak menaikkan izin sendiri.

**Baris 4, 13, 14 - `getDefinition`.** Menurut dokumentasi Microsoft, operasi ini
mensyaratkan izin baca **dan** tulis pada item. Untuk item berlabel sensitivitas
dengan proteksi terenkripsi, ada syarat tambahan yang **BELUM DIVERIFIKASI**.

**Baris 5 - Analisa Service.** Report discovery hanya memakai Fabric REST beta
`relations/downstream`. Tidak ada fallback Admin API, REST publik, atau API
internal. Nama report backing Power BI App dikenali dari flag/prefix Fabric atau,
untuk nama duplikat, dengan membandingkan daftar report workspace lewat member
REST `groups/{ws}/reports`. Bila discovery gagal, analisa model tetap berjalan
dengan cakupan report tidak lengkap.

**Baris 6 - Analisa Desktop.** Analisa model membaca instance `localhost:<port>`
tanpa token. Bila **Include report usage** aktif, aplikasi membaca definisi
report dari berkas `.pbix` yang terbuka; path dideteksi dari command line proses
PBIDesktop dan bisa dipilih manual bila tidak terbaca. Semua pemrosesan report
tetap lokal.

**Baris 7 - Preview values.** Query dijalankan dengan identitas yang sedang
login (Service) atau akun Windows pada koneksi Desktop, sehingga RLS pengguna
berlaku. Hasilnya ditampilkan di dialog dan tidak ditulis ke `outputs/`, tetapi
tetap terlihat di browser dan dapat disalin manual oleh pengguna.

**Baris 9 - Screenshot.** Embed token dibuat per permintaan dan disajikan dari
HTTP handler di memori pada `127.0.0.1` dengan port acak
(`core/pbi_capture/capture.py`), tidak ditulis ke disk. Halaman embed memuat
`powerbi-client` dari CDN eksternal (baris 18). Gambar yang dihasilkan disimpan
sebagai PNG di `outputs/TSD_assets/` dan disematkan ke HTML sebagai data URI,
sehingga berkas HTML juga memuat angka tersebut.

**Baris 11 - Lineage live.** Relasi diambil live lewat Fabric REST beta
`relations/upstream` dan `relations/downstream`, dengan item dari member REST.
Node datasource berasal dari member REST `datasources` semantic model/dataflow.
Cache respons hanya di memori proses (TTL pendek) dan dibersihkan saat
sign-in/sign-out atau reset server. Kegagalan endpoint datasource hanya
menambah warning; graph utama tetap tampil.

**Baris 14 - Restore.** Menimpa berarti mengganti seluruh definisi item.
Tidak ada mekanisme pembatalan di aplikasi; pemulihan bergantung pada backup
sebelumnya.

**Baris 15 - Refresh partisi.** Satu perintah TMSL mengirim seluruh target
sekaligus dan tidak dapat dibatalkan setelah dikirim. Aplikasi meminta
konfirmasi tertulis (`PROCESS` di web, `--yes` di CLI).

---

## 2. Otorisasi menurut peran dan lisensi

### 2.1 Peran workspace

| Peran | Read | Build | Write |
|---|---|---|---|
| Admin | Ya | Ya | Ya |
| Member | Ya | Ya | Ya |
| Contributor | Ya | Ya | Ya |
| Viewer | Ya | Tidak | Tidak |

Sumber: [Semantic model permissions][perm] (akses 9 Desember 2026).

Konsekuensi untuk tool ini:

- Ekstraksi metadata XMLA (baris 2, 3, 5, 6, 8, 12) membutuhkan **Build**.
- Pemegang **Build** setara *database reader*: RLS berlaku dan metadata internal
  model tidak terbuka.
- **Contributor ke atas** setara *database admin* pada model tersebut.
- Refresh partisi (baris 15) membutuhkan **Write**, jadi minimal Contributor.

Sumber untuk semantik Build/Write: [XMLA endpoint][xmla] (akses 9 Desember 2026).

### 2.2 Kapasitas dan setelan tenant

- Endpoint XMLA memerlukan kapasitas Premium, Fabric (F64 ke atas), atau
  lisensi per pengguna PPU. Sumber: [XMLA endpoint][xmla].
- Setelan tenant *"Allow XMLA endpoints and Analyze in Excel with on-premises
  semantic models"* dapat mematikan akses XMLA seluruh tenant.
- Setelan kapasitas menentukan XMLA **Off**, **Read**, atau **Read-write**.
  Pada **Read**, fitur tulis (baris 14 dan 15) gagal.

### 2.3 `getDefinition`

`getDefinition` untuk report dan semantic model mensyaratkan izin baca dan
tulis. Sumber: [semantic model][defm], [report][defr] (akses 9 Desember 2026).

Akibatnya, akun dengan peran **Viewer** tidak dapat memakai fitur 4, 5 (bagian
definisi report), 13, dan 14, meskipun ia dapat membuka report di browser.
Fitur tulis (Restore dan refresh partisi) tetap memerlukan peran Contributor ke
atas.

### 2.4 Member REST dan Fabric relations

- Daftar workspace/dataset/report/dashboard/dataflow/datasource memakai Power BI
  member REST; aplikasi tidak memakai Admin API atau Scanner API.
- Lineage live dan report discovery Analisa Service memakai Fabric REST beta
  `relations/upstream`/`relations/downstream`. Ketersediaan endpoint beta dan
  cakupan item yang dikembalikan dapat berubah; bila gagal, fitur terkait
  menampilkan warning/cakupan tidak lengkap, bukan mengklaim data lengkap.
- Tidak ada izin Fabric administrator yang diperlukan aplikasi web.

### 2.5 Service principal dan RLS

Service principal **tidak dapat** menjadi anggota role RLS/OLS melalui
keanggotaan role. Sumber: [XMLA endpoint][xmla] (akses 9 Desember 2026).

Konsekuensi:

- Perintah **CLI** memakai service principal (`core/auth.py::ServicePrincipal`).
  Metadata dan definisi yang dibacanya tidak disaring RLS.
- Aplikasi **web** memakai akun 365 yang login. XMLA memakai dialog MSOLAP
  dengan identitas pengguna, sehingga RLS pengguna berlaku.
- Analisa **Desktop** memakai koneksi lokal `localhost:<port>` tanpa token dan
  identitas akun Windows; report usage dibaca dari `.pbix` lokal.
- Screenshot memakai jalur yang sama di web dan CLI. Identitas RLS ditambahkan
  ke embed token hanya bila dataset mensyaratkannya: roles dikirim bila
  `isEffectiveIdentityRolesRequired`, username saja bila hanya
  `isEffectiveIdentityRequired`, dan tidak ada identitas bila keduanya tidak
  diminta (`core/pbi_capture/embed.py`). Nilainya berasal dari
  `RLS_USERNAME`/`RLS_ROLES` (CLI) atau preferensi halaman Pengaturan (web),
  sehingga hasil capture mewakili pengguna yang dikonfigurasi, bukan pengguna
  yang sedang menjalankan perintah.

### 2.6 Ringkasan harapan

Tabel berikut adalah **harapan** berdasarkan dokumentasi, bukan hasil uji.
Pembuktiannya ada di Bagian 5.

| Fitur | Tanpa peran | Viewer | Build saja | Contributor |
|---|---|---|---|---|
| Daftar workspace/dataset (member REST) | Gagal | Berhasil bila anggota | Berhasil | Berhasil |
| Metadata XMLA | Gagal | Gagal | Berhasil | Berhasil |
| Preview values | Gagal | Gagal | Berhasil (RLS berlaku) | Berhasil |
| `getDefinition` | Gagal | Gagal (butuh Write) | Gagal (butuh Write) | Berhasil |
| Analisa Desktop | Tergantung akses instance lokal dan berkas `.pbix` | | | |
| Table sources | Gagal | Gagal | Berhasil (XMLA) | Berhasil |
| Lineage live (Fabric beta) | Gagal | **BELUM DIVERIFIKASI** | **BELUM DIVERIFIKASI** | **BELUM DIVERIFIKASI** |
| Screenshot | Gagal | **BELUM DIVERIFIKASI** | **BELUM DIVERIFIKASI** | **BELUM DIVERIFIKASI** |
| Restore | Gagal | Gagal | Gagal | Berhasil |
| Refresh partisi | Gagal | Gagal | Gagal | Berhasil |

---

## 3. Library dan komponen pihak ketiga

### 3.1 Komponen .NET di `libs/`

Versi diambil dari metadata berkas (`ProductVersion`/`FileVersion`), diperiksa
9 Desember 2026. Tanda tangan digital diperiksa dengan
`Get-AuthenticodeSignature`.

| Komponen | ProductVersion | FileVersion | Penerbit di metadata | Tanda tangan | Fungsi | Lisensi |
|---|---|---|---|---|---|---|
| `Microsoft.AnalysisServices.AdomdClient.dll` | 19.120.1.0 | 17.0.103.16 | Microsoft Corporation | Valid, `CN=Microsoft Corporation` | Query DMV dan DAX | Proprietary Microsoft |
| `Microsoft.AnalysisServices.dll` | 19.120.1.0 | 17.0.103.16 | Microsoft Corporation | Valid | Objek model (TOM) | Proprietary Microsoft |
| `Microsoft.AnalysisServices.Core.dll` | 19.120.1.0 | 17.0.103.16 | Microsoft Corporation | Valid | Inti TOM | Proprietary Microsoft |
| `Microsoft.AnalysisServices.Tabular.dll` | 19.120.1.0 | 17.0.103.16 | Microsoft Corporation | Valid | Model tabular | Proprietary Microsoft |
| `Microsoft.AnalysisServices.Tabular.Json.dll` | 19.120.1.0 | 17.0.103.16 | Microsoft Corporation | Valid | Serialisasi TMSL | Proprietary Microsoft |
| `Microsoft.AnalysisServices.SPClient.Interfaces.dll` | 19.120.1.0 | 17.0.103.16 | Microsoft Corporation | Valid | Antarmuka SharePoint | Proprietary Microsoft |
| `Microsoft.Identity.Client.dll` (MSAL.NET) | 4.83.3 | 4.83.3.0 | Microsoft Corporation | Valid | Autentikasi | MIT |
| `Microsoft.Identity.Client.Broker.dll` | 4.83.3 | 4.83.3.0 | Microsoft Corporation | Valid | Broker autentikasi | MIT |
| `Microsoft.Identity.Client.NativeInterop.dll` | 0.20.4 | 0.20.4.0 | Microsoft.Identity.Client.NativeInterop | Valid, `CN=Microsoft Corporation` | Interop native MSAL | MIT |
| `Microsoft.IdentityModel.Abstractions.dll` | 8.16.0 | 8.16.0.26043 | Microsoft Corporation | Valid | Abstraksi token | MIT |
| `Newtonsoft.Json.dll` | 13.0.3 | 13.0.3.27908 | Newtonsoft | Valid, `CN=Microsoft Windows` (penandatanganan NuGet) | Serialisasi JSON | MIT |
| `System.*.dll` (11 berkas) | beragam | beragam | Microsoft Corporation / .NET | Valid | Dependensi .NET | MIT |
| `msalruntime*.dll` (3 berkas) | tidak ada metadata versi | - | Microsoft Corporation | Valid, `CN=Microsoft Corporation` | Runtime native MSAL | MIT menurut paket `Microsoft.Identity.Client.NativeInterop`; teks lisensi **BELUM DIVERIFIKASI** |

Catatan:

- `ProductVersion` dan `FileVersion` berbeda. Dokumen dan kode menyebut
  **19.120.1.0** (ProductVersion); Windows menampilkan 17.0.103.16 pada properti
  berkas.
- DLL Microsoft **bukan open source**. Isi lisensi dan hak redistribusinya
  **BELUM DIVERIFIKASI**: perlu mengunduh paket NuGet resmi, membaca berkas
  lisensi di dalamnya, lalu mengutip klausulnya.
- Kecocokan hash DLL dengan paket NuGet resmi **BELUM DIVERIFIKASI**.

### 3.2 Paket Python

Versi adalah versi yang terpasang saat pemeriksaan, bukan batas minimum di
`requirements.txt`. Lisensi dibaca dari berkas lisensi di dalam paket terpasang.

| Paket | Versi terpasang | Batas di `requirements.txt` | Fungsi | Lisensi |
|---|---|---|---|---|
| `playwright` | 1.65.1 | `>=1.45` | Browser otomasi untuk screenshot | Apache-2.0 |
| `uvicorn` | 0.54.0 | `>=0.30,<1.0` | Server ASGI lokal | BSD-3-Clause |
| `fastapi` | 0.163.2 | `>=0.115,<1.0` | Kerangka API lokal | MIT |
| `pandas` | 3.1.0 | `>=2.0` | Pengolahan tabel | BSD-3-Clause |
| `python-dotenv` | 1.2.4 | `>=1.0,<2.0` | Membaca `.env` | BSD-3-Clause |
| `pythonnet` | 3.2.1 | `>=3.0` | Menghubungkan .NET dan Python | MIT |
| `openpyxl` | 3.1.5 | `>=3.1` | Menulis XLSX | MIT |
| `msal` | 1.39.0 | `>=1.28,<2.0` | Autentikasi Entra | MIT |
| `azure-identity` | 1.27.0 | `>=1.17,<2.0` | Login browser akun 365 | MIT |
| `requests` | 2.34.2 | `>=2.31,<3.0` | HTTP (hanya `core/api/transport.py`) | Apache-2.0 |
| `httpx` | 0.28.1 | `>=0.27,<1.0` | Klien HTTP uji | BSD-3-Clause |
| `jinja2` | 3.1.6 | `>=3.1` | Template TSD | BSD-3-Clause |
| `msal-extensions` | 1.3.1 | transitif (`azure-identity`) | Cache token persisten | MIT |

Dependensi build, tidak ikut sebagai kode aplikasi:

| Paket | Versi | Fungsi | Lisensi |
|---|---|---|---|
| `pyinstaller` | 6.22.3 | Membuat executable | GPL-2.0-atau-lebih-baru **dengan Bootloader Exception**; run-time hooks Apache-2.0 |

Teks lengkap lisensi pihak ketiga ada di [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md).

### 3.3 Aset web dan katalog aturan

| Aset | Versi/sumber | Lisensi |
|---|---|---|
| Prism (`web/vendor/prism/`) | core + DAX + JSON | MIT (Lea Verou) |
| Lucide (`web/vendor/lucide/`) | 0.468.0 | ISC; sebagian berasal dari Feather (MIT) |
| `rules/BPARules.json` | Microsoft / Tabular Editor Best Practice Analyzer | MIT |
| `rules/PBIInspector-rules.json` | PBI Inspector (NatVanG) | MIT |
| `rules/custom_visuals.json` | DataChant/PowerBI-Visuals-AppSource, 1.376 visual, dibuat 9 Desember 2026 | MIT |
| `rules/m_connectors.json` | Dokumentasi Power Query Microsoft | Dokumentasi, bukan kode |
| `templates/tsd.template.html` | Repositori terpisah `template-tsd` | **BELUM DIVERIFIKASI** |

Sumber dan tanggal penyalinan tercatat di `rules/README.md`.

### 3.4 Runtime eksternal

| Komponen | Diperoleh dari | Lisensi | Catatan |
|---|---|---|---|
| Chromium | Diunduh Playwright saat instalasi/pemakaian pertama | BSD-3-Clause dan notice tambahan | Tidak dibundel di installer |
| `powerbi-client` 2.19.1 | `cdnjs.cloudflare.com` saat capture | MIT | Dimuat runtime dari CDN, tidak disalin ke repo |
| PyInstaller bootloader | Dibundel ke executable | GPL-2.0 + Bootloader Exception | Pengecualian mengizinkan distribusi executable gabungan |

---

## 4. Ketentuan pemakaian API dan lisensi

### 4.1 Microsoft APIs Terms of Use

Sumber: [Microsoft APIs Terms of Use][terms] (versi Oktober 2025, diakses
9 Desember 2026). Halaman lama `powerbi.microsoft.com/api-terms` tidak lagi
tersedia (mengembalikan 404); dokumen yang berlaku adalah halaman tersebut.

Bagian 3(b) adalah daftar larangan ("You may NOT:"), sehingga setiap kutipan di
bawah ini adalah perbuatan yang dilarang. Teks asli:

> **3(b)(4)** "Scrape, build databases or otherwise create copies of any data
> accessed or obtained using the Microsoft APIs, except as necessary to enable
> an intended usage scenario for your Application;"

> **3(b)(5)** "Request from the Microsoft APIs more than the minimum amount of
> data, or more than the minimum permissions to the types of data, that your
> Application needs for Customers to use the intended functionality of your
> Application;"

> **3(b)(11)** "Request, use or make available any data obtained using the
> Microsoft APIs outside any permissions expressly granted by Customers in
> connection with using your Application;"

> **3(b)(14)** "Redistribute or resell, or sublicense access to, the Microsoft
> APIs, any data obtained using the Microsoft APIs, or any other Microsoft
> Offering accessed through the Microsoft APIs; or"

> **4. Security** "Your Application must use reasonable security measures to
> protect the private data of your users." . "You must have a process to
> respond to any vulnerabilities in your Application ."

> **5(c)** "implement proper retention and deletion policies, including
> deleting all data when your user abandons your Application, uninstalls your
> Application, closes its account with you, or abandons the account,"

Pemetaan ke fitur:

| Ketentuan | Fitur yang bersinggungan | Status |
|---|---|---|
| 3(b)(4) - membuat salinan/basis data | Backup (baris 13), ekspor XLSX/CSV/JSON, cache memori | Salinan dibuat untuk kebutuhan analisa/pemulihan; tidak ada database persisten lintas pengguna. Kecukupan "necessary" **BELUM DIVERIFIKASI** |
| 3(b)(5) - data minimum | Preview values (maks. 500 baris), member REST per workspace, Fabric downstream/upstream per item | Pembatasan sudah diterapkan di kode; kecukupan "minimum" **BELUM DIVERIFIKASI** |
| 3(b)(11) - di luar izin yang diberikan | Ekspor hasil dibagikan ke pihak di luar workspace; CLI service principal membaca metadata tanpa RLS | Aplikasi tidak membatasi tujuan distribusi ekspor; perlu kebijakan pengguna |
| 3(b)(14) - redistribusi | Ekspor/backup dibagikan ke pihak di luar organisasi | Perlu kebijakan; aplikasi tidak membatasi tujuan distribusi |
| 4 - keamanan dan proses kerentanan | Seluruh aplikasi | Prosedur pelaporan ada di `SECURITY.md` (GitHub Security Advisories); pemberitahuan kebocoran data ke Microsoft **BELUM DIVERIFIKASI** |
| 5(c) - retensi dan penghapusan | `outputs/`, `data/`, cache token | **Belum ada** mekanisme penghapusan otomatis saat pengguna berhenti memakai aplikasi |

### 4.2 Fabric REST, XMLA, dan Microsoft Graph

- Bagian 2(a)(2) Microsoft APIs Terms menyatakan bahwa *Accompanying Terms*
  berlaku bila ada dan telah diterima. Apakah Fabric REST API (termasuk endpoint
  beta `relations`), XMLA endpoint, dan Power BI member REST memiliki
  *Accompanying Terms* yang menggantikan sebagian ketentuan umum:
  **BELUM DIVERIFIKASI**.
- Yang perlu dibaca: Microsoft Product Terms, dokumentasi Fabric/Power BI yang
  berlaku untuk organisasi.
- Microsoft Graph **tidak lagi dipakai** aplikasi (fitur upload snapshot sudah
  dihapus).
- Bagian 2(b) mewajibkan pendaftaran aplikasi bila dokumentasi API
  mensyaratkannya. Aplikasi web memakai registrasi bawaan `azure-identity`
  tanpa `client_id` sendiri (Bagian 6); apakah itu memenuhi bagian 2(b)
  **BELUM DIVERIFIKASI**.

### 4.3 Lisensi DLL Microsoft

- DLL Analysis Services (ADOMD, AMO/TOM) **bukan open source**.
- Isi lisensi, batas pemakaian, dan hak redistribusi: **BELUM DIVERIFIKASI**.
- Langkah yang diperlukan: unduh `Microsoft.AnalysisServices` dan
  `Microsoft.AnalysisServices.AdomdClient` versi 19.120.1 dari NuGet, baca
  berkas lisensi di dalam paket, kutip klausul yang relevan, lalu simpan
  salinannya di `THIRD_PARTY_NOTICES.md`.

### 4.4 Lisensi repositori

- Kode repositori BI Tools memakai **Apache License, Version 2.0** mulai
  1 Januari 2027. Pemegang hak cipta: **Bayu Okta Krisdianto**.
- Teks lisensi lengkap ada di [`LICENSE`](../LICENSE); pemberitahuan hak cipta
  proyek ada di [`NOTICE`](../NOTICE).
- Apache License 2.0 **tidak mengubah** lisensi komponen pihak ketiga dan tidak
  memberikan hak tambahan atas DLL Microsoft. Komponen pihak ketiga diatur di
  [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md) serta berkas lisensi
  masing-masing di `web/vendor/`.
- Paket distribusi (ZIP portable dan installer) menyertakan `LICENSE`,
  `NOTICE`, dan `THIRD_PARTY_NOTICES.md` di folder aplikasi; installer juga
  menampilkan halaman lisensi.
- Sebelum 1 Januari 2027 repositori memakai lisensi proprietary; ketentuan
  Apache License 2.0 berlaku untuk kode sejak perubahan berkas `LICENSE`
  tersebut.

---

## 5. Matriks uji

Bagian ini **belum dijalankan**. Semua sel berstatus **BELUM DIVERIFIKASI**.
Pengisian dilakukan manual di tenant uji, bukan di tenant produksi.

### 5.1 Cara mengisi

1. Siapkan enam akun uji dan tiga kapasitas uji (lihat 5.2).
2. Untuk setiap kombinasi, jalankan sebelas aksi (lihat 5.3).
3. Catat pada setiap sel: `Berhasil` atau `Gagal`, pesan error yang muncul, dan
   tanggal pengujian.
4. Jangan menulis nama workspace, dataset, atau tenant asli di dokumen ini;
   gunakan penanda seperti `WS-UJI-1`.
5. Bila hasil berbeda dari harapan di Bagian 2.6, catat perbedaannya dan
   perbarui Bagian 2.6 setelah diverifikasi.

### 5.2 Akun dan kapasitas

| Kode | Akun | Peran di workspace uji |
|---|---|---|
| A | Akun tanpa peran apa pun | - |
| B | Lisensi Free | Viewer |
| C | Lisensi Free | Build saja |
| D | Lisensi Pro | Viewer |
| E | Lisensi Pro | Build |
| F | Lisensi Pro | Contributor |

| Kode | Kapasitas |
|---|---|
| K1 | Shared / Pro (tanpa kapasitas khusus) |
| K2 | Premium atau Fabric F64 ke atas |
| K3 | Fabric di bawah F64 |

### 5.3 Tabel hasil

Isi kolom `Hasil`, `Pesan error`, dan `Tanggal` untuk setiap sel.

**Akun A - tanpa peran**

| Aksi | K1 | K2 | K3 |
|---|---|---|---|
| Daftar workspace | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Daftar dataset | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Ekstraksi metadata XMLA | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Preview values | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| `getDefinition` | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Analisa Service (`relations/downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Lineage live (`relations/upstream`/`downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Screenshot | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Backup | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Restore | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Refresh partisi | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Sign out lalu cek cache token | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |

**Akun B - Free, Viewer**

| Aksi | K1 | K2 | K3 |
|---|---|---|---|
| Daftar workspace | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Daftar dataset | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Ekstraksi metadata XMLA | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Preview values | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| `getDefinition` | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Analisa Service (`relations/downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Lineage live (`relations/upstream`/`downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Screenshot | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Backup | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Restore | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Refresh partisi | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Sign out lalu cek cache token | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |

**Akun C - Free, Build saja**

| Aksi | K1 | K2 | K3 |
|---|---|---|---|
| Daftar workspace | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Daftar dataset | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Ekstraksi metadata XMLA | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Preview values | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| `getDefinition` | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Analisa Service (`relations/downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Lineage live (`relations/upstream`/`downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Screenshot | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Backup | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Restore | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Refresh partisi | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Sign out lalu cek cache token | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |

**Akun D - Pro, Viewer**

| Aksi | K1 | K2 | K3 |
|---|---|---|---|
| Daftar workspace | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Daftar dataset | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Ekstraksi metadata XMLA | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Preview values | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| `getDefinition` | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Analisa Service (`relations/downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Lineage live (`relations/upstream`/`downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Screenshot | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Backup | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Restore | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Refresh partisi | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Sign out lalu cek cache token | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |

**Akun E - Pro, Build**

| Aksi | K1 | K2 | K3 |
|---|---|---|---|
| Daftar workspace | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Daftar dataset | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Ekstraksi metadata XMLA | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Preview values | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| `getDefinition` | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Analisa Service (`relations/downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Lineage live (`relations/upstream`/`downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Screenshot | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Backup | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Restore | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Refresh partisi | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Sign out lalu cek cache token | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |

**Akun F - Pro, Contributor**

| Aksi | K1 | K2 | K3 |
|---|---|---|---|
| Daftar workspace | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Daftar dataset | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Ekstraksi metadata XMLA | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Preview values | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| `getDefinition` | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Analisa Service (`relations/downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Lineage live (`relations/upstream`/`downstream`) | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Screenshot | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Backup | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Restore | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Refresh partisi | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |
| Sign out lalu cek cache token | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI | BELUM DIVERIFIKASI |

### 5.4 Uji tambahan yang tidak bergantung peran

| Uji | Harapan | Hasil |
|---|---|---|
| `Sign out` lalu periksa `%LOCALAPPDATA%\.IdentityService\bi-tools.nocae` | Berkas terhapus | BELUM DIVERIFIKASI |
| Login ulang setelah `Sign out` tanpa memasukkan kredensial | Kredensial diminta kembali | BELUM DIVERIFIKASI |
| Jalankan capture saat CDN tidak dapat diakses | Capture gagal dengan pesan jelas | BELUM DIVERIFIKASI |
| Jalankan Lineage saat Fabric relations gagal | Graph/empty state dengan warning, bukan data karangan | BELUM DIVERIFIKASI |
| Jalankan Analisa Service saat `relations/downstream` gagal | Analisa model tetap jalan dengan cakupan tidak lengkap (`Needs review`) | BELUM DIVERIFIKASI |
| Buka `outputs/` sebagai akun Windows lain | Berkas dapat dibaca | BELUM DIVERIFIKASI |

---

## 6. Risiko yang belum ditutup

Setiap risiko menyebut dampak, bukti, dan rencana. Status "terbuka" berarti
belum ada perbaikan di kode.

| # | Risiko | Dampak | Bukti | Rencana | Status |
|---|---|---|---|---|---|
| 1 | Aset capture dimuat dari CDN eksternal | Capture bergantung pada ketersediaan dan integritas `cdnjs.cloudflare.com`; ada permintaan keluar saat capture | `core/pbi_capture/capture.py` | Salin `powerbi-client` ke `web/vendor/` dan sajikan lokal | Terbuka |
| 2 | Screenshot dan preview memuat nilai data | Berkas HTML/PNG dan tampilan browser memuat angka report | `core/pbi_capture/`, `core/analysis_query.py` | Dokumentasikan; terapkan kebijakan retensi `outputs/`; pertimbangkan mode tanpa nilai | Terbuka |
| 3 | `outputs/` dan `data/` tidak dienkripsi | Siapa pun dengan akses folder dapat membaca definisi dan metadata | `core/paths.py` | Gunakan folder dengan izin ketat; pertimbangkan enkripsi disk | Terbuka |
| 4 | Web memakai app registration bawaan `azure-identity` | Persetujuan dan branding bergantung pada aplikasi pihak pertama Microsoft, bukan aplikasi organisasi | `core/auth.py::UserSession.credential` (tanpa `client_id`) | Daftarkan app registration organisasi bila kebijakan menuntut | Terbuka |
| 5 | Service principal melewati RLS | CLI membaca metadata dan definisi tanpa penyaringan RLS | `core/auth.py::ServicePrincipal`; dokumentasi XMLA | Batasi akses SP; dokumentasikan pada pengguna CLI | Terbuka |
| 6 | Lisensi DLL Microsoft belum diverifikasi | Distribusi ulang DLL bisa melanggar ketentuan Microsoft | `libs/*.dll` | Baca lisensi NuGet resmi, kutip, dan simpan | Terbuka |
| 7 | Cache token memakai lokasi default bersama alat lain | Berkas cache berada di folder yang sama dengan alat Microsoft lain | `%LOCALAPPDATA%\.IdentityService\` | Nama cache sudah dipisah (`bi-tools`); pertimbangkan lokasi khusus aplikasi | Terbuka (rendah) |
| 8 | Restore menimpa definisi tanpa pembatalan | Kesalahan restore tidak dapat diurungkan dari aplikasi | `core/restore.py` | Wajibkan backup sebelum restore; dokumentasikan prosedur rollback | Terbuka |
| 9 | Tidak ada kebijakan retensi dan penghapusan | Data di `outputs/`, `data/`, dan cache token bertahan setelah pengguna berhenti memakai aplikasi; bertentangan dengan Microsoft APIs Terms bagian 5(c) | Tidak ada kode yang menghapus data berdasarkan masa simpan atau status pengguna | Tetapkan masa simpan, sediakan perintah pembersihan, dokumentasikan di README | Terbuka |
| 10 | Packaged executable belum ditandatangani | SmartScreen atau Windows 11 Smart App Control dapat memblokir `bi-tools-cli.exe` (WinError 4551) | `packaging/` dan dokumentasi rilis | Gunakan build yang ditandatangani atau izin IT | Terbuka |
| 11 | Bergantung pada endpoint Fabric REST beta | Perubahan/permission endpoint `relations` dapat membuat report discovery dan Lineage gagal | `core/fabric_api.py`, `core/item_lineage.py` | Tangani kegagalan sebagai warning/cakupan tidak lengkap (sudah dilakukan); pantau perubahan API | Terbuka |
| 12 | Pelaporan kebocoran data ke Microsoft belum diverifikasi | Kewajiban pemberitahuan insiden menurut Microsoft APIs Terms belum jelas | `SECURITY.md` hanya memuat pelaporan kerentanan | Konsultasikan dengan tim kepatuhan | Terbuka |

Risiko yang sudah ditutup pada revisi sebelumnya:

- `Sign out` kini menghapus cache token persisten
  (`core/auth.py::clear_token_cache`), dan dokumentasi tidak lagi menyatakan
  token hanya di memori.
- Snapshot bersama dan seluruh jalur database persisten/Admin API/sync sudah
  dihapus, sehingga risiko pembacaan metadata lintas pengguna oleh penerima
  folder SharePoint tidak ada lagi.
- `THIRD_PARTY_NOTICES.md`, `LICENSE` (Apache-2.0), dan `NOTICE` tersedia;
  lisensi pihak ketiga tetap dicantumkan terpisah.
- Proses pelaporan kerentanan tersedia di `SECURITY.md`.

---

## Lampiran A - Peta kode

| Topik | Berkas dan fungsi |
|---|---|
| Login akun 365, cache token | `core/auth.py::UserSession` |
| Service principal CLI | `core/auth.py::ServicePrincipal` |
| Transport HTTP tunggal | `core/api/transport.py::Transport` |
| Member REST Power BI | `core/powerbi_rest.py::PowerBIClient`, `core/workspace_directory.py` |
| Fabric `getDefinition`/`updateDefinition`/relations | `core/fabric_api.py::FabricReportClient` |
| Lineage live dan deteksi App | `core/item_lineage.py`, `core/app_reports.py` |
| XMLA/ADOMD | `core/xmla_client.py`, `core/model.py`, `core/column_stats.py` |
| Analisa Service/Desktop | `core/usage_service.py`, `core/analysis_scan.py` |
| TOM/TMSL (tulis partisi, compare) | `core/tom_client.py`, `cli/partition.py`, `cli/tom_worker.py` |
| Preview nilai | `core/analysis_query.py` |
| Screenshot | `core/pbi_capture/` |
| Backup/restore | `core/backup.py`, `core/restore.py`, `core/pbip_project.py` |
| Keamanan server lokal | `server/security.py` |
| Lokasi runtime | `core/paths.py` |
| Cek pembaruan | `core/update_check.py` |
| Distribusi lisensi | `packaging/bi_tools.spec`, `packaging/bi-tools.iss` |

## Lampiran B - Istilah

| Istilah | Arti |
|---|---|
| ADOMD | Pustaka .NET untuk mengirim query ke model Analysis Services |
| DMV | Dynamic Management View: tabel status internal model |
| TOM | Tabular Object Model: objek .NET untuk membaca/mengubah model |
| TMSL | Tabular Model Scripting Language: perintah JSON untuk model |
| DAX | Bahasa ekspresi measure dan calculated column |
| M / Power Query | Bahasa transformasi data pada partisi |
| RLS / OLS | Row/object level security: pembatasan baris atau objek per role |
| PBIR | Format definisi report Power BI (satu berkas per objek) |
| Embed token | Token sementara untuk menampilkan report di halaman lain |
| Fabric relations beta | Endpoint `relations/upstream`/`relations/downstream?beta=true` untuk relasi item workspace |
| Member REST | Endpoint Power BI REST untuk pengguna/anggota workspace, tanpa izin admin |

[xmla]: https://learn.microsoft.com/en-us/fabric/enterprise/powerbi/service-premium-connect-tools
[perm]: https://learn.microsoft.com/en-us/power-bi/connect-data/service-datasets-permissions
[defm]: https://learn.microsoft.com/en-us/rest/api/fabric/semanticmodel/items/get-semantic-model-definition
[defr]: https://learn.microsoft.com/en-us/rest/api/fabric/report/items/get-report-definition
[terms]: https://learn.microsoft.com/en-us/legal/microsoft-apis/terms-of-use
