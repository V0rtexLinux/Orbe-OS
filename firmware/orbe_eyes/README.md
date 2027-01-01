# Orbe Eyes — rosto, sensores e voz

Firmware Arduino/C++ para **Waveshare ESP32-S3-Touch-AMOLED-1.75 (SKU 31261)**: ESP32-S3R8, 16 MB Flash, 8 MB PSRAM e AMOLED circular CO5300 de 466×466.

O rosto usa as poses e a projeção de [summer-exe/deskbot](https://github.com/summer-exe/deskbot), licença **Apache-2.0**. `LICENSE` e `NOTICE` contêm a licença, a atribuição e a lista de alterações. Este único firmware reúne:

- `face_loop`: poses, transições de 260 ms, piscadas e inclinação. A variante de demonstração percorre as 12 poses originais.
- `voice_buddy`: microfones ES7210 com cancelamento de eco esp-sr, alto-falante ES8311, IMU QMI8658, expressões de conversa, indicador de microfone e OTA/mDNS.
- `servo_snippet`: PCA9685 no barramento compartilhado, com limite de ±30°.

A conversa passa pela [orbe-bridge](../../bridge/README.md) para o bot **Orbe**, em português do Brasil. A placa não guarda chave da xAI. O desenho é feito pelo renderizador do deskbot e enviado por LovyanGFX, com dois buffers em PSRAM e DMA assíncrono. O firmware anterior `firmware/orbe_screen_bridge/` continua intacto.

Prévias: `preview/todos.png` e `preview/morph.gif`.

## Bibliotecas

- esp32:esp32 **3.3.10**
- SensorLib **0.3.1**, de `examples/arduino/libraries` do [repositório Waveshare](https://github.com/waveshareteam/ESP32-S3-Touch-AMOLED-1.75)
- LovyanGFX **1.3.3**
- ArduinoJson **7.4.3**

```bash
arduino-cli core update-index --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core install esp32:esp32@3.3.10 --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli lib install LovyanGFX@1.3.3 ArduinoJson@7.4.3
```

## Pinagem

Fonte: [Waveshare — referência de hardware](https://github.com/waveshareteam/ESP32-S3-Touch-AMOLED-1.75/blob/main/docs/HARDWARE_REFERENCE.md). Os pinos do Orbe estão em `config.h`.

| Função | Ligação |
|---|---|
| CO5300 D0, D1, D2, D3 | GPIO 4, 5, 6, 7 |
| CO5300 CS / SCLK / RST | GPIO 12 / 38 / 39; offset X=6, Y=0 |
| I²C compartilhado: toque, IMU, codecs e servo opcional | GPIO 15 SDA, GPIO 14 SCL |
| Toque CST9217 INT / RST | GPIO 11 / 40 |
| Áudio MCLK / BCLK / WS | GPIO 42 / 9 / 45 |
| Áudio para ES8311 / vindo do ES7210 | GPIO 8 / GPIO 10 |
| Amplificador | GPIO 46 |
| Botão de emergência opcional | GPIO 18, pino 7 do header; botão entre o pino e GND, com 100 nF em paralelo |
| NTC da LiPo 602535 | GPIO 16, pino 8 do header, ADC2_CH5; divisor 3,3 V → 10 kΩ 1% → GPIO16 → NTC → GND, com 100 nF no nó |
| Pi Zero 2 W / gravação | USB-C, 115200 baud |

Alimentação pelo USB-C de 5 V; GPIOs em 3,3 V. Não aplicar 5 V nos GPIOs. Na variante -G (SKU 31264), o GPIO 18 pode ser usado pelo GNSS; confira antes de ligar o botão.

## Configurar a conexão

Para usar **somente offline**, não crie `secrets.h`. A placa mostra o rosto, responde ao IMU e aceita os comandos seriais, sem ligar o Wi-Fi.

Para conversar:

1. Configure a [bridge](../../bridge/README.md).
2. Copie `secrets.example.h` para `secrets.h` nesta pasta, ou use `orbe_bridge.py pair --host ...`.
3. Preencha:
   - `BRIDGE_HOST_S`: somente o nome público, por exemplo `orbe.seu-dominio.com`.
   - `DEVICE_ID_S`: `orbe`.
   - `DEVICE_TOKEN_S`: o mesmo `ORBE_DEVICE_TOKEN` da bridge.
   - `WIFI_SSID_S` e `WIFI_PASS_S`: primeira rede 2,4 GHz, opcional.
   - `WIFI_SETUP_PASSWORD_S`: opcional, 8 a 63 caracteres. Vazio gera uma senha aleatória.
   - `OTA_PASSWORD_S`: opcional, pelo menos 12 caracteres. Vazio desativa OTA.

`secrets.h` é ignorado pelo Git; somente `secrets.example.h` deve ser versionado. Não coloque a chave da xAI na placa. Se faltar a configuração, o Wi-Fi ou a bridge, o rosto continua funcionando offline e mostra o anel âmbar. A placa tenta reconectar sozinha.

## Compilar e gravar

Defina `WAVESHARE` como a pasta `examples/arduino/libraries` do repositório Waveshare.

Linux:

```bash
cd firmware/orbe_eyes
WAVESHARE=/caminho/ESP32-S3-Touch-AMOLED-1.75/examples/arduino/libraries
FQBN='esp32:esp32:esp32s3:USBMode=hwcdc,CDCOnBoot=cdc,FlashSize=16M,PartitionScheme=app3M_fat9M_16MB,PSRAM=opi'
arduino-cli compile --fqbn "$FQBN" --libraries "$WAVESHARE" .
arduino-cli board list
arduino-cli upload -p /dev/ttyACM0 --fqbn "$FQBN" .
arduino-cli monitor -p /dev/ttyACM0 -c baudrate=115200
```

Windows PowerShell:

```powershell
cd firmware\orbe_eyes
$WAVESHARE = "C:\caminho\ESP32-S3-Touch-AMOLED-1.75\examples\arduino\libraries"
$FQBN = "esp32:esp32:esp32s3:USBMode=hwcdc,CDCOnBoot=cdc,FlashSize=16M,PartitionScheme=app3M_fat9M_16MB,PSRAM=opi"
arduino-cli compile --fqbn $FQBN --libraries $WAVESHARE .
arduino-cli board list
arduino-cli upload -p COM3 --fqbn $FQBN .
arduino-cli monitor -p COM3 -c baudrate=115200
```

Na IDE Arduino: ESP32S3 Dev Module, USB CDC On Boot habilitado, Flash 16 MB, partição **3MB APP / 9MB FATFS (16MB)** e PSRAM OPI. Para mudar opções de compilação na IDE, altere o valor em `config.h`. Se a placa não aparecer, segure BOOT, pressione e solte RESET e tente novamente.

Variantes (Linux; use uma compilação sem essa opção para voltar ao padrão):

```bash
# Demonstração das poses, sem precisar de Wi-Fi
arduino-cli compile --fqbn "$FQBN" --libraries "$WAVESHARE" --build-property "compiler.cpp.extra_flags=-DORBE_DEMO=1" .

# Servos habilitados
arduino-cli compile --fqbn "$FQBN" --libraries "$WAVESHARE" --build-property "compiler.cpp.extra_flags=-DORBE_ENABLE_SERVOS=1" .

# Tela girada 90° no sentido horário, USB-C embaixo
arduino-cli compile --fqbn "$FQBN" --libraries "$WAVESHARE" --build-property "compiler.cpp.extra_flags=-DORBE_DISPLAY_ROT_CW90=1" .
```

A orientação padrão é a mesma do firmware anterior do Orbe. A IMU acompanha a opção de rotação.

## Wi-Fi em viagens

A placa salva até cinco redes 2,4 GHz na memória NVS e escolhe a mais forte disponível. Se adicionar uma sexta, a mais antiga é removida.

Pela serial, uma linha JSON por vez:

```json
{"cmd":"wifi_add","ssid":"Minha rede","password":"minha senha"}
{"cmd":"wifi_list"}
{"cmd":"wifi_forget","ssid":"Minha rede"}
{"cmd":"wifi_setup"}
{"cmd":"bridge_set","host":"orbe.seu-dominio.com"}
```

Use `"password":""` para rede aberta. A lista nunca devolve senhas.

O portal abre automaticamente se não houver rede salva ou após 60 segundos sem Wi-Fi, e também por `wifi_setup`. Conecte o celular à rede **Orbe-Setup** usando a senha mostrada na tela e abra **http://192.168.4.1**. O portal fecha após cinco minutos. Essas funções de rede exigem a bridge configurada em `secrets.h`. Redes de hotel que exigem login pelo navegador ou eduroam podem não funcionar; nesse caso, use o roteador do celular.

## Conversar

- **Segurar a tela:** comece a falar ao tocar; solte para enviar.
- **Toque curto:** começa a ouvir e envia após 1,4 s de silêncio. Outro toque encerra.
- Um toque durante a resposta interrompe a fala.
- Um ponto verde no topo indica que o microfone está gravando.
- O áudio enviado é PCM16 mono de 16 kHz, com limite de 15 segundos. Gravações abaixo do limiar de energia são descartadas.
- O limiar inicial fica em `ORBE_TALK_MIN_RMS`, em `bridge_link.h`. Ajuste se a placa descartar falas baixas ou enviar ruído.

Pela serial:

```json
{"cmd":"device_status"}
{"cmd":"talk","action":"start"}
{"cmd":"talk","action":"stop"}
{"cmd":"stop"}
```

## Servos opcionais

`ORBE_ENABLE_SERVOS` é **0** por padrão. Nesse caso, nenhum movimento é feito e o comando serial retorna `servos_disabled`.

Para habilitar, compile com `-DORBE_ENABLE_SERVOS=1` e defina `ORBE_ENABLE_SERVOS=1` também em `bridge/.env`. Ligue o PCA9685 em SDA GPIO15 e SCL GPIO14, com GND comum. Configure o endereço **0x41** soldando A0, porque 0x40 é o ES7210. Alimente os servos com fonte externa adequada de 5 V; não os alimente pelo pino 3,3 V.

O `voice_buddy` original usava GPIO18/GPIO16. Essa ligação não foi usada porque conflita com a emergência e o NTC do Orbe.

```json
{"cmd":"servo","channel":0,"action":"center"}
{"cmd":"servo","channel":0,"action":"angle","angle_deg":15}
{"cmd":"servo","channel":1,"action":"wiggle"}
```

Canais 0 e 1, centro 1500 µs, limite de ±30° (1200–1800 µs). Nada se move ao ligar. O sinal é liberado após cada movimento. A emergência interrompe o movimento.

## OTA e mDNS

Com a bridge configurada e o Wi-Fi conectado, `http://orbe.local:8080/info` informa o estado. A atualização exige `OTA_PASSWORD_S`:

```bash
arduino-cli compile --fqbn "$FQBN" --libraries "$WAVESHARE" --output-dir /tmp/orbe-bin .
curl -u orbe:<senha-ota> -F "file=@/tmp/orbe-bin/orbe_eyes.ino.bin" http://orbe.local:8080/update
```

OTA funciona somente na rede local; não exponha essa porta pela bridge.

## Comandos seriais do Pi

Um objeto JSON por linha, terminado em `\n`. Mesmo formato de `app/screen_serial.py`:

| Comando | Efeito |
|---|---|
| `{"screen":"eyes","data":{"state":"happy"}}` | Muda a expressão |
| `{"screen":"eyes","data":{"state":"looking","x":-0.7,"y":0.2}}` | Olha na direção indicada; x e y de -1 a 1 |
| `{"screen":"eyes","data":{"online":false}}` | Indicador offline: anel âmbar; `true` mostra o ponto verde |
| `{"screen":"eyes","data":{"anim":"blink"}}` | Piscar uma vez |
| `{"screen":"ping"}` | Mantém a conexão e informa `fps`, `render_us` e `transfer_us` |
| `{"cmd":"selftest","part":"screen"}` | Desenha barras de cores por 3 s |

| Estado do Orbe | Pose do deskbot |
|---|---|
| idle, neutral, looking | idle |
| listening, waiting | idle ampliado |
| thinking | shifty |
| speaking | idle com boca |
| happy | joy |
| curious | skeptical |
| yawn | squeeze com boca |
| sleep | sleepy, olhos fechados |
| sleepy | sleepy |
| error | unimpressed |
| surprised | startled |
| emergency | surprised vermelho |
| dizzy | dizzy, espirais girando |
| sad, angry | derivadas da pose idle |

Também estão disponíveis `squeeze`, `skeptical`, `unimpressed`, `shifty`, `judgy`, `confused`, `startled`, `joy` e `love`.

Os campos antigos `mood`, `anim`, `pos`, `blink` e `idle` continuam válidos, assim como as telas `home`, `status`, `text` e `clear`. Resposta normal: `{"ok":true,"screen":"eyes"}`. Erro: `{"error":"..."}`. Toque e emergência emitem eventos `touch` e `emergency`. Logs de depuração do deskbot não são enviados pela serial.

## Segurança e tempos

- Linhas acima de 4096 bytes são descartadas até o próximo `\n`, com `line_too_long`.
- Comando inválido retorna erro sem alterar o estado.
- Após **30 s** sem comando válido do host, volta a `idle`. Envie `{"screen":"ping"}` a cada 10–20 s para manter uma expressão enviada pelo Pi.
- Após **60 s** sem atividade, entra em sono e reduz o brilho. Após mais 5 min, apaga a tela.
- Emergência silencia microfone e alto-falante e bloqueia servos. Enquanto o botão estiver pressionado, comandos que sairiam da emergência são recusados. Depois de soltá-lo, envie um estado normal.
- Se a IMU não responder, o rosto continua sem inclinação.

## Testar cada parte

1. **Rosto serial:** envie os estados da tabela e `selftest`; confira cores, piscadas e transições.
2. **IMU:** deixe a placa parada por um segundo ao ligar. Incline-a: os olhos devem acompanhar. Balance-a com cuidado: deve mostrar `dizzy` por cerca de 2 s.
3. **Offline:** grave sem `secrets.h` ou desligue o Wi-Fi. O rosto e a serial devem continuar funcionando.
4. **Wi-Fi e bridge:** envie `{"cmd":"device_status"}`. Confira `wifi`, `bridge`, `audio` e `imu` verdadeiros, além de `battery_temp_c`, `battery_ntc_mv`, `battery_thermal`, `charge_enabled` e `charge_current_ma`.
5. **Voz:** segure a tela, pergunte algo e solte. O rosto deve mostrar ouvindo, pensando e falando, e terminar aguardando.
6. **Emergência:** pressione o botão durante a fala; o som deve parar.
7. **Servos:** somente com a variante habilitada, comece com ângulos pequenos e deixe espaço livre.
8. **Térmica da bateria:** veja a seção abaixo. Não aqueça a LiPo de forma brusca.

Testes automáticos, a partir desta pasta:

```bash
bash tests/run.sh
cd ../..
python3 -W error::ResourceWarning -m unittest discover -s tests
cd bridge
python -m unittest discover -s tests -t . -v
```

`bash tests/run.sh` também regenera `preview/todos.png` e `preview/morph.gif`.

Para testar a serial com Python e pyserial, feche antes o monitor serial:

```bash
python3 - <<'PY'
import json, time, serial
s = serial.Serial("/dev/ttyACM0", 115200, timeout=1)
time.sleep(2)
for e in ["neutral", "happy", "sad", "angry", "surprised", "dizzy", "sleepy", "sleep", "thinking", "idle"]:
    s.write((json.dumps({"screen": "eyes", "data": {"state": e}}) + "\n").encode())
    print(s.readline().decode(errors="replace").strip())
    time.sleep(1.5)
s.close()
PY
```

## Modo montagem

O Orbe sente calor, peças no I2C, energia, movimento e toque o tempo todo. O rosto reage na hora, mesmo sem bridge. A fala pelo bot só acontece com o modo montagem ligado, exceto alertas críticos (`too_hot` e conexão errada), que sempre seguem.

Segurança, dita uma vez ao ligar o modo: a detecção só funciona com a placa ligada. Prefira alimentar somente pela bateria, sem USB nem PC, para a ponta aterrada do ferro não criar laço de terra, e mantenha o ferro longe dos pinos da placa. O melhor continua sendo soldar com a placa desligada, ligar depois e deixar o Orbe confirmar a conexão. Não solde com a placa energizada.

### Eventos

| Evento | Quando | Rosto local |
|---|---|---|
| `heat_near` | subida rápida de temperatura | `tickle` (cosquinha) |
| `too_hot` | subida muito forte, temperatura alta ou calor perto por muito tempo | emergência |
| `part_added` / `part_removed` | endereço I2C novo ou sumido | happy / confused |
| `boot_diff` | inventário diferente do último boot | happy |
| `power_*` | VBUS, bateria, carga e bateria baixa | curious, idle ou sleepy |
| `imu_shake`, `imu_tap`, `imu_vibration`, `imu_flip`, `imu_pickup` | movimento | dizzy, surprised, shifty, surprised, curious |
| `touch_poke` / `touch_hold` | toque curto / segurar 1,5 s | happy / love |
| `connection_made` / `connection_lost` / `connection_wrong` | fiação guiada | happy / confused / emergência |

### Limiares

No topo de `assembly_sense.h` e `wiring.h`. Para calibrar, use `{"cmd":"device_status"}` e observe `temp_c`, `heat_rise_c`, `battery_mv` e `i2c`.

| Constante | Padrão |
|---|---:|
| HEAT_NEAR_RISE_C | 1,2 °C em 4 s |
| HEAT_TOO_HOT_RISE_C | 6 °C em 4 s |
| HEAT_TOO_HOT_ABS_C | 60 °C |
| HEAT_SUSTAINED_MS | 20000 |
| BATT_LOW_MV | 3450 |
| IMU_TAP_G | 0,35 g |
| IMU_SHAKE_G | 0,45 g |
| VIB_MIN_G / VIB_MAX_G | 0,025 / 0,30 g |
| EVENT_SAME_GAP_MS | 4000 |
| POLL_MS | 25 (40 Hz) |

### Fiação guiada

Plano em `assembly_plan.json`. Os passos do PCA9685 estão marcados (PROVISÓRIO), porque SDA, SCL e GND separados são inferidos pelo ACK em 0x41.

1. LiPo 602535 no conector de bateria do AXP2101.
2. Fio amarelo do NTC no GPIO16.
3. Botão de emergência entre GPIO18 e GND, detectado ao apertar.
4. SDA do PCA9685 no GPIO15, opcional.
5. SCL do PCA9685 no GPIO14, opcional.
6. GND do PCA9685, opcional e provisório.
7. Dock pogo, visto como VBUS no AXP2101.

A sondagem usa pull fraco e pulsos de 60 µs só em pinos seguros. GPIO18 nunca é dirigido. Em falha, a sondagem para.

```json
{"cmd":"assembly_mode","enabled":true}
{"cmd":"wiring_mode","enabled":true}
{"cmd":"wiring_reset"}
{"cmd":"wiring_clear_fault"}
```

## Proteção térmica da bateria

A LiPo 602535 (600 mAh) tem NTC 10 kΩ no fio amarelo. O pino TS do AXP2101 vai ao NTC de 10 kΩ da própria placa, não à bateria; por isso o NTC da célula entra no ESP32 pelo GPIO16.

Circuito: 3,3 V → 10 kΩ 1% → GPIO16 → NTC → GND, com 100 nF entre GPIO16 e GND. A leitura usa mediana de 3 amostras a cada 5 s, em mV calibrados (`adc_oneshot_get_calibrated_result`, o mesmo caminho de `analogReadMilliVolts`). A temperatura sai da equação Beta. `NTC_BETA` vale 3950 e está marcado **PROVISÓRIO** no topo de `termico_ntc.h`.

Limiares, iguais a `app/modules/termico_ntc.py` (histerese exclusiva: religa só com 5 °C < T < 36 °C):

| Estado | Condição | Carga | Rosto |
|---|---|---|---|
| `ok` | leitura válida, fora dos casos abaixo | ligada, 300 mA | — |
| `alert` | ≥ 38 °C | ligada | `unimpressed` |
| `cut_hot` | ≥ 42 °C, ou ainda ≥ 36 °C depois de um corte | cortada no AXP2101 | emergência |
| `cut_cold` | ≤ 0 °C, ou ainda ≤ 5 °C depois de um corte | cortada | emergência |
| `fault_open` | > 3,15 V | cortada na hora | emergência |
| `fault_short` | < 0,15 V | cortada na hora | emergência |
| `adc_unavailable` | 3 amostras seguidas sem ADC válido | cortada | emergência |

No boot a corrente fica em 300 mA (`ICC` 0x62 = 9, o mesmo valor de `setChargerConstantCurr` da XPowersLib) e a carga só liga depois da primeira temperatura segura. O firmware já falava com o AXP2101 por I²C em 0x34; o corte usa o bit 1 do registrador 0x18, como `enableCellbatteryCharge` / `disableCellbatteryCharge`. A corrente de 300 mA é reafirmada sempre que a carga volta. O exemplo da Waveshare usa 400 mA; este firmware não copia esse valor.

ADC2 e Wi-Fi no ESP32-S3: o Arduino-ESP32 3.3.10 usa ESP-IDF 5.5.4. A documentação do oneshot diz que o ADC2 também é usado pelo Wi-Fi e que `adc_oneshot_read()` pode devolver `ESP_ERR_TIMEOUT` com resultado inválido ([ESP-IDF 5.5.1, ESP32-S3 ADC Oneshot](https://docs.espressif.com/projects/esp-idf/en/v5.5.1/esp32s3/api-reference/peripherals/adc_oneshot.html)). No ESP32 clássico o ADC2 falha sempre com Wi-Fi ligado; no S3 a leitura oneshot pode funcionar, mas não é garantida. `analogReadMilliVolts()` esconde o erro e devolve 0. Qualquer falha, timeout ou valor inválido conta como amostra ruim: a carga cai na hora e, após 3 amostras seguidas, o estado vira `adc_unavailable`. Sem temperatura conhecida a carga não fica ligada.

`{"cmd":"device_status"}` publica `battery_temp_c`, `battery_ntc_mv`, `battery_thermal`, `charge_enabled` e `charge_current_ma`. Mudança de estado gera `body_event` na serial e na bridge. Os eventos de corte, falha e alerta são críticos, então seguem mesmo fora do modo montagem. O passo do NTC em `assembly_plan.json` continua lendo o GPIO16.

### Calibrar e testar na bancada

**Aviso:** bateria de lítio. Trabalhe em superfície não inflamável, com a célula à vista, sem curto, sem perfuração e sem carga acima de 300 mA. Pare se a célula inchar, esquentar demais, cheirar ou vazar. Não use soprador térmico nem chama. Não deixe a LiPo carregando sem supervisão.

1. Confira o divisor desligado: 10 kΩ 1% entre 3,3 V e GPIO16, NTC entre GPIO16 e GND, 100 nF no nó. Meça o NTC a ~25 °C: cerca de 10 kΩ entre o fio amarelo e o GND.
2. Ligue a placa e envie `{"cmd":"device_status"}`. Com a célula perto de 25 °C, `battery_ntc_mv` deve ficar perto de 1650 e `battery_temp_c` perto de 25. `charge_current_ma` deve ser 300.
3. Compare com um termômetro encostado na célula, sem forçar o invólucro. Se o erro passar de ~2 °C, ajuste só `NTC_BETA` em `termico_ntc.h` (ainda PROVISÓRIO) e grave de novo.
4. Suba a temperatura **devagar**, por exemplo com a mão ou um pano morno, alguns graus por vez. Em ≥ 38 °C deve aparecer `alert` e o rosto `unimpressed`, com a carga ainda ligada. Não passe de 42 °C no primeiro ensaio; se chegar lá, `cut_hot` deve cortar a carga e mostrar emergência.
5. Deixe esfriar. A carga só volta abaixo de 36 °C. Não religue na faixa 36–42 °C.
6. Frio: só com a célula em ambiente controlado, sem condensar água na placa. A ≤ 0 °C deve cortar; a volta exige mais de 5 °C.
7. Falha: desconecte o fio amarelo (`fault_open`) e, em seguida, com a placa desligada, confira o curto do nó ao GND (`fault_short`). Nos dois casos a carga fica cortada.
8. Com Wi-Fi ligado, repita o `device_status`. Se o ADC2 falhar, o estado deve ir a `adc_unavailable` e a carga deve permanecer cortada.

O passo a passo do NTC na montagem guiada continua igual: GPIO16 entre 0,7 V e 2,7 V.

## Resultado da verificação

Compilado com arduino-cli e esp32 3.3.10, sem erros nem avisos no nível padrão (`--warnings default`).

| Variante | Flash | RAM estática |
|---|---:|---:|
| Sem `secrets.h`, padrão | 891.847 bytes (28%) | 48.988 bytes (14%) |
| Sem `secrets.h`, servos | 893.483 bytes (28%) | 48.996 bytes (14%) |
| Sem `secrets.h`, demonstração com rotação | 891.979 bytes (28%) | 48.996 bytes (14%) |
| Com conexão configurada, padrão | 1.416.287 bytes (45%) | 72.780 bytes (22%) |
| Com conexão, OTA, portal com senha e servos | 1.417.867 bytes (45%) | 72.796 bytes (22%) |
| Com conexão, OTA, portal com senha, demonstração e rotação | 1.416.447 bytes (45%) | 72.788 bytes (22%) |

- Testes host: 30.768 verificações, 0 falhas, nas versões com sanitizadores e otimizada.
- Testes do Orbe-OS: 230 passaram.
- Testes da bridge, incluindo o ciclo completo com dispositivo e bot simulados: 16 passaram, incluindo eventos do corpo.
- Testes dos detectores de montagem e fiação: 63 verificações, 0 falhas.
- Testes da proteção térmica: 46 verificações, 0 falhas.

A compilação host com sanitizadores mostra avisos internos da biblioteca ArduinoJson.
Não foi testado na placa física, em Wi-Fi real, nem com Cloudflare, xAI ou Grok Bot reais. A leitura do GPIO16, o corte no AXP2101 e o comportamento do ADC2 com Wi-Fi ligado ainda dependem de ensaio na bancada.
