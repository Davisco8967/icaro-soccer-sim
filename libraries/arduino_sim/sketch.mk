# Makefile for a Webots controller that runs the Arduino sketch sketches/$(SKETCH)/.
# A controller is two files: controllers/<name>/Makefile ("SKETCH = <name>" and
# "include ../../libraries/arduino_sim/sketch.mk") and controllers/<name>/<name>.cpp,
# which includes Arduino.h and the .ino file. Other .cpp files of the sketch are
# compiled too. Includes work as in the Arduino IDE: <icaro_hal.h>, <icaro_common.h>,
# <Servo.h>, <EEPROM.h>.
null :=
space := $(null) $(null)
WEBOTS_HOME_PATH?=$(subst $(space),\ ,$(strip $(subst \,/,$(WEBOTS_HOME))))
ROOT = ../..
SKETCH_DIR = $(ROOT)/sketches/$(SKETCH)
CXX_SOURCES = $(SKETCH).cpp $(ROOT)/libraries/arduino_sim/arduino_sim.cpp $(ROOT)/libraries/arduino_sim/arduino_main.cpp \
  $(ROOT)/libraries/arduino_sim/pins.cpp $(ROOT)/libraries/arduino_sim/wired_robot.cpp \
  $(ROOT)/libraries/arduino_sim/wire_spi.cpp \
  $(ROOT)/libraries/icaro_hal/hal_webots.cpp $(ROOT)/libraries/icaro_hal/omni_camera.cpp \
  $(ROOT)/libraries/icaro_hal/child_process.cpp \
  $(wildcard $(SKETCH_DIR)/*.cpp)
CXXFLAGS = -std=c++17
# BOARD = TEENSY41 (written by scripts/sketches.py from sketches/<name>/sketch.yaml): the
# virtual board of libraries/arduino_sim/boards.h. Without it, the generic core. In CFLAGS:
# Webots builds the dependency files (.d) with CFLAGS only, and they must see the board.
ifneq ($(strip $(BOARD)),)
CFLAGS += -DARDUINO_SIM_BOARD_$(strip $(BOARD))
endif
INCLUDE = -I$(ROOT)/libraries -I$(ROOT)/libraries/arduino_sim -I$(ROOT)/libraries/icaro_hal \
  -I$(ROOT)/libraries/icaro_common -I$(SKETCH_DIR)
include $(WEBOTS_HOME_PATH)/resources/Makefile.include
