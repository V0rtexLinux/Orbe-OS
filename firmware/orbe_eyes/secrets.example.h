#pragma once
// Copie para secrets.h (ignorado pelo Git) e preencha localmente.
// Nenhuma chave da xAI fica na placa: ela pertence somente à bridge no PC.
#define BRIDGE_HOST_S       "orbe.seu-dominio.com"  // Sem https:// e sem caminho
#define BRIDGE_PORT_S       443
#define DEVICE_ID_S         "orbe"
#define DEVICE_TOKEN_S      ""   // Mesmo valor de ORBE_DEVICE_TOKEN no PC

// Primeira rede Wi-Fi opcional. Outras podem ser salvas pela serial ou pelo portal.
#define WIFI_SSID_S         ""
#define WIFI_PASS_S         ""

// Portal de configuração: vazia = senha aleatória mostrada na tela ao abrir o portal.
#define WIFI_SETUP_PASSWORD_S ""
// Atualização OTA: desativada enquanto esta senha estiver vazia.
#define OTA_PASSWORD_S      ""
