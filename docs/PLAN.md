# Plan implementacji: pvepilot

Nazwa projektu, pakietu Pythona, użytkownika systemowego i polecenia to `pvepilot`. Opis: MCP server for Proxmox VE. Repozytorium: https://github.com/bauerpawel/pvepilot.

Stan źródeł: 2026-11-15. To jest plan, bez kodu aplikacji. Wersje bibliotek i szczegóły API trzeba ponownie sprawdzić w dniu implementacji, bo SDK MCP i Proxmox VE poruszają się niezależnie.

Serwer MCP (Model Context Protocol) czyta stan Proxmox VE 9 i, po włączeniu flagi, wykonuje ograniczony zestaw akcji zapisu. Transportem klientów jest Streamable HTTP. Ten sam program uruchamia się na dwa sposoby: obraz Docker na Debianie 13 oraz aplikacja w kontenerze LXC z szablonu Debian 13, także helperem w stylu community-scripts z tego repozytorium. Konfiguracja wchodzi wyłącznie przez zmienne środowiskowe: adres Proxmox i token API, a przy wielu serwerach także nazwa każdego z nich.

## 1. Ustalenia ze źródeł

Proxmox VE ma API REST pod `https://<host>:8006/api2/json/`. Każde żądanie niesie albo ciasteczko biletu, albo nagłówek `Authorization: PVEAPIToken=USER@REALM!TOKENID=UUID`. Token nie wymaga nagłówka CSRF. Sekret tokenu jest pokazywany raz, przy tworzeniu. Uprawnienia tokenu z włączoną separacją przywilejów (`privsep`, domyślne dla nowych tokenów) są przecięciem uprawnień użytkownika i tokenu. Endpointy konsoli maszyny i węzła nie działają z tokenem API. Zgodność API jest utrzymywana wewnątrz jednego wydania głównego Proxmox VE i nie jest gwarantowana między wydaniami głównymi.

Źródła, na których oparty jest ten plan:

- [Proxmox VE API](https://pve.proxmox.com/wiki/Proxmox_VE_API) — adres, nagłówek tokenu, brak CSRF, przykład indeksu API.
- [User Management](https://pve.proxmox.com/pve-docs/chapter-pveum.html) — tokeny, separacja przywilejów, opis ról i przywilejów, przykłady `pveum`, wyłączenie konsoli dla tokenu.
- `pve-access-control` `src/PVE/AccessControl.pm` (gałąź `master`) — skład roli `PVEAuditor`.
- `pve-manager` `PVE/API2/Cluster.pm` i `PVE/API2/Nodes.pm` — `GET /cluster/resources`, `GET /cluster/status`, `GET /cluster/tasks`, `GET /nodes`, `GET /nodes/{node}/status`, `GET /nodes/{node}/version`.
- `qemu-server` `src/PVE/API2/Qemu.pm` (gałąź `master`) — lista, status, konfiguracja, snapshot i zasilanie QEMU.
- `pve-container` `src/PVE/API2/LXC.pm`, `LXC/Status.pm`, `LXC/Config.pm`, `LXC/Snapshot.pm` — to samo dla LXC.
- `pve-storage` `src/PVE/Storage.pm` funkcja `check_volume_access` — kto widzi wolumeny.
- [Certificate Management](https://pve.proxmox.com/wiki/Certificate_Management) — CA klastra w `/etc/pve/pve-root-ca.pem`, brak endpointu do pobrania tego pliku.
- [proxmoxer 2.3.0](https://pypi.org/project/proxmoxer/) — klient wymieniony na stronie API Proxmoxa; wydanie 2.3.0 z 2026-03-04; Python 3.10–3.14.
- [mcp 2.3.0](https://pypi.org/project/mcp/) — oficjalny Python SDK, wydanie 2.3.0 z 2026-10-02. Metadane PyPI: Python `>=3.10`. Strona [dokumentacji v2](https://py.sdk.modelcontextprotocol.io/) w tym samym dniu pisze „Python 3.11+”. Projekt i tak jedzie na Pythonie 3.13 z Debiana 13, więc spełnia obie deklaracje.
- [@modelcontextprotocol/server 2.4.0](https://www.npmjs.com/package/@modelcontextprotocol/server) (2026-10-23), [go-sdk v1.8.0](https://github.com/modelcontextprotocol/go-sdk/releases) (2026-09-14), [rmcp 3.10.0](https://crates.io/crates/rmcp) (2026-11-12). Wszystkie cztery mówią protokół `2026-07-28`.
- [Streamable HTTP](https://modelcontextprotocol.io/specification/draft/basic/transports/streamable-http) i [Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization) — rewizja `2026-07-28`: jeden endpoint POST, brak sesji protokołu, walidacja `Origin`, OAuth 2.1 dla transportu HTTP.
- [Debian 13 „trixie”](https://www.debian.org/News/2025/20250809) (2025-08-09) zawiera Pythona 3.13. Oficjalny obraz Dockera: tagi `debian:13`, `debian:13-slim`, `debian:trixie` (w dniu sprawdzenia także `13.7`).

## 2. Język i SDK

Decyzja: Python 3.13, oficjalny pakiet `mcp` 2.3.x, klient `proxmoxer` 2.3.x, menedżer `uv` i plik `uv.lock`. Uzasadnienie, dla którego ten wybór wygrał z pozostałymi SDK:

Powody:

- Debian 13 ma Pythona 3.13 i w obrazie Dockera, i w szablonie LXC. Ta sama rodzina interpretera w obu wdrożeniach.
- `proxmoxer` jest klientem Pythona wskazanym na oficjalnej stronie API Proxmoxa. Backend `https` przyjmuje `user`, `token_name`, `token_value`, `verify_ssl` (domyślnie `True`; wartość trafia do `verify` w `requests`) i `timeout` (domyślnie 5 sekund, port domyślny 8006).
- SDK `mcp` 2.x wystawia `MCPServer`, transporty `stdio` i `streamable-http` oraz `TokenVerifier` razem z `AuthSettings` dla bearer tokenu na HTTP. Transport `sse` dokumentacja v2 zostawia starym klientom. Nowy serwer go nie włącza.
- Narzędzia opisuje się funkcjami z typami i docstringiem. Schemat JSON generuje SDK.

Porównanie, które doprowadziło do tej decyzji:

| Opcja | SDK MCP (2026-11-15) | Klient Proxmox | Skutek dla wdrożenia |
| --- | --- | --- | --- |
| Python 3.13 | `mcp` 2.3.0 | `proxmoxer` 2.3.0, wskazany na wiki API | venv w Debianie 13, ten plan |
| TypeScript | `@modelcontextprotocol/server` 2.4.0 | klienci społeczności z wiki API (`proxmox`, `pvea`, `cv4pve-api-javascript`); ich aktualnego wydania ten plan nie weryfikował | Node w LXC i w obrazie, inna struktura pakietu |
| Go | `go-sdk` v1.8.0 | wiki API wymienia `Telmate/proxmox-api-go` i `luthermonson/go-proxmox` | jeden statyczny plik binarny, wygodny w LXC; inny klient |
| Rust | `rmcp` 3.10.0 | brak klienta o statusie `proxmoxer` w przejrzanych źródłach | najświeższe SDK, najwięcej własnego kodu przy API |

`proxmoxer` jest synchroniczny. Wywołania idą przez `anyio.to_thread.run_sync`, żeby nie blokować pętli SDK. Klient powstaje raz na serwer przy starcie: token API nie ma odświeżania biletu.

## 3. Transport i uwierzytelnienie endpointu MCP

Transportem klientów jest Streamable HTTP. Endpoint to `http://<MCP_HOST>:<MCP_PORT>/mcp`. Domyślne wartości: `MCP_HOST=127.0.0.1`, `MCP_PORT=8000`, ścieżka `/mcp` (domyślna SDK). Osobnej zmiennej wyboru transportu nie ma.

`stdio` nie jest transportem wdrożenia. CLI go nie wystawia. Inspektor `mcp dev` nadal może odpalić obiekt `MCPServer` po stdio w czasie pracy nad kodem, bo tak działa SDK. Tego trybu nie ma w Dockerze, w unicie systemd, w helperze LXC ani w `server.json`.

Specyfikacja wymaga walidacji nagłówka `Origin` (przy złym `Origin` odpowiedź 403) i zaleca bind na localhost oraz uwierzytelnienie połączeń. SDK ma na to `transport_security`. Dozwolone hosty i originy wchodzą ze `MCP_ALLOWED_HOSTS` i `MCP_ALLOWED_ORIGINS` (listy rozdzielone przecinkami). Puste listy przy bindzie na localhost zostają przy domyślnej ochronie SDK.

Rewizja `2026-07-28` znosi sesję protokołu i strumień GET. Serwer odpowiada na POST ciałem JSON albo SSE ograniczonym do tego żądania. SDK negocjuje też starsze rewizje, więc starszy klient nadal przejdzie. `json_response=True` zostaje wyłączone: narzędzia tylko zwracają wynik i nie potrzebują wywołań zwrotnych do klienta, ale odpowiedź JSON-only obcina powiadomienia postępu. Zostawiamy domyślne zachowanie SDK.

Uwierzytelnienie endpointu MCP jest statycznym bearerem, osobno od tokenu Proxmoxa. Specyfikacja opisuje transport HTTP jako serwer zasobów OAuth 2.1. SDK wymaga pary `token_verifier` i `auth` (`AuthSettings`) i wtedy sprawdza `Authorization: Bearer` oraz wystawia `/.well-known/oauth-protected-resource`. `TokenVerifier` porównuje bearer z `MCP_AUTH_TOKEN` przez `secrets.compare_digest`. To jest ten statyczny sekret, nie wydawca tokenów. Klient konfiguruje URL i nagłówek `Authorization: Bearer <MCP_AUTH_TOKEN>`. Jeden sekret na proces: każdy klient tej instancji działa z tymi samymi uprawnieniami Proxmoxa. Osobne uprawnienia oznaczają osobną instancję.

Gdy `MCP_AUTH_TOKEN` jest puste, proces kończy się kodem 1. Wyjątek: `MCP_AUTH_DISABLED=true` razem z `MCP_HOST=127.0.0.1`. Ta kombinacja jest na lokalny eksperyment. Obraz Dockera, unit systemd i helper LXC jej nie ustawiają.

W kontenerze Docker bind `127.0.0.1` widać tylko wewnątrz kontenera. Obraz nasłuchuje na `0.0.0.0` wewnątrz sieci kontenera, a publikacja portu na hoście zostaje przy `127.0.0.1:8000:8000`. `MCP_AUTH_TOKEN` jest wtedy wymagany. TLS endpointu MCP kończy reverse proxy przed procesem. Sam proces w MVP mówi po HTTP.

Osobna ścieżka `GET /healthz` zwraca 200, gdy proces żyje. Nie woła Proxmoxa i nie wymaga bearea, żeby healthcheck Dockera i sondy nie trzymały sekretu. Nie wystawia danych klastra.

## 4. Konfiguracja środowiskowa

Sekrety wchodzą tylko przez środowisko, nigdy przez argumenty procesu. Dla zmiennych wymaganych pusta wartość i brak zmiennej są tym samym błędem. Błąd startu podaje nazwę zmiennej i regułę, bez wartości sekretu.

Nazwa serwera w narzędziach to argument `server`. Znakowy zestaw nazwy: `^[a-z][a-z0-9-]{0,31}$`. W kluczu zmiennej myślnik staje się podkreślnikiem, a litery wielkie. `home-lab` daje prefiks `PROXMOX_SERVER_HOME_LAB_`. Podkreślnik w nazwie jest zabroniony, bo `home-lab` i `home_lab` zlałyby się w jeden klucz.

### Jeden serwer

Nazwa w narzędziach: `default`. Argument `server` można pominąć.

```bash
PROXMOX_HOST=pve.example.com
PROXMOX_PORT=8006
PROXMOX_USER=mcp@pve
PROXMOX_TOKEN_NAME=mcp-readonly
PROXMOX_TOKEN_SECRET=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
PROXMOX_VERIFY_SSL=true
PROXMOX_CA_FILE=/etc/pvepilot/pve-root-ca.pem
PROXMOX_TIMEOUT=30
```

`PROXMOX_PORT` domyślnie 8006. `PROXMOX_VERIFY_SSL` domyślnie `true`. `PROXMOX_TIMEOUT` domyślnie 30 sekund (w `proxmoxer` domyślne 5 sekund jest za krótkie na `GET /cluster/resources` większego klastra; to założenie operacyjne, nie limit z dokumentacji Proxmoxa). `PROXMOX_CA_FILE` jest opcjonalne.

Zapis, gdy `PROXMOX_ENABLE_WRITE=true`, używa drugiego użytkownika na tym samym hoście:

```bash
PROXMOX_ENABLE_WRITE=true
PROXMOX_WRITE_USER=mcp-write@pve
PROXMOX_WRITE_TOKEN_NAME=mcp-write
PROXMOX_WRITE_TOKEN_SECRET=yyyyyyyy-yyyy-yyyy-yyyy-yyyyyyyyyyyy
```

Przy `PROXMOX_ENABLE_WRITE=false` te trzy zmienne są ignorowane i nie trafiają do logu. Narzędzi zapisu wtedy nie ma.

### Wiele serwerów

`PROXMOX_SERVERS` jest listą nazw rozdzieloną przecinkami. Każda nazwa ma własny komplet zmiennych. Argument `server` jest wymagany, gdy skonfigurowano więcej niż jeden serwer. Przy dokładnie jednej nazwie na liście argument zostaje opcjonalny.

```bash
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

Jeden wpis to jeden endpoint API. Właściciel tego repozytorium ma jeden klaster i używa schematu z jedną paczką zmiennych. Inni użytkownicy mogą mieć kilka klastrów, same węzły samodzielne albo mieszankę. Każdy z nich jest osobną nazwą w `PROXMOX_SERVERS`. Węzły tego samego klastra nie dostają osobnych wpisów. API i tak zwraca zasoby całego klastra i przy wywołaniu na konkretnym gościu robi `proxyto` na węzeł, który go trzyma. Pojedynczy węzeł Proxmox VE też obsługuje ścieżki `/cluster/...`, więc standalone nie ma osobnego klienta.

### Walidacja przy starcie

Proces kończy się kodem 1, zanim wystawi transport, gdy:

- ustawiono jednocześnie `PROXMOX_HOST` i `PROXMOX_SERVERS`;
- `PROXMOX_SERVERS` jest puste, ma duplikat albo nazwę spoza wzorca;
- brakuje `HOST`, `USER`, `TOKEN_NAME` albo `TOKEN_SECRET` dla któregoś serwera;
- `HOST` zawiera schemat (`https://`), ścieżkę albo spację; IPv6 jest w nawiasach, jak przyjmuje `proxmoxer`;
- `USER` nie ma dokładnie jednego `@` (forma `user@realm` z dokumentacji, na przykład `mcp@pve` albo `mcp@pam`);
- nazwa tokenu nie pasuje do wzorca z `pveum(1)`, `[A-Za-z][A-Za-z0-9.\-_]+`, albo sekret zawiera białe znaki, `!` albo `=`;
- port jest poza 1–65535, timeout nie jest dodatnią liczbą całkowitą;
- `VERIFY_SSL` nie jest `true`/`false`/`1`/`0`;
- `CA_FILE` jest ustawione i plik nie istnieje albo nie jest zwykłym plikiem;
- `PROXMOX_REDACT_GUEST_CONFIG` nie jest `true`/`false`/`1`/`0`;
- `PROXMOX_ENABLE_WRITE=true`, a dla któregoś serwera brakuje `WRITE_USER`, `WRITE_TOKEN_NAME` albo `WRITE_TOKEN_SECRET`, albo te wartości łamią te same reguły co para czytająca.

Po poprawnej konfiguracji proces woła `GET /api2/json/` na każdym serwerze. Ten indeks jest przykładem uwierzytelnionego wywołania w wiki API. Nieudane sprawdzenie jest błędem startu przy `PROXMOX_STARTUP_CHECK=true` (domyślnie) i tylko ostrzeżeniem przy `false`, żeby kontener wstał, gdy Proxmox jest chwilowo niedostępny. Log startu zawiera nazwę, host, port, użytkownika, nazwę tokenu i tryb TLS. Sekrety zostają poza logiem.

Pozostałe zmienne procesu:

| Zmienna | Domyślnie | Znaczenie |
| --- | --- | --- |
| `MCP_HOST` | `127.0.0.1` | bind HTTP |
| `MCP_PORT` | `8000` | port HTTP |
| `MCP_AUTH_TOKEN` | puste, wtedy start się nie udaje | statyczny bearer endpointu MCP |
| `MCP_AUTH_DISABLED` | `false` | dozwolone tylko z localhostem |
| `MCP_ALLOWED_HOSTS` | puste | lista do `transport_security` |
| `MCP_ALLOWED_ORIGINS` | puste | lista do `transport_security` |
| `PROXMOX_ENABLE_WRITE` | `false` | rejestruje cały zestaw narzędzi zapisu |
| `PROXMOX_REDACT_GUEST_CONFIG` | `true` | maska sekretów w `get_guest_config` |
| `PROXMOX_MAX_CONCURRENCY` | `4` | równoległe wywołania na jeden serwer |
| `PROXMOX_RPS` | `5` | lokalny limit żądań na jeden serwer |
| `LOG_LEVEL` | `info` | `debug` nadal bez sekretów |

## 5. TLS do Proxmoxa

Domyślny certyfikat węzła jest podpisany przez CA klastra i leży w `/etc/pve/nodes/<node>/pve-ssl.pem`. CA jest w `/etc/pve/pve-root-ca.pem`. Dokumentacja każe skopiować CA poza pasmem (scp albo istniejąca sesja SSH). Nie ma endpointu API ani WWW do pobrania tego pliku. Certyfikat ACME albo własny łańcuch ląduje w `/etc/pve/local/pveproxy-ssl.pem` i wtedy wystarcza zwykły magazyn CA systemu.

Tryby:

1. Publicznie zaufany certyfikat (ACME albo komercyjne CA): `PROXMOX_VERIFY_SSL=true`, bez `PROXMOX_CA_FILE`.
2. Domyślne CA klastra: `PROXMOX_VERIFY_SSL=true` i `PROXMOX_CA_FILE` wskazujący kopię `pve-root-ca.pem`. Wartość ścieżki idzie do `verify_ssl` w `proxmoxer`. Test jednostkowy ma potwierdzić, że biblioteka nie zamienia ścieżki na bool. Jeśli zamienia, warstwa własna przekaże ścieżkę do `requests` bez obchodzenia `proxmoxer` w pozostałych miejscach.
3. `PROXMOX_VERIFY_SSL=false` wyłącza weryfikację. Zostaje dozwolone. Start loguje jedno ostrzeżenie na serwer, z jego nazwą, bez certyfikatu i bez sekretu. `pvepilot.env.example` i README opisują ten tryb jako świadome osłabienie, nie jako ustawienie produkcyjne.

Obraz i unit zawierają pakiet `ca-certificates`. Plik CA jest montowany tylko do odczytu.

## 6. Uprawnienia tokenu Proxmox

Osobny użytkownik, nie `root@pam`. Przykład z dokumentacji `pveum`, ścieżka `/` i rola tylko do odczytu:

```bash
pveum user add mcp@pve --comment "MCP read-only"
pveum acl modify / --users mcp@pve --roles PVEAuditor
pveum user token add mcp@pve mcp-readonly --privsep 1
pveum acl modify / --tokens 'mcp@pve!mcp-readonly' --roles PVEAuditor
```

Składnia jest z aktualnego `pveum(1)`: `acl modify` bierze `--users` albo `--tokens` oraz `--roles`. Identyfikator tokenu pasuje do `[A-Za-z][A-Za-z0-9.\-_]+`. `--privsep` ma domyślnie `1`. Polecenie `user token add` wypisuje sekret tokenu i podręcznik mówi, że później nie da się go odczytać.

Obsługiwane jest wyłącznie Proxmox VE 9. Ścieżki w tym planie pochodzą z gałęzi `master` źródeł Proxmoxa w dniu 2026-11-15. Proxmox VE 8 nie jest celem testów ani dokumentacji. Przed implementacją te ścieżki trzeba porównać z API viewerem działającego węzła 9.

`PVEAuditor` w aktualnym `src/PVE/AccessControl.pm` składa się z przywilejów grup `audit`: `VM.Audit`, `VM.GuestAgent.Audit`, `Sys.Audit`, `Datastore.Audit`, `SDN.Audit`, `Pool.Audit`, `Mapping.Audit`. Podręcznik opisuje tę rolę jako „has read only access” i nie wypisuje listy. Skład roli potrafi się zmienić między wydaniami głównymi, więc na docelowym węźle 9 sprawdzenie to `pveum role list`.

Co te przywileje dają na endpointach przejrzanych w źródłach:

| Narzędzie czyta | Metoda i ścieżka | Przy sprawdzonym kodzie |
| --- | --- | --- |
| indeks, sonda | `GET /api2/json/` | przykład z wiki, żądanie uwierzytelnione |
| wersja węzła | `GET /nodes/{node}/version` | `user => all`; pola `version`, `release`, `repoid` |
| węzły | `GET /nodes` | `user => all`; przy braku `Sys.Audit` na `/nodes/{node}` statystyki idą do `extract_node_stats` z flagą braku audytu |
| status węzła | `GET /nodes/{node}/status` | `Sys.Audit` na `/nodes/{node}` |
| zasoby klastra | `GET /cluster/resources` | `user => all`, potem filtr per zasób |
| status klastra | `GET /cluster/status` | `Sys.Audit` na `/` |
| zadania | `GET /cluster/tasks` | pełna lista przy `Sys.Audit` na `/`, inaczej tylko zadania tego użytkownika |
| lista QEMU | `GET /nodes/{node}/qemu` | wpis zostaje przy `VM.Audit` na `/vms/{vmid}` |
| status QEMU | `GET /nodes/{node}/qemu/{vmid}/status/current` | `VM.Audit` |
| konfiguracja QEMU | `GET /nodes/{node}/qemu/{vmid}/config` | `VM.Audit` |
| snapshoty QEMU | `GET /nodes/{node}/qemu/{vmid}/snapshot` | `VM.Audit` |
| lista LXC | `GET /nodes/{node}/lxc` | `VM.Audit` na `/vms/{vmid}` |
| status LXC | `GET /nodes/{node}/lxc/{vmid}/status/current` | `VM.Audit` |
| konfiguracja LXC | `GET /nodes/{node}/lxc/{vmid}/config` | `VM.Audit` |
| snapshoty LXC | `GET /nodes/{node}/lxc/{vmid}/snapshot` | `VM.Audit` |

`GET /cluster/resources` przyjmuje opcjonalne `type` z enum `vm`, `storage`, `node`, `sdn`. Bez filtra zwraca też pule i sieć. Goście QEMU i LXC wchodzą pod filtr `type=vm` i mają w odpowiedzi `type` równe `qemu` albo `lxc`. Wpis wymaga:

- gość: `VM.Audit` na `/vms/{vmid}`;
- storage: `Datastore.Audit` na `/storage/{storeid}`;
- pula: `Pool.Audit` na `/pool/{pool}`;
- węzeł: wpis jest budowany zawsze, a flaga audytu steruje tym, co wkłada `extract_node_stats`;
- SDN: `SDN.Audit` na strefie.

`PVEAuditor` na `/` spełnia te sprawdzenia. Rola nie obejmuje `VM.PowerMgmt`, `VM.Snapshot`, `VM.Snapshot.Rollback`, `VM.Backup`, `VM.Config.Disk` ani `Datastore.AllocateSpace`.

`PVE::Storage::check_volume_access` jest sprawdzeniem odczytu konkretnego wolumenu. ISO, szablon i import przechodzą przy `Datastore.AllocateSpace` albo `Datastore.Audit`. Backup wymaga `Datastore.AllocateSpace` na storage i `VM.Backup` na właścicielu. Obraz dysku (`images` / `rootdir`) wymaga `Datastore.Audit` i `VM.Config.Disk`. Sam `PVEAuditor` nie przechodzi tego sprawdzenia dla backupu ani dla obrazu dysku. MVP nie wystawia narzędzia zawartości storage. Endpoint listy plików trzeba przeczytać osobno, zanim takie narzędzie powstanie.

Zapis jest w pierwszym wydaniu i zostaje za flagą `PROXMOX_ENABLE_WRITE` (domyślnie `false`). Dostaje drugiego użytkownika i drugi token, nie rozszerzenie tokenu czytającego. Rola własna, z `pveum(1)`:

```bash
pveum role add MCPGuestControl --privs "VM.PowerMgmt VM.Snapshot"

pveum user add mcp-write@pve --comment "MCP write"
pveum acl modify /vms --users mcp-write@pve --roles MCPGuestControl
pveum user token add mcp-write@pve mcp-write --privsep 1
pveum acl modify /vms --tokens 'mcp-write@pve!mcp-write' --roles MCPGuestControl
```

Użytkownik czytający ma tylko `PVEAuditor`. Użytkownik zapisujący ma tylko `MCPGuestControl` na `/vms` (propagacja domyślnie włączona, więc schodzi na `/vms/{vmid}`). Rozdzielenie użytkowników zostaje skuteczne nawet przy pomyłkowym `--privsep 0`, bo użytkownik czytający tych przywilejów nie ma. Z kodu QEMU (`src/PVE/API2/Qemu.pm`) i LXC (`LXC/Status.pm`, `LXC/Snapshot.pm`):

- `POST .../status/start`, `.../status/shutdown`, `.../status/stop` i `.../status/reboot` wymagają `VM.PowerMgmt` na `/vms/{vmid}` i zwracają string. Przykład UPID w wiki jest przy asynchronicznym utworzeniu LXC.
- `POST .../snapshot` wymaga `VM.Snapshot`. Schemat tej metody opisuje zwracany string jako „the task ID”. Narzędzie tworzy snapshot. Nie woła rollbacku ani DELETE.
- Rollback QEMU i LXC ma sprawdzenie `any` na `VM.Snapshot` i `VM.Snapshot.Rollback`. Przyznanie `VM.Snapshot` przepuszcza więc także rollback na tym endpoincie. Serwer MCP rollbacku nie wywołuje. Token z `VM.Snapshot` nadal może zrobić rollback poza tym serwerem.

Konsola (`vncproxy`, `termproxy`, SPICE) zostaje poza zakresem: dokumentacja tokenów mówi, że te endpointy wymagają przywilejów użytkownika i nie są dostępne przez token.

## 7. Narzędzia

Wspólne argumenty narzędzi czytających: `server` (wymagany przy więcej niż jednym serwerze). Odpowiedź jest JSON-em przepuszczonym z API, obciętym do pól potrzebnych modelowi, z redakcją z sekcji 8. Błąd Proxmoxa (401, 403, 4xx, timeout, błąd TLS) wraca jako błąd narzędzia z kodem HTTP i komunikatem serwera, bez nagłówków i bez ciała, jeśli ciało mogłoby zawierać echo żądania.

Czytanie, rejestrowane zawsze:

| Narzędzie | Co woła | Argumenty poza `server` |
| --- | --- | --- |
| `list_servers` | tylko lokalna konfiguracja | brak |
| `get_node_version` | `GET /nodes/{node}/version` | `node` |
| `list_nodes` | `GET /nodes` | brak |
| `get_node_status` | `GET /nodes/{node}/status` | `node` |
| `get_cluster_status` | `GET /cluster/status` | brak |
| `list_resources` | `GET /cluster/resources` | opcjonalne `type`: `vm`, `storage`, `node`, `sdn` |
| `list_guests` | `list_resources` z `type=vm`, potem filtr | opcjonalne `kind`: `qemu` albo `lxc`, opcjonalne `node`, `status` |
| `get_guest_status` | `.../qemu/{vmid}/status/current` albo `.../lxc/{vmid}/status/current` | `node`, `vmid`, `kind` |
| `get_guest_config` | `.../config` dla tego `kind` | `node`, `vmid`, `kind` |
| `list_snapshots` | `GET .../snapshot` | `node`, `vmid`, `kind` |
| `list_storage` | `list_resources` z `type=storage` | opcjonalne `node` |
| `list_tasks` | `GET /cluster/tasks` | opcjonalne `limit` (domyślnie 50, tnie już po stronie MCP; API tasks w przejrzanym schemacie nie ma parametru limitu) |

`list_servers` zwraca nazwę, host, port, `verify_ssl`, `user` i nazwę tokenu. Sekretem, którego nie zwraca, jest wartość tokenu.

`kind` jest jawny, bo ścieżki QEMU i LXC są inne. Gdy wywołujący poda samo VMID, narzędzie bierze `type` z wpisu `GET /cluster/resources`. Więcej niż jeden wpis o tym VMID jest błędem narzędzia, bez wybierania pierwszego z brzegu.

Zapis jest w pierwszym wydaniu. Przy `PROXMOX_ENABLE_WRITE=false` (domyślnie) żadnego z tych narzędzi nie ma na liście `tools/list`. Przy `true` rejestrowane są wszystkie naraz: `guest_start`, `guest_shutdown`, `guest_stop`, `guest_reboot`, `guest_snapshot`. Wywołanie zapisu idzie klientem tokenu zapisującego. Odczyt nigdy nie używa tego tokenu.

| Narzędzie | Metoda | `confirm` |
| --- | --- | --- |
| `guest_start` | `POST .../status/start` | `{server}:{node}:{vmid}:start` |
| `guest_shutdown` | `POST .../status/shutdown` | `{server}:{node}:{vmid}:shutdown` |
| `guest_stop` | `POST .../status/stop` | `{server}:{node}:{vmid}:stop` |
| `guest_reboot` | `POST .../status/reboot` | `{server}:{node}:{vmid}:reboot` |
| `guest_snapshot` | `POST .../snapshot` | `{server}:{node}:{vmid}:snapshot:{snapname}` |

`confirm` musi być równy co do znaku. Opis narzędzia każe modelowi powtórzyć ten ciąg użytkownikowi i wywołać narzędzie dopiero po zgodzie. To hamulec pomyłki, nie granica wobec klienta, który sam poda właściwy ciąg. Granicą jest flaga, ACL tokenu i to, kto może wołać endpoint MCP.

Narzędzie zapisu zwraca task ID i nie czeka na koniec zadania. Kolejne `list_tasks` pokazuje stan. Parametry niebezpieczne ze schematu (`skiplock`, `migratedfrom`, `force-cpu`, `timeout` równe zero) nie są wystawione. `guest_stop` jest osobnym narzędziem od `guest_shutdown`. W `src/PVE/API2/Qemu.pm` opis `stop` mówi, że proces QEMU kończy się natychmiast, porównuje to do wyjęcia wtyczki i ostrzega o możliwym uszkodzeniu danych VM. Opis `shutdown` mówi o zdarzeniu ACPI i czystym zamknięciu systemu gościa. W `LXC/Status.pm` opis `stop` mówi o natychmiastowym przerwaniu procesów w kontenerze, a `shutdown` o czystym zamknięciu.

Poza zakresem także później, dopóki nie powstanie osobna decyzja: tworzenie i usuwanie gości, rollback i usuwanie snapshotów, migracja, backup, zmiana konfiguracji, zasilanie węzła, konsola.

## 8. Bezpieczeństwo

- Sekrety (`PROXMOX_TOKEN_SECRET`, `MCP_AUTH_TOKEN`, nagłówek `Authorization`, `PVEAPIToken`) nie wchodzą do logów, wyjątków, błędów narzędzi ani argumentów procesu. Filtr logów maskuje te wzorce, zanim zapisze linię. Test jednostkowy podaje sekret i sprawdza, że w przechwyconym logu go nie ma.
- `get_guest_config` stosuje `PROXMOX_REDACT_GUEST_CONFIG`. Domyślnie `true`: przed zwrotem schodzi rekurencyjnie po JSON-ie i podmienia na `**********` wartość klucza `sshkeys` (bez względu na wielkość liter) oraz każdego klucza, którego nazwa zawiera `password` (też bez względu na wielkość liter, więc także `cipassword`). `false` zwraca ciało API bez tej podmiany. Inna wartość kończy start kodem 1. W aktualnym `src/PVE/API2/Qemu.pm` sam odczyt konfiguracji QEMU, konfiguracji oczekującej i konfiguracji snapshotu podmienia `cipassword` na `**********` jeszcze po stronie PVE, więc ta maska zostaje także przy `false`. Ten sam plik zalicza `sshkeys` do opcji cloud-init i w przejrzanym odczycie nie stosuje dla niego tej podmiany. `src/PVE/API2/LXC/Config.pm` nie zawiera `cipassword`. Lista kluczy maski MCP nie jest deklarowana jako kompletna.
- Limit `PROXMOX_RPS` i `PROXMOX_MAX_CONCURRENCY` jest lokalny, na proces i na serwer. W przejrzanej dokumentacji API nie ma opisanego limitu zapytań klienta, więc serwer MCP nakłada własny, żeby gadatliwy model nie zalał `pveproxy`. Nadmiar czeka krótko, potem narzędzie zwraca błąd limitu.
- Timeout bierze się z `PROXMOX_TIMEOUT`. Ponawianie dotyczy wyłącznie idempotentnego GET, najwyżej raz, i tylko przy błędzie połączenia. POST zapisu nie jest ponawiany.
- Bind, `Origin` i bearer są opisane w sekcji 3. Porównanie bearea jest stałoczasowe.
- Endpoint HTTP za reverse proxy dostaje TLS na proxy. Proces ufa nagłówkowi `X-Forwarded-For` tylko przy `MCP_TRUST_PROXY=true`, domyślnie `false`.
- Obraz i usługa działają jako nie-root. Plik z sekretami ma tryb `0600` i właściciela użytkownika usługi.
- Zapis jest wyłączony osobną flagą i osobnym tokenem Proxmoxa. Token czytający nie dostaje przywilejów zapisu „na zapas”.

## 9. Struktura repozytorium

```text
README.md
docs/PLAN.md
pyproject.toml
uv.lock
src/pvepilot/
  __init__.py
  cli.py              # Streamable HTTP i healthz
  config.py           # env -> model serwerów
  server.py           # MCPServer i rejestracja narzędzi
  proxmox.py          # fabryka ProxmoxAPI, limity, błędy
  redact.py
  tools_read.py
  tools_write.py
tests/
  test_config.py
  test_redact.py
  test_tools_read.py
  test_tools_write.py
  fixtures/           # JSON z API, bez sekretów
deploy/
  Dockerfile
  docker-compose.yml
  pvepilot.env.example
  pvepilot.service
  install-lxc.sh
  ct/pvepilot.sh
  install/pvepilot-install.sh
server.json
.github/workflows/ci.yml
.github/workflows/release.yml
```

`pyproject.toml` nazywa projekt i pakiet `pvepilot` i wystawia skrypt konsoli `pvepilot`. Zależności runtime: `mcp>=2.3,<3`, `proxmoxer>=2.3,<3`, `requests`. Grupa dev: `pytest`, `pytest-asyncio`, `respx` albo `responses`, `ruff`. Wersje górne są po to, żeby kolejne major SDK nie weszło samo. Python w projekcie: `>=3.13`.

## 10. Obraz Docker

Baza: `debian:13-slim`. To oficjalny obraz Debiana 13, ten sam system co szablon LXC, z Pythonem 3.13 z apt (`python3`, `python3-venv`, `ca-certificates`). Obraz `python:3.13-slim-trixie` też stoi na Debianie 13, ale wnosi własny CPython obok pakietu dystrybucji. Wspólna baza z LXC jest ważniejsza. Na następne wydanie Debiana przechodzimy świadomie, razem z LXC, a nie przez pływający tag `stable-slim`.

Tag `debian:13-slim` jest przebudowywany mniej więcej raz w miesiącu, więc oba etapy robią `apt-get upgrade` przed instalacją pakietów. Dzięki temu świeży build ma poprawki bezpieczeństwa opublikowane od tamtej pory.

Szkic, który ma powstać w `deploy/Dockerfile`:

- etap budowania instaluje `uv` albo `pip` i tworzy venv w `/opt/pvepilot/venv` z lockfile;
- etap końcowy kopiuje sam venv, bez toolchainu;
- `useradd --system --create-home --home-dir /var/lib/pvepilot --shell /usr/sbin/nologin pvepilot`;
- `USER pvepilot`;
- `ENV MCP_HOST=0.0.0.0 MCP_PORT=8000`;
- `LABEL io.modelcontextprotocol.server.name="io.github.bauerpawel/pvepilot"`;
- `EXPOSE 8000`;
- `HEALTHCHECK` woła `GET http://127.0.0.1:8000/healthz` (python z venv, bez dokładania curla);
- `ENTRYPOINT` to konsola skryptu z venv.

`deploy/docker-compose.yml` publikuje `127.0.0.1:8000:8000`, podaje `env_file: pvepilot.env` (plik lokalny, poza gitem) i montuje katalog CA jako `:ro`. `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, tymczasowy `tmpfs` na `/tmp`. Przykład w repozytorium to `pvepilot.env.example` z pustymi sekretami.

## 11. Aplikacja w LXC

Kontener LXC z szablonu Debian 13. Dokładną nazwę pliku bierze się z `pveam available --section system` w dniu instalacji (rodzina `debian-13-standard`; numer rewizji się zmienia). Aplikacja działa wewnątrz gościa, nie na hoście Proxmoxa, i rozmawia z API po HTTPS tak samo jak kontener Docker. Nie używa `pvesh` ani montowania `/etc/pve`.

`deploy/install-lxc.sh` jest idempotentny i zakłada, że jest uruchomiony w tym LXC jako root:

1. `apt-get install` pakietów `python3`, `python3-venv`, `ca-certificates`;
2. użytkownik systemowy `pvepilot`;
3. venv w `/opt/pvepilot/venv` i instalacja wydanego pakietu (wheel albo `pip install` z katalogu);
4. utworzenie `/etc/pvepilot.env` z trybem `0600`, jeśli pliku nie ma, na podstawie example; istniejącego pliku nie nadpisuje;
5. instalacja `pvepilot.service` i `systemctl enable --now`.

Unit:

- `User=pvepilot`, `Group=pvepilot`, `EnvironmentFile=/etc/pvepilot.env`;
- `ExecStart=/opt/pvepilot/venv/bin/pvepilot`;
- `Restart=on-failure`;
- `NoNewPrivileges=true`, `PrivateTmp=true`, `ProtectSystem=strict`, `ProtectHome=true`, `ReadWritePaths=/var/lib/pvepilot`.

Helper w stylu community-scripts jest w tym repozytorium i uruchamia się na hoście Proxmox VE 9. Nie jest zgłaszany upstream. Dwa pliki, zgodnie z układem opisanym w [anatomy of a container script](https://community-scripts.org/docs/ct/detailed_guide) (stan na 2026-11-15):

- `deploy/ct/pvepilot.sh` ładuje silnik tak jak aktualny `ct/debian.sh`: `source` pliku `core/build.func`, z adresem domyślnym `https://raw.githubusercontent.com/community-scripts/core/main/core/build.func`, nadpisywanym przez `COMMUNITY_SCRIPTS_CORE_URL`. W dniu implementacji ten URL przypinamy do commita, nie do `main`.
- `APP="pvepilot"`. Silnik składa z tego `NSAPP=pvepilot` i szuka `install/pvepilot-install.sh`. Osobnego nadpisania `NSAPP` nie trzeba, bo w nazwie nie ma spacji ani myślnika.
- Domyślne, nadpisywalne zmienne: `var_os=debian`, `var_version=13`, `var_unprivileged=1`, `var_cpu=1`, `var_ram=512`, `var_disk=4`, `var_arm64=yes`. Kontener jest nieuprzywilejowany, bo proces tylko wychodzi po HTTPS do API.
- `deploy/install/pvepilot-install.sh` jest tym, co silnik uruchamia w środku. Woła `install-lxc.sh` z wydanego archiwum. Nie instaluje Dockera.
- Sekret nie wchodzi w argv. Gdy operator poda `ENV_FILE` wskazujący lokalny plik na hoście, skrypt kopiuje go do `/etc/pvepilot.env` w kontenerze (`pct push`) i ustawia `0600`. Bez `ENV_FILE` zostawia example i nie uruchamia usługi, dopóki plik z sekretami nie powstanie.
- `update_script` podmienia venv z kolejnego wydania GitHub i restartuje usługę. `/etc/pvepilot.env` zostawia.

## 12. Testy

Jednostkowe, bez sieci:

- parser konfiguracji: jeden serwer, wiele serwerów (klastry i węzły samodzielne), mieszanie obu schematów, złe nazwy, złe TLS, brak pary zapisującej przy włączonej fladze, sekrety nie pojawiają się w komunikacie błędu;
- redakcja logów oraz `PROXMOX_REDACT_GUEST_CONFIG=true` i `false`;
- `confirm` zapisu, w tym `reboot`: zgodny ciąg przechodzi do klienta zapisującego, niezgodny nie woła API, przy `PROXMOX_ENABLE_WRITE=false` żadnego narzędzia zapisu nie ma w rejestrze, przy `true` jest cała piątka.

API Proxmoxa jest mockowane na poziomie HTTP (`responses` albo `respx` pod `requests`), fixture’ami JSON zdjętymi z dokumentacji i ze źródeł schematu, z usuniętymi sekretami. Testy narzędzi sprawdzają ścieżkę, metodę, nagłówek `Authorization` (wartość porównywana w teście, nie logowana) i kształt odpowiedzi dla: listy zasobów z filtrem `type=vm`, braku gościa bez `VM.Audit` (pusta lista, nie wyjątek), 403, timeoutu, błędu TLS.

Test live jest oznaczony `pytest -m live` i uruchamia się tylko przy `PROXMOX_LIVE_TEST=true` oraz komplecie zmiennych wskazujących na klaster testowy. CI go nie uruchamia. Zakres live: `GET /api2/json/`, `list_nodes`, `list_guests` na klastrze jednowęzłowym. Zapis w teście live wymaga osobnego klastra i osobnej zgody. W MVP go nie ma.

## 13. CI

GitHub Actions, job na każdym pushu i pull requeście:

1. `uv sync` i `ruff check` na Pythonie 3.13;
2. `pytest` bez markera `live`;
3. `docker build` z `deploy/Dockerfile` i start kontenera z fałszywym tokenem oraz `PROXMOX_STARTUP_CHECK=false`, potem oczekiwanie na kod 200 z `/healthz`.

Obraz CI używa tego samego `debian:13-slim`. Sekrety Proxmoxa nie występują w workflow.

Osobny workflow `docker-refresh.yml` działa co tydzień (poniedziałek, cron) i na żądanie. Buduje obraz bez cache i z `pull`, sprawdza `/healthz` tak samo jak CI i zapisuje w podsumowaniu wersję Debiana i Pythona. Przed pierwszym tagiem buduje `main` i niczego nie publikuje. Po wydaniu przebudowuje najnowszy tag `vX.Y.Z` z drzewa tego tagu (zależności Pythona z jego `uv.lock`) i ponownie wysyła do GHCR `X.Y.Z`, `X.Y` i `latest` dla `linux/amd64` i `linux/arm64`. Starszych wydań nie przebudowuje.

## 14. Wersjonowanie, wydania i MCP Registry

Wersja semantyczna pakietu, serwera MCP (`MCPServer(..., version=...)`) i pola `version` w `server.json` jest jedna. Tag gita `vX.Y.Z` buduje publiczny obraz `ghcr.io/bauerpawel/pvepilot:X.Y.Z` (oraz tagi `X.Y` i `latest`) dla `linux/amd64` i `linux/arm64`. Obraz jest publiczny, bo Registry przy weryfikacji OCI czyta adnotację, a prywatnego GHCR nie wciągnie. W obrazie nie ma sekretów. `CHANGELOG.md` powstaje przy pierwszym wydaniu kodu. Wydanie GitHub dołącza wheel i jednostkę systemd. Wheel służy instalatorowi LXC. Major protokołu MCP podbijamy tylko razem z majorem SDK, gdy zerwie się kompatybilność z klientami `2026-07-28`.

Wpis w MCP Registry ma nazwę `io.github.bauerpawel/pvepilot`. Schemat sprawdzony 2026-11-15 to `https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json`. Registry jest w preview i dokumentacja zastrzega możliwe łamiące zmiany, więc schemat trzeba ponownie otworzyć w dniu pierwszego `publish`. Logowanie `mcp-publisher login github` kontem `bauerpawel` dowodzi własności namespace `io.github.bauerpawel`. Potem `mcp-publisher publish` czyta `server.json` z katalogu głównego.

`remotes` nie wchodzi do `server.json`. Dokumentacja Registry mówi, że zdalny URL musi być publicznie osiągalny, a jeden URL może należeć tylko do jednej nazwy serwera. Ta aplikacja stoi u każdego użytkownika osobno, przy jego klastrze. Wspólnego endpointu nie ma.

W `server.json` są dwa pakiety, oba z transportem `streamable-http` i `url` `http://127.0.0.1:8000/mcp`. To ten sam kształt, którego oficjalny przykład schematu używa dla pakietu nasłuchującego lokalnie.

- OCI: identyfikator `ghcr.io/bauerpawel/pvepilot:<wersja>` niesie tag i nie ma osobnego pola `version` (tak walidator OCI wymaga w kodzie Registry). Adnotacja obrazu `io.modelcontextprotocol.server.name` ma wartość `io.github.bauerpawel/pvepilot`.
- PyPI: `registryType` `pypi`, `identifier` `pvepilot`, `version` zgodna z tagiem, `runtimeHint` `uvx`. Właściciel sprawdził, że nazwa jest wolna. Publikacja jest w pierwszym wydaniu, razem z obrazem. README pakietu ma w osobnej linii komentarz `<!-- mcp-name: io.github.bauerpawel/pvepilot -->`, bo tak Registry sprawdza własność pakietu PyPI. Workflow tagu publikuje wheel przez trusted publisher (OIDC), bez długo żyjącego tokenu na PyPI.

`environmentVariables` opisują zmienne procesu: wymagane sekrety (`PROXMOX_TOKEN_SECRET`, `MCP_AUTH_TOKEN`, a przy zapisie także `PROXMOX_WRITE_TOKEN_SECRET`) z `isSecret: true`, plus host, użytkownik i flaga zapisu.

Opis w `server.json` i w README to „MCP server for Proxmox VE”. Tekst dodaje, że to niezależny klient API, bez afiliacji z Proxmox Server Solutions GmbH.

Szkic pokazuje tożsamość i transport. `environmentVariables` dociągają zmienne z sekcji 4, które proces musi dostać. Sekrety mają `isSecret: true`.

Szkic wpisu:

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json",
  "name": "io.github.bauerpawel/pvepilot",
  "title": "pvepilot",
  "description": "MCP server for Proxmox VE",
  "repository": {
    "url": "https://github.com/bauerpawel/pvepilot",
    "source": "github"
  },
  "version": "1.0.0",
  "packages": [
    {
      "registryType": "oci",
      "identifier": "ghcr.io/bauerpawel/pvepilot:1.0.0",
      "transport": {
        "type": "streamable-http",
        "url": "http://127.0.0.1:8000/mcp"
      }
    },
    {
      "registryType": "pypi",
      "registryBaseUrl": "https://pypi.org",
      "identifier": "pvepilot",
      "version": "1.0.0",
      "runtimeHint": "uvx",
      "transport": {
        "type": "streamable-http",
        "url": "http://127.0.0.1:8000/mcp"
      }
    }
  ]
}
```

Kolejność wydania: tag, publiczny obraz z etykietą, wheel na PyPI i w GitHub Release, `server.json` z tym samym numerem, `mcp-publisher publish`. Workflow `release.yml` robi obraz, wheel i publikację PyPI. Publikację do Registry uruchamia ręczny krok na tagu, po tym jak obraz jest już publiczny i pakiet `pvepilot` jest na PyPI, bo weryfikacja czyta adnotację obrazu i opis pakietu.

## 15. Kamienie milowe

1. Pierwsze wydanie `pvepilot`. Odczyt, cała piątka narzędzi zapisu za flagą domyślnie wyłączoną, dwa tokeny, jeden i wiele serwerów, Streamable HTTP ze statycznym bearerem, redakcja sterowana zmienną, `PROXMOX_VERIFY_SSL=false` z ostrzeżeniem, Docker, `install-lxc.sh`, helper community-scripts, testy mockowane, CI, publiczny GHCR, pakiet PyPI `pvepilot` i `server.json` w Registry. Cel: Proxmox VE 9.
2. Później, już po odczytaniu ścieżek z API viewera węzła 9: odczyt agenta gościa (`VM.GuestAgent.Audit` jest w `PVEAuditor`) i zawartość storage zgodna z `check_volume_access`. Rollback, usuwanie snapshotów, tworzenie i usuwanie gości zostają poza tym krokiem.

## 16. Decyzje

Odpowiedzi właściciela z 2026-11-15. Sekcje 2–15 są już do nich dostosowane.

1. Język zostaje przy Pythonie 3.13, `mcp` 2.3.x i `proxmoxer` 2.3.x.
2. Zapis wchodzi w całości: `guest_start`, `guest_shutdown`, `guest_stop`, `guest_reboot` i `guest_snapshot`. `reboot` jest w tym zestawie, bo tak został wymieniony; ścieżka `POST .../status/reboot` z `VM.PowerMgmt` jest w aktualnym QEMU i LXC. Rollback, usuwanie snapshotu, tworzenie i usuwanie gości nie były w planowanych narzędziach i dalej ich nie ma. Flaga `PROXMOX_ENABLE_WRITE` domyślnie `false` rejestruje albo całą piątkę, albo nic. Token czytający to `PVEAuditor` na osobnym użytkowniku. Token zapisujący to rola `MCPGuestControl` (`VM.PowerMgmt`, `VM.Snapshot`) na `/vms`, też na osobnym użytkowniku. `VM.Snapshot` na endpoincie rollbacku jest alternatywą dla `VM.Snapshot.Rollback`, więc ten token potrafi zrobić rollback poza tym serwerem. Serwer tej metody nie wywołuje.
3. Endpoint MCP uwierzytelnia statyczny bearer `MCP_AUTH_TOKEN`. Pełnego OAuth 2.1 nie budujemy. Jeden sekret na instancję.
4. Klienci łączą się po Streamable HTTP. `stdio` nie jest transportem wdrożenia ani wpisem w Registry.
5. Serwer idzie do MCP Registry jako `io.github.bauerpawel/pvepilot`, pakietem OCI `ghcr.io/bauerpawel/pvepilot` i pakietem PyPI `pvepilot`, bez `remotes`. PyPI jest w pierwszym wydaniu. Przepływ jest w sekcji 14.
6. Właściciel ma jeden klaster i używa schematu jednego serwera. Konfiguracja wielu nazw obsługuje też kilka klastrów, węzły samodzielne i mieszankę. Jeden wpis to jeden endpoint API, nie każdy węzeł klastra.
7. Obsługujemy tylko Proxmox VE 9.
8. `PROXMOX_VERIFY_SSL=false` zostaje. Start loguje ostrzeżenie, a example i README opisują skutek.
9. Helper w stylu community-scripts leży w tym repozytorium (`deploy/ct/pvepilot.sh` i `deploy/install/pvepilot-install.sh`). Upstream community-scripts nie jest częścią tej decyzji.
10. Redakcją `get_guest_config` steruje `PROXMOX_REDACT_GUEST_CONFIG`, domyślnie `true`. Przy `true` maskowane są `sshkeys` i klucze zawierające `password`. Przy `false` wraca ciało API. Maska `cipassword` po stronie QEMU zostaje w obu trybach.

Nowych pytań, które zmieniałyby kształt projektu, nie ma.
