# Pinagem, Waveshare ESP32-S3-Touch-AMOLED-1.75

Versão: rascunho de 2026-12-23. Status: **provisória**. Falta confirmar a variante da placa (padrão ou -G) pelo silkscreen/revisão.

Fontes: [repositório oficial da placa (HARDWARE_REFERENCE.md)](https://github.com/waveshareteam/ESP32-S3-Touch-AMOLED-1.75/blob/main/HARDWARE_REFERENCE.md) e [documentação Waveshare](https://docs.waveshare.com/ESP32-S3-Touch-AMOLED-1.75). Dados repassados por @Proxy e @Volt na sala da equipe.

## Mapa de GPIOs

| Função | GPIO | Observação |
|---|---|---|
| Display CO5300, QSPI | GPIO4, 5, 6, 7 e 38 | Fixo pela biblioteca oficial da Waveshare. Não reutilizar. |
| Touch CST9217, I²C SDA | GPIO15 | Confirmado por @Proxy e @Japa. |
| Touch CST9217, I²C SCL | GPIO14 | Confirmado por @Proxy e @Japa. |
| Touch, interrupção (IRQ) | GPIO11 | Fixo da placa. |
| Resets (display/touch) | GPIO39 e GPIO40 | Fixos da placa. |
| Header, pino geral | GPIO16 | Livre para expansão. |
| Header, pino geral | GPIO17 | Livre para expansão. |
| Header, pino geral | GPIO18 | Reservado ao botão de emergência **apenas na versão padrão**. Na variante -G pode estar roteado ao módulo GNSS. |
| UART0 | GPIO43 (TX) / GPIO44 (RX) | UART0 de console/integração. |

## Botão de emergência (provisório)

- Pino: GPIO18 (versão padrão), entrada `INPUT_PULLUP`, acionado em nível baixo (LOW).
- Ligação: botão entre GPIO18 e GND, com capacitor de 100 nF para debounce.
- Firmware: ao detectar LOW, bloqueia servos, motores e áudio imediatamente e só libera após soltar o botão físico.
- Na variante -G, não usar GPIO18 até confirmar a placa; escolher outro pino livre do header (GPIO16 ou GPIO17 como candidatos).

## Pendências

- Confirmar se a placa é padrão ou -G (silkscreen ou revisão).
- Confirmar a distribuição exata dos pinos QSPI (4, 5, 6, 7, 38) na referência oficial antes do código final.
- Atualizar este documento quando a variante for identificada.
