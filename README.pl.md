# pvepilot

[English](https://github.com/bauerpawel/pvepilot/blob/main/README.md) · [GitHub](https://github.com/bauerpawel/pvepilot)

Serwer MCP dla Proxmox VE. Niezależny klient API, bez powiązania z Proxmox Server Solutions GmbH.

Czyta klaster Proxmox VE 9 albo samodzielny węzeł i, po włączeniu flagi, może uruchomić, zamknąć, zatrzymać, zrestartować albo zrobić snapshot gościa. Klienci łączą się po Streamable HTTP na `/mcp`. Ten sam program działa w Dockerze albo w LXC na Debianie 13.

<!-- mcp-name: io.github.bauerpawel/pvepilot -->

Proxmox VE 8 jest poza zakresem. Proces mówi po HTTP. TLS kończy reverse proxy, gdy klient nie jest na tej samej maszynie.

## Bezpieczeństwo

- Wystaw endpoint MCP po HTTPS, jeśli łączy się z nim coś poza procesem na tym samym hoście. Sam pvepilot nie kończy TLS.
- Trzymaj `MCP_AUTH_TOKEN` i sekrety tokenów Proxmoxa poza gitem, historią powłoki, zrzutami ekranu i czatem. Gdy klient umie, niech czyta sekret ze zmiennej środowiskowej albo z pytania.
- `PROXMOX_VERIFY_SSL=false` wyłącza sprawdzanie certyfikatu. Start loguje ostrzeżenie. Nie używaj tego w sieci, której nie ufasz.
- Token zapisu może wyłączyć gościa i utworzyć snapshot. Ciąg `confirm` zatrzymuje pomyłkowe wywołanie narzędzia. Nie zatrzymuje klienta, który sam poda właściwy ciąg.
- Compose publikuje tylko `127.0.0.1:8000`. Nie publikuj `0.0.0.0:8000`, jeśli z przodu nie ma proxy albo zapory.

## Instalacja

Kroki 2–4 korzystają z plików repozytorium (poza `docker run` w kroku 2):

```bash
git clone https://github.com/bauerpawel/pvepilot.git
cd pvepilot
```

### 1. Token i rola API Proxmoxa

Osobny użytkownik, nie `root@pam`. Sekret tokenu jest pokazywany raz. Separacja przywilejów (`--privsep 1`) jest domyślna dla nowych tokenów. Ustaw ją na użytkowniku i na tokenie, jak niżej.

Rola do odczytu to `PVEAuditor` na `/`. Na aktualnym węźle VE 9 składa się z przywilejów `*.Audit` (`VM.Audit`, `Sys.Audit`, `Datastore.Audit` i pozostałych, które wypisuje `pveum role list`). Sprawdź listę na swoim węźle. Między wydaniami głównymi potrafi się zmienić.

```bash
pveum user add mcp@pve --comment "MCP read-only"
pveum acl modify / --users mcp@pve --roles PVEAuditor
pveum user token add mcp@pve mcp-readonly --privsep 1
pveum acl modify / --tokens 'mcp@pve!mcp-readonly' --roles PVEAuditor
```

Zapis to drugi użytkownik i drugi token. Użytkownik czytający zostaje przy samym `PVEAuditor`. Rola zapisu to `MCPGuestControl` (`VM.PowerMgmt` i `VM.Snapshot`) na `/vms`. Odczyt nigdy nie używa tokenu zapisu.

`VM.Snapshot` przechodzi też na endpoincie rollbacku Proxmoxa jako alternatywa dla `VM.Snapshot.Rollback`. Ten serwer rollbacku nie woła. Cokolwiek innego, co ma ten token, może.

```bash
pveum role add MCPGuestControl --privs "VM.PowerMgmt VM.Snapshot"
pveum user add mcp-write@pve --comment "MCP write"
pveum acl modify /vms --users mcp-write@pve --roles MCPGuestControl
pveum user token add mcp-write@pve mcp-write --privsep 1
pveum acl modify /vms --tokens 'mcp-write@pve!mcp-write' --roles MCPGuestControl
```

Token API nie otworzy konsoli.

CA klastra skopiuj poza pasmem. Nie ma API do `/etc/pve/pve-root-ca.pem`.

```bash
scp root@pve.example:/etc/pve/pve-root-ca.pem ./pve-root-ca.pem
```

Pomiń ten plik, gdy certyfikat węzła jest publicznie zaufany (ACME albo komercyjne CA).

### 2. Docker

Każde wydanie publikuje obraz `ghcr.io/bauerpawel/pvepilot` w GitHub Container Registry dla `linux/amd64` i `linux/arm64`, z tagami `X.Y.Z`, `X.Y` i `latest`. Pobranie nie wymaga logowania. Obraz to `debian:13-slim`, działa jako użytkownik `pvepilot` i wewnątrz kontenera słucha na `0.0.0.0`. W każdy poniedziałek najnowsze wydanie jest przebudowywane z aktualnymi pakietami Debiana i wysyłane pod tymi samymi tagami. Ponowne pobranie tego samego tagu daje poprawki bezpieczeństwa Debiana, a sam pvepilot się nie zmienia.

**Compose z gotowym obrazem.** `deploy/docker-compose.yml` wskazuje `ghcr.io/bauerpawel/pvepilot:1.0.0`, więc Compose pobiera obraz i niczego nie buduje:

```bash
cp deploy/pvepilot.env.example deploy/pvepilot.env
# edytuj deploy/pvepilot.env — ustaw MCP_AUTH_TOKEN i token Proxmoxa
docker compose -f deploy/docker-compose.yml pull
docker compose -f deploy/docker-compose.yml up -d
```

Żeby pobrać cotygodniową przebudowę, uruchom ponownie te same `pull` i `up -d`. Plik Compose przypina wersję, więc nowszy pvepilot przychodzi z `git pull`.

**`docker run` bez kopii repozytorium.** Potrzebny jest plik env, zrobiony na podstawie [deploy/pvepilot.env.example](https://github.com/bauerpawel/pvepilot/blob/main/deploy/pvepilot.env.example), i katalog `ca` obok niego. Flagi odpowiadają plikowi Compose:

```bash
mkdir -p ca
docker run -d --name pvepilot --restart unless-stopped \
  --env-file pvepilot.env \
  -p 127.0.0.1:8000:8000 \
  -v "$PWD/ca:/etc/pvepilot/ca:ro" \
  --read-only --tmpfs /tmp \
  --cap-drop ALL --security-opt no-new-privileges:true \
  ghcr.io/bauerpawel/pvepilot:1.0.0
```

Żeby zaktualizować, wykonaj `docker pull ghcr.io/bauerpawel/pvepilot:1.0.0`, usuń kontener przez `docker rm -f pvepilot` i uruchom to samo polecenie jeszcze raz.

**Budowanie ze źródeł.** Build uruchamia `apt-get upgrade`, więc obraz ma poprawki bezpieczeństwa Debiana dostępne w chwili budowania:

```bash
docker compose -f deploy/docker-compose.yml up --build -d
```

`--build` korzysta z warstw z cache, więc żeby później pobrać nowsze pakiety, przebuduj obraz przez `docker compose -f deploy/docker-compose.yml build --pull --no-cache`. Lokalny build dostaje ten sam tag co opublikowany obraz, więc późniejsze `docker compose pull` zastąpi go opublikowanym.

Nie ustawiaj `MCP_HOST=127.0.0.1` w `pvepilot.env`. To zwiąże proces tylko z loopbackiem kontenera i opublikowany port przestanie działać. Obraz sam ustawia `MCP_HOST=0.0.0.0`.

Zarówno Compose, jak i powyższe polecenie `docker run` publikują port tylko na loopbacku hosta, montują katalog CA tylko do odczytu w `/etc/pvepilot/ca`, ustawiają główny system plików tylko do odczytu, zdejmują wszystkie capabilities, ustawiają `no-new-privileges` i dają tmpfs na `/tmp`. Dla CA klastra przy Compose:

```bash
cp pve-root-ca.pem deploy/ca/pve-root-ca.pem
```

Przy `docker run` skopiuj plik do `ca/`. W obu przypadkach ustaw `PROXMOX_CA_FILE=/etc/pvepilot/ca/pve-root-ca.pem`.

### 3. Helper LXC

Na hoście Proxmox VE 9, jako root, z kopii tego repozytorium:

```bash
bash deploy/ct/pvepilot.sh
```

Helper jest w układzie skryptów community-scripts i ładuje ich silnik z przypiętego commita. Nie jest częścią katalogu upstream. Tworzy nieuprzywilejowany kontener Debian 13 (1 CPU, 512 MiB RAM, dysk 4 GiB, `arm64` dozwolone).

Żeby sekrety weszły razem z kontenerem, wskaż `ENV_FILE` na plik na hoście. Kopiuje go `pct push`. Sekret nie jest argumentem polecenia. W kontenerze plik ma tryb `0600` i właściciela `pvepilot`.

```bash
ENV_FILE=/root/pvepilot.env bash deploy/ct/pvepilot.sh
```

Bez `ENV_FILE` zostaje przykład w `/etc/pvepilot.env` i usługa nie startuje. Edytuj go w kontenerze, potem `systemctl start pvepilot`.

`update` w tym kontenerze podmienia virtualenv z [wydania GitHub](https://github.com/bauerpawel/pvepilot/releases) i zostawia `/etc/pvepilot.env`. Zanim powstanie pierwsze wydanie, wraca do archiwum gałęzi domyślnej.

### 4. Ręczna instalacja na Debianie 13

W kontenerze albo maszynie wirtualnej Debian 13, jako root, z kopii źródeł albo archiwum z [Releases](https://github.com/bauerpawel/pvepilot/releases):

```bash
bash deploy/install-lxc.sh
```

Instaluje `python3`, `python3-venv` i `ca-certificates`, tworzy użytkownika systemowego `pvepilot`, virtualenv w `/opt/pvepilot/venv` i `pvepilot.service` (`ExecStart=/opt/pvepilot/venv/bin/pvepilot`, `EnvironmentFile=/etc/pvepilot.env`).

Gdy `/etc/pvepilot.env` nie istnieje, instalator kopiuje przykład, tryb `0600`, właściciel `pvepilot`, i nie uruchamia usługi. Istniejący plik zostaje, a usługa jest włączana i startuje.

```bash
install -o pvepilot -g pvepilot -m 0600 deploy/pvepilot.env.example /etc/pvepilot.env
# edytuj /etc/pvepilot.env
systemctl enable --now pvepilot
```

Wheel też działa: `bash deploy/install-lxc.sh --wheel /path/pvepilot.whl`.

### 5. Sprawdzenie, że proces żyje

`/healthz` nie woła Proxmoxa i nie wymaga bearea. Treść to `ok`.

```bash
curl -fsS http://127.0.0.1:8000/healthz
```

`/mcp` bez bearea odpowiada 401:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST http://127.0.0.1:8000/mcp \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize"}'
```

Log podaje nazwę serwera, host, port, użytkownika, identyfikator tokenu i tryb TLS. Nie zawiera sekretów tokenów.

## Zmienne środowiskowe

Sekrety wchodzą tylko przez środowisko. Pusta wartość i brak zmiennej to ten sam błąd. Błąd startu podaje nazwę zmiennej i regułę, nie sekret.

Szablony: [deploy/pvepilot.env.example](https://github.com/bauerpawel/pvepilot/blob/main/deploy/pvepilot.env.example) i [.env.example](https://github.com/bauerpawel/pvepilot/blob/main/.env.example). To ten sam tekst. Nie poprzedzaj linii słowem `export`, jeśli plik czyta systemd.

### Endpoint MCP

| Zmienna | Domyślnie | Znaczenie |
| --- | --- | --- |
| `MCP_HOST` | `127.0.0.1` | Adres nasłuchu. Obraz Dockera ustawia `0.0.0.0`. |
| `MCP_PORT` | `8000` | Port nasłuchu. |
| `MCP_AUTH_TOKEN` | puste, start się nie udaje | Klienci wysyłają `Authorization: Bearer <wartość>`. |
| `MCP_AUTH_DISABLED` | `false` | Dozwolone tylko razem z `MCP_HOST=127.0.0.1`. Docker, systemd i helper LXC tego nie ustawiają. |
| `MCP_ALLOWED_HOSTS` | puste | Lista `Host` rozdzielona przecinkami, dla `/mcp`. Ustaw razem z `MCP_ALLOWED_ORIGINS` albo zostaw obie puste. |
| `MCP_ALLOWED_ORIGINS` | puste | Lista `Origin` rozdzielona przecinkami. Odrzucony `Origin` to HTTP 403. |
| `MCP_TRUST_PROXY` | `false` | Przy `true` ufaj `X-Forwarded-For` od łączącego się proxy. Przy `false` ten nagłówek jest ignorowany. |
| `MCP_PUBLIC_URL` | puste | Adres, pod którym klienci widzą serwer: `http://` albo `https://`, host i opcjonalny port, bez ścieżki. Trafia do `/.well-known/oauth-protected-resource/mcp` i do nagłówka odpowiedzi `401`. Puste oznacza `http://<MCP_HOST>:<MCP_PORT>`, gdzie `0.0.0.0` jest pokazywane jako `127.0.0.1`, co jest błędne dla klienta na innej maszynie. |
| `LOG_LEVEL` | `info` | `debug`, `info`, `warning`, `error` albo `critical`. Debug nadal nie loguje sekretów. |

Puste listy przy `127.0.0.1` zostają przy domyślnej ochronie SDK (`127.0.0.1`, `localhost`, `[::1]`). Bind Dockera `0.0.0.0` tej ochrony nie włącza. Ustaw obie listy, gdy serwer woła przeglądarka albo inna nazwa hosta:

```bash
MCP_ALLOWED_HOSTS=127.0.0.1:*,localhost:*
MCP_ALLOWED_ORIGINS=http://127.0.0.1:*,http://localhost:*
```

### Jeden serwer Proxmoxa

Argument narzędzia `server` można pominąć. Jego nazwa to `default`.

```bash
MCP_AUTH_TOKEN=replace-with-a-long-random-string
PROXMOX_HOST=pve.example.com
PROXMOX_PORT=8006
PROXMOX_USER=mcp@pve
PROXMOX_TOKEN_NAME=mcp-readonly
PROXMOX_TOKEN_SECRET=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
PROXMOX_VERIFY_SSL=true
PROXMOX_CA_FILE=/etc/pvepilot/ca/pve-root-ca.pem
PROXMOX_TIMEOUT=30
PROXMOX_ENABLE_WRITE=false
```

| Zmienna | Domyślnie | Znaczenie |
| --- | --- | --- |
| `PROXMOX_HOST` | wymagane w tym układzie | Nazwa hosta albo IPv4, albo IPv6 w nawiasach (`[2001:db8::1]`). Bez schematu i bez ścieżki. |
| `PROXMOX_PORT` | `8006` | Port API. |
| `PROXMOX_USER` | wymagane | `user@realm`, na przykład `mcp@pve` albo `mcp@pam`. |
| `PROXMOX_TOKEN_NAME` | wymagane | Identyfikator tokenu. Wzorzec `[A-Za-z][A-Za-z0-9.\-_]+`. |
| `PROXMOX_TOKEN_SECRET` | wymagane | Sekret tokenu. Bez spacji, `!` i `=`. |
| `PROXMOX_VERIFY_SSL` | `true` | `true`, `false`, `1` albo `0`. |
| `PROXMOX_CA_FILE` | brak | Ścieżka do kopii `pve-root-ca.pem`. Idzie do weryfikacji TLS. Pomiń przy publicznie zaufanym certyfikacie. |
| `PROXMOX_TIMEOUT` | `30` | Sekundy na żądanie. GET jest ponawiany raz po błędzie połączenia. POST nie jest ponawiany. |
| `PROXMOX_ENABLE_WRITE` | `false` | `true` rejestruje całą piątkę narzędzi zapisu i wymaga tokenu zapisu poniżej. |
| `PROXMOX_WRITE_USER` | | Użytkownik zapisu, `user@realm`. Przy wyłączonym zapisie jest ignorowany i nie trafia do logu. |
| `PROXMOX_WRITE_TOKEN_NAME` | | Identyfikator tokenu zapisu. |
| `PROXMOX_WRITE_TOKEN_SECRET` | | Sekret tokenu zapisu. |
| `PROXMOX_REDACT_GUEST_CONFIG` | `true` | Maskuje `sshkeys` i każdy klucz, którego nazwa zawiera `password` (także `cipassword`), ciągiem `**********`. `false` zwraca ciało API. QEMU i tak maskuje `cipassword`, zanim wyśle ciało. |
| `PROXMOX_STARTUP_CHECK` | `true` | `GET /api2/json/` musi się udać, także tokenem zapisu, gdy zapis jest włączony. `false` loguje ostrzeżenie i idzie dalej. |
| `PROXMOX_MAX_CONCURRENCY` | `4` | Równoległe wywołania Proxmoxa na jeden serwer. |
| `PROXMOX_RPS` | `5` | Rozpoczęte wywołania na sekundę na jeden serwer. Wywołanie, które nie ruszy w ciągu sekundy, zwraca błąd limitu. |

Nie ustawiaj jednocześnie `PROXMOX_HOST` i `PROXMOX_SERVERS`.

### Wiele serwerów

Każda nazwa to jeden endpoint API: jeden klaster albo jeden samodzielny węzeł. Nie dodawaj osobnej nazwy dla każdego węzła tego samego klastra. API zwraca cały klaster i przy gościu robi proxy na węzeł, który go trzyma.

`server` jest wymagany, gdy na liście jest więcej niż jedna nazwa. Przy dokładnie jednej nazwie zostaje opcjonalny. Myślnik w nazwie staje się podkreślnikiem w zmiennej: `home-lab` daje `PROXMOX_SERVER_HOME_LAB_`. Podkreślnik w nazwie jest odrzucany, bo `home-lab` i `home_lab` dostałyby ten sam prefiks.

```bash
MCP_AUTH_TOKEN=replace-with-a-long-random-string
PROXMOX_SERVERS=home,office

PROXMOX_SERVER_HOME_HOST=10.0.0.11
PROXMOX_SERVER_HOME_PORT=8006
PROXMOX_SERVER_HOME_USER=mcp@pve
PROXMOX_SERVER_HOME_TOKEN_NAME=mcp-readonly
PROXMOX_SERVER_HOME_TOKEN_SECRET=secret-home
PROXMOX_SERVER_HOME_VERIFY_SSL=true
PROXMOX_SERVER_HOME_CA_FILE=/etc/pvepilot/home-ca.pem
PROXMOX_SERVER_HOME_TIMEOUT=30

PROXMOX_SERVER_OFFICE_HOST=pve.office.example
PROXMOX_SERVER_OFFICE_USER=mcp@pve
PROXMOX_SERVER_OFFICE_TOKEN_NAME=mcp-readonly
PROXMOX_SERVER_OFFICE_TOKEN_SECRET=secret-office
PROXMOX_SERVER_OFFICE_VERIFY_SSL=true

PROXMOX_ENABLE_WRITE=true
PROXMOX_SERVER_HOME_WRITE_USER=mcp-write@pve
PROXMOX_SERVER_HOME_WRITE_TOKEN_NAME=mcp-write
PROXMOX_SERVER_HOME_WRITE_TOKEN_SECRET=secret-home-write
PROXMOX_SERVER_OFFICE_WRITE_USER=mcp-write@pve
PROXMOX_SERVER_OFFICE_WRITE_TOKEN_NAME=mcp-write
PROXMOX_SERVER_OFFICE_WRITE_TOKEN_SECRET=secret-office-write
```

`PORT`, `VERIFY_SSL`, `CA_FILE` i `TIMEOUT` mają ten sam prefiks i te same wartości domyślne co w układzie jednego serwera. Przy `PROXMOX_ENABLE_WRITE=true` zmienne zapisu są wymagane dla każdej nazwy.

## Podłączenie klienta

Endpoint to `http://127.0.0.1:8000/mcp` na maszynie, na której działa pvepilot, albo `https://<twoj-host>/mcp`, gdy TLS kończy reverse proxy. Każdy klient wysyła:

```http
Authorization: Bearer <MCP_AUTH_TOKEN>
```

pvepilot publikuje `/.well-known/oauth-protected-resource/mcp`, bo Python SDK wymaga tego dokumentu przy sprawdzaniu bearea. Za dokumentem nie ma wydawcy tokenów. Nie prowadź klienta przez logowanie OAuth dla tego sekretu. Wklej bearer albo niech klient weźmie go ze zmiennej środowiskowej.

Przykłady używają `http://127.0.0.1:8000/mcp`. Podmień URL, gdy serwer jest gdzie indziej. Składnia jest z dokumentacji danego produktu z chwili pisania tego tekstu.

### Claude Code

[Connect Claude Code to tools via MCP](https://code.claude.com/docs/en/mcp):

```bash
claude mcp add --transport http pvepilot http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <MCP_AUTH_TOKEN>"
```

W `.mcp.json` ten sam serwer to `"type": "http"` plus `url` i `headers`. W tym pliku `streamable-http` jest aliasem `http`. Wpis z `url` i bez `type` jest pomijany.

### Claude Desktop

Dwie oficjalne drogi i nie są tym samym.

**Zdalny własny konektor.** [Get started with custom connectors using remote MCP](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) dodaje serwer z ustawień Claude. Połączenie wychodzi z sieci Anthropic, nie z twojego komputera, także w aplikacji Desktop. URL musi być publicznym HTTPS na porcie 443. Host, adres prywatny albo port inny niż 443 nie przejdą. W Request headers dodaj stały bearer `Authorization`. [Authentication for connectors](https://claude.com/docs/connectors/building/authentication) opisuje ten statyczny nagłówek. Nie każda organizacja go ma.

**Lokalny most.** `claude_desktop_config.json` uruchamia lokalny program. Sam nie ma pola `url`. Projekt [mcp-remote](https://github.com/punkpeye/mcp-remote) opisuje ten most. W Windows spacja wewnątrz `args` jest psuta, więc nagłówek nie ma spacji wokół dwukropka, a wartość bearea siedzi w `env`:

```json
{
  "mcpServers": {
    "pvepilot": {
      "command": "npx",
      "args": [
        "mcp-remote",
        "http://127.0.0.1:8000/mcp",
        "--header",
        "Authorization:${PVEPILOT_AUTH}"
      ],
      "env": {
        "PVEPILOT_AUTH": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

Plik konfiguracji to `~/Library/Application Support/Claude/claude_desktop_config.json` na macOS i `%APPDATA%\Claude\claude_desktop_config.json` na Windows. Po edycji zrestartuj aplikację.

### Cursor

[Dokumentacja MCP Cursor](https://cursor.com/docs/mcp). Plik projektu `.cursor/mcp.json` albo `~/.cursor/mcp.json` dla wszystkich projektów. `${env:NAME}` jest rozwijane w `headers`.

```json
{
  "mcpServers": {
    "pvepilot": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${env:MCP_AUTH_TOKEN}"
      }
    }
  }
}
```

### VS Code i GitHub Copilot

[Opis konfiguracji MCP](https://code.visualstudio.com/docs/agents/reference/mcp-configuration). Plik workspace `.vscode/mcp.json` używa `servers`, `type`, `url` i `headers`. `inputs` pyta o token i nie zapisuje go w pliku. [Przewodnik MCP Copilota](https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/extend-copilot-with-tools-and-context/extend-copilot-chat-with-mcp?tool=vscode) używa tego samego pliku dla repozytorium i konfiguracji użytkownika dla jednej maszyny.

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "pvepilot_token",
      "description": "pvepilot MCP_AUTH_TOKEN",
      "password": true
    }
  ],
  "servers": {
    "pvepilot": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${input:pvepilot_token}"
      }
    }
  }
}
```

Przenośny `.mcp.json` w katalogu workspace używa `mcpServers` zamiast `servers`. Ta forma nie obsługuje `inputs`.

### Windsurf

[Windsurf Cascade MCP](https://docs.windsurf.com/windsurf/cascade/mcp). Zdalne HTTP używa `serverUrl` (albo `url`) i `headers`. Udokumentowany plik to `~/.codeium/windsurf/mcp_config.json`. `${env:NAME}` działa w `headers`.

```json
{
  "mcpServers": {
    "pvepilot": {
      "serverUrl": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer ${env:MCP_AUTH_TOKEN}"
      }
    }
  }
}
```

Po zapisaniu odśwież panel MCP.

### Codex CLI

[Codex MCP](https://developers.openai.com/codex/mcp). Plik użytkownika `~/.codex/config.toml` albo `.codex/config.toml` w zaufanym projekcie. `bearer_token_env_var` to nazwa zmiennej środowiskowej. Codex wysyła jej wartość jako `Authorization: Bearer <wartość>`.

```toml
[mcp_servers.pvepilot]
url = "http://127.0.0.1:8000/mcp"
bearer_token_env_var = "MCP_AUTH_TOKEN"
```

Statyczna mapa to `http_headers`, jeśli wolisz nie używać środowiska:

```toml
[mcp_servers.pvepilot]
url = "http://127.0.0.1:8000/mcp"
http_headers = { Authorization = "Bearer <MCP_AUTH_TOKEN>" }
```

Tej drugiej formy nie commituj.

### Gemini CLI

[Serwery MCP Gemini CLI](https://google-gemini.github.io/gemini-cli/docs/tools/mcp-server.html). `httpUrl` to Streamable HTTP. `url` to starszy transport SSE, więc dla pvepilot nie używaj `url`. Konfiguracja użytkownika to `~/.gemini/settings.json`. Konfiguracja projektu to `.gemini/settings.json`.

```bash
gemini mcp add --transport http pvepilot http://127.0.0.1:8000/mcp \
  --header "Authorization: Bearer <MCP_AUTH_TOKEN>"
```

Ten sam wpis w `settings.json`:

```json
{
  "mcpServers": {
    "pvepilot": {
      "httpUrl": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

### Continue

[Konfiguracja MCP w Continue](https://docs.continue.dev/customize/deep-dives/mcp) i [opis config.yaml](https://docs.continue.dev/reference). `type: streamable-http` plus `requestOptions.headers`:

```yaml
mcpServers:
  - name: pvepilot
    type: streamable-http
    url: http://127.0.0.1:8000/mcp
    requestOptions:
      headers:
        Authorization: Bearer <MCP_AUTH_TOKEN>
```

### Zed

[Zed MCP](https://zed.dev/docs/ai/mcp). Ustawienia, AI, MCP Servers, Add Remote Server, albo `context_servers` w pliku ustawień. Zdalny serwer bez nagłówka `Authorization` uruchamia pytanie OAuth Zeda, które tu nie pasuje, więc ustaw nagłówek.

```json
{
  "context_servers": {
    "pvepilot": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

### Open WebUI

[Open WebUI MCP](https://docs.openwebui.com/features/extensibility/mcp). Administrator otwiera Settings, Integrations, External Tool Servers, Add Connection. Typ ustaw na **MCP (Streamable HTTP)**, nie na OpenAPI. URL serwera to `http://127.0.0.1:8000/mcp` (albo URL HTTPS). W Auth wybierz **Bearer** i w polu klucza wstaw `MCP_AUTH_TOKEN`. Pusty Bearer wysyła `Authorization: Bearer` bez niczego dalej i pvepilot to odrzuca. Open WebUI ma też pole Headers (JSON), gdy nagłówek chcesz ustawić sam.

### LM Studio

[Serwery MCP w LM Studio](https://lmstudio.ai/docs/app/mcp). Program, Install, Edit `mcp.json`. LM Studio używa tego samego kształtu `url` i `headers` co Cursor.

```json
{
  "mcpServers": {
    "pvepilot": {
      "url": "http://127.0.0.1:8000/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_AUTH_TOKEN>"
      }
    }
  }
}
```

## Narzędzia

Narzędzia odczytu są rejestrowane zawsze. Każde bierze opcjonalny argument `server`. Przy jednym endpoincie nazwa to `default` (albo jedyna nazwa w `PROXMOX_SERVERS`) i `server` można pominąć. Przy więcej niż jednym endpoincie `server` jest wymagany.

| Narzędzie | Co woła |
| --- | --- |
| `list_servers` | Tylko lokalna konfiguracja. Bez sekretu tokenu. |
| `get_node_version` | `GET /nodes/{node}/version` |
| `list_nodes` | `GET /nodes` |
| `get_node_status` | `GET /nodes/{node}/status` |
| `get_cluster_status` | `GET /cluster/status` |
| `list_resources` | `GET /cluster/resources`. Opcjonalne `type`: `vm`, `storage`, `node` albo `network`. `network` zwraca strefy SDN i jest filtrowane tutaj, bo Proxmox VE 9 odrzuca `type=network`, a dla `type=sdn` nie zwraca nic. `sdn` znaczy to samo co `network`. |
| `list_guests` | `type=vm`, potem opcjonalne `kind` (`qemu` albo `lxc`), `node` i `status`. |
| `get_guest_status` | `.../qemu/{vmid}/status/current` albo `.../lxc/{vmid}/status/current` |
| `get_guest_config` | `.../config` dla tego rodzaju |
| `list_snapshots` | `GET .../snapshot`, bez wpisu `current`, który Proxmox dodaje dla bieżącego stanu. `current_parent` podaje snapshot, od którego ten stan pochodzi. |
| `list_storage` | `type=storage`, opcjonalny `node` |
| `list_tasks` | `GET /cluster/tasks`, potem pierwsze `limit` wierszy (domyślnie 50) już tutaj, nie w Proxmoxie |

Podaj `node` i `kind` razem z VMID albo samo VMID, a pvepilot znajdzie gościa. Dwa zasoby z tym samym VMID to błąd. Pusta lista gości znaczy, że token odczytu żadnego nie widzi.

Narzędzia zapisu istnieją tylko przy `PROXMOX_ENABLE_WRITE=true`, cała piątka albo nic. Każde bierze `confirm`, który musi zgadzać się co do znaku. Tekst narzędzia każe modelowi powtórzyć ten ciąg i wołać dopiero po twojej zgodzie. Zły `confirm` nie woła Proxmoxa. Wynik to identyfikator zadania. Narzędzie na nie nie czeka.

| Narzędzie | `confirm` |
| --- | --- |
| `guest_start` | `{server}:{node}:{vmid}:start` |
| `guest_shutdown` | `{server}:{node}:{vmid}:shutdown` |
| `guest_stop` | `{server}:{node}:{vmid}:stop` |
| `guest_reboot` | `{server}:{node}:{vmid}:reboot` |
| `guest_snapshot` | `{server}:{node}:{vmid}:snapshot:{snapname}` |

`guest_shutdown` prosi gościa o wyłączenie (ACPI na QEMU). `guest_stop` wyłącza go natychmiast. Na QEMU to ta sama klasa akcji co wyjęcie wtyczki i może uszkodzić dyski gościa. Utworzenie snapshotu nie robi rollbacku i nie kasuje snapshotu.

Ten serwer nie tworzy, nie usuwa, nie migruje i nie przebudowuje gości.

## Rozwój

Python 3.13, [`uv`](https://docs.astral.sh/uv/), `mcp` 2.3.x i `proxmoxer` 2.3.x. Testy udają API Proxmoxa.

```bash
uv sync --all-groups
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

`pytest` pomija testy oznaczone `live`. `PROXMOX_LIVE_TEST=true uv run pytest -m live` woła `GET /api2/json/`, `list_nodes` i `list_guests` na klastrze ze środowiska. CI tej zmiennej nie ustawia.

`mcp dev` nadal może podłączyć się po stdio w czasie edycji, bo tak działa inspektor SDK. stdio nie jest transportem wdrożenia. CLI, obraz, unit systemd, helper LXC i `server.json` go nie wystawiają.

[server.json](https://github.com/bauerpawel/pvepilot/blob/main/server.json) to `io.github.bauerpawel/pvepilot`. Nie ma wpisu `remotes`. Zwykły push nie publikuje obrazu, pakietu PyPI ani wpisu w rejestrze. Tag `vX.Y.Z` uruchamia workflow wydania. Po pierwszym wydaniu workflow `Docker refresh` w każdy poniedziałek przebudowuje najnowszy tag bez cache, sprawdza `/healthz` i ponownie wysyła `X.Y.Z`, `X.Y` i `latest`. Pakiety Debiana są aktualne, a zależności Pythona zostają takie jak w wydaniu. Przed pierwszym tagiem buduje `main` i niczego nie wysyła.
