null :=
space := $(null) $(null)
WEBOTS_HOME_PATH?=$(subst $(space),\ ,$(strip $(subst \,/,$(WEBOTS_HOME))))
CXX_SOURCES = drive_probe.cpp ../../libraries/icaro_hal/hal_webots.cpp
CXXFLAGS = -std=c++17
INCLUDE = -I../../libraries
include $(WEBOTS_HOME_PATH)/resources/Makefile.include
