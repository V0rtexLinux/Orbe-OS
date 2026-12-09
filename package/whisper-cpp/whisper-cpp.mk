################################################################################
#
# whisper-cpp
#
################################################################################

WHISPER_CPP_VERSION = v1.9.6
WHISPER_CPP_SOURCE = $(WHISPER_CPP_VERSION).tar.gz
WHISPER_CPP_SITE = https://github.com/ggml-org/whisper.cpp/archive/refs/tags
WHISPER_CPP_LICENSE = MIT
WHISPER_CPP_LICENSE_FILES = LICENSE
# estatico: evita conflito de libggml com o llama.cpp (que e compartilhado)
WHISPER_CPP_CONF_OPTS = \
	-DBUILD_SHARED_LIBS=OFF \
	-DCMAKE_POSITION_INDEPENDENT_CODE=ON \
	-DWHISPER_BUILD_TESTS=OFF \
	-DWHISPER_BUILD_EXAMPLES=ON \
	-DWHISPER_SDL2=OFF \
	-DWHISPER_FFMPEG=OFF \
	-DGGML_NATIVE=OFF \
	-DGGML_OPENMP=OFF

ifeq ($(BR2_TOOLCHAIN_HAS_LIBATOMIC),y)
WHISPER_CPP_CONF_OPTS += -DCMAKE_EXE_LINKER_FLAGS="-latomic"
endif

$(eval $(cmake-package))
