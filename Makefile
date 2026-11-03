# make build  - compile every Webots controller
# make test   - build, then open every world headless (scripts/run_worlds.py):
#               worlds/test_*.wbt pass only if Webots exits 0 AND prints "PASS <test name>";
#               the other worlds must open and run a few steps. Any Webots warning fails.
# make unit   - tests without Webots: tests/unit/*.cpp (assert) and tests/unit/test_*.py
ifeq ($(shell uname),Darwin)
  # On macOS headers live in Webots.app/Contents, so the two variables differ.
  WEBOTS_HOME ?= /Applications/Webots.app
  WEBOTS_HOME_PATH ?= $(WEBOTS_HOME)/Contents
  WEBOTS ?= "$(WEBOTS_HOME)/Contents/MacOS/webots"
  # Command Line Tools ship a linker that always matches their SDK; an older
  # Xcode next to newer CLT fails with "tapi error: unknown architecture".
  ifneq ($(wildcard /Library/Developer/CommandLineTools/usr/bin/ld),)
    export DEVELOPER_DIR ?= /Library/Developer/CommandLineTools
  endif
else
  WEBOTS_HOME ?= /usr/local/webots
  WEBOTS_HOME_PATH ?= $(WEBOTS_HOME)
  WEBOTS ?= xvfb-run -a $(WEBOTS_HOME)/webots
endif
export WEBOTS_HOME WEBOTS_HOME_PATH

CONTROLLERS := $(dir $(wildcard controllers/*/Makefile))
WORLDS := $(wildcard worlds/*.wbt)
WEBOTS_FLAGS := --batch --mode=fast --no-rendering --stdout --stderr --minimize
UNIT_CPP := $(wildcard tests/unit/*.cpp)
UNIT_CXXFLAGS := -std=c++17 -Wall -Wextra -Werror -UNDEBUG -Ilibraries

.PHONY: build test unit clean

build:
	@for d in $(CONTROLLERS); do $(MAKE) --no-print-directory -C $$d || exit 1; done

test: build
	@python3 scripts/run_worlds.py --webots '$(WEBOTS)' --flags '$(WEBOTS_FLAGS)' $(WORLDS)

unit:
	@mkdir -p build/unit
	@for f in $(UNIT_CPP); do \
	  n=$$(basename $$f .cpp); echo "== $$n"; \
	  $(CXX) $(UNIT_CXXFLAGS) -o build/unit/$$n $$f && ./build/unit/$$n || exit 1; \
	done
	@python3 -m unittest discover -s tests/unit -p 'test_*.py'

clean:
	@for d in $(CONTROLLERS); do $(MAKE) --no-print-directory -C $$d clean; done
	@rm -rf build/unit
