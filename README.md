# agentic-ssh-mcp

Claude gibi yapay zekâ ajanlarının uzak sunucularda SSH ile komut çalıştırmasını sağlayan bir MCP sunucusu.

Ajan bir sunucuda komut çalıştırınca çıktı çoğu zaman binlerce satır olur ve hepsi modelin bağlamına dolar. Bu sunucu çıktıyı doğrudan döndürmez. Önce işin durumunu ve kısa bir özetini verir; tam çıktı gerekirse ayrıca istenir. Böylece uzun log'lar, Kubernetes pod çıktıları ya da hata dökümleri bağlamı şişirmez.

## Ne yapar

- **Komut çalıştırır.** Parola, SSH anahtarı ya da ssh-agent ile bağlanır. Komut beklenerek ya da arka planda çalışabilir.
- **Çıktıyı ayrı tutar.** `ssh_execute` ve `check_job_status` ham `stdout`/`stderr` döndürmez. Tam çıktı `get_job_output` ile alınır.
- **Hata olunca son satırları ekler.** Komut başarısız olursa çıktının son 50 karakteri `tail` alanında gelir.
- **Log özetler.** İki seviye var:
  - `basic`: Tekrarlayan satırları ve zaman damgalarını sadeleştirip hata kalıplarını gruplar. Ek bir şey gerektirmez.
  - `extreme`: `basic` sonucunu yerel bir dil modeline (Ollama, varsayılan `phi3:mini`) verip 2-3 cümlelik özet çıkarır. Ollama kapalıysa kendiliğinden `basic`'e döner.
- **Geçmişi saklar.** Her iş ve çıktısı yerel bir SQLite veritabanına yazılır. Bir sunucuda daha önce neler çalıştığı `get_ssh_history` ile görülür.
- **Parolaları maskeler.** İstek kayıtlarında `password`, `token`, `secret` gibi alanlar `***` olarak saklanır.

Her yanıtta `source` ve `authority` alanları bulunur. Model böylece verinin nereden geldiğini ayırt edebilir: canlı çalıştırma sonucu (`primary`), veritabanındaki durum (`replica`) ya da kaydedilmiş tam çıktı (`snapshot`).

## Kurulum

Python 3.10 veya üstü gerekir.

```bash
git clone https://github.com/MSelcukAkbas/agentic-ssh-mcp.git
cd agentic-ssh-mcp
pip install -r requirements.txt
```

Sunucuyu depo klasöründen başlatın:

```bash
python -m app.main
```

`python app/main.py` çalışmaz; modül olarak başlatılmalı.

### Claude Code'a eklemek

```bash
claude mcp add ssh -e PYTHONPATH=/yol/agentic-ssh-mcp -- python -m app.main
```

### Claude Desktop ve diğer istemciler

```json
{
  "mcpServers": {
    "ssh": {
      "command": "python",
      "args": ["-m", "app.main"],
      "env": {
        "PYTHONPATH": "C:\\yol\\agentic-ssh-mcp",
        "SSH_MCP_DB": "C:\\yol\\agentic-ssh-mcp\\.data\\ssh_mcp.db"
      }
    }
  }
}
```

### Ayarlar

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `SSH_MCP_DB` | `./.data/ssh_mcp.db` | İş geçmişinin tutulduğu SQLite dosyası |
| `OLLAMA_URL` | `http://localhost:11434/api/generate` | Ollama adresi |
| `OLLAMA_MODEL` | `phi3:mini` | `extreme` özet için kullanılan model |

Ollama isteğe bağlıdır. Sunucu açılırken Ollama'ya ulaşamazsa uyarı yazar ve yalnız `basic` özetle çalışmaya devam eder. Model, 10 dakika kullanılmazsa bellekten boşaltılır.

## Araçlar

### `ssh_execute`

Uzak sunucuda komut çalıştırır.

| Parametre | Tür | Açıklama |
|---|---|---|
| `host` | str | Sunucu adresi |
| `username` | str | SSH kullanıcısı |
| `command` | str | Çalıştırılacak komut |
| `password` | str, isteğe bağlı | Verilmezse SSH anahtarı / ssh-agent denenir |
| `timeout` | int, isteğe bağlı | Saniye; varsayılan 30 |
| `background` | bool | `true` ise hemen `job_id` döner |
| `summary` | `{enabled, mode}` | `mode`: `basic` veya `extreme` |

```json
{
  "job_id": "5e01f600-...",
  "status": "done",
  "exit_code": 0,
  "summary": "...",
  "details_available": true,
  "source": "execution",
  "authority": "primary"
}
```

### `check_job_status`

Bir işin durumunu, zamanlarını ve özetini verir. Hata varsa `tail` alanı eklenir.

### `get_job_output`

Bir işin tam `stdout` ve `stderr` çıktısını verir.

### `get_ssh_history`

Bir sunucu ve kullanıcı için geçmiş işleri yeniden eskiye listeler.

## Güvenlik notu

Sunucu anahtarı doğrulaması kapalıdır (`known_hosts=None`). Bu, ilk bağlantıda onay istememek için bilerek yapıldı; ama ortadaki adam saldırısına karşı koruma sağlamaz. Yalnız güvendiğiniz ağlardaki sunucularla kullanın.

## Klasör yapısı

```
app/
  core/        ayarlar, veri modelleri, parola maskeleme
  db/          SQLite bağlantısı ve sorgular
  jobs/        iş yöneticisi (beklemeli ve arka plan çalıştırma)
  mcp/         MCP araçları
  ssh/         asyncssh ile bağlantı
  summarizer/  log özetleme ve Ollama model yönetimi
  main.py      sunucunun başlangıç noktası
tests/
  smoke_test.py
```

## Test

```bash
python -m tests.smoke_test
```

Test gerçek bir sunucuya bağlanmaz. Ulaşılamayan bir adrese istek atarak hata yolunu, parola maskelemeyi, çıktı ayrımını, arka plan işlerini ve parolasız bağlantı denemesini kontrol eder.
