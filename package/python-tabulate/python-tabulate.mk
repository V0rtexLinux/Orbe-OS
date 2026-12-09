################################################################################
#
# python-tabulate
#
################################################################################

PYTHON_TABULATE_VERSION = 0.10.0
PYTHON_TABULATE_SOURCE = tabulate-0.10.0-py3-none-any.whl
PYTHON_TABULATE_SITE = https://files.pythonhosted.org/packages/99/55/db07de81b5c630da5cbf5c7df646580ca26dfaefa593667fc6f2fe016d2e
PYTHON_TABULATE_LICENSE = MIT
PYTHON_TABULATE_DEPENDENCIES = python3 

# a fonte e uma wheel (zip): so copiamos e extraimos no site-packages
define PYTHON_TABULATE_EXTRACT_CMDS
	mkdir -p $(@D)
	cp $(PYTHON_TABULATE_DL_DIR)/$(PYTHON_TABULATE_SOURCE) $(@D)/
endef

define PYTHON_TABULATE_INSTALL_TARGET_CMDS
	mkdir -p $(TARGET_DIR)/usr/lib/python$(PYTHON3_VERSION_MAJOR)/site-packages
	python3 -m zipfile -e $(@D)/$(PYTHON_TABULATE_SOURCE) \
		$(TARGET_DIR)/usr/lib/python$(PYTHON3_VERSION_MAJOR)/site-packages
endef

$(eval $(generic-package))
