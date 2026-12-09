include $(sort $(wildcard $(BR2_EXTERNAL_PINGENTE_PATH)/package/*/*.mk))

# aiohttp 3.13 (llhttp com NEON) nao compila em ARMv7 32-bit: usar so a versao Python pura
PYTHON_AIOHTTP_ENV += AIOHTTP_NO_EXTENSIONS=1
