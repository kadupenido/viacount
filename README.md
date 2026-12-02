# ViaCount

Contagem de veículos **na via** em câmera Intelbras (RTSP), com OpenCV, YOLO11, ByteTrack e painel web local. Dois modos em `config/default.yaml`: **linha** (cruzamento de linha virtual) ou **movimento** (deslocamento horizontal na via dentro de uma ROI).

## Publicar no GitHub

O repositório está preparado para ficar **público**: `.env`, `config/camera.json`, `config/calibration.json` e pesos `*.pt` ficam fora do Git (veja `.gitignore`). Use `cp .env.example .env` e defina credenciais novas antes de subir em produção.

```bash
git init
git add .
git commit -m "Initial public release"
gh repo create viacount --public --source=. --remote=origin --push
```

Sem o [GitHub CLI](https://cli.github.com/), crie o repositório vazio no site, depois:

```bash
git remote add origin git@github.com:SEU_USUARIO/viacount.git
git branch -M main
git push -u origin main
```

**Nunca** faça commit de `.env` nem de URLs RTSP com senha. O `.env.example` usa apenas placeholders.

## Requisitos

- Python 3.10+
- GPU NVIDIA (testado como alvo: RTX 4050) com driver que suporte o wheel CUDA do PyTorch
- Câmera acessível por RTSP. Na Intelbras use o stream extra, `subtype=1`

O TensorRT é opcional.

## Instalação

Na raiz do projeto:

```bash
python -m venv .venv
source .venv/bin/activate
```

Instale o PyTorch com CUDA **antes** do restante, para o Ultralytics não puxar uma build de CPU. O wheel estável atual no PyPI é CUDA 13.2 e roda em drivers que reportam CUDA 13.x (a RTX 4050 com driver recente entra aqui):

```bash
pip install torch torchvision
pip install -r requirements.txt
pip uninstall -y opencv-python
pip install --force-reinstall opencv-python-headless
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu')"
```

O Ultralytics declara `opencv-python`. Os dois pacotes instalam o módulo `cv2` no mesmo lugar; o `uninstall` seguido do `--force-reinstall` deixa só o build sem GUI. Se a GPU não aparecer, escolha em [pytorch.org](https://pytorch.org) um índice que não seja mais novo que o CUDA mostrado no `nvidia-smi`. Se o `pip install -r requirements.txt` substituir o PyTorch, reinstale o wheel CUDA.

## Câmera

A URL RTSP é configurada no menu **Câmera** em `/live` após o login (botão no topo → **Conectar**). A configuração fica em `config/camera.json` (não versionado; senha em texto como no `.env` antigo).

Ordem de prioridade na subida do serviço:

1. `config/camera.json` (salvo pelo painel)
2. `rtsp_url` em `config/default.yaml`
3. `RTSP_URL` no `.env` / ambiente (opcional, para bootstrap sem UI)

Formato típico Intelbras:

```text
rtsp://USUARIO:SENHA@IP:554/cam/realmonitor?channel=1&subtype=1
```

`subtype=1` é o stream de menor resolução, usado na detecção. Caracteres especiais da senha precisam ir URL-encoded. A captura força RTSP sobre TCP (`OPENCV_FFMPEG_CAPTURE_OPTIONS=rtsp_transport;tcp`), lê em uma thread e guarda só o último frame.

## Docker (recomendado)

Pré-requisito: [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) para usar a GPU.

```bash
cp .env.example .env
# Edite .env: VIACOUNT_AUTH_USER, VIACOUNT_AUTH_PASSWORD e VIACOUNT_SESSION_SECRET (obrigatórios)
docker compose up -d --build
docker compose logs -f
```

Landing em `http://localhost:8000` (ou a porta de `VIACOUNT_PORT`). Faça login em **Entrar** com as credenciais do `.env`. Ao vivo: `/live`; histórico: `/dashboard` (PostgreSQL — o serviço `postgres` sobe no `docker compose`).

## Autenticação

O painel exige login. Não há cadastro na interface: defina no `.env` o usuário (`VIACOUNT_AUTH_USER`), a senha (`VIACOUNT_AUTH_PASSWORD`) e um segredo para o cookie de sessão (`VIACOUNT_SESSION_SECRET`, mínimo 16 caracteres; recomendado 32+). Sem essas variáveis o serviço não sobe. Opcional: `VIACOUNT_SESSION_MAX_AGE` (segundos, padrão 86400).

**Erro `address already in use`:** a porta do host está ocupada (em geral um `uvicorn` local antigo). Pare com `pkill -f 'uvicorn app.main:app'` ou defina `VIACOUNT_PORT=8001` no `.env` e rode `docker compose up -d` de novo.

Comandos úteis:

```bash
docker compose down
docker compose up -d --build   # após mudar código
```

Sem GPU (só CPU, bem mais lento). O `docker-compose.cpu.yml` também sobe PostgreSQL e define `DATABASE_URL` como o compose padrão:

```bash
docker compose -f docker-compose.cpu.yml up -d --build
```

O `config/default.yaml` do host é montado no container; edite a linha de contagem sem rebuild. O peso `yolo11s.pt` é baixado na **build** da imagem.

Se a câmera estiver na mesma máquina, use o IP da LAN na URL do painel, não `127.0.0.1`. Se a RTSP só responder na rede do host, use `network_mode: host` (descomente no `docker-compose.yml`) e acesse em `http://localhost:8000` — com host network a seção `ports:` é ignorada.

## Executar (sem Docker)

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Abra `http://localhost:8000`, entre com as credenciais do `.env` e acesse **Ao vivo** (`/live`). Na primeira vez, abra o menu **Câmera**, informe a URL RTSP e clique em **Conectar**. A página mostra o vídeo anotado e totais, classes, FPS e latência. Na primeira execução o Ultralytics baixa `yolo11s.pt`.

Sem GPU o serviço sobe em CPU, com `half` desligado, e o painel avisa.

## Modo de contagem

Em `counting.mode`:

- `line` — cruzamento de linha (comportamento clássico).
- `motion` — contagem por movimento na via, sem exigir cruzar uma linha (padrão no `default.yaml` atual).

### Modo movimento

O retângulo `motion.roi` cobre a faixa da rua em coordenadas normalizadas `[x1, y1, x2, y2]` (`y` cresce para baixo). Cada veículo rastreado conta **uma vez por sentido** quando o centróide se desloca pelo menos `motion.min_displacement` (fração da largura do frame) em relação ao ponto em que entrou na ROI, após `motion.min_frames` frames dentro dela:

- **D→E** (`in`, direita→esquerda): deslocamento para a esquerda na imagem (x diminui).
- **E→D** (`out`, esquerda→direita): deslocamento para a direita (x aumenta), se `count_bidirectional: true`.

Veículos parados não atingem o limiar de deslocamento. Ajuste `motion.roi` até o retângulo no vídeo cobrir só a via. Se houver falsos positivos, aumente `min_displacement` ou `min_frames`. `motion.rearm_frames` libera nova contagem no mesmo sentido após o veículo “voltar” metade do caminho. `motion.min_speed_px` (0 = desligado) exige deslocamento mínimo em pixels entre frames no instante da contagem.

Exemplo:

```yaml
counting:
  mode: motion

motion:
  roi: [0.05, 0.30, 0.95, 0.90]
  label_in: "D→E"
  label_out: "E→D"
  min_displacement: 0.10
  min_frames: 12
```

### Calibração na interface

Com `counting.mode: motion`, use o botão **Calibrar** na barra do vídeo:

1. O sistema captura um frame e **sugere** um retângulo na via (heurística de cor/asfalto).
2. Arraste os cantos para delimitar a **área da via**.
3. Arraste os **dois pontos laranja** ao longo do fluxo na via (**horizontalmente**, dentro da ROI) e informe a **distância real em metros** entre eles (marcações na pista, faixas, etc.).
4. **Salvar** grava [`config/calibration.json`](config/calibration.json) (ROI + escala) e aplica na hora, sem reiniciar o serviço.

A escala usa só o trecho **horizontal** entre os pontos para `meters_per_pixel` e converter velocidade em **km/h** no dashboard. Segmentos quase verticais são rejeitados ou exibem aviso na calibração.

Dentro da ROI, cada veículo é contado pelo **deslocamento horizontal** (D→E ou E→D); não há linha no meio separando faixas.

O painel mostra **Calibrado** quando esse arquivo existe. No Docker, o diretório `config/` precisa estar montado com **permissão de escrita** para o container.

A detecção automática é uma estimativa: confira sempre no snapshot antes de salvar. O modo `line` não usa essa calibração.

### Modo linha

Os pontos ficam em `config/default.yaml`, normalizados de 0 a 1 (`y` cresce para baixo):

```yaml
line:
  p1: [0.50, 0.0]   # topo
  p2: [0.50, 1.0]   # base (linha vertical na largura x=0.5)
```

O lado positivo é onde `(p2 - p1) × (ponto - p1)` é positivo. Na linha vertical (topo → base), o positivo fica **à esquerda**. As duas passagens entram no total: **direita→esquerda** (`D→E`) e **esquerda→direita** (`E→D`), desde que `count_bidirectional: true`. Após cruzar, o veículo pode ser contado de novo no mesmo sentido quando voltar ao lado de origem (`line_rearm_frames`). Para deslocar na horizontal, altere só o `x` (mesmo valor em `p1` e `p2`). O mesmo `track_id` não entra de novo na mesma direção enquanto o rastreamento estiver ativo.

Ajuste os pontos até a linha desenhada no vídeo cobrir o trecho da via. Confira o sentido com um veículo conhecido. `count_bidirectional: false` faz o total e o detalhe por classe considerarem só a entrada.

Classes iniciais (COCO): carro `2`, moto `3`, ônibus `5`, caminhão `7`. Para um modelo maior, troque `model` para `yolo11m.pt`.

## PostgreSQL e dashboard

Com Docker, o `docker-compose.yml` inclui **PostgreSQL** e define `DATABASE_URL` para o app. No `.env`, ajuste se necessário:

```text
DATABASE_URL=postgresql+psycopg://viacount:viacount@postgres:5432/viacount
```

Cada contagem gera um registro em `crossing_events` (sentido, classe, cor estimada, velocidade). A cada `analytics.sample_interval_sec` (padrão 5 s) grava-se uma amostra em `traffic_samples` (ocupação e congestionamento).

Em [`config/default.yaml`](config/default.yaml), bloco `analytics`:

- `meters_per_pixel` — opcional no YAML; normalmente vem da **calibração de escala** na interface. Se preenchido manualmente no YAML, prevalece sobre a escala salva. Sem escala, o gráfico de velocidade no dashboard fica vazio até calibrar.
- `max_speed_kmh` — padrão `90` em via urbana; passagens acima desse valor **não gravam** velocidade (picos de tracker ou calibração errada).
- `congestion.occupancy_high` / `speed_low_px_s` — limiares do nível de congestionamento.

Sem `DATABASE_URL`, o serviço de contagem ao vivo continua; o dashboard retorna aviso de banco não configurado.

Desenvolvimento local: suba só o Postgres com `docker compose up -d postgres` e use `DATABASE_URL=postgresql+psycopg://viacount:viacount@localhost:5432/viacount` no `.env` (exponha a porta 5432 no compose se precisar).

## TensorRT (opcional)

Com CUDA e o TensorRT compatível com o PyTorch:

```bash
python scripts/export_tensorrt.py --model yolo11s.pt --imgsz 640
```

Coloque o `.engine` gerado em `tensorrt_engine` no YAML. O engine vale para a mesma GPU e o mesmo `imgsz`. Se o arquivo não existir, o serviço usa o `.pt`.

## Testes

```bash
python -m unittest discover -s tests -v
```

## Licença

[MIT](LICENSE).
