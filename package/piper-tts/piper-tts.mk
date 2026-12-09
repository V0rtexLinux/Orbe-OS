################################################################################
#
# piper-tts
#
################################################################################

PIPER_TTS_VERSION = 2023.11.14-2
PIPER_TTS_SOURCE = piper_linux_armv7l.tar.gz
PIPER_TTS_SITE = https://github.com/rhasspy/piper/releases/download/$(PIPER_TTS_VERSION)
# binário pronto: o pacote não compila nada, só instala
PIPER_TTS_LICENSE = MIT (piper), GPL-3.0+ (espeak-ng), MIT (onnxruntime)
PIPER_TTS_LICENSE_FILES =

define PIPER_TTS_EXTRACT_CMDS
	mkdir -p $(@D)/piper
	tar -xzf $(PIPER_TTS_DL_DIR)/$(PIPER_TTS_SOURCE) -C $(@D)/piper --strip-components=1
endef

define PIPER_TTS_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/opt/piper
	cp -a $(@D)/piper/. $(TARGET_DIR)/opt/piper/
	chmod 0755 $(TARGET_DIR)/opt/piper/piper \
		$(TARGET_DIR)/opt/piper/piper_phonemize \
		$(TARGET_DIR)/opt/piper/espeak-ng 2>/dev/null || true
	ln -sf /opt/piper/piper $(TARGET_DIR)/usr/bin/piper
endef

$(eval $(generic-package))
