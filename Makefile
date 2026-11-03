# make build  - compile every Webots controller
# make test   - build, then run every worlds/test_*.wbt headless.
#               A test passes only if Webots exits 0 AND prints "PASS <test name>".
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
WORLD_TESTS := $(wildcard worlds/test_*.wbt)
WEBOTS_FLAGS := --batch --mode=fast --no-rendering --stdout --stderr --minimize

.PHONY: build test clean

build:
	@for d in $(CONTROLLERS); do $(MAKE) --no-print-directory -C $$d || exit 1; done

test: build
	@for w in $(WORLD_TESTS); do \
	  name=$$(basename $$w .wbt); echo "== $$name"; \
	  out=$$($(WEBOTS) $(WEBOTS_FLAGS) $$w 2>&1); status=$$?; echo "$$out"; \
	  if [ $$status -ne 0 ] || ! echo "$$out" | grep -q "^PASS $$name"; then echo "FAIL $$name"; exit 1; fi; \
	done; echo "All world tests passed"

clean:
	@for d in $(CONTROLLERS); do $(MAKE) --no-print-directory -C $$d clean; done
