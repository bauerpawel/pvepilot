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
- węzeł: wpis jest budowany zawsze, a flaga audytu steruje [+22587 bytes at .content[1].resource.text]