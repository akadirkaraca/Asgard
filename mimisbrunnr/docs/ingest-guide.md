# Ingest Rehberi — kaynakları nasıl konumlandırıp indexlerim

Bu rehber, bir expert'in bilgi kaynaklarını Google Drive (veya yerel) üzerinden
`/ingest` ile yerel vektör DB'ye nasıl aktaracağını **adım adım** anlatır. Amaç:
yapıyı tam anlaman ve küçük değişiklikleri Claude Code'a sormadan kendin
halledebilmen.

---

## Zihinsel model: Drive'da **iki ayrı** konum var

Bunu karıştırmak en sık yapılan hata. Birbirinden bağımsız iki şey:

| # | Ne | Nerede | İçinde ne var |
|---|---|---|---|
| **1** | **Expert paketi** | `<DRIVE_FOLDER>/experts/<expert-adı>/` | `agent.md` + `sources.yaml` |
| **2** | **Bilgi kaynakları** (asıl dökümanlar) | *senin seçtiğin herhangi bir klasör(ler)* | `.md` / `.txt` / Google Docs |

- **(1)** expert'in *kişiliğini* ve *hangi kaynakları kullanacağını* tanımlar → `/expert` bunu indirir.
- **(2)** vektörleştirilecek *gerçek içeriktir* → `/ingest` bunu embed eder.
- Bağlantı: **(1)**'deki `sources.yaml`, **(2)**'deki klasörün **id**'sini işaret eder.

İkisi aynı klasör de olabilir ama ayrı tutmak çok daha temiz.

---

## Bölüm A — Bir kerelik kurulum (env var)

`/expert`'in paketi Drive'da nerede arayacağını bilmesi için **kök experts
klasörünü** bir env var ile veriyorsun. `.mcp.json` bunu ortamdan okur
(`${MIMISBRUNNR_DRIVE_FOLDER:-}`).

`~/.bashrc`'ye ekle (sonra `source ~/.bashrc` ya da yeni terminal):

```bash
export MIMISBRUNNR_DRIVE_FOLDER="<kök-klasörün-drive-id'si>"
```

**Drive id nasıl alınır:** klasörü tarayıcıda aç, URL şuna benzer:

```
https://drive.google.com/drive/folders/1AbCdEf...XYZ
                                        └──────┬──────┘
                                        işte bu id
```

İlgili diğer env var'lar (hepsinin makul varsayılanı var, dokunmasan da olur):

| Değişken | Varsayılan | İş |
|---|---|---|
| `MIMISBRUNNR_DRIVE_FOLDER` | _(boş)_ | expert paketlerinin kök klasörü |
| `MIMISBRUNNR_EXPERTS_DIR` | `~/.mimisbrunnr/experts` | indirilen paketlerin yerel cache'i |
| `MIMISBRUNNR_DB_PATH` | `~/.mimisbrunnr/db` | yerel LanceDB vektör deposu |
| `MIMISBRUNNR_EMBED_MODEL` | `intfloat/multilingual-e5-large` | embedding modeli |

---

## Bölüm B — Drive'da yapıyı kurma (adım adım)

Diyelim expert adın `robotic-arm-gripper-expert`.

**1. Kök + experts iskeleti** (Drive web arayüzünde klasör oluştur):

```
Mimisbrunnr/                         ← MIMISBRUNNR_DRIVE_FOLDER = bunun id'si
└── experts/
    └── robotic-arm-gripper-expert/
        ├── agent.md
        └── sources.yaml
```

**2. Bilgi kaynakları klasörü** (ayrı, istediğin yere):

```
GripperDocs/                         ← bu klasörün id'sini not al
├── grasp-control.md
├── force-sensing.md
└── kinematics.md
```

> ⚠️ İlk deneme için **`.md` / `.txt`** ya da **Google Docs** kullan. **PDF
> kullanma** — şu an pipeline içeriği düz metin olarak alıyor; PDF'in ham
> byte'ları metin değildir, çöp embed olur. (PDF desteği sonraya.)

**3. `GripperDocs` klasörünün id'sini kopyala** (URL'den) — `sources.yaml`'a
koyacağız.

---

## Bölüm C — İki dosyanın içeriği

### `agent.md` (kişilik + kurallar)

`examples/experts/robotic-arm-gripper-expert/agent.md` şablonunu direkt
yükleyebilirsin. Kritik kurallar (`security.py` bunları zorluyor):

```markdown
---
name: robotic-arm-gripper-expert        # ZORUNLU, klasör adıyla aynı olsun
description: ...                          # ne zaman kullanılacağını anlatır
tools: Read                              # sadece allowlist: Read, Grep, Glob, mcp__mimisbrunnr__*
model: sonnet                            # opsiyonel
---

You are a senior robotics engineer specializing in robotic-arm grippers...
(buradan aşağısı serbest — persona)
```

> `tools:` içine `Bash`/`Write`/başka MCP yazarsan **install reddedilir**
> (güvenlik). Boş bırakırsan da olur.

### `sources.yaml` (hangi kaynaklar)

```yaml
expert: robotic-arm-gripper-expert

sources:
  drive_folders:
    - id: "1GripperDocsKlasorId..."     # ← Bölüm B-3'teki id buraya
      label: gripper-docs
  drive_files: []                        # tekil dosya istersen: - id: "..."
  notebooklm: []                         # notebook id'leri (notebooklm-mcp gerekir)
  local_dirs: []                         # yereldeki klasör(ler) — Bölüm F
```

Kullanmadığın bölümü `[]` bırak.

---

## Bölüm D — Çalıştırma sırası

Bir proje dizininde `claude` aç. **Önce plugin güncel mi:** M2 tool'ları + yeni
bağımlılıklar için son sürümde ol (`/plugin` ile mimisbrunnr'ı güncelle/yeniden
kur; `uvx` ilk çalıştırmada `fastembed/lancedb/chonkie`'yi kurar).

**1. Expert'i kur:**

```
/expert robotic-arm-gripper-expert bir test sorusu
```

Bu, paketi Drive'dan indirir, `.claude/agents/`'a yazar ve
`~/.mimisbrunnr/experts/<ad>/`'a **cache**'ler. İlk kurulumdan sonra *"restart
claude"* der — subagent'ı konuşturmak için gerekir ama **ingest için gerekmez**.

**2. Kaynakları indexle:**

```
/ingest robotic-arm-gripper-expert
```

Bu, cache'teki `sources.yaml`'ı okur → Drive'daki `GripperDocs`'u listeler →
`ingest_plan` → her dosyayı çekip `ingest_source` ile embed eder.

> İlk `/ingest` embedding modelini (**~2.2 GB, multilingual-e5-large**) bir kez
> indirir; sonrası tamamen offline.

**3. Doğrula:**

```
status        (mimisbrunnr tool'u) → "index": {chunks, sources, memberships}
search        → örn. search(expert="robotic-arm-gripper-expert", query="grasp force")
```

`chunks > 0` ve `search` alakalı parça döndürüyorsa çalışıyor demektir.

---

## Bölüm E — "Küçük değişikliği kendim nasıl yaparım"

3 tür değişiklik var, üçü **farklı** yerden yönetiliyor:

### 1) Kaynak *içeriği* değişti / yeni döküman ekledim

→ Drive'daki `GripperDocs`'a dosyayı ekle/düzenle, sonra tekrar `/ingest <ad>`.
Değişmemiş dosyalar `modifiedTime` ile atlanır, sadece değişen/yeni olan yeniden
embed edilir. **En kolay, en sık senaryo.**

### 2) *Kaynak listesi* değişti (yeni klasör/dosya id'si ekledim)

⚠️ Dikkat: `/ingest`, `sources.yaml`'ın **Drive'daki değil, yerel cache'teki**
kopyasını okur. Drive'da değiştirmen tek başına yetmez. İki seçenek:

- **Hızlı yol:** yerel cache dosyasını doğrudan düzelt:
  `~/.mimisbrunnr/experts/robotic-arm-gripper-expert/sources.yaml`
  (editörle aç, id'yi ekle, kaydet) → sonra `/ingest`.
- **Temiz yol:** cache'i sıfırla, `/expert` ile paketi yeniden indirt:
  ```bash
  rm -rf ~/.mimisbrunnr/experts/robotic-arm-gripper-expert
  rm .claude/agents/robotic-arm-gripper-expert.md
  ```
  sonra `/expert <ad> ...` (yeniden indirir) → `/ingest`.

### 3) *Persona* değişti (agent.md düzenledim)

→ Drive'da `agent.md`'yi düzelt, sonra yukarıdaki **"temiz yol"** ile cache'i
silip `/expert` ile yeniden indir (+ claude restart). Persona subagent dosyasında
yaşar; Drive'ı değiştirmek tek başına yereli güncellemez.

### Bir kaynağı tamamen kaldırmak

→ `deindex_expert(expert="...")` tool'u: expert'in üyeliklerini siler, başka
expert kullanmıyorsa chunk'ları da prune eder.

---

## Bölüm F — En basit alternatif: Drive'sız (`local_dirs`)

Drive'la uğraşmadan mekanizmayı görmek/geliştirmek istersen, **tamamen yerel** ve
**kendi kendine yeten** yol:

`sources.yaml`:

```yaml
expert: robotic-arm-gripper-expert
sources:
  local_dirs:
    - /home/akadir/gripper-docs      # buraya .md/.txt dosyalarını at
```

Sonra `/ingest <ad>` → server dosyaları **doğrudan** okur (Drive MCP yok, ağ
yok). İçerik değiştirmek = klasöre dosya bırak/düzenle, tekrar `/ingest`; mtime
ile otomatik dedup. "Kendim hallederim" için en pürüzsüz akış bu.

---

## Nasıl çalışıyor (özet)

- Depolama **kaynağa göre** (source-addressed): aynı kaynağı 2 expert kullansa da
  **bir kez** embed edilir. `expert_sources` tablosu expert→kaynak üyeliğini,
  `chunks` tablosu kaynağa bağlı parçaları tutar.
- Değişmemiş kaynak `version` (Drive `modifiedTime` / dosya mtime) ile atlanır;
  versiyon yoksa içerik **hash**'iyle dedup edilir (fetch olur ama yeniden embed
  olmaz).
- Chunk'lama chonkie (token-bazlı, model tokenizer'ı, 480 token); embedding
  `multilingual-e5-large` (1024-dim, çok-dilli, yerel CPU); depo LanceDB
  (vektör + opsiyonel BM25 hybrid).
- Retrieval `search` tool'uyla hazır; expert'in cevabına query-time bağlanması
  **M3**.
