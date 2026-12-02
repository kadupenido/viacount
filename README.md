# ViaCount

Contagem de veículos **na via** a partir de câmera RTSP (ex.: Intelbras), com OpenCV, YOLO11, ByteTrack e painel web local.

## O que faz

- Transmissão ao vivo com anotações, totais por classe, FPS e latência (`/live`)
- Contagem em dois modos configuráveis em [`config/default.yaml`](config/default.yaml):
  - **line** — cruzamento de linha virtual
  - **motion** — deslocamento horizontal dentro de uma ROI (padrão atual)
- Histórico e gráficos em `/dashboard` quando há PostgreSQL (`DATABASE_URL`)
- Calibração na interface (modo `motion`): ROI, escala em metros e estimativa de velocidade (km/h)

## Requisitos

- **Docker + GPU:** [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
- **Sem Docker:** Python 3.10+, GPU NVIDIA recomendada (driver compatível com o wheel CUDA do PyTorch)
- CPU apenas: possível, bem mais lento — use [`docker-compose.cpu.yml`](docker-compose.cpu.yml) ou o app sobe em CPU com aviso no painel
- Câmera acessível por RTSP; em Intelbras costuma-se usar o stream extra (`subtype=1`)

## Como rodar

### Docker (recomendado)

```bash
cp .env.example .env
# Edite: VIACOUNT_AUTH_USER, VIACOUNT_AUTH_PASSWORD, VIACOUNT_SESSION_SECRET
docker compose up -d --build
docker compose logs -f
```

Acesse `http://localhost:8001` (ou a porta definida em `VIACOUNT_PORT`; no compose o host mapeia para a porta `8000` do container — ver [`docker-compose.yml`](docker-compose.yml)).

1. Faça login (**Entrar**)
2. Abra **Ao vivo** (`/live`)
3. Menu **Câmera** → informe a URL RTSP → **Conectar**

O serviço `postgres` sobe junto no compose para o dashboard. O peso `yolo11s.pt` é obtido na build ou na primeira execução.

Comandos úteis: `docker compose down`, `docker compose up -d --build` (após mudar código). O diretório `./config` é montado no container; edite `default.yaml` sem rebuild.

Sem GPU:

```bash
docker compose -f docker-compose.cpu.yml up -d --build
```

### Sem Docker

```bash
python -m venv .venv
source .venv/bin/activate
pip install torch torchvision
pip install -r requirements.txt
pip uninstall -y opencv-python
pip install --force-reinstall opencv-python-headless
```

Instale o PyTorch com CUDA **antes** de `requirements.txt`. Se o `pip` trocar o torch, reinstale o wheel CUDA. Confira a GPU:

```bash
python -c "import torch; print(torch.cuda.is_available())"
```

Copie e configure o `.env` como acima, depois:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Abra `http://localhost:8000`, entre com as credenciais e configure a câmera pelo painel. Na primeira execução o Ultralytics pode baixar `yolo11s.pt`.

## Configuração

Detalhes e valores padrão estão em [`config/default.yaml`](config/default.yaml). Arquivos locais (`config/camera.json`, `config/calibration.json`, `.env`) não devem ser versionados com credenciais reais.

### Autenticação

O painel exige login. Não há cadastro na interface: defina no [`.env.example`](.env.example) / `.env`:

- `VIACOUNT_AUTH_USER`
- `VIACOUNT_AUTH_PASSWORD`
- `VIACOUNT_SESSION_SECRET` (mínimo 16 caracteres; recomendado 32+)

Opcional: `VIACOUNT_SESSION_MAX_AGE` (segundos, padrão 86400).

### Câmera RTSP

Ordem de prioridade ao subir:

1. `config/camera.json` (salvo pelo painel)
2. `rtsp_url` em `config/default.yaml`
3. `RTSP_URL` no ambiente (bootstrap sem UI)

Exemplo Intelbras:

```text
rtsp://USUARIO:SENHA@IP:554/cam/realmonitor?channel=1&subtype=1
```

`subtype=1` é o stream de menor resolução. Caracteres especiais na senha devem ir URL-encoded. A captura usa RTSP sobre TCP.

### Modos de contagem

Em `counting.mode`:

| Modo | Ideia |
|------|--------|
| `motion` | ROI normalizada (`motion.roi`). Cada veículo conta uma vez por sentido após `min_frames` na ROI e deslocamento ≥ `min_displacement` (fração da largura do frame). `count_bidirectional` habilita os dois sentidos. |
| `line` | Linha entre `line.p1` e `line.p2` (coordenadas 0–1; `y` cresce para baixo). Cruzamento conta entrada/saída conforme labels e `count_bidirectional`. |

Classes COCO padrão: carro, moto, ônibus, caminhão. Modelo maior: troque `model` para `yolo11m.pt` se couber na GPU.

### Calibração (modo `motion`)

No vídeo ao vivo, **Calibrar**:

1. Ajuste o retângulo da via (há sugestão automática por cor)
2. Posicione dois pontos ao longo do fluxo na via e informe a distância real em metros
3. **Salvar** grava `config/calibration.json` e aplica sem reiniciar

A escala alimenta velocidade no dashboard. O modo `line` não usa essa calibração. No Docker, `config/` precisa de escrita no container.

### Dashboard e PostgreSQL

Com Docker, `DATABASE_URL` aponta para o serviço `postgres` (valor padrão no compose). Cada contagem vira registro; amostras periódicas alimentam ocupação e congestionamento (`analytics` no YAML).

Sem `DATABASE_URL`, o ao vivo funciona; o dashboard informa que o banco não está configurado. `max_speed_kmh` evita gravar velocidades absurdas (tracker ou calibração). Velocidade média no gráfico fica vazia até haver escala (calibração ou `meters_per_pixel` manual no YAML).

## Limitações

- **GPU:** sem NVIDIA, inferência em CPU e FPS baixo; `half` fica desligado.
- **Rede:** use o IP da LAN na URL RTSP, não `127.0.0.1`, se a câmera estiver na mesma máquina. Se a RTSP só responder na rede do host, descomente `network_mode: host` em [`docker-compose.yml`](docker-compose.yml) e acesse em `http://localhost:8000` (com host network o mapeamento `ports:` é ignorado).
- **Postgres + dev local:** o compose não publica a porta do Postgres no host; para `uvicorn` na máquina com o mesmo banco, exponha `5432` num override ou rode o app dentro do compose.
- **Contagem:** veículos parados no modo `motion` não atingem `min_displacement`; calibração automática da via é estimativa — confira antes de salvar.
- **Porta:** erro `address already in use` — pare o processo na porta ou altere `VIACOUNT_PORT` no `.env`.
- **TensorRT (opcional):** engine válido só para a mesma GPU e `imgsz`; se o arquivo não existir, usa-se o `.pt`.

  ```bash
  python scripts/export_tensorrt.py --model yolo11s.pt --imgsz 640
  ```

  Defina o caminho em `tensorrt_engine` no YAML.

## Testes

```bash
python -m unittest discover -s tests -v
```

## Licença

[MIT](LICENSE).