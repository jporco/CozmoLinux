![CozmoLinux — O Cozmo junto do seu desktop Linux.](docs/portfolio/banner.svg)

# CozmoLinux 3.3.0

Controle e acompanhe um robô Anki Cozmo pelo Linux sem depender do celular. O foco é manter um modo base estável na estação de carregamento, com reações a sensores, notificações KDE e recursos de voz.

**Conexão Wi-Fi · modos base e livre · OLED · reconhecimento de voz · watchdog**

## Demonstração

<p align="center"><img src="docs/portfolio/cozmo-demo.png" alt="Demonstração de CozmoLinux, sem dados reais" width="920"></p>

Render gerado pelo módulo original da tela OLED, com notificação fictícia e ampliação de 5×. Nenhum robô foi conectado durante a demonstração.

[Instruções em inglês](#english) · [Instruções em português (Brasil)](#português-brasil)

## English

Run an **Anki Cozmo** robot from a Linux PC — no phone required. CozmoLinux 3.3.0 connects over Wi-Fi, keeps the robot on the charger, uses the original Cozmo animation/behavior resources, reacts to face, sound, touch and motion, shows notifications on the OLED, and supports voice wake word + optional local LLM chat (Ollama).

This release is focused on a reliable base mode: the original animation clips are sanitized before transmission so wheels, lift and body motion cannot be sent while docked. The free mode keeps the normal Cozmo behavior path.

> **Arch Linux only** — this project is developed and tested on **Arch-based** distributions: Arch Linux, CachyOS, Manjaro, EndeavourOS, Garuda, Artix, and similar (`ID=arch` or `ID_LIKE=arch` in `/etc/os-release`). Other distros are not supported by the installer.

## Requirements

| Item | Notes |
|------|--------|
| **OS** | Arch-based Linux with **NetworkManager** (`nmcli`) |
| **Desktop** | KDE Plasma recommended (DBus notifications); X11 or Wayland |
| **Hardware** | Anki Cozmo (2016–2018), USB Wi-Fi or onboard Wi-Fi for robot AP |
| **Python** | 3.11+ (3.14 tested) |
| **Optional** | [Ollama](https://ollama.com) for conversational replies |
| **Optional** | USB microphone for voice commands |

Cozmo creates a Wi-Fi access point (`Cozmo_XXXX`) when awake on the charger. Your PC connects to that AP; the robot is always at **`172.31.1.1`**.

## Quick install

```bash
git clone https://github.com/jporco/CozmoLinux.git
cd CozmoLinux
chmod +x install.sh
./install.sh
```

To install and enable both user services in one step, run `./install-service.sh` after configuring `config.env`.

Then edit `config.env` and set **`COZMO_WIFI_SENHA`** to the password printed on Cozmo's Wi-Fi label (or under the robot).

## Configuration

Copy is created automatically as `config.env`. Important keys:

| Variable | Description |
|----------|-------------|
| `COZMO_WIFI_SENHA` | Cozmo Wi-Fi password (**required**) |
| `COZMO_VOLUME` | Speaker volume 0–65535 |
| `WEATHER_CITY` / `WEATHER_LAT` / `WEATHER_LON` | Weather for voice/OLED |
| `MIC_DEVICE` | Microphone name (empty = system default) |
| `OLLAMA_URL` / `OLLAMA_MODEL` | Local LLM (optional) |
| `NOTIF_PC_AUDIO` | `0` = notification sound **only on Cozmo** (default) |

Never commit `config.env` — it contains your Wi-Fi password.

## Usage

**Connect Wi-Fi (first time or after reboot):**

```bash
./conectar-cozmo.sh
```

**Run in foreground (debugging):**

```bash
cd CozmoLinux
set -a && source config.env && set +a
PYTHONPATH=src .venv/bin/python -m cozmo_companion
```

**Systemd user service (auto-start with your session):**

```bash
systemctl --user enable --now cozmo-companion.service
systemctl --user enable --now cozmo-guardian.service
tail -f cozmo-companion.log
```

**Terminal controls:**

```bash
cozmo             # show configured volume
cozmo +           # louder
cozmo -           # quieter
cozmo volume 50   # set volume in percent
cozmo status      # service states and local heartbeat
cozmo stop        # stop Guardian first, then Companion
cozmo start       # start Companion, then Guardian
cozmo reboot      # restart both and wait for a fresh healthy session
cozmo help
```

`cozmo stop` keeps both user services stopped for the current session without disabling their normal start at login/reboot. `cozmo start` uses the normal service startup; the robot may still be waiting for Wi-Fi, shown separately in `cozmo status`. Logs are in `cozmo-companion.log` and `guardian.log`.

## What's new in 3.3.0

- Only the physical top button changes base/free mode. Pickup, charging contact and sleep never unlock the wheels.
- Natural head posture, timed day/night behaviour and quiet, varied naps; actual wheel-speed telemetry avoids spurious wakeups and redundant motor stops.
- Shake in base mode to cycle one card at a time (clock, temperature, three-hour forecast). Free mode uses original dizzy animations.
- Intermittent, local camera observation with a bounded frame queue; fresh cliff data, orientation, battery and vision guard short supervised movement.
- 595 automated tests passed in an isolated environment. Physical camera, live weather and head posture were verified; physical shake/free-navigation and overnight validation are still pending.

See [sensor behaviour and safety](docs/comportamento-sensores.md).

## Previous release (3.2.0)

- 13 varied petting reactions and 8 wake-up expressions, using motion inference rather than requiring head displacement.
- Configurable night routine (22:00–07:00 by default), quiet naps and optional local sound effects.
- Base movement safeguards, cached link monitoring, safer Guardian log maintenance, and `cozmo start/stop/status`.
- Optional original sound effects: prepare your existing locally installed Cozmo assets with `python scripts/preparar-sons-locais.py` (requires `vgmstream-cli` and `ffmpeg`). Enable `COZMO_BASE_SOM_ANKI=1` in your own configuration and restart the companion. Audio files are not distributed; without them the OLED reactions remain available.

See [night behaviour and safety](docs/vida-noturna.md).

## Features

- **No phone** — direct UDP via [pycozmo](https://github.com/zayfod/pycozmo)
- **Official behavior resources** — reactions are resolved from the installed `AnimationTriggerMap` and behavior trigger map
- **Charger / base mode** — wheels, lift and body motion disabled while docked; head button toggles base vs free intent
- **Dynamic OLED** — original clip variants are selected with anti-repeat and light-aware timing; the OLED is kept visible
- **Sensor reactions** — face/camera, sound, touch on the head, pickup, shake, impact and charger events
- **KDE notifications** — short beep + app name on OLED (no PC speaker by default)
- **Voice** — wake word + Vosk STT (Portuguese model installed by `install.sh`)
- **Stability** — UDP governor, COZMO 01 recovery, guardian watchdog
- **Safe Wi-Fi** — does not break your main internet when Cozmo is offline (`COZMO_WIFI_SAFE=1`)

## Project layout

```
CozmoLinux/
├── install.sh           # Arch installer
├── config.env.example   # template (no secrets)
├── conectar-cozmo.sh    # Wi-Fi connect helper
├── src/cozmo_companion/ # application
├── scripts/             # diagnostics & helpers
├── systemd/             # user units (paths filled by install.sh)
└── data/                # runtime (Vosk model, volume, logs)
```

## Tests

```bash
PYTHONPATH=src .venv/bin/python -m pytest src/cozmo_companion -q --import-mode=importlib
```

## Troubleshooting

| Problem | Check |
|---------|--------|
| `COZMO 01` on screen | Wait for guardian recovery; see `cozmo-companion.log` |
| No ping to `172.31.1.1` | Cozmo on charger, arm up, `./conectar-cozmo.sh` |
| No voice | `MIC_DEVICE`, PipeWire/PulseAudio, `VOSK_MODEL` path |
| Notifications silent | `NOTIF_SOM=1`, volume `cozmo +`, robot not in sleep |
| Wrong Wi-Fi route | `ip route get 172.31.1.1` must **not** go `via` home gateway |

Hardware diagnostic:

```bash
PYTHONPATH=src .venv/bin/python scripts/diagnostico-hardware.py
```

## License

MIT — see [LICENSE](LICENSE). Not affiliated with Anki or Digital Dream Labs.

---

## Português (Brasil)

# CozmoLinux 3.3.0

Controle um **Anki Cozmo** pelo Linux — **sem celular**. O CozmoLinux 3.3.0 conecta via Wi-Fi, mantém o robô na base carregando, usa os recursos originais de animação/comportamento do Cozmo, reage a câmera, som, toque e movimento, mostra notificações no OLED, toca bips curtos no **alto-falante do Cozmo** e aceita palavra de ativação + chat opcional com LLM local (Ollama).

No modo base, os clips originais são sanitizados antes do envio: rodas, elevador e movimento do corpo nunca são transmitidos enquanto o robô está encaixado. No modo livre, o fluxo normal do Cozmo permanece disponível.

> **Somente Arch Linux** — projeto feito para distros **baseadas em Arch**: Arch Linux, CachyOS, Manjaro, EndeavourOS, Garuda, Artix etc. (`ID=arch` ou `ID_LIKE=arch` em `/etc/os-release`). O instalador **não** suporta Ubuntu, Fedora ou Debian.

## Requisitos

| Item | Detalhe |
|------|---------|
| **SO** | Linux baseado em Arch com **NetworkManager** (`nmcli`) |
| **Ambiente** | KDE Plasma recomendado (notificações DBus) |
| **Hardware** | Anki Cozmo, Wi-Fi no PC para o AP do robô |
| **Python** | 3.11+ |
| **Opcional** | Ollama, microfone USB |

Com o Cozmo na base e o braço levantado, ele cria o Wi-Fi `Cozmo_XXXX`. O IP do robô é **`172.31.1.1`**.

## Instalação rápida

```bash
git clone https://github.com/jporco/CozmoLinux.git
cd CozmoLinux
chmod +x install.sh
./install.sh
```

Para instalar e habilitar os dois serviços do usuário de uma vez, use `./install-service.sh` depois de configurar o `config.env`.

Edite `config.env` e defina **`COZMO_WIFI_SENHA`** (senha na etiqueta Wi-Fi do Cozmo).

## Configuração

| Variável | Descrição |
|----------|-----------|
| `COZMO_WIFI_SENHA` | Senha do Wi-Fi do Cozmo (**obrigatório**) |
| `COZMO_VOLUME` | Volume do alto-falante (0–65535) |
| `WEATHER_CITY` / `WEATHER_LAT` / `WEATHER_LON` | Clima na voz/OLED |
| `MIC_DEVICE` | Nome do microfone (vazio = padrão do sistema) |
| `NOTIF_PC_AUDIO` | `0` = som de notificação **só no Cozmo** (padrão) |

**Nunca** envie `config.env` para o Git — contém senha Wi-Fi.

## Uso

```bash
./conectar-cozmo.sh                    # conectar Wi-Fi
PYTHONPATH=src .venv/bin/python -m cozmo_companion   # foreground
systemctl --user enable --now cozmo-companion.service cozmo-guardian.service
```

### Comandos do terminal

```bash
cozmo             # mostra volume configurado
cozmo +           # aumenta volume
cozmo -           # diminui volume
cozmo volume 50   # define volume em porcentagem
cozmo status      # estado dos serviços e heartbeat local
cozmo stop        # para primeiro o Guardian, depois o Companion
cozmo start       # inicia o Companion e o Guardian
cozmo reboot      # reinicia ambos e aguarda nova sessão saudável
cozmo help
```

O comando `cozmo stop` mantém os dois serviços parados nesta sessão; não desabilita a inicialização normal ao entrar no sistema novamente. `cozmo start` usa a partida normal dos serviços, preservando a política de base. Se o robô estiver desligado ou fora do Wi-Fi, o estado dos serviços e o da conexão são mostrados separadamente em `cozmo status`. Os logs estão em `cozmo-companion.log` e `guardian.log`.

## Novidades da 3.3.0

- Somente o botão físico superior alterna os modos base e livre; levantar ou perder contato não destrava rodas.
- Postura natural da cabeça, cochilos e roncos noturnos; velocidade medida das rodas evita despertares falsos e comandos redundantes.
- Sacudida na base alterna uma tela por vez: hora, temperatura, previsão de três horas. Fora da base, reações originais de tontura.
- Câmera local intermitente, fila curta, sensores de chão, orientação e bateria protegem os deslocamentos supervisionados.
- 595 testes automatizados aprovados. Câmera, clima e postura verificados no robô; validação física de sacudidas, navegação livre e sono ainda pendente.

Veja [comportamento e sensores](docs/comportamento-sensores.md).

## Versão anterior (3.2.0)

- 13 reações de carinho e 8 de despertar, com detecção por movimento físico e sem forçar a cabeça.
- Rotina noturna configurável (22h–07h por padrão), cochilos e roncos discretos opcionais.
- Trava da base reforçada, monitoramento de conexão em cache, manutenção dos logs e comandos `cozmo start/stop/status`.
- Sons originais opcionais: use `python scripts/preparar-sons-locais.py` com os assets já disponíveis localmente (`vgmstream-cli` e `ffmpeg` necessários). Ative `COZMO_BASE_SOM_ANKI=1` no seu `config.env` e reinicie o Companion. Sem arquivos de áudio, as reações visuais permanecem disponíveis.

Veja [comportamento noturno e segurança](docs/vida-noturna.md) e [visor da base](docs/visor-base.md).

## Recursos

- Sem celular (UDP)
- Recursos originais do app: `AnimationTriggerMap` + mapa de reações do behavior system
- Modo base travado por padrão e modo livre armado somente pelo botão superior; o contato físico nunca autoriza rodas.
- No modo base, uma sacudida por cartão: hora → temperatura → previsão. No modo livre, reações originais de tontura.
- [Política dos sensores e limites de segurança](docs/comportamento-sensores.md)
- OLED dinâmico com variações dos clips originais, anti-repetição e reação à luz
- Reações a rosto/câmera, som, toque na cabeça, levantar, sacudir, impacto e carregador
- Notificações KDE → OLED + bip no Cozmo
- Voz em português (modelo Vosk instalado pelo `install.sh`)
- Recuperação COZMO 01 e guardian de estabilidade
- Wi-Fi seguro quando o Cozmo está desligado

## Testes

```bash
PYTHONPATH=src .venv/bin/python -m pytest src/cozmo_companion -q --import-mode=importlib
```

## Problemas comuns

| Sintoma | O que fazer |
|---------|-------------|
| Tela `COZMO 01` | Ver `cozmo-companion.log`; aguardar recuperação |
| Sem ping | Base + braço levantado → `./conectar-cozmo.sh` |
| Sem voz | `MIC_DEVICE`, PipeWire, caminho `VOSK_MODEL` |
| Sem som de notif | `NOTIF_SOM=1`, `cozmo +`, robô acordado |

## Licença

MIT — veja [LICENSE](LICENSE). Projeto independente; não afiliado à Anki ou Digital Dream Labs.
