# orbe-bridge

Ponte Python 3.12+ entre o robô Orbe e o bot **Orbe** no Grok Bot.

```text
Orbe (qualquer Wi-Fi 2,4 GHz)
   | WSS de saída
   v
Cloudflare Tunnel <--- orbe-bridge no PC Windows (127.0.0.1:8787)
                              | STT Groq (padrão) ou xAI
                              +--> webhook HTTPS --> rotina do bot Orbe
                              |
                              +<-- HTTPS /mcp <---- ferramentas do bot Orbe
                              | TTS Piper local (padrão) ou xAI
                              +--> áudio PCM --> Orbe
```

O PC Windows precisa ficar ligado durante o uso. Nenhum lado precisa abrir portas no roteador.
As chaves da Groq e da xAI ficam somente em `bridge/.env`, no PC. A placa recebe apenas seu token de pareamento.

## 1. Instalar no Windows

Instale o Python 3.12 ou 3.14 pelo [python.org](https://www.python.org/downloads/windows/) ou `winget install Python.Python.3.12`.
O modo padrão usa o pacote `piper-tts` 1.9.3, que publica wheel Windows x64 (`win_amd64`) compatível com Python 3.14.
No PowerShell, dentro da pasta `Orbe-OS`:

```powershell
cd .\bridge
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe orbe_bridge.py init
notepad .env
```

`init` cria `bridge/.env` e gera valores aleatórios para `ORBE_DEVICE_TOKEN` e `ORBE_MCP_SECRET`.
Não substitui um arquivo existente. `bridge/.env` é ignorado pelo Git.

| Campo | Valor |
|---|---|
| `ORBE_PORT` | `8787`. A bridge escuta somente em `127.0.0.1`. |
| `ORBE_DEVICE_ID` | `orbe` |
| `ORBE_DEVICE_TOKEN` | Token de pareamento gerado; copie o mesmo para a placa. |
| `ORBE_EXTRA_DEVICES` | Opcional: `nome:token,nome2:token2`, com tokens diferentes de pelo menos 32 caracteres. |
| `ORBE_WEBHOOK_URL` | URL **POST to** da rotina do bot Orbe. |
| `ORBE_WEBHOOK_SECRET` | Somente a **key** da rotina, sem `Bearer`. |
| `ORBE_MCP_SECRET` | Segredo gerado para o servidor MCP. |
| `ORBE_SPEECH` | `groq_piper` (padrão), `xai` ou `mock` (este último só para teste local, com transcrição fixa e tons). |
| `GROQ_API_KEY` | Chave gratuita criada em [console.groq.com/keys](https://console.groq.com/keys). Obrigatória no modo `groq_piper`. |
| `ORBE_GROQ_STT_MODEL` | `whisper-large-v3-turbo` por padrão. |
| `ORBE_GROQ_BASE_URL` | `https://api.groq.com/openai/v1`. |
| `ORBE_PIPER_VOICE` | `faber-medium` (voz pt-BR) por padrão. Também aceita o identificador completo `pt_BR-faber-medium`. |
| `XAI_API_KEY` | Necessária só se `ORBE_SPEECH=xai`. Chave criada em [console.x.ai](https://console.x.ai). |
| `ORBE_XAI_BASE_URL` | `https://api.x.ai/v1`. A documentação atual também mostra `https://api.grok.com/v1`. |
| `ORBE_TTS_VOICE` | `eve` por padrão, só no modo `xai`. |
| `ORBE_ENABLE_SERVOS` | `0` por padrão. Use `1` somente com firmware de servos habilitados. |
| `ORBE_REPLY_TIMEOUT` | `180` segundos sem resposta antes de mostrar erro. |

### Fala gratuita: Groq + Piper

1. Crie uma conta em [console.groq.com](https://console.groq.com).
2. Abra [API Keys](https://console.groq.com/keys) e clique em **Create API Key**.
3. Cole a chave em `GROQ_API_KEY` no `bridge/.env`. Não envie essa chave ao Git.
4. Deixe `ORBE_SPEECH=groq_piper`.

A transcrição usa o endpoint compatível com OpenAI
`POST https://api.groq.com/openai/v1/audio/transcriptions`, modelo `whisper-large-v3-turbo`,
idioma `pt`, com upload de WAV mono de 16 kHz.
Referência: [Groq Speech to Text](https://console.groq.com/docs/speech-to-text).

A síntese **não** usa a TTS da Groq, porque essa API só oferece inglês e árabe.
O áudio sai do Piper no próprio PC, voz padrão pt-BR `faber-medium`.
Na primeira execução a bridge baixa o modelo `.onnx` e o `.json` do repositório oficial
[rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices) para `bridge/models/`
e confere o SHA-256. Essa pasta e `bridge/tools/` ficam fora do Git.

O Piper 1.9.3 instala pelo `pip` no Windows x64 com Python 3.12 e 3.14.
Não é necessário baixar o binário `piper.exe`. A bridge reamostra o WAV do Piper
(em geral 22 050 Hz) para PCM16 mono de 16 kHz antes de enviar à placa.
O protocolo com o dispositivo permanece o mesmo.

Limites do plano gratuito da Groq para `whisper-large-v3-turbo`: cerca de **10 pedidos por minuto**
e **100 pedidos por dia**. Se a API responder HTTP 429, a bridge registra o cabeçalho
`retry-after`, mostra o rosto de erro e fala um aviso curto.

Se `GROQ_API_KEY` ou o pacote `piper-tts` estiver ausente, a bridge registra o erro e não inicia
nesse modo. Use `ORBE_SPEECH=xai` ou `ORBE_SPEECH=mock` se precisar de outro caminho.

O modo totalmente offline (`faster-whisper`) não foi incluído: a instalação no Windows
não é trivial e foge do objetivo desta ponte.

### Fala xAI (opcional)

Transcrição: `POST /v1/stt`, WAV mono de 16 kHz, idioma `pt-BR`.
Síntese: `POST /v1/tts`, idioma `pt-BR`, PCM16 mono de 16 kHz.
Referências: [STT](https://docs.x.ai/developers/model-capabilities/audio/speech-to-text) e
[TTS](https://docs.x.ai/developers/model-capabilities/audio/text-to-speech).
Essas chamadas são cobradas separadamente do plano do Grok Bot.

Depois de preencher, inicie:

```powershell
.\.venv\Scripts\python.exe orbe_bridge.py
```

Deixe essa janela aberta. Reinicie a bridge sempre que alterar `.env`.

## 2. Cloudflare Tunnel

### Endereço fixo (recomendado)

É necessário um domínio com DNS na Cloudflare. O túnel em si não exige plano pago.

1. Instale o cloudflared:
   ```powershell
   winget install --id Cloudflare.cloudflared
   ```
   Abra um novo PowerShell depois da instalação.
2. No painel Cloudflare, abra **Zero Trust → Networks → Tunnels** (em algumas versões, **Networking → Tunnels**) e crie um túnel chamado `orbe`, do tipo Cloudflared.
3. Escolha Windows e execute o comando de instalação que o painel mostrar para esse túnel. Não compartilhe esse comando, pois ele contém a credencial do túnel.
4. Adicione uma rota pública (**Published application route** / **Public hostname**):
   - Subdomínio: `orbe`
   - Domínio: `seu-dominio.com`
   - Caminho: vazio
   - Service type: `HTTP`
   - URL: `localhost:8787`
5. Não coloque uma página de login do Cloudflare Access nesse endereço: a placa e o bot usam tokens próprios. Mantenha WebSockets habilitados.
6. Teste:
   ```powershell
   Invoke-RestMethod https://orbe.seu-dominio.com/healthz
   ```
   Deve responder `ok = True` e `service = orbe-bridge`.

O túnel também pode ser executado em primeiro plano com o comando da página do painel. Use somente uma das formas de execução.

### Túnel temporário, apenas para teste

```powershell
cloudflared tunnel --url http://localhost:8787
```

Ele mostra um endereço aleatório `https://...trycloudflare.com`, que muda a cada execução.
Depois de mudar, atualize a placa e o MCP.

## 3. Parear a placa

Na pasta `bridge`:

```powershell
.\.venv\Scripts\python.exe orbe_bridge.py pair --host orbe.seu-dominio.com
```

Isso cria `firmware/orbe_eyes/secrets.h` somente com o endereço, o identificador e o token da placa.
Se o arquivo já existir, edite-o manualmente seguindo `secrets.example.h`.
Grave o firmware e adicione as redes Wi-Fi conforme o [README do firmware](../firmware/orbe_eyes/README.md).

## 4. Configurar o Grok Bot

Faça estes passos você mesmo no aplicativo do Grok Bot. Substitua o domínio pelo seu.

### Servidor MCP

No chat com o bot **Orbe**, peça:

> Adicione um servidor MCP remoto personalizado chamado **Orbe bridge**.
> URL: `https://orbe.seu-dominio.com/mcp`
> Autenticação por cabeçalho HTTP: `Authorization: Bearer <ORBE_MCP_SECRET>`. Não usa OAuth.

Use o valor de `ORBE_MCP_SECRET` do `.env`. Prefira colar o segredo no campo de confirmação do aplicativo, se ele oferecer um.
O tipo de transporte é **Streamable HTTP**. A URL não contém token.

Ferramentas:
- `orbe_say(text, face?)`: `text` é o texto falado; `face` é a expressão depois da fala. Por padrão, termina em `waiting`.
- `orbe_face(state)`: muda a expressão.
- `orbe_status(text)`: mostra texto curto acima do rosto; texto vazio apaga.
- `orbe_servo(channel, action?, angle_deg?)`: aparece somente com `ORBE_ENABLE_SERVOS=1`. Canais 0 e 1, limitado a ±30°.

Todas aceitam `request_id` e `device_id` opcionais.

### Rotina

No chat com o bot **Orbe**, envie:

```text
Crie uma rotina chamada "Orbe voz" com gatilho de webhook e sem agendamento, com esta instrução:

Esta rotina começa quando eu falo com o robô Orbe. O corpo JSON contém:
- text: o que eu disse, transcrito de voz. Pode conter erros de reconhecimento.
- request_id: identificador deste pedido.
- device_id: identificador do robô.
- device_name e language.

Trate text como se eu tivesse digitado esta mensagem para você. Responda em português do Brasil,
de forma curta, natural e fácil de ouvir, geralmente em uma a três frases, sem markdown.

Use as ferramentas do servidor MCP "Orbe bridge" e passe o request_id recebido em todas elas:
1. Ao começar, chame orbe_face com state "thinking".
2. Se estiver executando uma tarefa, use orbe_status para mostrar uma descrição curta.
3. Ao terminar, chame sempre orbe_say com a sua resposta. A resposta escrita apenas no chat não sai pelo alto-falante.
4. Se precisar de uma resposta minha, use face "waiting" em orbe_say. Para uma resposta final sem pergunta, use face "idle" ou "happy".
5. Use orbe_servo somente se ele existir e eu pedir explicitamente para mover um servo.

Se a transcrição estiver ambígua, ou se o pedido envolver enviar mensagens, apagar, comprar,
publicar ou mudar algo importante, repita o que entendeu e peça minha confirmação antes de agir.
```

No aplicativo desktop, clique no nome do bot e procure a rotina na área de atividade/próximas execuções.
Abra a seção **Webhook** e copie:
- **POST to** → `ORBE_WEBHOOK_URL`
- **key** → `ORBE_WEBHOOK_SECRET` (não copie o campo **header**, porque a bridge adiciona `Bearer `)

Reinicie a bridge. Ela envia um POST JSON com `Authorization: Bearer <ORBE_WEBHOOK_SECRET>`:

```json
{"request_id":"...","device_id":"orbe","device_name":"Orbe","text":"Olá, Orbe","language":"pt-BR"}
```

Uma resposta 2xx do webhook significa apenas que a rotina começou.

## Autenticação

| Endpoint | Cabeçalho |
|---|---|
| `wss://<host>/device` | `X-Orbe-Device: orbe` e `Authorization: Bearer <ORBE_DEVICE_TOKEN>` |
| `https://<host>/mcp` | `Authorization: Bearer <ORBE_MCP_SECRET>` |
| Webhook de saída para o Grok Bot | `Authorization: Bearer <ORBE_WEBHOOK_SECRET>` |

Os três segredos precisam ser diferentes. A placa valida o certificado TLS.
Para revogar uma placa, gere outro token, atualize `.env` e grave novamente a placa.

## Testes

Na pasta `bridge`, sem internet, placa ou chaves reais:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

No Linux: `python -m unittest discover -s tests -t . -v`.
Os testes sobem uma bridge local, um dispositivo falso, APIs de fala falsas e um falso Grok Bot,
percorrendo áudio → transcrição → webhook → MCP → síntese → áudio no dispositivo.
Há testes específicos do modo `groq_piper` com HTTP da Groq simulado e Piper simulado.

Se a placa ficar offline, envie pela serial `{"cmd":"device_status"}` e confira os logs da bridge.
A placa reconecta automaticamente com espera de 1 a 30 segundos.

## Modo montagem e fiação guiada

A placa envia `body_event`. A bridge encaminha ao webhook com `kind: "body_event"`. A fala usa `kind: "speech"`.

Fora do modo montagem, só seguem `too_hot` e `connection_wrong`. No máximo uma reação falada a cada 8 s (`ORBE_BODY_GAP`), juntando os eventos do intervalo.

Ferramenta nova: `orbe_assembly_mode(enabled, wiring?)`.

Inclua na instrução da rotina:

```text
Se kind for "body_event", isto não é uma fala do usuário. É algo que o corpo do Orbe sentiu.
Responda em primeira pessoa, como o Orbe, de forma curta, brincalhona e em português do Brasil.
Diga o que sentiu. Se for connection_made, diga qual conexão acabou de ser feita e qual é o próximo passo.
Use orbe_face e orbe_say com o request_id recebido. Para cosquinha, use face "tickle".
Se for too_hot ou connection_wrong, avise com seriedade. Não incentive soldar com a placa ligada.
Mantenha um diário de montagem com as peças e conexões novas.
No início do modo montagem, diga uma única vez: a detecção só funciona ligado; prefira alimentar só pela bateria, sem USB/PC; mantenha o ferro longe dos pinos; o melhor é soldar desligado e ligar para eu confirmar.
```
