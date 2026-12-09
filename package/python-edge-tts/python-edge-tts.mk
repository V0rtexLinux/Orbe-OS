################################################################################
#
# python-edge-tts
#
################################################################################

PYTHON_EDGE_TTS_VERSION = 7.4.2
PYTHON_EDGE_TTS_SOURCE = edge_tts-7.4.2-py3-none-any.whl
PYTHON_EDGE_TTS_SITE = https://files.pythonhosted.org/packages/99/9c/bb606289e957c132413eaa14e4b35f8a1525c57b9a690abe6c4d871c09c7
PYTHON_EDGE_TTS_LICENSE = LGPL-3.0-or-later
PYTHON_EDGE_TTS_DEPENDENCIES = python3 python-aiohttp python-certifi python-tabulate python-typing-extensions

# a fonte e uma wheel (zip): so copiamos e extraimos no site-packages
define PYTHON_EDGE_TTS_EXTRACT_CMDS
	mkdir -p $(@D)
	cp $(PYTHON_EDGE_TTS_DL_DIR)/$(PYTHON_EDGE_TTS_SOURCE) $(@D)/
endef

define PYTHON_EDGE_TTS_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/usr/lib/python$(PYTHON3_VERSION_MAJOR)/site-packages
	python3 -m zipfile -e $(@D)/$(PYTHON_EDGE_TTS_SOURCE) \
		$(TARGET_DIR)/usr/lib/python$(PYTHON3_VERSION_MAJOR)/site-packages
endef

$(eval $(generic-package))
