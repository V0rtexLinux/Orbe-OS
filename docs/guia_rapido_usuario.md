# Guia Rápido do Usuário — Orbe-OS v2 (Pingente IA)

Bem-vindo ao **Orbe-OS v2**. Este guia cobre o primeiro boot, configuração pelo navegador, controles do dia a dia e regras essenciais de segurança.

---

## 1. Avisos de Segurança (Leia Antes de Usar)

- **Bateria LiPo junto ao corpo:** use **apenas** a célula 1S 2500 mAh 2C com circuito de proteção (PCM) e fusível **PTC 3,0 A** instalados, separada fisicamente do Raspberry Pi Zero 2 W por uma barreira térmica rígida dentro da carcaça.
- **Temperatura:** se a carcaça ficar desconfortavelmente quente (> 42 °C) ou o pingente emitir alerta térmico por voz, **desligue a chave geral imediatamente** e deixe esfriar em superfície não inflamável.
- **Recarga e USB:** recarregue pela porta **USB-C do módulo IP5306** (5 V / 2 A). Nunca conecte o Pi ou a tela ao computador com a chave geral da bateria ligada (a menos que use cabo sem fio +5 V).
- **Sinais de perigo:** se notar cheiro químico, estufamento da bateria ou aquecimento anormal, desligue a chave geral e não utilize a célula.

---

## 2. Primeiro Boot e Configuração pelo Painel Web (Porta 8081)

1. Ligue a **chave geral** do pingente. A tela circular AMOLED acende com os olhos **SmoothEyes v2** em repouso (branco-lavanda) e o LED de status pisca durante o boot.
2. Conecte seu celular ou computador na mesma rede Wi-Fi do pingente e abra no navegador:
   ```
   http://<ip-do-pingente>:8081
   ```
3. No **Painel Web Local**, preencha e salve:
   - **API xAI (`XAI_API_KEY`)**: habilita o cérebro online (Grok LLM + Visão).
   - **API Groq (`GROQ_API_KEY`)**: habilita transcrição de voz online ultrarrápida.
   - **Webhook do Grok Bot (`webhook_url` e `webhook_secret`)**: permite que o pingente dispare tarefas em segundo plano no seu Grok Bot.
   - **Modo de operação**: deixe em `auto` (usa online quando há Wi-Fi e alterna automaticamente para offline sem internet).
   - **Fone Bluetooth (`bt_mac`)**: informe o endereço MAC do fone (`AA:BB:CC:DD:EE:FF`) para configurar ou trocar o fone em campo sem SSH nem reflash (o daemon `bt.sh --watch` reconecta automaticamente; deixe vazio para limpar).
4. Na mesma tela, você pode acompanhar **temperatura da CPU**, **RAM livre**, **alertas de tensão (undervoltage)**, **status da tela (`screen_connected`)**, **memória salva** (gerenciável via `POST /api/prefs`) e **testar as expressões dos olhos (incluindo emergência e indicador online/offline) ao vivo**.

---

## 3. Controles no Dia a Dia

| Controle | Como usar | O que faz |
|---|---|---|
| **Botão PTT (Push-to-Talk)** | Segure para falar e solte | Acorda o pingente, grava sua voz e responde pelo fone Bluetooth. |
| **Toque curto na tela (Touch)** | Toque rápido (`< 0,7 s`) | Acorda a tela do Modo Sono e faz os olhos reagirem felizes. |
| **Toque longo na tela (Touch)** | Segure (`≥ 0,7 s`) | Repete a última resposta falada (ou informa a hora atual). |
| **Botão de Emergência** | Clique rápido | Interrompe imediatamente áudio, gravação PTT e navegação GPS em andamento. |

---

## 4. Entendendo os Olhos (SmoothEyes v2)

- **Branco-lavanda (piscando suave):** em repouso (`idle`), pronto para ouvir.
- **Verde:** ouvindo sua voz (`listening`) ou reagindo feliz (`happy`).
- **Amarelo:** processando sua pergunta (`thinking`) ou olhar curioso (`curious`).
- **Ciano:** falando a resposta (`speaking`).
- **Bocejo → olhos fechados (brilho baixo):** Modo Sono automático após 60 s sem uso (economiza bateria para **5–6 h** de uso intermitente e protege a tela AMOLED contra *burn-in*).
- **Vermelho:** erro de conexão/sistema (`error`), alerta térmico (> 70 °C) ou parada de emergência (`emergency`).
- **Ponto discreto na base da tela:** **verde-água** = modo online ativo; **âmbar** = modo offline ativo.

---

## 5. Dicas Rápidas

- **Memória:** diga *"lembre que eu prefiro respostas curtas"* (ou qualquer preferência) — o Orbe-OS salva em memória persistente e lembra mesmo após reiniciar, online ou offline.
- **Sem internet:** o pingente continua funcionando com `whisper.cpp`, `llama.cpp`, Piper TTS (pt-BR) e Tesseract OCR.
- **Problemas?** Verifique a temperatura e os logs direto em `http://<ip-do-pingente>:8081` ou consulte `docs/plano_testes_seguranca.md`.

## Segurança do Painel Web (`8081`) e Sono da Tela AMOLED
- **Chaves mascaradas (`***`):** após salvar `xai_api_key`, `groq_api_key` ou `webhook_secret` no Painel Web (`http://<ip-do-orbe>:8081`), elas aparecem mascaradas como `***` por segurança. Ao alterar outros campos (como `modo` ou locais), **não precisa redigitá-las**: deixe vazio ou `***` para manter os valores já salvos.
- **Sono em dois estágios da tela AMOLED:** após **60 s** sem uso, a tela reduz o brilho (estágio 1, economia a `80 MHz`); após **+5 min** contínuos em sono, o painel apaga totalmente (brilho `0`, estágio 2). Qualquer toque na tela, acionamento do botão de emergência (`GPIO18`) ou resposta do Orbe acorda a tela instantaneamente.
- **Botão de Emergência (`GPIO18`):** interrompe imediatamente a fala, descarta a gravação PTT em andamento, para a navegação GPS e **cancela lembretes ativos**, colocando os olhos em modo de alerta.
- **Gerenciar memória por voz (`esquecer_preferencia`) ou pelo Painel Web (`POST /api/prefs`):** além de salvar e consultar preferências, você pode apagar uma informação antiga dizendo, por exemplo, *"Orbe, esqueça minha preferência de café"*, ou salvar/remover preferências direto pelo Painel Web `8081` (`POST /api/prefs`).
