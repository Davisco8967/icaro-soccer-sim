null :=
space := $(null) $(null)
WEBOTS_HOME_PATH?=$(subst $(space),\ ,$(strip $(subst \,/,$(WEBOTS_HOME))))
CXX_SOURCES = test_omni_openmv.cpp ../../libraries/icaro_hal/hal_webots.cpp ../../libraries/icaro_hal/omni_camera.cpp \
  ../../libraries/icaro_hal/child_process.cpp
CXXFLAGS = -std=c++17
INCLUDE = -I../../libraries
include $(WEBOTS_HOME_PATH)/resources/Makefile.include
